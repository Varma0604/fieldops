# Northstar Logistics · reference handoff

The dispatch workflow receives a shipment export and separate carrier events. The source owner must confirm the timezone, stable shipment references, and event identifiers before cutover.

1. Compare the shipment CSV headers to the [mapping](northstar-logistics-mapping.yaml). Use `shipment_ref` for a single shipment snapshot. Send changes as separate carrier events with a unique `event_id`.
2. On an empty demo database run `python -m tools.demo` in the API service. Expect 1,244 accepted shipments, 6 missing-hub reviews, 25 duplicate uploads, and 24 accepted carrier events. Confirm 73 delayed records in the dashboard.
3. Repeat a signed event with identical data. Confirm a duplicate. A modified body with the old signature must fail. See [source contracts](../operations.md).
4. Inspect an open row, confirm the correct hub with dispatch, and submit the complete corrected record using its audit ID. Verify the same shipment reference and the link back to the failed attempt.
5. Compare source totals with per-request outcomes and record any unexplained difference. Delay flags count events, not current shipment state. Keep the original dispatch workflow authoritative until the owner accepts the output.

If checks fail, stop uploads and webhook forwarding, retain the source files, restore the previous approved mapping, restart the API, and replay a small sample. Escalate identity conflicts to the source owner. Do not create replacement IDs to hide conflicting records.
