"""Sequential real HTTP benchmark. Run against an isolated empty development database only."""

import csv
import hashlib
import importlib.metadata
import io
import json
import math
import os
import platform
import sys
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import httpx
from sqlalchemy import func, select, text

from app.core import Canonical, Ingestion, Sessions
from tools.fixture import fixture


def quantile(values, q):
    return round(sorted(values)[math.ceil(len(values) * q) - 1], 3)


def audit(slug):
    with Sessions() as db:
        q = (
            select(Canonical.source, Canonical.external_id)
            .where(Canonical.tenant_slug == slug)
            .group_by(Canonical.source, Canonical.external_id)
        )
        count = db.scalar(
            select(func.count())
            .select_from(Canonical)
            .where(Canonical.tenant_slug == slug)
        )
        unique = db.scalar(select(func.count()).select_from(q.subquery()))
        attempts = db.scalar(
            select(func.count())
            .select_from(Ingestion)
            .where(Ingestion.tenant_slug == slug)
        )
        return dict(canonical=count, extra_rows=count - unique, audit_rows=attempts)


def machine():
    with Sessions() as db:
        pg = (
            db.scalar(text("show server_version"))
            if db.bind.dialect.name == "postgresql"
            else "sqlite"
        )
    info = dict(
        os=platform.system(),
        arch=platform.machine(),
        kernel=platform.release(),
        python=platform.python_version(),
        database=pg,
        logical_cpus=os.cpu_count(),
        packages={
            k: importlib.metadata.version(k)
            for k in ["sqlalchemy", "fastapi", "psycopg", "httpx", "uvicorn"]
        },
    )
    if Path("/proc/cpuinfo").exists():
        info["cpu"] = next(
            (
                l.split(":", 1)[1].strip()
                for l in Path("/proc/cpuinfo").read_text().splitlines()
                if "model name" in l
            ),
            "unknown",
        )
        info["memory_visible"] = Path("/proc/meminfo").read_text().splitlines()[0]
    return info


def run(base, dest, n=100000, size=1000):
    if n < 1 or not 0 < size <= 5000 or n % size:
        raise ValueError("use equal batches of 1 to 5000")
    tenants = ["northstar-logistics", "harbor-retail"]
    if any(audit(t)["audit_rows"] for t in tenants):
        raise RuntimeError("Refusing to benchmark a nonempty database")
    dest.mkdir(exist_ok=True, parents=True)
    report = dict(
        utc=datetime.now(UTC).isoformat(),
        source="local synthetic fixtures",
        machine=machine(),
        rows_per_tenant=n,
        batch_size=size,
        latency="HTTP request, including commit. Nearest rank, milliseconds.",
        benchmark_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        results=[],
    )
    headers = (
        {"Authorization": "Bearer " + os.environ["OPERATOR_TOKEN"]}
        if os.getenv("OPERATOR_TOKEN")
        else {}
    )
    with (
        httpx.Client(
            base_url=base, trust_env=False, timeout=120, headers=headers
        ) as client,
        (dest / "batches.jsonl").open("x") as raw,
    ):
        for slug in tenants:
            prefix = "/tenants/" + slug
            for phase in ["initial", "replay"]:
                latencies = []
                counts = Counter()
                started = time.perf_counter()
                for i in range(0, n, size):
                    if slug == tenants[0]:
                        rows = list(fixture(slug, size, i))
                        buf = io.StringIO()
                        writer = csv.DictWriter(buf, fieldnames=rows[0])
                        writer.writeheader()
                        writer.writerows(rows)
                        path = prefix + "/csv"
                        kw = dict(
                            files={
                                "file": ("northstar.csv", buf.getvalue(), "text/csv")
                            }
                        )
                    else:
                        path = prefix + "/pull"
                        kw = dict(params=dict(offset=i, limit=size))
                    before = time.perf_counter()
                    response = client.post(path, **kw)
                    ms = (time.perf_counter() - before) * 1000
                    data = response.raise_for_status().json()
                    counts.update(data["counts"])
                    latencies.append(ms)
                    raw.write(
                        json.dumps(
                            dict(
                                tenant=slug,
                                phase=phase,
                                offset=i,
                                rows=size,
                                http_ms=ms,
                                counts=data["counts"],
                            )
                        )
                        + "\n"
                    )
                    raw.flush()
                elapsed = time.perf_counter() - started
                recon = client.get(prefix + "/reconciliation").raise_for_status().json()
                checked = audit(slug)
                row = dict(
                    tenant=slug,
                    phase=phase,
                    seconds=round(elapsed, 4),
                    rows_per_second=round(n / elapsed, 2),
                    p50_batch_ms=quantile(latencies, 0.50),
                    p95_batch_ms=quantile(latencies, 0.95),
                    counts=counts,
                    reconciliation=recon,
                    **checked,
                )
                print(slug, phase, row["rows_per_second"], counts, checked, flush=True)
                report["results"].append(row)
                assert counts == Counter(
                    {"ACCEPTED" if phase == "initial" else "DUPLICATE": n}
                )
                assert checked == dict(
                    canonical=n,
                    extra_rows=0,
                    audit_rows=n * (1 if phase == "initial" else 2),
                )
                assert (
                    recon["accepted"] == n
                    and recon["data_quality_score"] == 100
                    and recon["review"] == 0
                )
    (dest / "summary.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    run(
        os.getenv("FIELDOPS_API", "http://127.0.0.1:8000"),
        Path(sys.argv[1]),
        int(sys.argv[2]) if len(sys.argv) > 2 else 100000,
    )
