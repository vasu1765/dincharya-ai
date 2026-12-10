# M2 completion native verification packet

**Status:** prepared. Not executed. PostgreSQL and Docker execution need separate owner authorization. This packet
grants no protected-database, archive, signing, migration, Telegram, startup, STOP or deployment authority. Acer
remains under STOP.

## Candidate and prerequisites

- **Candidate:** the exact final commit of `development/m2-complete-01`, as recorded in the completion report, on a clean
  checkout. `sha256sum --quiet -c docs/daily-release.sha256` must pass.
- **Docker host:** the pinned host. `daily_feedback_delta.sh` checks the Docker ID.
- **Images, local only (`--pull never`):**
  - PG17 `sha256:ff871389…3b4f`
  - application `sha256:fff0b1b5…93ca`
- **Network:** networkless containers, tmpfs data, invented owner 101 and bot 102, and an in-memory Telegram recorder.
- **Astronomy inputs:** public DE440s `c1c7feea…49f2`, and the pinned wheel directory for calendar modes.

## Run order

The first run is diagnostic. Stop at the first failure, preserve its output, and correct the failure with the original
provider before any rerun. Allow at most three attempts.

| # | Command | Schema | Covers |
| --- | --- | --- | --- |
| 1 | `REV=<sha> tests/daily_feedback_delta.sh duration` | 0001–0011 | Duration semantics, point and block conflicts, availability reads |
| 2 | `REV=<sha> tests/daily_feedback_delta.sh preferences` | 0001–0013 | Preference revisioning, defaults and precedence |
| 3 | `REV=<sha> KERNEL=… WHEELS=… tests/daily_feedback_delta.sh lunar-qualification` | 0001–0014 | Panchang qualification gates and withheld outcomes |
| 4 | `python3 -m unittest tests/integration/rem01_confirmation_native.py` | 0001–0033 | Committed slots against confirmation, replay and foreign sender |
| 5 | `python3 -m unittest tests/integration/m2_completion_native.py` | 0001–0033 | Owner-flow completion scenarios (below) |
| 6 | `M2C_RELEASE_CHAIN=1 python3 -m unittest tests/integration/m2_completion_native.py` | 0001–0033, then e0034 and e0035 | The same scenarios on the release chain, plus conflict router attachment |

Run 5 is new and has never been executed. It drives the real `LiveReview` path through the journal-backed gateway:
- **Duration and wording.** A 1000-minute duration (the four-digit range), isolated on its own day, with "at the start";
  "1 hour in advance".
- **Rejections.** An invalid clock and an out-of-range duration never create a proposal.
- **Reminder slots.** Every occurrence that was clear of all offsets at approval carries exactly the requested offsets,
  for daily, weekly and yearly rules. A silent yearly rule has empty slot sets.
- **Preferences.** A saved default applies, and an explicit `none` overrides it.
- **`/abort`.** It changes no saved row, and the preview already shown stays approvable.
- **Stale clarification.** A lunar clarification opens, and the next civil request still creates exactly one civil
  proposal, never a lunar one.

The accepted conflict-override native suite (972/972 at `ae68c7f`) is **not** repeated. This assignment changes no
conflict module or SQL; run 6 confirms only that the router still attaches on the release chain.

## Evidence map for the 26 items awaiting verification

| Item | Offline evidence (this candidate) | Native closure |
| --- | --- | --- |
| SCH-01 | Civil conflict disclosure tests | Run 1, with conflict override accepted natively |
| SCH-04 | `test_duration*`, SCH-03 regressions | Runs 1, 5 |
| SCH-06, NLP-03 | `test_m2_context_safe` | Run 5 (stale clarification) |
| SCH-07, PAN-09 | Lunar repeat and skip tests | Run 3, then owner real-profile publication |
| SCH-08 | Point and block tests | Run 1 |
| REM-01 | Offset tests | Runs 4, 5 (recurrence slot sets) |
| REM-02 | Regression test (`796d8b3`) | Independent review only |
| REM-04 | Silent preview tests | Run 5 (silent annual) |
| REM-07, PREF-01, PREF-03, PREF-06, PREF-07, PAN-12 | `test_preferences*`, settings surface | Runs 2, 5 |
| NLP-06 | Historical context tests | Independent review only (offline-scoped) |
| NLP-09, UX-10 | `/abort` tests | Run 5 |
| NLP-10, UX-05 | `test_unsupported_replies` | Independent review only |
| PAN-04, PAN-07 | Publication and Adhika inventory tests | Run 3, then owner publication approval |
| UX-01, UX-02 | `test_help_surface`, round-trip regressions | Independent review only |
| SEC-04 | Context isolation tests | Run 5 |

## Expected evidence

- **Per run:** the exit status, the `PASS`/`FAIL` lines, and the server version.
- **Runs 5 and 6:** the `M2C_RESULT` JSON (`M2C_SHOW=1`).

Store the raw output privately, mode 600, under `~/dincharya-native-evidence/m2-completion-<sha>/`. Do not publish
raw logs.
