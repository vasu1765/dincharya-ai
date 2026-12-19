# TC03-B: G-1 credential-removal contract corrections

Branch `development/m2-l2r-g1`, base 70ec901. Offline only; no network, native execution or credential. `e2e.cleanup_ok`,
`l2r_acceptance` and `vmhost.gate` (65) are unchanged; `secrets` stays `unverified`; nothing is adopted. The corrected contract
is `docs/engineering/L2R-G1-EVIDENCE-CONTRACT.md`.

## Independent review findings (Codex, CHANGES REQUIRED) and where each is handled

| Review finding | ID | Fix | Regression |
| --- | --- | --- | --- |
| Host media: absence before observation counted as zeroization | G1-01 | wipe records from `cleanup.zeroize`, recomputed digests, inode binding | `tests/test_tc03_b_host.py` G101 |
| Guest files: fixed-path unstage + absence readback; complete copy removal unproven | G1-08 | per-field wipe + zero READBACK, exact count, absent field uncertain, stray stage entry uncertain | G108 |
| Guest processes: agent excluded, forwarder not covered | G1-09 | forwarder uid joins the consumer set, guard stops forwarder units, unreadable fd tables uncertain, `stop` must return `True`; agent covered by documented exemption + core/limits + host QEMU exit | G109 |
| Temporary storage: filename scans; `renamed-copy.bin` gave `{removed, scanned 2}` | G1-07 | mount table + swap + exact inventory (any name unexplained) | G107 `test_the_reviewed_counterexample_renamed_copy_is_not_removed` |
| Session persistence: complete exclusion unverified | G1-07 | memory-backed/read-only/absent roots + inventory, no `*.session` pattern | G107 |
| Core dumps: no per-consumer historical protection | G1-10 | `LimitCORE=0` readback per consumer unit + `/proc/<pid>/limits` of the agent | G110 |
| Overlays and snapshots: complete media, process, swap, snapshot evidence | G1-03, G1-04, G1-02 | launched-argv proof, swap proof, PrivateTmp readback, invocation-bound process evidence | G102-G104 |
| Recovery fence closed before the combined witness | G1-05 | `Recovery.finish(..., evidence)` gate, evaluated after removal and before the `.closed` record | G105 |
| Interpreter-backed processes (`argv[0]` is the interpreter) | G1-02 | classification by script path in the first four argv elements | G102 |

Each finding id, the failing command/output on 70ec901 and the corrected behaviour are in the task report; the baseline run is
reproducible with `git archive 70ec901` plus the two new test files (22 host and 32 guest failures or errors there, none now).

## Changed files

`vm/cleanup.py`, `vm/host_witness.py`, `vm/guest_witness.py`, `vm/guest_guard.py` (unstage/witness only), `vm/credential_removal.py`,
`telegram/vm_native.py` (scrub records, `cleanup_record` gate, `last_cleanup`), existing tests updated to the corrected semantics
(fake artifacts can never reach `removed`, so offline journeys now end with the fence open), new `tests/test_tc03_b_host.py` and
`tests/test_tc03_b_guest.py`.
