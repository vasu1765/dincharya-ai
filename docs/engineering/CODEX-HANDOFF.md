# Handoff to Codex, 28 December 2026, 23:40 IST

The owner has moved primary development from Claude to Codex. This page is complete without the Claude conversation. Detail is in the linked pages; do not repeat accepted work.
The repository is **public**: no names, bot names, ids, tokens or personal data in files, commits or pull requests.

## 1. State

| | Branch and commit | Folder | PR | Status |
| --- | --- | --- | --- | --- |
| M2 | release `902282c` | | | Accepted (D28) |
| M3 Adhyayan | `development/m3-fix-01` `ad4bb3f` | `~/dincharya-m3-fix` | #61 (on #55) | Used successfully. **Open:** the owner has not confirmed the two Sanskrit messages |
| **M4, installed** | release `89e603b`; `development/m4-01` `755b65e` adds documents and tests only | runs from `~/dincharya-release-89e603bb251e`; work: `~/dincharya-m4-main` | #60 | Installed 28 Dec, 14:22 IST. Ten core Telegram checks passed. **Open:** one request in the owner's own words; the maintenance of 29 Dec |
| M5 Daily companion | `development/m5-integration-01` `e63985e` | `~/dincharya-m4-replay` (sic); release folder ready: `~/dincharya-release-e63985edc0f0` | #62 | Qualified, reviewed, not installed |
| M6 Reliability | `development/m6-integration-01` `95a5397` (code `7854e91`) | `~/dincharya-m6` | #63 | Qualified, reviewed, not installed; no release folder yet |
| M7 Arogya | `development/m7-arogya-01` `0dbb337` | `~/dincharya-m7` | none | Built, review findings fixed, final tests running (section 2) |
| M8 Vittiya | `development/m8-vittiya-01` `597b9d6` | `~/dincharya-m8` | none | Design only: `docs/engineering/M8-VITTIYA.md` there. Its base is `5732cc4`, older than the last M7 commit |
| M9 Atma-Chintan | | | none | Requirements only: section 5 of [requirements B](PERSONAL-REQUIREMENTS-B.md) |
| This page, roadmap | `docs/codex-handoff-01` | `~/dincharya-codex` | see the PR list | Documents only, on top of M6 |

Each branch contains the one before it. No worktree listed here had uncommitted changes; all listed branches are pushed. All PRs are drafts; none may be merged without the owner. Source branches that are already contained and need
no work: `m5-01`, `m5-companion-01`, `m5-calendar-01`, `m5-fixes-01`, `m6-reliability-01`, `m6-fixes-01`, `m4-replay-01`, `docs/personal-roadmap-01`.

## 2. The running Arogya tests

A background script started by Claude tests `0dbb337` in `~/dincharya-m7`. **Do not change, commit or switch anything in that folder until it has finished.** It starts nothing between 02:45 and
04:15 IST and stops by itself when the owner runs an upgrade. Logs are copied every minute to `~/dincharya-handoff/logs/m7-final/`; `done.txt` ends with `finished`.
The files are named by the start time in IST instead of the suite:

| File | Suite | Result at the handoff |
| --- | --- | --- |
| 2224 | offline, 3,076 tests | Pass |
| 2225, 2227, 2235 | arogya 7, companion 16, ux 24 | Pass |
| 2242, 2256, 2304 | study 29, language 35, reliability 13 | Pass |
| 2318 | m2, 24 cases | Running |
| next, in this order | lunar 20, L3-M7-UPGRADE, L3-RENEWAL | Not started |

If the script died (no `finished`, and `pgrep -af l2test.py` shows nothing), run only what is missing: remove the finished ones from `~/dincharya-handoff/tools/m7-remaining.sh`, then start it.
The Claude agent that built M7 may still commit the evidence to this branch itself when the script ends, if allowance is left. So look at `git log` and `git status` in `~/dincharya-m7` first; anything
after `0dbb337` that touches only documents needs no new test. The tests need the Claude session and WSL to stay open; if either is closed, use `m7-remaining.sh`.
Before the review fixes the same suites, L3-M7-UPGRADE and L3-RENEWAL had all passed (`logs/m7-before-review-fixes`).
No correction is outstanding in M7. Still to do: evidence, release manifest, push, PR (work package 1).

## 3. Rules that hold

- **Owner only:** installing, `disable`, `enable`, `renew`, `upgrade`, `rollback`, STOP, merging, anything paid, reading production credentials. Codex may run the read-only `status`.
- **Never touch** containers, volumes or networks named `dincharya-personal*`, `dincharya_personal*` or `dincharya-ai*`, `~/.local/state/dincharya-personal`, or `~/ollama-eval`. Do not delete old volumes or worktrees without asking.
- **Nightly maintenance** at 03:30 IST: no Docker, L2, L3 or full offline run from 02:45 to 04:15, and none while the owner upgrades. `~/dincharya-handoff/tools/idle-run.sh COMMAND` enforces both and runs one heavy
  job at a time (exit 75: try again after ten minutes). It also refuses while the script of section 2 has a test running; between two of its tests it could start, so wait for `finished`.
- **D26:** simplest working solution for one user. No repeated qualification: rerun only what a change affects. No language model (D32).
- A defect gets a failing test first. The files `tests/corpus/*unseen*` and `adhyayan-eval-2.json` are never opened by whoever writes the parser.
- Now that Codex writes the code, the independent review comes from the other provider when Claude is available again. Until then use a fresh Codex session that did not write it, and say so.

## 4. Commands

```bash
V=~/venvs/m2-context-safe/bin/python; H=~/dincharya-handoff/tools
$V -B scripts/run-tests.py --timeout 100 -q -p test_arogya.py        # one offline file; httpx is only in this environment
$H/idle-run.sh $H/offline.sh ~/dincharya-m7 /tmp/off-m7              # all offline tests, about one minute
$H/idle-run.sh $V -B scripts/l2test.py --suite arogya                # real PostgreSQL: arogya reliability companion ux study language lunar; m2 needs: --suite m2 --m4
$H/idle-run.sh $V -B scripts/l2test.py --suite study --case L2-AD-EXPORT
$H/idle-run.sh $V -B scripts/l3test.py rehearsal --case L3-M7-UPGRADE    # and L3-RENEWAL
$V -B scripts/corpus-report.py                                       # also --review, --review 2, --learning; expected 425/427, 651/657, 415/430, 215/215, 0 wrong
$V -B scripts/check-safe-source.py FILES                             # before every commit; it refuses *.sha256 by design
$V -B scripts/regenerate-release-manifest.py                         # after the last commit; commit the result, then --check must give exit 0
(cd ~/dincharya-release-89e603bb251e && $V -B scripts/personal-operate.py status)      # read-only
gh api -X PATCH repos/OWNER/REPO/pulls/N -F body=@FILE               # `gh pr edit` fails here
```

Codex needs write access to the work folders and to the common Git directory, and Docker for L2 and L3:

```bash
codex -C ~/dincharya-codex -s workspace-write -a on-request --add-dir ~/dincharya-m7 --add-dir ~/dincharya-m8 --add-dir ~/dincharya-m6 --add-dir ~/dincharya-m4-replay --add-dir ~/dincharya-m4-main --add-dir ~/dincharya-handoff --add-dir ~/dincharya-m2-bootstrap-01/.git
```

## 5. Database steps

One additive step for each release. The upgrade tool applies exactly one step, so releases are installed in order: M4 (e0039), M5, M6, M7.

| Step | Release | Decision |
| --- | --- | --- |
| up to `e0039_03` | M4, installed | Frozen, never edited |
| `m5/e0040_00` | M5 | One table, `beta.daily_notice`, for Later, Done and the morning message. Frozen, because M5 is sealed |
| `m6/e0041_00` | M6 | `beta.trouble`, `beta.last_look`; held messages no longer block `recording_ready()`. Frozen unless a defect is found before the installation |
| `m7/e0042_00` | M7 | `beta.routine`, `routine_schedule`, `routine_record` in schema `beta` (a new schema would change the rehearsal tool). Not journaled: no reminder comes from it (D29) |
| `m8/e0043_00` | M8 | Planned: `beta.bill`, `bill_schedule`, `bill_payment`; amounts in whole paise |

Rollback is possible only before the cutover of an upgrade; afterwards recovery is forward only. Each step has its `MANIFEST.sha256`.

## 6. Reviews and evidence to keep

- [M5 Codex](reviews/M5-CODEX-REVIEW.md), [M6 Codex](reviews/M6-CODEX-REVIEW.md), [M7 Codex](reviews/M7-CODEX-REVIEW.md). Claude's own review of M5 (four findings, all fixed) is described in PR #62.
- Accepted limits: end of the M5 review, [M6 release](M6-RELEASE.md#known-limits), `M7-RELEASE.md` on the M7 branch. Do not reopen them without a real case.
- Evidence tables: [M4](M4-RELEASE.md), PR #62, [M6](M6-RELIABILITY.md#evidence). Raw outputs and prompts: `~/dincharya-handoff/reviews` and `logs` (not in Git).
- Unexplained, once each, passed on repeat: a disposable PostgreSQL not ready in 90 seconds (M5), and a container that did not start with Docker exit 125 (M6). Look into it only if it returns.

## 7. The owner's seven open decisions

M6 and M7 are built for the recommended answers. "All recommended" answers all of them.

| # | Question | Recommended | Needed for |
| --- | --- | --- | --- |
| 1 | After one unconfirmed message: go on, never resend it, name it? | Yes | M6 |
| 2 | Reminders missed while the laptop slept: one list, no late sending? | Yes | M6 |
| 3 | Nightly copy of the encrypted backup to the owner's own Google Drive, the passphrase also on paper? | Yes | the copy in M6, which is off until set up |
| 4 | Order M6 Reliability, M7 Arogya, M8 Vittiya, M9 Atma-Chintan? | Yes | M7 and later |
| 5 | Vittiya: bills first? | Yes | M8 |
| 6 | Done counts for chosen routines, and small records are saved at once with Undo? | Yes | M7, M8 |
| 7 | M5: scope "daily companion", and one message while STOP is in place when the maintenance failed? | Yes to both | M5 |

Assumed for M8 and told to the owner: totals by calendar year and day of payment, an amount is required, up to 14 days early without a question.

**The owner also has to:** (a) send both messages and see 31 Dec 2028 in each preview: `/learn Sanskrit`, then `31st December 2028`, `beginner`, `4 hours a week.`; and `/learn Sanskrit by 31 December 2028, beginner, 4 hours a week.`
(b) send one request in their own words. (c) leave the laptop on overnight.

## 8. Work packages for Codex, in this order

1. **Close M7.** When `finished` is written and everything has exit 0: in `~/dincharya-m7` write the results into the evidence part of `M7-AROGYA.md`, merge `docs/codex-handoff-01`, regenerate the release manifest, commit, push, open a
   draft PR on `development/m6-integration-01`. A failure: read the log, repeat that one suite once, then fix the cause.
2. **Morning of 29 December: M4.** Run `status`. Expected: running, last maintenance 29 Dec, restore check passed, STOP absent. A late run after sleep is only an observation. Record it in `M4-RELEASE.md` on `development/m4-01`, push. With the owner's sentence
   it completes M4; record that as D34 in `docs/DECISIONS.md`. A misread sentence becomes a permanent test first (`tools/l2test/language.py`, NL-REPLAY).
3. **Close M3** in `M3-RELEASE.md` only after the owner confirms both Sanskrit messages.
4. **M5 installation** after M4 is accepted and decision 7 is answered: give the owner sections 1 and 2 of [M5-RELEASE](M5-RELEASE.md) with the folder `~/dincharya-release-e63985edc0f0`. No heavy test meanwhile. Afterwards check `status` read-only.
5. **M6 release folder** when M5 is accepted and decisions 1 to 3 are answered: `git worktree add --detach ~/dincharya-release-<first 12 characters> development/m6-integration-01`, `regenerate-release-manifest.py --check` there, then [M6-RELEASE](M6-RELEASE.md). M7 follows
   the same way after some weeks of use.
6. **M8 Vittiya** after decisions 4 and 5: merge the final M7 into `development/m8-vittiya-01`, check the line references of the design again, build it with the tests of its section 5 first. Then one review, the affected suites and an L3 upgrade case.
7. **M9:** a two-page design in the same form, only after M8. **By real use:** the 25 open items in [requirements A](PERSONAL-REQUIREMENTS-A.md); items 1 to 9, 11, 12, 20 and 21 are in M6 (the backup copy only prepared).
8. **Dates:** approval ends 1 February 2027, 14:17 IST (`renew`, or any installed release, extends it). Publish the lunar dates for 2028 by 2 November 2027 ([procedure](CALENDAR-REFRESH.md)).

Tidying the old draft PRs #31 to #53 and #56 to #59 and the old worktrees can wait; ask the owner first.
