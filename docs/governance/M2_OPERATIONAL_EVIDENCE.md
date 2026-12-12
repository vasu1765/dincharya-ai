# M2 operational evidence reconciliation — 11 December 2026

Status: documentation candidate, not an acceptance permit. Runtime revision b7bc8394036b60a03441ea30d2e8b8239851a824 ([PR #41](https://github.com/vasu1765/dincharya-ai/pull/41)). Evidence below is a sanitized transcription of owner-session reports and owner confirmation in the project conversation; private receipts remain local and were not independently inspected by the documentation editor. GitHub refs were checked. Historical pinned records remain unchanged.

| Gate | Reported result | Remaining evidence |
| --- | --- | --- |
| A0 synthetic rehearsal | Passed | Retain original evidence |
| A1 actual parked schema 0032 capture | Encrypted archive; 53 tables, 2,978 rows, four sequences | Local capture receipt |
| A3 actual-data rehearsal | Passed 21 migrations; preserved all 53 original tables and 2,978 rows; router attached | E4 scoped evidence |
| A4 fenced rollback restore | Passed | E4 scoped evidence |
| CP2 rollback signature / custody | Owner signature verified; separate signing and recovery custody | Local receipt only |
| D2 cold-volume recovery | Isolated copy verified; content and metadata compared; directory allocation size difference excluded; original volume retained | Local verification receipt |
| CP3 migration | 0033, e0034_00–09 and e0035_00–09 applied; router attaches | 68 post-migration tables, 2,978 rows; live feature journeys pending |
| CP4 post-migration backup / restore | Encrypted capture and isolated restore passed; 68 tables, 2,978 rows | E4 scoped evidence |
| CP5 renewed cutover | Reported passed; STOP preserved until activation | Local receipt |
| CP6 forecast publication | Runbook corrections reported (plan mount and tmpfs); exact final publication receipt not available to editor | Obtain sanitized counts, horizon and final outcome before closing five I-class items |
| Live activation | Actual start 11 Dec 10:25 IST, 20 minutes late; signed window 11 Dec 10:05 to 18 Dec 10:05 IST, unchanged | Partial E5 observation; expiry and full week pending |
| First attended maintenance | Owner confirmed parking, digest check, encrypted backup and scrub, restart and serving preflight passed | Exact completion timestamp and next required start not supplied; checkpoint and retention verification separate |
| Historical UAT cleanup | Owner confirmed remaining synthetic activity cancelled | Retain local receipt; no further incident engineering |

Offline gate reported for final release: 1,268 (1,010 + 86 + 172); distinguish older 1,256 tooling count. No fresh tests were executed for this documentation update.

## Live and offline UAT

- PR #42: six live read-only commands passed; unthreaded replies attributed by exact bot, window and shape; measured turn latency includes polling. Preview and cancellation passed with same-message edit recovery after callback timeout.
- Historical confirmation incident: authorized read-only diagnostic reported a journaled owner-account acceptance 2.7 seconds after preview, not an application text-path bypass. Device unknown. Four focused offline regressions passed. Owner confirmed cleanup of the remaining active synthetic activity. Diagnostic reported five proposals across four titles; do not infer missing fifth row details from the abbreviated report.
- [PR #44](https://github.com/vasu1765/dincharya-ai/pull/44) at ab314ce: 289 offline dispatcher cases in mock mode, weighted 35.5/100. Outcomes: 25 understood and supported, 24 correct clarification, 22 honestly unsupported, 23 partial, 157 not understood, one incorrect assumption, 37 require live data. Catalogue allocation: 240 live-compatible, 24 controlled mutation, 13 offline-only, 12 superseded by safety checkpoint. Compatibility is not execution. Comprehensive and reduced automated runners rejected; parked. Manual checklist at tools/uat/MANUAL-CHECKLIST.md on PR #44 is the remaining functional exercise, not yet reported complete.
- 188 reported deferred findings (106 language, 26 multilingual, 34 intelligence, 22 usability) are observations, not necessarily 188 unique bugs or additions to the 67-item register.
- [PR #45](https://github.com/vasu1765/dincharya-ai/pull/45) at 056fb6e: narrowed parser correction, not accepted or deployed. Wrong relative dates, inferred weekly recurrence and swallowed durations require correction or safe clarification. Reported 1,041 tests, two release byte-pin failures; do not call the full gate passed.
- [PR #46](https://github.com/vasu1765/dincharya-ai/pull/46) at 097cfcc: offline maintenance candidate, 91 focused tests and 1,101 full-suite passes reported; independent review rejected twice, not enabled. Proposed independent owner STOP and maintenance hold; automation never clears owner STOP. Implementation and review remain pending.

## Remaining acceptance

Manual functional journeys, actual reminder delivery and duplicate evidence, forecast publication receipt, mandatory parser correctness, accepted automatic maintenance and persistent runtime, backup/checkpoint continuity, reboot/lid/worker verification, signed-window expiry, seven-day observation and owner exit decision. One attended maintenance does not prove automatic operation or complete OPS-03–07. Preserve the original 67 dispositions until individual evidence closes them. No live approval, release change, tag, branch deletion or promotion is granted here.

## Terminology

CP is used as a checkpoint label in the local release handoff; formal expansion and complete CP0–CP6 mapping not independently verified. DPAPI = Windows Data Protection API (CurrentUser protection of local recovery material); never publish protected payloads or secrets. UAT = User Acceptance Testing. CMS = Cryptographic Message Syntax.

## 12 December 2026 — isolated native civil smoke acceptance

PD accepts the limited Gate A civil smoke at draft PR #47 revision `ec61172b534e54fd20dc9fc3c1ed42746a642cce` (remote head verified). This is synthetic native evidence, not E5 production observation or M2 exit. Owner-session consolidated report is the evidence source; local raw receipts have not been inspected by PD. No release promotion or additional run is authorized.

- Invocation 1 at defca9cb235a7cac9bbf7adb856a95e9bc1e6825: exit 1, 13.564 s, all 53 migrations and router SQL check passed; LIFECYCLE-bind ValueError; six subsequent lifecycle steps not run; owned cleanup passed. Offline reproduction identified a 29-character fixture signer below existing 32-character minimum. Fixture-only in-memory signer correction and allowlisted binding diagnostics passed 42 targeted offline tests, including four regressions and a targeted independent Claude review. Broader sweep reported eleven missing-httpx failures on both original and corrected revisions; full offline suite is not newly certified.
- Invocation 2: owner authorized exactly one attended run at the corrected revision. Exit 0, 13.883 s, 66 host checks and seven lifecycle assertions passed, 900 s overall deadline with 60 s cleanup reserve. Exact immutable source, pinned daemon/images, PostgreSQL 17.11 socket-only cluster, all 53 migrations, role-separated journal runtime and unified router verified. Both owned containers independently absent, zero nonce resources, scratch roots removed, checkout clean. Both authorizations consumed.
- Preview stored exact proposal, preference and receipt, no active occurrence or reminder slots. Confirmation activated exact UUID, 30-minute 09:00 IST occurrence and two pending slots (at start and 15 minutes before); journal tip sequence 2. Read-only rule list showed exact bound actions. Distinct cancellation preview left occurrence and slots unchanged; confirmation cancelled rule revision 2, disabled occurrence, cancelled both slots, journal tip sequence 4. Final active list empty; independent SQL snapshots verified intended row changes and unrelated table fingerprints.
- Candidate-bound digest 887fe958f220a55db88bdaa346b6d6e431380813a791196909a28325aa1d7a90; template digest 7d05aaade7dade4c0c09039731e65341ffb716a24236c6bf1902f012ed3f017e; rendered run digest 251d80c12321433252f0d6e2519ce7d4ccbe1e9b051fb50698d49cc88da47cad.
- Scope limits: actual reminder delivery/timing, recurrence, modification, pause/resume, conflict-specific decisions, calendar qualification and publication, PAN-14/15 success, outer relay HTTP/n8n, Telegram SDK/HTTP and poller, production CP6, direct-login custody, restore and persistent runtime not established by this smoke. Gate B remains rejected/parked. Functional expansion still draft; comprehensive UAT not accepted. Prior manual checklist remains historical/targeted diagnostic fallback; reusable isolated functional UAT is the intended primary acceptance route. Existing personal maintenance and production observation obligations unchanged.
- Maintenance update from prior owner-session report: previous scrub 11 Dec 17:17 UTC; required next maintenance start before 12 Dec 20:47 IST. Subsequent maintenance receipt not supplied as of this documentation update; do not infer that service is currently healthy or that the deadline was met.

## 13 December 2026 — owner observation closure (OD-19)

Owner requests ending the seven-day exercise and continuing development and test. Disposition: observation checkpoint accepted by owner with remainder waived; no claim of uninterrupted seven-day operation. Latest reported operator log: 12 Dec 17:17:54 UTC / 22:47:54 IST, rc=1, STOP reinstated. Owner attributes interruption to closing laptop lid without AC power. Exact exception and possible scrub-expiry contribution not established. Current maintenance/serving status unknown beyond last reported STOP. Preserve signed window expiry and fail-closed requirements; this is not authorization to restart or override guards. Functional UAT, actual delivery, CP6, automatic maintenance, reboot/lid recovery, backup/checkpoint continuity and remaining M2 correctness gates continue. This decision supersedes earlier references to mandatory elapsed seven-day observation; all historical evidence remains intact.
