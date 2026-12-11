# Generic lunar re-enable: Stage 1 versus Stage 3 (EXPERIMENTAL, NOT EXECUTED)

## What Stage 1 does (minimum mechanism)

A generic or paired lunar occurrence is never re-enabled and never receives a new enabling generation. Three layers, all existing
or added in the occurrence guard (`beta.override_guard`, e0034_05:63):

1. `fence_generic_enable` (0012:421-430, unchanged): `false -> true` on any rule in `lunar_generic_rule` raises
   `generic lunar occurrence requires a new review`.
2. The same refusal, repeated in the guard (e0034_05:80-86), so it does not depend on trigger NAME order
   (`fence_generic_enable` < `snapshot_duration` < `zz_override_guard`). Test LU-03..LU-06 disable layer 1 and show the guard alone
   refuses with generation unchanged.
3. Qualification gate (e0034_05:95-100): an enabling write on a rule that has lunar members and is not `lunar_rule_allowed`
   (0017:39-42) raises P2001 for any writer, including the override path. Existing wrappers (0017:126-140: P2001 strict, disable when
   rolling) are unchanged; this repeats their refusal at the one place every enabling write passes.

The pre-existing "enabling generation" is `occurrence.generation` (bumped by the guard on a civil false->true, e0034_05:87). The
minimum change is to make that bump unreachable for lunar rows; no new column or table.

An override pair can never cover a lunar occurrence: `beta.override_offerable` (e0034_04:63) excludes any proposal in
`lunar_generic_rule`, `lunar_schedule`, `monthly_dashami_rule` or `lunar_rule_member` (LU-16b, LU-16c).

## What Stage 1 does NOT do (Stage 3)

* No grant, approval, review table or notice for a lunar conflict; no `occurrence_review`; no per-occurrence lunar override.
* No Telegram surface for a lunar re-enable. The owner path is: cancel and recreate (new rule, new rows, new review).
* No equivalence evidence for paired granularity (architecture H1) and no notice channel (H2).
* No change to the lunar qualification lifecycle (admission, authorization, publication, withdrawal).

## Non-regression claim and its limit

Existing lunar tests (`tests/experimental_stage1/lunar_regression/`) are unchanged and unrun against the new guard text. The new
tests (`contract/lunar/`) show the guard refuses what the fence refuses. A legacy lunar rule (`lunar_schedule`, no member row) is not
gated by layer 3; layers 1-2 do not apply to it (no `lunar_generic_rule` row). Its behaviour is unchanged from 0017 and is not
re-examined here (open D-05).
