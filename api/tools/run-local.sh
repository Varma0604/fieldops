#!/bin/bash
set -euo pipefail
: "${DATABASE_URL:?set DATABASE_URL to a new isolated test database}"
export HARBOR_INVENTORY_URL=http://127.0.0.1:18001/inventory
export FIELDOPS_API=http://127.0.0.1:18000
python -m uvicorn app.mock:app --port 18001 --log-level warning &
mock=$!
python -m uvicorn app.main:app --port 18000 --log-level warning &
api=$!
trap 'kill "$mock" "$api" 2>/dev/null || true; wait || true' EXIT
python - <<'PY'
import httpx, time
with httpx.Client(trust_env=False) as c:
 for u in ("http://127.0.0.1:18001/inventory?limit=1","http://127.0.0.1:18000/tenants"):
    for i in range(100):
        try:
            if c.get(u).status_code in (200,403):break
        except httpx.RequestError:pass
        time.sleep(.1)
    else:raise RuntimeError("servers not ready")
PY
python -m tools.benchmark "$@"
