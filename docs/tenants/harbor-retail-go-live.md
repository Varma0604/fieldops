# Harbor Retail · reference handoff

The inventory workflow receives warehouse snapshots through a mock REST service and purchase orders in CSV. Confirm that each snapshot has its own `snapshot_id`. A SKU can appear in many snapshots. The example assumes one CSV row per purchase order. Multi-line orders need stable line IDs before import.

1. Verify warehouse, quantity, timestamp, and SKU names against the [mapping](harbor-retail-mapping.yaml). Times require an offset. Available and expected quantities must be nonnegative integers.
2. Run the README demo on an empty stack. The first 900 inventory records arrive synchronously. The worker processes the next 250 and skips all 250 on retry. Expect 117 accepted purchase orders and 3 negative quantities in review.
3. Check the 72 low-stock flags and 38 mismatches. Low stock means five units or fewer. A mismatch compares expected and available units on the same snapshot. These counts can overlap.
4. Follow the [correction exercise](../operations.md). Reconcile each source against its export and verify the audit link with the operator. Obtain sign-off before replacing a manual workflow.

For an outage, pause inventory jobs, preserve offsets, and continue using the existing inventory report. Repair the connector or restore the approved mapping before resubmitting the affected page. Review changed snapshots with the inventory owner.
