# Claude independent review — A cycle 1 (c34f336→8409523) and C initial (7df8872→dbaa2af)

## A cycle 1: offline PASS-WITH-FINDINGS; native-plan PASS-WITH-FINDINGS (fix T1-1 before worker-source grant)
F1 closed, F2 closed (independent scan of 53 chain files: exactly 5 insert targets excluded), F3 closed, F4 mostly, F5/F6 closed, F7 partial.
- T1-1 Medium: row review needs an ungranted pg_restore; add a worker-source step rendering the dump to SQL as a 4th reviewed output with SHA.
- T1-2 Medium: 30 s due window applied to no-send ticks and the expected-fail restart tick; use only before= for no-send ticks, drop window on restart tick.
- T1-3 Low: TOC regex untested against real pg_restore --list (special entries); allow documented entries.
- T1-4 Low: exclusion test static (trigger-derived inserts); add guard.
- T1-5 Low: pre-send vs unknown distinction is a documented product gap; record in matrix/owner decision.
- T1-6 Low: A-handoff stale wording.
- T1-7 Medium: see C-8.

## C initial: CHANGES-REQUIRED
- C-1 High: readoption test rewrite always passes (git history); restore original, add separate pinned candidate re-adoption delta for exactly the six changed files verified against the working tree; historical record untouched.
- C-2 Medium: "Schedule Gym biweekly on Monday at 9:00" gives one-off "Gym biweekly"; add biweekly|fortnightly|alternate|other|every N to DATE_RESIDUE.
- C-3 Medium: "Schedule Smarta Ekadashi on 2026-12-20 at 6:00" bypasses observance fence; exclude vaishnava/smarta tradition terms from civil-title route.
- C-4 Low (owner decision): festival-named literal-date yearly civil rules.
- C-5 Medium: DURATION_RESIDUE too broad ("Office hours", "Board minutes review"); require number/number-word.
- C-6 Low: trailing "on" in title.
- C-7 Low: SCH-05 matrix row lists E2 cases under E3; annotate.
- C-8 Medium: v2 manifest and PROFILES carry legacy civil-worker that A removed; drop on merge and re-render digests.
Confirmed: new case dates correct; 20 accepted cases unchanged; genuine lunar routing preserved; weekday/IST semantics correct.
