"""Recompute counts and percentiles from a saved run without database access."""

import hashlib
import json
import math
import sys
from pathlib import Path
from collections import Counter


def verify(folder):
    summary = json.loads((folder / "summary.json").read_text())
    script = Path(__file__).with_name("benchmark.py")
    assert (
        hashlib.sha256(script.read_bytes()).hexdigest() == summary["benchmark_sha256"]
    )
    batches = [
        json.loads(line) for line in (folder / "batches.jsonl").read_text().splitlines()
    ]
    n, size = summary["rows_per_tenant"], summary["batch_size"]
    phases = {
        (tenant, phase)
        for tenant in ("northstar-logistics", "harbor-retail")
        for phase in ("initial", "replay")
    }
    assert len(summary["results"]) == len(phases)
    assert len(batches) == len(phases) * n // size
    for result in summary["results"]:
        key = (result["tenant"], result["phase"])
        phases.remove(key)
        group = [b for b in batches if (b["tenant"], b["phase"]) == key]
        assert [b["offset"] for b in group] == list(range(0, n, size))
        status = "ACCEPTED" if key[1] == "initial" else "DUPLICATE"
        counts = Counter()
        for b in group:
            assert b["rows"] == b["counts"][status] == sum(b["counts"].values()) == size
            counts.update(b["counts"])
        assert dict(counts) == result["counts"]
        times = sorted(b["http_ms"] for b in group)
        for p in [50, 95]:
            assert (
                round(times[math.ceil(len(times) * p / 100) - 1], 3)
                == result[f"p{p}_batch_ms"]
            )
        assert result["canonical"] == n and result["extra_rows"] == 0
        assert result["audit_rows"] == n * (1 if key[1] == "initial" else 2)
        assert result["reconciliation"]["accepted"] == n
        assert result["reconciliation"]["data_quality_score"] == 100
        assert abs(result["seconds"] - n / result["rows_per_second"]) < 0.001
        print(*key, n, status, "OK")
    assert not phases


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run without -O to enable assertions")
    verify(Path(sys.argv[1]))
