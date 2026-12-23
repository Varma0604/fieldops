# Upgrade and rollback

The uploaded starter did not retain the source identities needed to deduplicate historical replays. This version checks for the old ingestion schema and stops before trying to use it. There is no automatic in-place migration.

1. Stop writers. Preserve the old code, mappings, and credentials. Back up the database and verify restoration into a separate environment.
2. Use a new database or a distinct Compose project. Keep the original volume intact. Schema creation assumes an empty target. The tenant registration endpoint now takes the same structured sources as the YAML files. REST sources require trusted file configuration.
3. Inventory old records by original tenant and source. Have the owner supply stable external IDs. Resolve rows marked only as replay against their original submissions. Quarantine unresolved identities. Historical reviews and their audit IDs stay in the archived database.
4. Import verified originals through the correct adapters. Preserve signed events through a trusted sender. Compare per-source counts, review conflicts, and replay a sample before routing traffic.
5. On discrepancies, suspend the new writers, preserve new input and audit history, and switch back to the intact previous deployment. Reconcile the cutover interval before resuming.

A changed mapping may produce a changed normalized payload for an old key. Test changes in staging and retain each mapping version alongside the recorded hash.
