# Unified M2 conflict override

PR #39 tracks `development/m2-conflict-override-unified` against
`development/m2-integration-01`. The PM accepted Stage 1 at
`50107669df58f705823d3c666eef80bf37734afd`. Its revision, draft PR #38 and
native evidence remain available independently. Integration resumed from the
published PR #39 checkpoint `d385e3f9edb3f53c9194b94c7543401798d6281b`.

## Integrated implementation

- Civil, generic monthly and annual Panchang, paired and supported legacy
  schedules share candidate selection and conflict predicates with the
  materializers. Calendar qualification, sunrise and re-enable fences apply.
- Projection withholds the affected occurrence or atomic batch and preserves
  the rule and unaffected output. Durable notice reservations suppress
  duplicate sends and keep uncertain deliveries reserved across restart.
- The dedicated occurrence journal binds approval and skip to the exact
  offer, disclosure and received message. The database rechecks the plan
  and conflict pairs under the writer lock. Replay reads the complete
  original outcome and applied batch. Recovery reconciles attested orphans.
- Initial civil and supported lunar approvals use the accepted series
  journal, receipt and guard. A stale initial lunar offer requires a fresh
  draft. Supported civil modification and pause/resume enforce revision
  and enabling generation. Unsafe lunar editing and re-enable still refuse.
- Native fixtures use owned database sessions, simulated gateway transport
  and synthetic archive data. One exported snapshot binds the unified dump
  and source fingerprint. The archive verifies fencing, synthetic activation
  and independent activation refusal.

Codex owned integration, SQL, journal, recovery and native infrastructure.
Claude implemented durable gateway restart and action routing in a separate
worktree. Separate Codex worktrees prepared the initial lunar migration and
native fixtures. Independent review follows successful unified native evidence.

## Verification and release

Use the [native inventory](M2_UNIFIED_NATIVE_COVERAGE.md) and
[execution procedure](M2_UNIFIED_NATIVE_EXECUTION_REQUEST.md). The unified
chain requires separate bounded disposable authorization. Offline and static
SQL checks are preparatory evidence. The operational recovery wrapper and
activation on Acer require separate authorization.

[Release file selection](M2_UNIFIED_RELEASE_SCOPE.md) identifies intended
source, required regressions, native harnesses and superseded scaffolding.
Keep the original worktrees, migrations 0001–0033 and accepted evidence
intact. Unified acceptance, independent review, release adoption and the
remaining attended M2 release gates are separate. Acer remains under STOP.
