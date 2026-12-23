# FieldOps

FieldOps imports shipment files, signed carrier events, purchase orders, and inventory snapshots into PostgreSQL. An operator can trace an exception to its input, fix a rejected row, and replay it without creating a second canonical record.

**Status** · Local reference implementations with synthetic data. Two configured tenants, one additional onboarding exercise, and a measured HTTP benchmark. AWS deployment and a real organization pilot remain open.

![Local FieldOps dashboard showing both tenants and four sources](docs/dashboard-local.png)

The screenshot comes from the mixed-data demo below. The benchmark used a separate, empty database.

## Run the demo

Use Docker Compose v2, Bash, and OpenSSL. From this directory run

```bash
bash scripts/init-local.sh
docker compose up --build -d --wait
docker compose exec -T api python -m tools.demo
docker compose exec -T worker python -m app.worker enqueue --offset 900 --limit 250 --wait
docker compose exec -T worker python -m app.worker enqueue --offset 900 --limit 250 --wait
```

Open the [dashboard](http://localhost:3000), [API reference](http://localhost:8000/docs), or [Prometheus](http://localhost:9090/targets). Refresh the dashboard after ingestion. On a fresh database, expect 2,819 attempts, 2,535 accepted records, 275 duplicates, and 9 open reviews. The worker pulls an inventory page twice. Repeating the demo adds audit rows and more invalid attempts.

Run `docker compose down` to stop. Keep the generated `.env` with the database volume. Use a fresh project and volume for benchmarks. See [upgrade and rollback](docs/upgrade.md) before using older data.

## Measured replay behavior

One local Linux run on PostgreSQL 16.2, using 100 sequential requests of 1,000 records per phase. Each replay sent the same fixture through the same adapter.

| Source and phase | Accepted | Review | Duplicates | Rows/s | P50 batch | P95 batch |
|---|---:|---:|---:|---:|---:|---:|
| Shipment CSV, initial | 100,000 | 0 | 0 | 6,507.01 | 153.755 ms | 202.541 ms |
| Shipment CSV, replay | 0 | 0 | 100,000 | 4,918.96 | 204.486 ms | 247.714 ms |
| Inventory REST, initial | 100,000 | 0 | 0 | 5,244.74 | 194.919 ms | 257.468 ms |
| Inventory REST, replay | 0 | 0 | 100,000 | 4,570.13 | 211.882 ms | 340.948 ms |

The database held **200,000 canonical records and 400,000 audit rows** after replay. The harness counted distinct source and ID pairs within each tenant and found zero extra canonical rows. Every generated row was valid, so the reconciliation score stayed at 100% for both tenants. No webhook throughput or customer performance is inferred.

Latency covers one HTTP request through database commit, including the local mock server for REST. Throughput also includes client preparation and writing the batch log. See [raw batches](evidence/local/batches.jsonl) and [machine, totals, and reconciliation](evidence/local/summary.json). Check the saved arithmetic and harness digest with only Python 3.12 installed.

```bash
python3 api/tools/verify_evidence.py evidence/local
```

### Reproduce with a fresh database

Run from `api` in a Python 3.12 environment. Use an empty, dedicated PostgreSQL database for each command that writes fixtures. The harness uses localhost ports 18000 and 18001. It refuses a database with prior attempts for either benchmark tenant.

```bash
cd api
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m pytest -q
# Set DATABASE_URL to an empty postgresql+psycopg:// database first
bash tools/run-local.sh ../evidence/my-run
python -m tools.verify_evidence ../evidence/my-run
```

`TEST_DATABASE_URL` selects a separate empty PostgreSQL database for pytest. The default test backend is temporary SQLite. `python -m tools.replay_check` exercises a single 100,000-row transaction plus replay directly on another fresh database. Never run these scripts with Python optimization enabled.

## How the implementation works

- [Mappings](docs/tenants) declare the adapter, source ID field, canonical field names, required values, and alert rules. Startup validates and registers all matching YAML files. The third [Cedar Campus exercise](docs/onboarding.md) requires no application changes.
- [Ingestion](api/app/core.py) enforces a unique database key on tenant, source, and external ID. A matching normalized payload returns `DUPLICATE`. A changed payload with the same ID goes to `REVIEW`. A new event needs a new event ID. Missing fields, extra columns, invalid timestamps, and malformed quantities also go to review.
- [Operator API](docs/operations.md) records raw input, normalized data, mapping hash, errors, timestamps, and replay lineage. A corrected record can become `REPLAYED`. Fresh information never silently replaces an earlier canonical row.
- [Inventory worker](api/app/worker.py) processes requested pages through Redis Streams. Stalled jobs can be reclaimed after two minutes. Completed and failed job results expire after a day. Failed pulls require manual resubmission. The benchmark calls the synchronous API directly.
- [Northstar](docs/tenants/northstar-logistics-go-live.md) and [Harbor](docs/tenants/harbor-retail-go-live.md) describe source-specific acceptance checks and rollback. [AWS demo](infra/terraform/README.md) and [pilot protocol](docs/pilot.md) cover the remaining field work.

## Verification boundary

The API passed 12 tests on each of SQLite and PostgreSQL. The local process test covered Redis, HTTP, the production Next.js build, browser rendering, and the metrics endpoint. [Evidence](evidence/) includes logs. Compose configuration and the rendered startup script passed static checks. A Docker daemon was unavailable, and Terraform could not start the AWS provider socket for full validation. The [CI workflow](.github/workflows/verify.yml) includes both checks. No AWS resources or external customer data were used.
