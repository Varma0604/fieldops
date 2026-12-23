# Operator guide

The Compose setup restricts published ports to the host. The server-rendered dashboard uses a viewer credential and displays aggregate information for all tenants. Anyone who can reach the dashboard can see those aggregates. Operators can read raw rows and write to all tenants. These are global demo roles. Keep the dashboard, metrics, and API private. Add per-user and per-tenant authorization, secret rotation, data retention controls, and upload limits at the ingress before handling sensitive data.

## Correct an inventory exception

With the stack running, execute from the project root in Bash. Read the generated token locally and avoid posting it in logs.

```bash
base=http://127.0.0.1:8000
auth="Authorization: Bearer $(sed -n 's/^OPERATOR_TOKEN=//p' .env)"
retail="$base/tenants/harbor-retail"
id=$(curl -fsS -H "$auth" -H 'Content-Type: application/json' \
  --data-binary @samples/harbor-inventory-invalid.json "$retail/ingest" | \
  python3 -c 'import json,sys; print(json.load(sys.stdin)["id"])')
curl -fsS -H "$auth" "$retail/records?open_only=true"
curl -fsS -H "$auth" -H 'Content-Type: application/json' \
  --data-binary @samples/harbor-inventory-corrected.json "$base/records/$id/replay"
curl -fsS -H "$auth" "$retail/reconciliation"
unset auth
```

The corrected snapshot has four available units. On a fresh ID expect `REPLAYED`, a link to the original audit ID, and a low-stock flag. A completed review cannot be edited again. A replay without a request body revalidates the original input. Signed events cannot be edited through this API. Have the sender issue a corrected, signed event. Reconcile any unresolved earlier exceptions explicitly.

## Source contracts

All routes below follow `/tenants/{tenant}`. Use the operator bearer token except for signed webhooks. The viewer can access reconciliation and metrics, but cannot read raw records or submit data.

| Request | Contract |
|---|---|
| POST `/csv?source=csv` or `/csv?source=purchase-orders` | Multipart `file`, UTF-8, unique headers, up to 32 MiB and 100,000 rows. Malformed files fail as a request. |
| POST `/pull?source=inventory-api&offset=0&limit=1000` | Reads a nonempty JSON array from the configured mock REST server, with a limit of 1–5,000 rows. |
| POST `/webhook?source=carrier` | One JSON object up to 64 KiB. Use a Unix timestamp within 300 seconds. Sign the exact body bytes as below. |
| POST `/ingest` | Single unsigned operator input with `source` and `record`. Supply the configured source explicitly. |
| GET `/records?open_only=true` | Newest unresolved reviews first. Use `before` with the last returned ID and `limit` up to 500. |

The carrier sends `X-Timestamp` and `X-Signature`. Compute the latter as `sha256=` plus the lowercase hex HMAC-SHA256 with `WEBHOOK_SECRET` over UTF-8 `{tenant}.{source}.{timestamp}.` followed by the raw body. [Demo code](../api/tools/demo.py) includes a working sender. The demo uses one signing key. Isolate credentials per integration before onboarding independent partners.

## Interpret the totals

Each valid canonical insertion increments accepted, including a successful correction. Review counts open exceptions, including repeated invalid submissions. Duplicates track identical valid replays. Attempts count all stored rows, including superseded reviews. Adapter failures without a parsed row appear in metrics. The quality score is `100 × accepted / (accepted + open reviews)`, undefined for no data. Flags count qualifying canonical records, so multiple events can refer to one shipment or SKU.

The API exposes `fieldops_ingestions_total` by status, `fieldops_source_failures_total`, `fieldops_batch_seconds`, and `fieldops_last_success_timestamp_seconds` by tenant and source. Freshness tracks the last successful processing time and includes duplicates. Use source timestamps separately to measure actual event age. Prometheus counters reset on process restart. Database totals persist.

Run `docker compose logs --tail 50 worker api` for a failed pull. Check the configured URL and page, then requeue the same offset and limit. Replays are safe for unchanged source identities. Investigate changed payloads with the data owner before changing any mapping.
