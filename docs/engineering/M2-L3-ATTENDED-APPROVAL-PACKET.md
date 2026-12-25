# M2 Level 3 attended execution: configuration and approval packet

**Date:** 25 December 2026. **Status:** prepared, not executed. **Production:** under STOP.

The attended run acts on the personal deployment. Steps A5–A7 lift STOP for one bounded window and send one real
reminder. This packet prepares that run. It does not authorize it, lift STOP, or read the personal deployment,
custody or credentials. Execution needs the owner's separate approval of one exact plan digest.

## 1. Release candidate the run is bound to

The plan binds one clean revision. A0 checks HEAD, a clean tree and `sha256sum -c docs/daily-release.sha256` at that
revision.

| Item | Value |
| --- | --- |
| Candidate revision `R` | The tip of `proposal/m2-final-readoption` once the owner confirms the re-adoption record ([adoption packet §4](M2-RELEASE-ADOPTION-PACKET.md#4-source-re-adoption-owner-confirmation)). It is rebased on this branch, so `R` contains this packet. |
| Source closeout at `R` | `scripts/review-source-adoption.py --verify-m2-closeout` must print `PASS M2 owner disposition fc212939…885f artifacts=72 adopted_migrations=29`. It fails before re-adoption, by design. |
| Release manifest at `R` | 327 entries. `--check` and `sha256sum -c` both exit 0. |
| Why not an earlier revision | Before re-adoption, four adopted artifacts differ from the owner record and the closeout fails. |

## 2. Evidence reused (accepted functional tests are not repeated)

| Evidence | Revision | Still valid at `R` because |
| --- | --- | --- |
| L3 rehearsal 7/7: LAPTOP-DEPLOY, REBOOT-RECOVERY, PERSISTENT-DB, MISSED-REMINDERS, DUPLICATE-WORKER, BACKUP-RESTORE, DAILY-RESTORE | `d8287df` | `git diff d8287df R` changes no file under `dincharya/`, `database/`, `tools/l2test/`, `scripts/daily-*.sh` or `scripts/l3test.py`. It changes documentation, the re-adoption record and pin, the delta, one manifest line, the FINAL-02 VM tool and the safe-source scanners. |
| BL-16 daily restore | `9ec8ce5` (Codex ACCEPT) | Unchanged |
| Manifest reconciliation (six entries) | `1871a96` (Codex ACCEPT), `d8287df` | Unchanged |
| Full offline suite | `R` before confirmation (proposal branch) | 2,533 tests ran, 10 skipped. Three tests pass only outside the hidden `~/.claude` job path; they pass from a normal checkout. |

A rerun is needed only if a runtime path changes after `R`.

## 3. Configuration (owner-only, outside the repository)

Write it with `umask 077`. `load_config` refuses missing or extra fields, short hashes and relative paths. A0 and A1
check the container and the CMS pins against the live host.

```json
{"revision": "<R: 40 hex>",
 "env_file": "<absolute path of the private compose env file used by scripts/daily-host.sh>",
 "custody_sha256": "<sha256 of the custody launch.json>",
 "operator_root": "<absolute host path mounted at /run/daily (holds STOP)>",
 "db_container": "<64-hex id of the personal PostgreSQL container>",
 "recipient_pem": "<absolute path of the CMS recipient certificate>",
 "recipient_sha256": "<its sha256>",
 "recovery_key": "<absolute path of the CMS recovery key>",
 "recovery_key_sha256": "<its sha256>",
 "evidence": "<absolute path of a new, empty, private directory>",
 "probe_title": "L3 probe"}
```

The owner fills the private values locally. The project never reads them:
- **Digests:** `sha256sum` of the custody file, the recipient certificate and the recovery key.
- **Container id:** `docker ps --no-trunc --format '{{.ID}} {{.Names}}'` for the personal database container.
- **Evidence directory:** `install -d -m 0700 <evidence>`.

## 4. Render, review and approve

```bash
cd ~/dincharya-personal && git checkout --detach <R> && git status --porcelain   # must print nothing
V=$HOME/venvs/m2-context-safe/bin/python; export PYTHONDONTWRITEBYTECODE=1
$V -B scripts/review-source-adoption.py --verify-m2-closeout      # PASS … artifacts=72 adopted_migrations=29
sha256sum -c --quiet docs/daily-release.sha256 && echo manifest-ok
$V -B scripts/l3test.py attended plan --config ~/l3-config.json --out ~/l3-plan.json --hours 4
sha256sum ~/l3-plan.json                                            # equals the printed approval digest
```

Before approving, review the rendered plan:
- the revision `R`;
- the Docker daemon id of this laptop;
- the window (4 hours from rendering, maximum 6);
- the exact `daily-host.sh` command;
- the database container;
- the nine steps A0–A8 (table in [L3-OPERATIONAL-ACCEPTANCE](L3-OPERATIONAL-ACCEPTANCE.md#attended-procedure-owner)).

**The approval is the plan's SHA-256.** It authorizes exactly that file, on this host, within its window:
- STOP is lifted at A5.
- Within A7 the runner recreates STOP before the first reminder, then the owner removes it for the restart.
- STOP is restored at A8, and on any failure.
- One reminder is sent to the owner's own chat.

It does not authorize production activation, publication, cutover, merge, push or a further run. A run outside the
window, from another revision or host, or with a changed configuration refuses with exit 3 and executes nothing.

## 5. Execute (only after approval)

```bash
$V -B scripts/l3test.py attended run --plan ~/l3-plan.json --approve <plan digest>
# A1 prompts for the CMS passphrase (hidden, never stored).
# A3 exits 3: reboot the laptop, log in, run the same command again (resumes at A4 when the boot id changed).
# A7 prints the probe message: send it from the owner's Telegram chat, confirm, and confirm exactly one reminder.
```

**Stop conditions:**
- Any failed check recreates STOP, records the failure in `<evidence>/progress.json` and exits 1.
- An uncertain delivery is never replayed. The worker refuses to start, and the inspection path in
  [M2_ATTENDED_RELEASE](../M2_ATTENDED_RELEASE.md) applies.

**Return for the record** (hashes and counts only):
- `<evidence>/l3-attended-report.json`;
- the exit status;
- the A7 confirmation.

The runtime logs and the L3 archive stay private in `<evidence>`.

## 6. After the run (owner decisions, unchanged)

- **OPS-03:** the 03:30 maintenance observation.
- **OPS-06:** the expiry observation.
- **Level 3:** its disposition and rollback state.
- **Production:** it stays under STOP until separately authorized. Any rollout follows the
  [sole-owner live rollout decision](../M2_ATTENDED_RELEASE.md#sole-owner-live-rollout-decision) and its review,
  recovery-verification, role-separation and custody prerequisites.
