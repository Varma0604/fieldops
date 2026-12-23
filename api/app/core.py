"""Mapping, validation and transactional ingestion shared by all adapters."""

import hashlib
import json
import os
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import (
    JSON,
    Column,
    DateTime,
    Index,
    Integer,
    String,
    UniqueConstraint,
    create_engine,
    insert,
    inspect,
    select,
)
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as lite_insert
from sqlalchemy.orm import DeclarativeBase, sessionmaker

URL = os.getenv("DATABASE_URL", "sqlite:///./fieldops.db")
engine = create_engine(
    URL,
    connect_args={"check_same_thread": False, "timeout": 30}
    if URL.startswith("sqlite")
    else {},
)
Sessions = sessionmaker(engine, expire_on_commit=False)
MAPPINGS = Path(
    os.getenv("MAPPINGS_DIR", Path(__file__).resolve().parents[2] / "docs/tenants")
)


class Base(DeclarativeBase):
    pass


class Tenant(Base):
    __tablename__ = "tenants"
    id = Column(Integer, primary_key=True)
    slug = Column(String(80), unique=True, nullable=False)
    name = Column(String(160))
    industry = Column(String(80))
    mapping = Column(JSON, nullable=False)


class Canonical(Base):
    __tablename__ = "canonical_records"
    id = Column(Integer, primary_key=True)
    tenant_slug = Column(String(80), nullable=False)
    source = Column(String(60), nullable=False)
    external_id = Column(String(256), nullable=False)
    payload = Column(JSON, nullable=False)
    fingerprint = Column(String(64), nullable=False)
    flags = Column(String(160), nullable=False)
    __table_args__ = (
        UniqueConstraint(
            "tenant_slug", "source", "external_id", name="uq_record_identity"
        ),
    )


class Ingestion(Base):
    __tablename__ = "ingestions"
    id = Column(Integer, primary_key=True)
    tenant_slug = Column(String(80), nullable=False)
    source = Column(String(60), nullable=False)
    external_id = Column(String(256))
    raw_payload = Column(JSON, nullable=False)
    canonical_payload = Column(JSON, nullable=False)
    status = Column(String(20), nullable=False)
    errors = Column(JSON, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False)
    replayed_from = Column(Integer)
    resolved_by = Column(Integer)
    mapping_hash = Column(String(64), nullable=False)
    __table_args__ = (
        Index("ix_audit_tenant_source", "tenant_slug", "source", "status"),
    )


class Source(BaseModel):
    model_config = ConfigDict(extra="forbid")
    adapter: Literal["csv", "rest", "webhook", "api"]
    id: str = Field(min_length=1)
    mapping: dict[str, str] = Field(min_length=1)
    required: list[str]
    low_stock: int = 0
    url_env: str | None = None

    @model_validator(mode="after")
    def check(self):
        if not set(self.required + ["occurred_at", "facility"]) <= self.mapping.keys():
            raise ValueError("required canonical keys must be mapped")
        if self.adapter == "rest" and not self.url_env:
            raise ValueError("REST source needs a URL environment variable")
        return self


class Config(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tenant: str = Field(pattern=r"^[a-z0-9-]{1,80}$")
    name: str = Field(min_length=1, max_length=160)
    industry: str = Field(max_length=80)
    sources: dict[str, Source] = Field(min_length=1)


def digest(obj):
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


def register(db, cfg, replace=False):
    data = {k: v.model_dump() for k, v in cfg.sources.items()}
    if any(not k or len(k) > 60 for k in data):
        raise ValueError("invalid source")
    item = db.scalar(select(Tenant).where(Tenant.slug == cfg.tenant))
    if item and not replace:
        raise ValueError("tenant exists")
    if item is None:
        item = Tenant(slug=cfg.tenant)
        db.add(item)
    item.name, item.industry, item.mapping = cfg.name, cfg.industry, data
    return item


def initialize():
    meta = inspect(engine)
    if meta.has_table("ingestions") and "external_id" not in {
        c["name"] for c in meta.get_columns("ingestions")
    }:
        raise RuntimeError(
            "Legacy database has no source identities. Back up and follow docs/upgrade.md."
        )
    Base.metadata.create_all(engine)
    paths = sorted(MAPPINGS.glob("*-mapping.yaml"))
    if not paths:
        raise RuntimeError(f"No tenant mappings in {MAPPINGS}")
    with Sessions.begin() as db:
        seen = set()
        for f in paths:
            cfg = Config.model_validate(yaml.safe_load(f.read_text()))
            if cfg.tenant in seen:
                raise ValueError("duplicate tenant configuration")
            seen.add(cfg.tenant)
            register(db, cfg, replace=True)


def normalize(rule, row, from_csv=False):
    out = {k: row.get(v) for k, v in rule["mapping"].items()}
    errs = []

    def error(key, why):
        errs.append(dict(field=key, reason=why))

    key = row.get(rule["id"])
    if not isinstance(key, str) or not key.strip() or len(key.strip()) > 256:
        error(rule["id"], "missing or invalid external ID")
        key = None
    else:
        key = key.strip()
    extra = row.keys() - set(rule["mapping"].values()) - {rule["id"]}
    for field in sorted(extra):
        error(field, "schema drift: unexpected field")
    for field in sorted(set(rule["required"] + ["occurred_at", "facility"])):
        v = out.get(field)
        if v is None or (isinstance(v, str) and not v.strip()):
            error(field, "required field missing")
    for k, v in out.items():
        if v is None:
            continue
        if k in ("quantity", "expected", "on_hand"):
            if (
                from_csv
                and isinstance(v, str)
                and v.isascii()
                and v.isdigit()
                and len(v) <= 12
            ):
                out[k] = v = int(v)
            if type(v) is not int or not 0 <= v <= 999999999999:
                error(k, "expected nonnegative integer")
        elif not isinstance(v, str):
            error(k, "expected text")
    try:
        stamp = datetime.fromisoformat(out["occurred_at"])
        if stamp.utcoffset() is None:
            raise ValueError
        out["occurred_at"] = stamp.astimezone(UTC).isoformat()
    except (ValueError, TypeError, OverflowError):
        error("occurred_at", "expected timestamp with timezone")
    flags = []
    if not errs:
        if out.get("status") == "DELAYED":
            flags.append("delayed")
        if out.get("on_hand") is not None:
            if out["on_hand"] <= rule.get("low_stock", 0):
                flags.append("low_stock")
            if out.get("expected") is not None and out["expected"] != out["on_hand"]:
                flags.append("mismatch")
    return key, out, errs, ",".join(flags)


def present(r):
    data = {c.name: getattr(r, c.name) for c in Ingestion.__table__.columns}
    data["tenant"] = data.pop("tenant_slug")
    return data


def write_batch(db, tenant, source, rows, *, prior=None):
    """One transaction per caller. Insert first, then classify losing rows against the committed winner."""
    rule = tenant.mapping[source]
    version = digest(rule)
    slug = tenant.slug
    sql_insert = lite_insert if db.bind.dialect.name == "sqlite" else pg_insert
    result = Counter()
    single = None
    for offset in range(0, len(rows), 1000):
        audit = []
        candidates = {}
        for raw in rows[offset : offset + 1000]:
            key, doc, errors, flags = normalize(rule, raw, rule["adapter"] == "csv")
            if prior and prior.external_id and prior.external_id != key:
                raise ValueError("cannot change the original external ID")
            audit.append(
                dict(
                    tenant_slug=slug,
                    source=source,
                    external_id=key,
                    raw_payload=raw,
                    canonical_payload=doc,
                    status="REVIEW",
                    errors=errors,
                    created_at=datetime.now(UTC),
                    replayed_from=prior.id if prior else None,
                    mapping_hash=version,
                )
            )
            if not errors:
                candidates.setdefault(
                    key,
                    dict(
                        tenant_slug=slug,
                        source=source,
                        external_id=key,
                        payload=doc,
                        fingerprint=digest(doc),
                        flags=flags,
                    ),
                )
        winners = set()
        fingerprints = {}
        if candidates:
            # Stable lock order avoids deadlocks with concurrent overlapping uploads.
            stmt = (
                sql_insert(Canonical.__table__)
                .on_conflict_do_nothing(
                    index_elements=["tenant_slug", "source", "external_id"]
                )
                .returning(Canonical.external_id)
            )
            winners = set(
                db.execute(stmt, [candidates[k] for k in sorted(candidates)]).scalars()
            )
            fingerprints = {k: v["fingerprint"] for k, v in candidates.items()}
            collided = candidates.keys() - winners
            if collided:
                if db.bind.dialect.name == "postgresql":
                    from sqlalchemy import text

                    matched = db.execute(
                        text("""
                        SELECT c.external_id, c.fingerprint
                        FROM unnest(CAST(:ids AS text[])) AS batch(key)
                        JOIN canonical_records c ON c.external_id=batch.key
                        WHERE c.tenant_slug=:slug AND c.source=:src
                    """),
                        dict(ids=list(collided), slug=slug, src=source),
                    )
                else:
                    matched = db.execute(
                        select(Canonical.external_id, Canonical.fingerprint).where(
                            Canonical.tenant_slug == slug,
                            Canonical.source == source,
                            Canonical.external_id.in_(collided),
                        )
                    )
                fingerprints.update(matched.all())
        for item in audit:
            key = item["external_id"]
            if not item["errors"]:
                if key in winners:
                    winners.remove(key)
                    item["status"] = "REPLAYED" if prior else "ACCEPTED"
                elif fingerprints[key] == digest(item["canonical_payload"]):
                    item["status"] = "DUPLICATE"
                else:
                    item["errors"] = [
                        dict(
                            field=rule["id"],
                            reason="identity conflict: payload changed",
                        )
                    ]
            result[item["status"]] += 1
        if len(rows) == 1:
            single = Ingestion(**audit[0])
            db.add(single)
            db.flush()
            if prior and prior.status == "REVIEW" and not prior.resolved_by:
                # Follow the latest attempt even if it, too, requires review.
                prior.resolved_by = single.id
        else:
            db.execute(insert(Ingestion.__table__).returning(Ingestion.id), audit).all()
    return result, present(single) if single else None
