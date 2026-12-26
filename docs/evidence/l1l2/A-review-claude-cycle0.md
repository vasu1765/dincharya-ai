# Package A independent review (Claude Opus 5.5, reviewer; Codex implementer) at c34f336 vs 004fd0a

Offline draft publication: PASS-WITH-FINDINGS. Native-plan readiness: CHANGES-REQUIRED (findings 1, 2; 3 relabel).
Ran: UAT discovery 180 OK; test_uat_native_worker 12 OK; reminder worker and planned cutover OK. Plan digests unchanged for
smoke/civil-functional/lunar-functional; civil-worker a7f3c729… -> daa0d725… (expected).

1. High — WORKER-PRE-SEND bypasses RuntimeCustody.worker and signs its own rejection (native_worker.py:513-551). Production
   JournalDelivery.run_once turns any transport exception into "uncertain"; the asserted 30-second retry state is unreachable.
   Fix: drive via custody.worker with a recorder raising before request; assert uncertain, recording_ready false, no receipt;
   separate run/profile from WORKER-UNKNOWN (one fencing case per run). Retryable pre-send would be a separate reviewed source change.
2. High — archive contract unattainable via reviewed product paths (NATIVE-WORKER.md; native_worker.py:95-108); data-only dump of a
   migrated source also carries migration-seeded rows -> duplicate keys on restore. Fix: checked-in reviewed synthetic seed SQL;
   separate "worker-source" disposable step under its own exact grant producing a data-only dump excluding migration-seeded tables;
   review TOC, row values, baseline JSON, digests, storage; owner accepts SQL-seeded synthetic source as the reviewed archive.
3. Medium — WORKER-INTERRUPTED reconciliation is harness-performed finish, not product restart (native_worker.py:571-580). Relabel;
   assert lease deadline still future; document real expiry -> uncertain -> reviewed receipt path.
4. Medium — real-clock margins thin (~250-270 s of 300 s); due anchored before prepare; post-tick fault_due checks. Fix: anchor on
   database_now at prepare start, check margins before each tick, fail early on budget.
5. Low — WORKER-BIND reports ephemeral CMS digest not raw pin; CMS roundtrip key adjacent; openssl unpinned (needs >= 3.0).
6. Low — real dispatcher-driven prepare() untested offline.
7. Low — handoff says uncommitted; pre-send wording misstates production behaviour.
Confirmed: real PlannedCutover with runtime sessions closed; binding after finalization; independent admin evidence; refusal without
archive pins; fault injectors confined to tools/uat. Oracles for DUE, DUPLICATE, MISSED strong; CANCELLED-STALE weak but valid.
