"""Measure a fresh mapping walkthrough. Start BEFORE filling discovery answers."""

import hashlib
import re
import json
import shutil
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import yaml


def stamp(label):
    return dict(step=label, unix=time.time(), utc=datetime.now(UTC).isoformat())


out = Path(sys.argv[2])


def event(label, **kw):
    with (out / "events.jsonl").open("a") as f:
        f.write(json.dumps({**stamp(label), **kw}) + "\n")


def hashfile(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


op = sys.argv[1]
if op == "start":
    out.mkdir(exist_ok=False, parents=True)
    event("discovery_template_opened")
    shutil.copy("../docs/discovery-template.yaml", out / "discovery.yaml")
elif op == "map":
    data = yaml.safe_load((out / "discovery.yaml").read_text())
    if data.get("adapter") != "csv" or not re.fullmatch(
        r"[a-z0-9-]{1,80}", str(data.get("tenant") or "")
    ):
        raise ValueError("Use a lowercase tenant slug and CSV for this walkthrough")
    if not all(data.values()):
        raise ValueError("incomplete discovery")
    event("discovery_completed", sha256=hashfile(out / "discovery.yaml"))
    cfg = {k: data[k] for k in ("tenant", "name", "industry")}
    cfg["sources"] = {
        data["source"]: dict(
            adapter=data["adapter"],
            id=data["external_id"],
            mapping=data["canonical_mapping"],
            required=list(data["canonical_mapping"]),
        )
    }
    mapped = out / (data["tenant"] + "-mapping.yaml")
    mapped.write_text(yaml.safe_dump(cfg, sort_keys=False))
    event("mapping_generated", sha256=hashfile(mapped))
elif op == "verify":
    import os
    import tempfile

    log = [json.loads(line) for line in (out / "events.jsonl").read_text().splitlines()]
    assert [x["step"] for x in log] == [
        "discovery_template_opened",
        "discovery_completed",
        "mapping_generated",
    ]
    discovery = out / "discovery.yaml"
    data = yaml.safe_load(discovery.read_text())
    mapping = out / (data["tenant"] + "-mapping.yaml")
    assert (
        hashfile(discovery) == log[1]["sha256"]
        and hashfile(mapping) == log[2]["sha256"]
    )
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["MAPPINGS_DIR"] = tmp
        for f in Path("../docs/tenants").glob("*-mapping.yaml"):
            shutil.copy(f, tmp)
        shutil.copy(mapping, tmp)
        from fastapi.testclient import TestClient

        from app.main import app

        h = (
            {"Authorization": "Bearer " + os.environ["OPERATOR_TOKEN"]}
            if os.getenv("OPERATOR_TOKEN")
            else {}
        )
        with TestClient(app, headers=h) as c:
            prefix = "/tenants/" + data["tenant"]
            assert c.get(prefix + "/reconciliation").json()["attempts"] == 0
            event(
                "config_loaded", tenants=[r["slug"] for r in c.get("/tenants").json()]
            )
            for status in ["ACCEPTED", "DUPLICATE"]:
                f = out / "sample.csv"
                result = (
                    c.post(
                        prefix + "/csv",
                        params={"source": data["source"]},
                        files={"file": (f.name, f.read_bytes())},
                    )
                    .raise_for_status()
                    .json()
                )
                assert result["counts"][status] == result["total"] > 0
                event(
                    status,
                    counts=result["counts"],
                    elapsed_seconds=round(time.time() - log[0]["unix"], 3),
                    sample_hash=hashfile(f),
                )
            final = c.get(prefix + "/reconciliation").json()
            assert final["accepted"] == final["duplicates"] == result["total"]
            event("verified", reconciliation=final)
else:
    raise ValueError("choose start, map, verify")
