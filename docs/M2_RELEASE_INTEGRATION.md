# M2 unified conflict override: development integration

`development/m2-integration-01` integrates the accepted unified conflict override
([acceptance](M2_UNIFIED_ACCEPTANCE.md)) by fast-forward. This record grants
no merge to `main`, migration promotion, activation or deployment authority.
Acer remains under STOP.

## Lineage

| Item | Revision |
| --- | --- |
| Previous integration head | `2a64ab1a90fa921d26ee70b716be951ba8e39366` |
| Accepted executable revision (native 972/972) | `ae68c7f12a45adb8ab131d7134556c89eabd4ad4`, tree `6fa60e175dd84cfea468fa53359169f016447738` |
| Acceptance record (docs only) | `e8364fe09d76c43f831f9e12aa612bc2ad6964a8` |

The previous integration head was an ancestor of the accepted revision. The
integration added no executable change: its diff against
`ae68c7f` contains documentation only. Git history preserves the full
unified development, review and remediation lineage.

## Release file classification

| Class | Paths | Disposition |
| --- | --- | --- |
| Application release source | `dincharya/conflict_*.py` (8 modules), and changes to `daily_live.py`, `daily_review.py`, `authority_journal.py`, `journal_operations.py`, `recovery_activation.py` and `recovery_inspection.py` | Shipped. `LiveReview.configure_conflict_router` attaches conflict review only when the complete unified SQL interface is installed. Without the new migrations, the existing runtime behaviour is unchanged. |
| Release migrations, not promoted | `database/experimental/stage1/migration/e0034_00..09` and `database/experimental/unified/e0035_00..09` | Accepted bytes, unchanged. Promotion into the personal sequence needs explicit owner approval and the attended release. |
| Accepted production migrations | `database/personal/0001..0033` | Unchanged. Not rewritten. |
| Required regression coverage | `tests/experimental_unified/test_*.py` (172 offline tests), the Stage 1 contract, planner, lunar, privilege and gateway groups, the unified SQL groups, and REM-01 | Retained. They are part of the authoritative offline gate and the native inventory. |
| Disposable native harness | `tests/experimental_stage1/native/run_stage1.sh`, `tests/experimental_unified/{run_native.sh,attended_launch.sh,archive_roundtrip.sh,run_paired_race.sh}`, `database/experimental/stage1/archive_lifecycle/`, and the label and migration manifests | Retained as verification tooling. Its checksums are pinned by the native packet. |
| Historical scaffolding | v2 prototype and the alternate Stage 1 streams | Already absent from this tree. They remain available at `50107669` and in Git history. A reference scan found no unused experimental file. |

## Migration order and manifests

The release order is 53 migrations, matching the accepted native install order:

1. `0001..0033` (personal);
2. `e0034_00..09`;
3. `e0035_00..09`.

| Manifest | Scope | State on this tree |
| --- | --- | --- |
| `database/experimental/stage1/archive_lifecycle/MIGRATION_PINS.txt` | 43 ordered pins, `0001..0033` and `e0034_00..09` | All verified against the files. The personal pins equal `docs/daily-release.sha256`. |
| `database/experimental/unified/MANIFEST.sha256` | `e0035_00..09` | Verified. |
| Native packet `packet-ae68c7f.md` | 25 pinned artifacts | Verified at execution. |
| `docs/daily-release.sha256` | The approved daily release (REM-01 lineage `689263d`) | Not regenerated. 15 entries differ. 8 were already stale in the integration lineage: `daily_live.py`, `daily_queries.py`, `daily_review.py`, `feedback_intent.py`, `lunar_natural.py`, `recurring_intent.py`, `tests/test_daily_feedback.py` and `tests/test_release_2b_dispatch.py`. The other 7 changed only through the unified work: `authority_journal.py`, `journal_operations.py`, `recovery_activation.py`, `recovery_inspection.py`, `tests/test_daily_live_release.py`, `tests/test_journal_operations.py` and `tests/test_segmented_journal.py`. The unified work also changed `daily_live.py` and `daily_review.py`, which were already stale. |

Regenerate `docs/daily-release.sha256` once, from the final M2 release source,
during attended release preparation. At that point, add the 8 `conflict_*`
modules that `daily_live.py` loads. Regenerating it earlier would publish a
release manifest for a candidate that still changes.

## Verification

The authoritative offline gate on the integration head passed with 1,129 tests and
zero failures, errors or skips. The material-change assessment found no executable
difference from the native-accepted tree, so no targeted review or native rerun is
required.
