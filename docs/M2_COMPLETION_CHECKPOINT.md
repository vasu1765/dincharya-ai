# Milestone 2 completion checkpoint

This is the historical INT-006 checkpoint. See the
[integrated results](M2_COMPLETION_RESULTS.md) for subsequent stages.

## INT-006 recovery adoption

GitHub draft PR #23 was at `c0c1f5dcdd02a83b8845612623167688fe0167ec`, draft
PR #27 was at `27920b09d93b77dcd417a403af5a0049da4c3deb`, and festival
draft PR #24 was at `36ef69a5a61d34523718312543ab3b7cf9457a21`. The
recovery candidate descended directly from the integrated branch. The
festival branch split at `5ad627c445f1fe6f1077a5283c4d7d40fe505f6f` and
remains separate for tradition and source review.

The development branch fast-forwarded to the reviewed recovery candidate.
Migrations 0001–0018, the calendar engine and CAL-005A qualification
artifacts are unchanged. Migrations 0019–0026 retain their order and exact
tested source. All 184 release hashes matched. The source and test paths
are byte-identical to the accepted native journey revision `40cc2e6`.
INT-005 evidence for the populated upgrade, forced synchronous commit,
scoped startup, exact-tip activation, receipt reconciliation, one fake
transport call, quarantine and disposable cleanup carries forward.
[Exact reviewed evidence](INT005_RECOVERY_READINESS.md)

## Sequence after adoption

| Stage | Status |
| --- | --- |
| PERF-001 | Isolated implementation and acceptance required before adoption. |
| REC-006 | Fresh-cluster role provisioning and encrypted restore remain untested. Existing acceptance used two databases in one fixture cluster. |
| CAL-006 / CAL-007 | CAL-005A remains valid for 30 ordinary Delhi monthly Purnimanta profiles from 1 January to 7 March 2027. Wider evidence, annual rules and intercalary cases remain open. |
| FEST-003 | Draft PR #24 remains research; claims require tradition-specific primary or institutional evidence. |
| Functional completeness | Existing scoped evidence carries forward. Signed recorded-update and negative-case matrix remains open. |
| OPS-003 | Local operational acceptance and custody checklist remain open. Production provisioning and access require separate approval. |
| INT-007 / M2-EXIT | Consolidated acceptance and owner decision matrix remain open. |
