# Third tenant walkthrough

Cedar Campus is a fictional equipment desk. A checkout is identified by loan number. Two loans may reference the same asset. The [exercise](../evidence/onboarding) contains discovery answers, a sample, generated mapping, hashes, and timestamped events.

The recorded walkthrough copied prepared answers into the template and used FastAPI TestClient against PostgreSQL. Three loans loaded and three retries returned duplicate. The 2.081 seconds to first acceptance measure the scripted exercise only. Human discovery and implementation time remain unknown.

## Repeat with a new operator

Start from the `api` directory in the Python environment described in the README. Use an empty, disposable database. The mapping loader writes tenant configuration even during verification.

```bash
export DATABASE_URL=sqlite:///./training.db
python -m tools.onboard start ../training
# Complete ../training/discovery.yaml and save a small export as ../training/sample.csv
python -m tools.onboard map ../training
python -m tools.onboard verify ../training
```

Start before interpreting the source. Use a new slug and a CSV source. Specify the source identifier and a canonical-to-source mapping including `occurred_at` and `facility`. Include the owner, cadence, and measurable acceptance checks. All mapped fields are required in this walkthrough. Do not reuse the prepared answers in a human timing study.

Inspect `events.jsonl` for elapsed time from opening the template to first accepted ingest. Retain failed attempts and log interruptions or assistance. The replay must preserve the canonical count. Document environment setup separately. Obtain the operator's approval before publishing a timing result.

To enable the example on the demo stack, copy `evidence/onboarding/cedar-campus-mapping.yaml` into `docs/tenants/`, restart the API, and upload the sample to `/tenants/cedar-campus/csv?source=checkouts`. Restarting reloads mappings. Removing a YAML file does not delete stored tenant state.
