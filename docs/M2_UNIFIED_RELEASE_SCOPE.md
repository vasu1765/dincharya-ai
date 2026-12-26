# Unified conflict override release scope

The unified candidate layers onto accepted Stage 1
`50107669df58f705823d3c666eef80bf37734afd` in draft PR #38.
The accepted revision remains the evidence source for its native results and
independent review. The unified branch uses a separate development and review
lineage. Acer remains under STOP.

| Purpose | Paths and decision |
| --- | --- |
| Intended integration source | Relevant `dincharya/` application and journal changes, the ordered `database/experimental/stage1/migration/` and `database/experimental/unified/` sequences, and the reviewed restore and role contract. Promote migration bytes only after explicit owner approval. |
| Required regression tests | Stage 1 contract, planner, lunar, privilege and gateway groups plus unified simulations, occurrence decisions, transition and recovery groups, and all seven REM-01 assertions. |
| Native harness and inputs | The pinned Stage 1 runner with unified groups, the Stage 1 archive lifecycle harness, the new unified archive roundtrip, and exact migration and expected-label manifests. These are disposable verification tooling. |
| Operational rollout | The experimental recovery wrapper, protected-environment custody and owner activation remain separately reviewed operations. |
| Historical evidence | The v2 prototype and the alternate Stage 1 planner, journal, lock and restore streams and their standalone rehearsals are available in the accepted revision. Their consolidated successors and all accepted test groups stay in this branch. |

The draft PR is a development branch. Source adoption needs a dedicated
review of the files and migration ordering. Native acceptance evidence stays
attached to the exact tested tree.
