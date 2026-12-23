"""HTTP adapters and operator endpoints."""

import csv
import hashlib
import hmac
import io
import json
import os
import time
from collections import Counter as Counts
from contextlib import asynccontextmanager
from datetime import UTC, datetime

import httpx
from fastapi import (
    Depends,
    FastAPI,
    Header,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
)
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from .core import (
    Canonical,
    Config,
    Ingestion,
    Sessions,
    Tenant,
    initialize,
    present,
    register,
    write_batch,
)


@asynccontextmanager
async def lifespan(app):
    initialize()
    yield


app = FastAPI(title="FieldOps", version="0.2.0", lifespan=lifespan)
labels = ["tenant", "source"]
attempts = Counter("fieldops_ingestions", "Rows processed", labels + ["status"])
failures = Counter("fieldops_source_failures", "Rejected adapter requests", labels)
latency = Histogram(
    "fieldops_batch_seconds", "Source batch processing including commit", labels
)
freshness = Gauge(
    "fieldops_last_success_timestamp_seconds",
    "Last successfully processed source batch",
    labels,
)
MAX_BYTES = 32 * 1024 * 1024


def session():
    with Sessions() as db:
        yield db


def access(request: Request, authorization: str = Header("")):
    token = os.getenv("OPERATOR_TOKEN")
    viewer = os.getenv("VIEWER_TOKEN")
    if not token and not viewer and os.getenv("FIELDOPS_MODE", "local") == "local":
        return
    allowed = [token]
    if request.method == "GET" and not request.url.path.endswith("/records"):
        allowed.append(viewer)
    if not any(
        key and hmac.compare_digest(authorization.encode(), f"Bearer {key}".encode())
        for key in allowed
    ):
        raise HTTPException(403, "access denied")


auth = [Depends(access)]


class Payload(BaseModel):
    source: str = Field(default="api", max_length=60)
    record: dict


class Fix(BaseModel):
    record: dict


def find(db, slug):
    tenant = db.scalar(select(Tenant).where(Tenant.slug == slug))
    if not tenant:
        raise HTTPException(404, "tenant not found")
    return tenant


def resolve(db, slug, source, adapter=None):
    tenant = find(db, slug)
    if source == "api" and source not in tenant.mapping:
        source = next(iter(tenant.mapping))
    rule = tenant.mapping.get(source)
    if not rule or (adapter and rule["adapter"] != adapter):
        raise HTTPException(404, "unknown source or adapter")
    return tenant, source, rule


def store(db, t, source, rows, prior=None):
    if not 1 <= len(rows) <= 100000 or any(not isinstance(x, dict) for x in rows):
        raise HTTPException(422, "expected 1 to 100000 objects")
    try:
        if "\\u0000" in json.dumps(rows, allow_nan=False):
            raise ValueError("invalid null character")
        counts, record = write_batch(db, t, source, rows, prior=prior)
    except (ValueError, TypeError, OverflowError) as e:
        raise HTTPException(422, str(e)) from e
    db.commit()
    for k, n in counts.items():
        attempts.labels(t.slug, source, k).inc(n)
    if counts["ACCEPTED"] + counts["REPLAYED"] + counts["DUPLICATE"]:
        freshness.labels(t.slug, source).set_to_current_time()
    return dict(
        total=len(rows),
        counts={k: counts[k] for k in ["ACCEPTED", "REVIEW", "DUPLICATE", "REPLAYED"]},
        record=record,
    )


def receive(db, t, source, get_rows, prior=None):
    with (
        latency.labels(t.slug, source).time(),
        failures.labels(t.slug, source).count_exceptions(),
    ):
        return store(db, t, source, get_rows(), prior)


@app.get("/health")
def health():
    return {"status": "ok", "time": datetime.now(UTC).isoformat()}


@app.get("/metrics", dependencies=auth)
def metrics():
    return Response(generate_latest(), headers={"Content-Type": CONTENT_TYPE_LATEST})


@app.get("/tenants", dependencies=auth)
def tenants(db=Depends(session)):
    return [
        dict(
            slug=t.slug,
            name=t.name,
            industry=t.industry,
            mapping=next(iter(t.mapping.values()))["mapping"],
            sources=list(t.mapping),
        )
        for t in db.scalars(select(Tenant).order_by(Tenant.slug))
    ]


@app.post("/tenants", status_code=201, dependencies=auth)
def create_tenant(data: Config, db=Depends(session)):
    # Arbitrary URLs and secrets cannot be selected through tenant creation.
    if any(s.adapter == "rest" for s in data.sources.values()):
        raise HTTPException(422, "REST connectors are configured by file")
    try:
        register(db, data)
        db.commit()
    except (ValueError, IntegrityError) as e:
        raise HTTPException(409, "invalid or duplicate tenant") from e
    return data


@app.post("/tenants/{slug}/ingest", status_code=201, dependencies=auth)
def ingest(slug: str, data: Payload, db=Depends(session)):
    t, source, rule = resolve(db, slug, data.source)
    if rule["adapter"] == "webhook":
        raise HTTPException(403, "use signed webhook")
    return receive(db, t, source, lambda: [data.record])["record"]


def parse_csv(file):
    raw = file.file.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise HTTPException(413, "CSV exceeds limit")
    try:
        reader = csv.DictReader(
            io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True
        )
        names = reader.fieldnames or []
        if not names or len(set(names)) != len(names) or not all(names):
            raise HTTPException(422, "missing or duplicate CSV headers")
        rows = []
        for r in reader:
            if None in r or None in r.values():
                raise HTTPException(422, "malformed CSV row")
            if len(rows) >= 100000:
                raise HTTPException(413, "too many records")
            rows.append(r)
        return rows
    except (UnicodeError, csv.Error) as e:
        raise HTTPException(422, "malformed CSV") from e


@app.post("/tenants/{slug}/csv", dependencies=auth)
def upload(slug: str, file: UploadFile, source: str = "csv", db=Depends(session)):
    t, source, _ = resolve(db, slug, source, "csv")
    return receive(db, t, source, lambda: parse_csv(file))


@app.post("/tenants/{slug}/pull", dependencies=auth)
def pull(
    slug: str,
    source: str = "inventory-api",
    offset: int = Query(0, ge=0),
    limit: int = Query(1000, ge=1, le=5000),
    db=Depends(session),
):
    t, source, rule = resolve(db, slug, source, "rest")

    def fetch():
        url = os.getenv(rule["url_env"])
        if not url:
            raise HTTPException(503, "inventory endpoint not configured")
        try:
            with httpx.Client(
                timeout=10, trust_env=False, follow_redirects=False
            ) as client:
                r = client.get(url, params=dict(offset=offset, limit=limit))
                r.raise_for_status()
                if len(r.content) > MAX_BYTES:
                    raise ValueError
                items = r.json()
                if not isinstance(items, list) or len(items) > limit:
                    raise ValueError
                return items
        except (httpx.HTTPError, ValueError) as e:
            raise HTTPException(502, "invalid inventory response") from e

    return receive(db, t, source, fetch)


@app.post("/tenants/{slug}/webhook")
async def webhook(
    slug: str,
    request: Request,
    source: str = "carrier",
    x_timestamp: str = Header(""),
    x_signature: str = Header(""),
    db=Depends(session),
):
    t, source, _ = resolve(db, slug, source, "webhook")
    raw = await request.body()

    def read():
        secret = os.getenv("WEBHOOK_SECRET")
        if not secret:
            raise HTTPException(503, "signature verification not configured")
        if len(raw) > 65536:
            raise HTTPException(413, "oversized event")
        if (
            not x_timestamp.isascii()
            or not x_timestamp.isdigit()
            or len(x_timestamp) > 11
            or abs(time.time() - int(x_timestamp)) > 300
        ):
            raise HTTPException(401, "invalid timestamp")
        message = f"{slug}.{source}.{x_timestamp}.".encode() + raw
        expected = (
            "sha256=" + hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()
        )
        if not hmac.compare_digest(expected.encode(), x_signature.encode()):
            raise HTTPException(401, "bad signature")
        try:
            return [json.loads(raw)]
        except ValueError as e:
            raise HTTPException(422, "invalid JSON") from e

    return receive(db, t, source, read)


@app.get("/tenants/{slug}/records", dependencies=auth)
def records(
    slug: str,
    status: str | None = None,
    limit: int = Query(100, ge=1, le=500),
    before: int | None = None,
    open_only: bool = False,
    db=Depends(session),
):
    find(db, slug)
    q = select(Ingestion).where(Ingestion.tenant_slug == slug)
    if status:
        q = q.where(Ingestion.status == status)
    if before:
        q = q.where(Ingestion.id < before)
    if open_only:
        q = q.where(Ingestion.status == "REVIEW", Ingestion.resolved_by.is_(None))
    return [
        present(row) for row in db.scalars(q.order_by(Ingestion.id.desc()).limit(limit))
    ]


@app.post("/records/{record_id}/replay", dependencies=auth)
def replay(record_id: int, fix: Fix | None = None, db=Depends(session)):
    prev = db.scalar(
        select(Ingestion).where(Ingestion.id == record_id).with_for_update()
    )
    if not prev:
        raise HTTPException(404, "record not found")
    if prev.resolved_by:
        raise HTTPException(409, f"superseded by {prev.resolved_by}")
    t, source, rule = resolve(db, prev.tenant_slug, prev.source)
    if fix and (prev.status != "REVIEW" or rule["adapter"] == "webhook"):
        raise HTTPException(409, "corrections require an open unsigned review")
    raw = fix.record if fix else prev.raw_payload
    return receive(db, t, source, lambda: [raw], prev)["record"]


@app.get("/tenants/{slug}/reconciliation", dependencies=auth)
def reconciliation(slug: str, db=Depends(session)):
    t = find(db, slug)
    sources = {
        s: dict(accepted=0, review=0, duplicates=0, attempts=0, last_success=None)
        for s in t.mapping
    }
    grouped = (
        select(
            Ingestion.source,
            Ingestion.status,
            Ingestion.resolved_by.is_(None),
            func.count(),
            func.max(Ingestion.created_at),
        )
        .where(Ingestion.tenant_slug == slug)
        .group_by(Ingestion.source, Ingestion.status, Ingestion.resolved_by.is_(None))
    )
    for s, status, unresolved, n, when in db.execute(grouped):
        v = sources.setdefault(
            s, dict(accepted=0, review=0, duplicates=0, attempts=0, last_success=None)
        )
        v["attempts"] += n
        if status == "REVIEW":
            if unresolved:
                v["review"] += n
        else:
            if status == "DUPLICATE":
                v["duplicates"] += n
            else:
                v["accepted"] += n
            when = when.astimezone(UTC) if when.tzinfo else when.replace(tzinfo=UTC)
            v["last_success"] = max(v["last_success"] or when, when)
    sums = {
        k: sum(v[k] for v in sources.values())
        for k in ("accepted", "review", "duplicates", "attempts")
    }
    total = sums["accepted"] + sums["review"]
    flags = (
        select(Canonical.flags, func.count())
        .where(Canonical.tenant_slug == slug, Canonical.flags != "")
        .group_by(Canonical.flags)
    )
    alerts = Counts()
    for codes, n in db.execute(flags):
        for f in codes.split(","):
            alerts[f] += n
    return dict(
        tenant=slug,
        total=total,
        **sums,
        data_quality_score=round(100 * sums["accepted"] / total, 2) if total else None,
        alerts=alerts,
        sources=sources,
    )
