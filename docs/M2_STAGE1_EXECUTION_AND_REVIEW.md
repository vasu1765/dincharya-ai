# M2 Stage 1: prototype execution and independent review (record)

Status: prototype evidence obtained. Stage 1 is NOT accepted. Implementation is NOT authorized.

## Restore handoff (verified from the observer's own records)
- Completion record and success marker validated directly: plan 401d000d…, restore revision eb0f3b9, launcher 58480383…
- restore=passed; verification passed before and after authority fencing; cleanup passed; STOP present; scheduled task disabled; scheduler result 0; no blocker field.
- Window: started 19:00:00 IST; completed 19:00:07.078 IST.

## Coordinator
- Detached coordinator (pid 2568644, armed 18:43 IST) detected the success marker at 19:00:22 IST, passed its checks, executed the approved command once, and exited. Single-execution lock present; no retry.

## Prototype execution (revision e645f85, PostgreSQL 17.11, pinned image ff87138…)
- Evidence: cdproto-evidence-64f5ab0b0fcf0ac8cab6d3aa.txt (outside repository). Verdict PASS.
- Labels: 93 expected, 93 pass, 0 fail. SQLSTATE assertions: 29, all match expected.
- Protected containers before and after: identical (running; ids, health, restart counts, start times).
- Cleanup: run container removed by recorded id; zero prototype-labelled and zero restore-labelled residues.
- Limits: synthetic prototype. It does not exercise the real decision path, real slot creation, or lunar markers.

## Independent Stage 1 review (gpt-6.2-sol, high, read-only): ESCALATE
Blockers (per reviewer, to be consolidated for PM):
1. Stale approvals can strand the real retry; replay re-enters the mutating path.
2. Civil projection and slot atomicity lack a real-schema proof (planner parity, slots, strict vs rolling).
3. Restore can hide a bad grant before validation; no archive-based rehearsal yet.
4. Writer lock contract open: effective ACLs, per-role isolation, direct DML and the compatibility roll_forward.
5. Disclosure lacks received-message proof (gateway renders every frozen pair).
Major: lunar regression evidence for the shared write path is required.
Minor: some labels overstate their assertions (T01e, T05i, T06g, T10k). Correcting them changes the reviewed tests and therefore needs fresh authorization; they were not changed.

## Next
No implementation authorization. Next steps require explicit PM decision: whether to commission native real-schema proofs (not run), and whether to revise the labels before any further execution.
