# conflict_override_stage1_v2 corrections (UNEXECUTED; SQL not run)

Copy of conflict_override_stage1 (frozen, untouched). Only four labels changed. Label count stays 93; one rename (T05i). SQLSTATE notice count unchanged (T01e moved from t_expect to t_expect_msg, which emits exactly one SQLSTATE notice like t_expect; T05i stays t_expect).

## T01e-native-exclusion-backstop (kept label; strengthened)
- Existing proved: an overlapping explicit-duration insert raises 23P01 after DISABLE TRIGGER occ_before. It never checked the trigger state or which mechanism raised, and the guard's own 23P01 would also satisfy it.
- Label claims: the narrowed native exclusion itself rejects the overlap with the guard off.
- Changed: statement is now a DO block that raises XX001 unless pg_trigger.tgenabled='D' for occ_before, raises XX002 unless the partner (ra 10:00-11:00) is enabled, unstamped and ranged, then inserts the 10:20-11:20 row. Uses t_expect_msg: SQLSTATE 23P01 AND message matches 'violates exclusion constraint "proto_active_duration"' (the guard puts the constraint name only in CONSTRAINT, not the message).
- Why: ties 23P01 to the native constraint and the disabled-guard condition; the original insert and expectation are retained.

## T05i (renamed to T05i-caller-point-snapshotted-before-guard-rejected; behavioural)
- Existing proved: position('STEP1')<position('STEP2') in prosrc; passes if STEP1 is absent (position 0 < n) and says nothing about behaviour.
- Label claims: snapshot happens before the guard.
- Changed: insert for rule rd (60 min) at 11:10 with caller duration NULL and ends NULL must be rejected 23P01. 11:10-12:10 overlaps only the stamped 10:30-11:30 row, which native indexes ignore; if the guard ran first it would see a point (accepted, policy D3) and the insert would succeed. Rejection proves the rule duration was snapshotted first. The DO block also keeps the source-order check, failing (XX001) if STEP1/STEP2 is absent or misordered.
- Why: outcome-based proof; original assertion is preserved, with the absent-marker hole closed. Rename needed only because the label described a source property; EXPECTED_LABELS.txt updated (still 93).

## T06g-disable-always-allowed (kept label; strengthened)
- Existing proved: one UPDATE enabled=false on rn did not error (t_expect_ok); effect only seen later in T06h.
- Label claims: disabling an authorized row is always allowed.
- Changed: DO block asserts before: rn enabled, stamped, generation 1. Runs the UPDATE, requires exactly one row, then rn is disabled with stamp NULL and generation 1, and the partner rx row is identical (whole-row compare) to its pre-update value and still enabled and unstamped. Any failure raises, failing the label.
- Why: asserts success, stamp clearing and partner immutability in the label itself; original success condition retained.

## T10k-invariant-clean-after-partner-disable (kept label; strengthened)
- Existing proved: violations() empty and rn stamp = s0 after T10j; passes vacuously if the pair was never enabled or rx was never disabled.
- Label claims: invariant stays clean after the partner is disabled while the pair was a valid overlap.
- Changed: before T10j a psql \gset captures pair_enabled_before (rx 10:00 enabled AND rn 10:30 enabled, stamp s0, generation 1). T10k requires it true, rx now disabled, rn still enabled with stamp s0 and generation 1, violations() empty, and the original stamp equality.
- Why: fails if the pair was never enabled or the partner disable did not take effect.
