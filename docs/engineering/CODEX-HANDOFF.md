# Handoff to Codex, updated 30 December 2026

**The state below is from 31 December. The newest is in [CLAUDE-TAKEOVER](CLAUDE-TAKEOVER.md).**

Codex is the primary developer while Claude is unavailable. This page is complete without the Claude conversation. Detail is in the linked pages; do not repeat accepted work.
The repository is **public**: no names, bot names, ids, tokens or personal data in files, commits or pull requests.

## 1. State

PRs #60, #61 and #65 checked against GitHub. [M8 draft #66](https://github.com/vasu1765/dincharya-ai/pull/66) targets M7. M4 maintenance is recorded in d495bac.
M1–M6 personally accepted ([D36](../DECISIONS.md#d36)). Start the [sequential plan](PERSONAL-UPGRADES.md) at M7.
Use the idle runner on WSL for native tests. The reviewed M8 and M9 revisions passed L2 and upgrade rollback. See the candidate release notes for the review fixes and retest evidence.

| | Branch and commit | Folder | PR | Status |
| --- | --- | --- | --- | --- |
| M2 | release `902282c` | | | Accepted (D28) |
| M3 Adhyayan | `development/m3-fix-01` `ad4bb3f` | `~/dincharya-m3-fix` | #61 (on #55) | Accepted. Both Sanskrit examples passed |
| M4 | release `89e603b`; `development/m4-01` `d495bac` adds documents and tests only | historical release `~/dincharya-release-89e603bb251e`; work: `~/dincharya-m4-main` | #60 | Installed and accepted. Step 14, maintenance and weekly restore passed |
| M5 Daily companion | `development/m5-integration-01` `e63985e` | `~/dincharya-m4-replay` (sic); release folder: `~/dincharya-release-e63985edc0f0` | #62 | Accepted · all seven owner checks passed |
| **M6 Reliability, installed** | `development/m6-integration-01` `95a5397` (code `7854e91`) | `~/dincharya-m6` | #63 | Accepted at `95a539772795`. Six checks passed including actual sleep and network recovery |
| M7 Arogya | `development/m7-arogya-01` `47d016d` (code `0dbb337`) | `~/dincharya-m7` |  #65 | Qualified, reviewed. Detached release verified, next attended upgrade |
| M8 Vittiya | `development/m8-vittiya-02` `dfbf65a214d6` | `~/dincharya-release-dfbf65a214d6` | #66 | [Bill tracking](M8-RELEASE.md) with replay, timing and re-link corrections. See native evidence |
| M9 Atma-Chintan | `development/m9-chintan-01` `febc954a045f` | `~/dincharya-release-febc954a045f` | #67 | [Reflection](M9-CHINTAN.md), old unanswered buttons close after opt-out. See native evidence |
| This page, roadmap | `docs/codex-handoff-01` | `~/dincharya-codex` | see the PR list | Documents only, on top of M6 |

Each branch contains the one before it. No worktree listed here had uncommitted changes; the earlier M3–M7 branches are on GitHub. Draft #66 targets #65. Draft #67 targets #66. All PRs are drafts; none may be merged without the owner. Source branches that are already contained and need
no work: `m5-01`, `m5-companion-01`, `m5-calendar-01`, `m5-fixes-01`, `m6-reliability-01`, `m6-fixes-01`, `m4-replay-01`, `docs/personal-roadmap-01`.

## 2. The Arogya tests are finished

Everything passed on `0dbb337`; later commits change documents and the manifest only: offline 3,076 tests (10 skipped); arogya 7, companion 16, ux 24, study 29, language 35, reliability 13, m2 24, lunar 20;
L3-M7-UPGRADE and L3-RENEWAL. Logs: `~/dincharya-handoff/logs/m7-final` (named by start time in IST). Nothing of this needs to be repeated, and no test is running.

## 3. Rules that hold

- **Owner only:** installing, `disable`, `enable`, `renew`, `upgrade`, `rollback`, STOP, merging, anything paid, reading production credentials. Codex may run the read-only `status`.
- **Never touch** containers, volumes or networks named `dincharya-personal*`, `dincharya_personal*` or `dincharya-ai*`, `~/.local/state/dincharya-personal`, or `~/ollama-eval`. Do not delete old volumes or worktrees without asking.
- **Nightly maintenance** at 03:30 IST: no Docker, L2, L3 or full offline run from 02:45 to 04:15, and none while the owner upgrades. `~/dincharya-handoff/tools/idle-run.sh COMMAND` enforces both and runs one heavy
  job at a time (exit 75: try again after ten minutes).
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

One additive step for each release. The upgrade tool applies exactly one step, so releases are installed in order: M4 (e0039), M5, M6, M7, M8, M9.

| Step | Release | Decision |
| --- | --- | --- |
| up to `e0039_03` | M4, installed | Frozen, never edited |
| `m5/e0040_00` | M5 | One table, `beta.daily_notice`, for Later, Done and the morning message. Frozen, because M5 is sealed |
| `m6/e0041_00` | M6 | `beta.trouble`, `beta.last_look`; held messages no longer block `recording_ready()`. Installed and accepted at e0041. Keep the migration frozen |
| `m7/e0042_00` | M7 | `beta.routine`, `routine_schedule`, `routine_record` in schema `beta` (a new schema would change the rehearsal tool). Not journaled: no reminder comes from it (D29) |
| `m8/e0043_00` | M8 | `beta.bill`, `bill_schedule`, `bill_payment`; amounts in whole paise |
| `m9/e0044_00` | M9 | `beta.reflection_question`, `reflection_setting` and three nullable columns on `daily_notice` |

Rollback is possible only before the cutover of an upgrade; afterwards recovery is forward only. Each step has its `MANIFEST.sha256`.

## 6. Reviews and evidence to keep

- M8 (#66) and M9 (#67) remain drafts. The detached source trees match the reviewed local versions and the trees published to GitHub.
  Final checks used disposable PostgreSQL 17 and simulated Telegram on WSL. No personal stop, real send or database access.
- Independent reviews led to new failing replays for the bill amount, retries after Undo and old reflection buttons after off/on.
  The corrected candidates passed affected L2 journeys. L3-M8-UPGRADE and L3-M9-UPGRADE passed after the fixes.
  The shared morning counter tests use the wording of the installed schema. Keep the earlier evidence and repeat only on changed paths.
- The [five-domain inventory](FIVE-DOMAINS.md) and [current work packages](PERSONAL-PACKAGES.md) list work beyond these versions.
  A13 adds e0045 in #71. The separate A14 draft stacks its read function on that schema. Keep both out of personal M9.


- [M5 Codex](reviews/M5-CODEX-REVIEW.md), [M6 Codex](reviews/M6-CODEX-REVIEW.md), [M7 Codex](reviews/M7-CODEX-REVIEW.md). Claude's own review of M5 (four findings, all fixed) is described in PR #62.
- Accepted limits: end of the M5 review, [M6 release](M6-RELEASE.md#known-limits), `M7-RELEASE.md` on the M7 branch. Do not reopen them without a real case.
- Evidence tables: [M4](M4-RELEASE.md), PR #62, [M6](M6-RELIABILITY.md#evidence). Raw outputs and prompts: `~/dincharya-handoff/reviews` and `logs` (not in Git).
- Unexplained, once each, passed on repeat: a disposable PostgreSQL not ready in 90 seconds (M5), and a container that did not start with Docker exit 125 (M6). Look into it only if it returns.

## 7. Accepted recommendations

On 29 December the owner accepted all seven recommendations ([D34](../DECISIONS.md#d34--personal-roadmap-answers-29-december-2026)).
M6 includes the Google Drive copy, off by default. The owner must authorize account connection and personal uploads separately.
M1 through M6 are accepted (D35 and D36). Reopen only on a new defect.

## 8. Work packages

The #75 Telegram defect reproduced against M9. WSL PG17 passed lower numbers, press expiry, restart and duplicate tests after the correction.
The first rehearsal from M9 passed. The independent review led to a second pinned SQL file for identity and restart handling.
Both SQL files passed the populated upgrade together, including injected failure, recovery and one pending send.
The worker replayed an undone payment at a lower update number beside a fresh command. Only the fresh amount counted.
Keep the same personal release pins.
#71 tracks a card reveal only after a confirmed reply. The card receipt amendment passed the populated rollback and restore.
#73 carries both card files before the history reader. #74 created and replaced a pair in a rolled-back trial.
The progress report survived and failure on the second replacement restored the old reminders.
A second fixture made a pair visible to the worker. Skipping one date and moving another survived a stale
group replacement attempt. The chat command for creating a group remains preview-only.
#76 passed the populated M9 routine steps upgrade, rollback, retry and export with invented data.
#72 used saved Hindi and Hinglish through a dated choice and preview. #70 verified one warning across two failed
synthetic copies and success on the third night. These drafts stay separate from the personal sequence.


1. Preserve [M7 qualification](M7-AROGYA.md#evidence) and the [M4 maintenance result](M4-RELEASE.md) from `d495bac`.
2. Keep the accepted M3 and M4 record. A new defect gets a failing synthetic example first.
3. Detached M7–M9 candidates and pins are checked. Follow the [attended sequence](PERSONAL-UPGRADES.md) starting at M7.
4. Retain M8 and M9 worker and migration results. See #69–#76 for separate drafts. Serialize schema changes and rehearse from each previous release.
5. Select remaining [personal work packages](PERSONAL-PACKAGES.md) by use. Track renewal before 1 February 2027 and the [calendar refresh](CALENDAR-REFRESH.md) by 2 November 2027.

Tidying the old draft PRs #31 to #53 and #56 to #59 and the old worktrees can wait; ask the owner first.
