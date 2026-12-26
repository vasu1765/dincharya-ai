# M2 FINAL-03 · release decision and evidence

**HOLD · personal STOP · 26 December 2026.** Release candidate R is `85a3a2cf3dcdd3226800260d55fcc3fdb189d1f3`.
Use this exact revision for a future attended plan. Documentation changes on top are handoff only.
The guest remains pinned to its own candidate. M2 acceptance, repository publication, real calendar
publication and personal activation have distinct effects and require their respective decisions.

## Source closeout and publication request

The owner-confirmed seven-row record landed at `c20de2d94ae5e01a17fd53ef1d478dee4562c52e` from
`proposal/m2-final-readoption`. The five integrated paths match the proposal byte for byte.
Record SHA-256 `36fc3f550ed83dd410fdd6af5b42eb7269886d42401eb134f65f1a261a4e3df7` binds the original package,
source `61b3619519f8485fc053f60f39134031fee30c07` and the shared [PR #52](https://github.com/vasu1765/dincharya-ai/pull/52) locator.
The pending-delta schema retains its legacy status label. Its empty row array and matching record pin
mean zero outstanding source differences. The archived package and historical prior bytes stay in Git.
The [adoption packet](M2-RELEASE-ADOPTION-PACKET.md) gives prior digests, reasons and local verdicts.

| Path | Exact blob at adopted source and R | Same bytes at #52 head | Provenance |
| --- | --- | --- | --- |
| `dincharya/attended_operator.py` | `0ecdc30e0c5991248ec7839558ee1081a73bc771` | differs | Local attended change |
| `dincharya/attended_runtime.py` | `ffd15c0c832187199c8b7c02bfe7c80bed78e40d` | differs | Local attended change |
| `dincharya/beta_preview.py` | `6ff9a977fc6297b5262117c8a401f14fc95f9e5c` | yes | Package C |
| `dincharya/historical_panchang.py` | `91be4e70026f7ba299d56f2ebc3808c5f8a8135a` | yes | Prior adoption carried forward |
| `dincharya/lunar_development.py` | `0df903b29cc02a4a79b6f364883793a22409661b` | yes | Prior adoption carried forward |
| `dincharya/recurring.py` | `d3f33cb5c0ddcfceb7cb42360a325e962b5e710a` | yes | Prior adoption carried forward |
| `dincharya/recurring_intent.py` | `66560d6d9f6f47e97c1a78d038213f073a7f5a36` | yes | Package C |

GitHub readback on 26 December found draft #52 open from `development/m2-l1-l2-completion-01`
at `c00015559cc4b79d293541a25a27cf2efd8dae38` into `development/m2-panchang-closure-01`
at `545f8e5cd5740e0336252915cd73002fcdda08b4`. Zero submitted reviews, review threads and conversation comments.
Five rows match that head, including the three earlier rows. Two rows appear in the PR diff.
Local Claude and Codex reviews are attributable to their stated source scopes. The PR locator
does not establish publication of those verdicts or the two newer attended modules.

**Single publication request for later owner disposition.** Authorize publication of the exact
`development/m2-personal-l2r` tip R to a new remote branch of that name and one draft
integration PR against `development/m2-l1-l2-completion-01` at the head above. This is a fast-forward
descendant by 152 commits. Include the record and manifest,
a sanitized summary of local reviews with links to tracked reports, and the open acceptance gates.
Recheck both refs first. If either moved, reconcile the diff before publication. Keep #52's historical
scope intact. Retain the existing record URL unless the owner requests a new binding.
Leave merge, deployment, personal writes and calendar publication for separate decisions.

## Acceptance by boundary

The commands, original plan bindings, cleanup receipts and consumption are preserved in the
[FINAL-01 ledger](FINAL-01.md). R is the integrated candidate. Each receipt identifies
its own tested revision.

| Boundary | Result | Evidence and remaining work |
| --- | --- | --- |
| L1 civil and lunar | 22/22 including expected clarification, 13/13 | [Pinned outcomes](../evidence/l1l2/native/FINAL-01-results.json). Scoped to the adopted frozen successor. |
| L1 worker | Retry 6/6, groups 5 and 6 each 3/3, restart 4/4, amended expiry 3/3 | [Worker record](FINAL-01-WORKER.md). Quarantine remains the disposition for uncertain delivery. No resend. |
| L2 | 23/23 local and 18/18 real Telegram, then 4/4 local and 3/3 live callbacks | [Telegram review](reviews/FINAL-01-TELEGRAM.md). Separate message namespaces and SQL effects preserved. |
| PAN-07 | Sealed guest booted. Renewed normal phase refused. Zero qualification receipts | [Native clock diagnosis](FINAL-03-VM.md). Three clock boots and two functional boots with fresh exact grants remain. |
| Release | Source reconciled, 327 checksum entries, 72 package artifacts, 29 adopted migrations | These counts describe different inventories. Check all 56 installed migrations and the rollback point in the authorized parked session. |
| L3 | [Disposable 7/7](M2-RELEASE-ADOPTION-PACKET.md#6-l3-rehearsal-at-the-release-revision) including repaired daily restore | [Attended packet](M2-L3-ATTENDED-APPROVAL-PACKET.md) pending. Only the CLI and attended module changed within the rehearsal paths since that receipt. |

## M2 exit ledger

The [70-row reconciliation](M2-REQUIREMENTS-RECONCILIATION.md) supplies the requirement IDs,
scope and original receipts. **37 accepted, 19 deferred and 14 mandatory rows open.** Count
PAN-07 once. Its future-date proof and its real publication proof are both outstanding.

| Open IDs | Evidence needed to close |
| --- | --- |
| PAN-07 | [Probe](FINAL-03-VM.md), qualified clocks, all four guest cases including one positive reminder, cleanup and publication evidence. |
| PAN-04, PAN-09, PAN-10, SCH-07, PAN-15 | Reviewed Delhi rule coverage, actual publication receipt, real recurrence confirmation and both original single and paired requests. The historical forecast is a comparison baseline. |
| REM-08, OPS-01, OPS-02 | One intended delivery matched across the personal schedule, attempt, receipt and journal, second process refusal with continuing ownership, ambiguous outcome inspection. |
| OPS-04, OPS-05 | Encrypted backup, independently verified scratch restore, unchanged inventory and persistent mounts after a real reboot, journal recovery and clean stop. |
| OPS-03, OPS-06 | Separate attended 03:30 maintenance and signed expiry observations. The runner parks before expiry. |
| OPS-07 | Owner records OD-19 elapsed observation waiver and the integrated acceptance or rejection, defects, rollback state and final STOP. |

Use [backlog BL-10 to BL-15](M2-FUNCTIONAL-BACKLOG.md) for the owner decision card.
Retain explicit Gregorian dates for festival-named civil titles unless changed by the owner.
Record disposition of recorder exceptions before exit. Decide whether CP6 publication is required
at exit or reserved for release. Keep all six publication claims open until their evidence exists.
BL-20 onward groups the 19 deferrals. The 188 UAT notes are observations, not another 188 gates.
The corrected restore command and migration safeguards are reusable. The personal schema,
runtime custody, recovery point and rollback remain unobserved for R.

## Bounded verification and reuse

Run in a clean detached development checkout of R. All commands below are offline.
The VM preview needs retained evidence. The attended template reads Git only and creates
a new private worksheet. Keep it outside the checkout.

```bash
set -eu
V="$HOME/venvs/m2-context-safe/bin/python"
"$V" -B scripts/review-source-adoption.py --verify-m2-closeout
"$V" -B scripts/regenerate-release-manifest.py --check
sha256sum --quiet -c docs/daily-release.sha256
"$V" -B scripts/check-safe-manifest.py docs/*.sha256 docs/evidence/*.sha256
for name in vm_final02 uat_vm_clock_qualification l3test release_readoption candidate_readoption_delta daily_restore release_rehearsal source_sync
do
    "$V" -B -m unittest discover -s tests -p "test_${name}.py"
done
"$V" -B scripts/vm-final02.py diagnose
"$V" -B scripts/l3test.py attended template --out "$HOME/l3-config.json"
```

The eight focused modules passed 53 + 5 + 30 + 4 + 2 + 6 + 49 + 53 = **202 tests**.
The fixture port probes needed normal local socket access. Clean R passed deterministic regeneration,
all checksums, nine checksum scans and the worksheet smoke check. Reuse the prior synthetic archive,
Telegram and worker results within their recorded scopes. New disposable and live commands are in
[qualification](../QUALIFICATION.md) and subject to [grant consumption](FINAL-01-GRANTS.md).

## Independent review and next milestone

Claude subscription accepted the VM diagnostic and CPU binding. On the attended changes Claude
identified an unhandled terminal hangup with a detached worker and a lost STOP on interrupted probe
resume. The correction covers HUP, TERM and INT, reinstates STOP and blocks replay. Claude accepted
the focused follow-up. The added A5 ownership check also refuses a rapid restart with a surviving worker.
Unit tests exercised actual hangup in a child with a synthetic operator directory. The harness
binds Compose to the approved STOP mount and DB and checks a finite daily window. A7 reconciles
the reminder to its own reservation, timing, attempt, chat and message before accepting one delivery.
Review evidence is local and static. The live runtime still requires observation.

The [M3 assignments](M3-ADHYAYAN-ASSIGNMENTS.md) give the six owner defaults, database boundaries,
Telegram exchanges, mock fixtures, acceptance tests and integration order. WP0 remains held for
OD-22 acceptance and owner assignment. No M3 code has started.
