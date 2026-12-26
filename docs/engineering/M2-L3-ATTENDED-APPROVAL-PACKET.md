# M2 Level 3 attended execution: configuration and approval packet

> **Do not render or run this packet at `85a3a2c`.** The parked inspection found the installed database at `e0035_09`.
> Run the [upgrade session](M2-UPGRADE-SESSION.md) first, at the revision in [FINAL-04](FINAL-04.md#evening-update-26-december). It writes the configuration in section 3.

**Date:** 26 December 2026. **Status:** prepared, not executed. **Production:** under STOP.

The attended run acts on the personal deployment. Steps A5–A7 lift STOP for one bounded window and send one real
reminder. This packet prepares that run. It does not authorize it, lift STOP, or read the personal deployment,
custody or credentials. Execution needs the owner's separate approval of one exact plan digest.

## 1. Release candidate the run is bound to

The plan binds one clean revision. A0 checks HEAD, a clean tree and `sha256sum -c docs/daily-release.sha256` at that
revision.

| Item | Value |
| --- | --- |
| Candidate revision `R` | `85a3a2cf3dcdd3226800260d55fcc3fdb189d1f3` on `development/m2-personal-l2r`. [Integrated source record](FINAL-03.md). |
| Source closeout at `R` | `scripts/review-source-adoption.py --verify-m2-closeout` must print `PASS M2 owner disposition fc212939…885f artifacts=72 adopted_migrations=29`. Closeout passed with the confirmed seven rows. |
| Release manifest at `R` | 327 entries. `--check` and `sha256sum -c` both exit 0. |
| Why not an earlier revision | Before re-adoption, four adopted artifacts differ from the owner record and the closeout fails. |

## 2. Evidence reused (accepted functional tests are not repeated)

| Evidence | Revision | Still valid at `R` because |
| --- | --- | --- |
| L3 rehearsal 7/7: LAPTOP-DEPLOY, REBOOT-RECOVERY, PERSISTENT-DB, MISSED-REMINDERS, DUPLICATE-WORKER, BACKUP-RESTORE, DAILY-RESTORE | `d8287df` | Application, migrations, worker, rehearsal driver and daily shell files match the accepted revision. The attended driver and its CLI changed. See the focused regression record in [FINAL-03](FINAL-03.md). |
| BL-16 daily restore | `9ec8ce5` (Codex ACCEPT) | Unchanged |
| Manifest reconciliation (six entries) | `1871a96` (Codex ACCEPT), `d8287df` | Unchanged |
| Full offline suite | Earlier proposal branch | 2,533 tests ran, 10 skipped. Three tests pass only outside the hidden `~/.claude` job path; they pass from a normal checkout. |

The seven disposable cases retain their original scope. Attended SQL, process ownership and delivery still need personal observations.

## 3. Configuration (owner-only, outside the repository)

**Approval boundary.** The only offline preparation is a new worksheet in a clean development checkout of R.
It reads Git and writes private JSON. It leaves all host fields blank. Keep the worksheet on the laptop.

```bash
umask 077
V=$HOME/venvs/m2-context-safe/bin/python
"$V" -B scripts/l3test.py attended template --out "$HOME/l3-config.json"
```

**Owner request for parked inspection.** Permit read-only verification at R on the laptop with STOP present.
Read only host and image identifiers, release pins, mounted target paths, migration history, parked ownership
and custody pins needed for planning. Keep secrets and personal rows on the host. Record the daemon,
candidate, installed migration suffix and pass/fail only. This scope excludes starts, migration, backup,
publication, Telegram and STOP removal. If the deployed schema or release differs, use the separately authorized
[planned cutover](../M2_PLANNED_CUTOVER.md) with a verified restore point and rollback decision before A0.
Under separate change approval, install the Git archive of R in a fresh owner-controlled release directory, preserve the provisioned volumes
and verify export equality through daily-host. Never initialize an empty personal database to satisfy a check.
The owner keeps control of the private config and digest comparison.

After that permission, fill the worksheet locally with `umask 077`. `load_config` refuses missing or extra fields, short hashes and relative paths. A0 and A1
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

The owner fills the private values locally. Keep private values out of the repository and chat. The runner reads them locally.
- **Digests:** `sha256sum` of the custody file, the recipient certificate and the recovery key.
- **Container id:** `docker ps --no-trunc --format '{{.ID}} {{.Names}}'` for the personal database container.
- **Evidence directory:** `install -d -m 0700 <evidence>`.

## 4. Render, review and approve

```bash
# In a dedicated clean checkout pinned to R. Only after parked inspection is authorized.
R=85a3a2cf3dcdd3226800260d55fcc3fdb189d1f3
set -eu
: "${OPERATOR_ROOT:?set to the approved private directory holding STOP}"
test "$(git rev-parse HEAD)" = "$R" || exit 1
test -z "$(git status --porcelain)" || exit 1
V=$HOME/venvs/m2-context-safe/bin/python; export PYTHONDONTWRITEBYTECODE=1
$V -B scripts/review-source-adoption.py --verify-m2-closeout      # PASS … artifacts=72 adopted_migrations=29
sha256sum -c --quiet docs/daily-release.sha256 && echo manifest-ok
bash scripts/m2-personal-preflight.sh "$R" "$OPERATOR_ROOT" "$V" || exit 1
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

Before approval, verify the separate daily approval and launch custody bind R, daemon, authority epoch and
approval bytes. Keep the release parked. The daily approval is seven days, the only length a cutover accepts. The plan
window must have at least 20 minutes left at A5 and 17 at A7; a guard restores STOP when it ends. Review all other due personal work in that interval. Daily mode can
process other eligible reminders and incoming commands. Choose an empty window or explicitly include those
effects. Keep paid models disabled. Include recovery, storage, operator and custody checks from
[the release procedure](../M2_ATTENDED_RELEASE.md) and record an approved rollback point.

**Exact owner wording after local rendering.** Fill every field from the private plan and approved custody packet.

> I approve one attended A0–A8 run of plan SHA-256 [digest] on revision [R], daemon [ID],
> epoch [epoch], daily approval [digest] and custody [digest] from [opens UTC] until [expires UTC].
> I approve the encrypted backup and disposable restore, laptop reboot and database restart, duplicate launch
> test, controlled STOP removals at A5 and A7, the Telegram rule and its single intended reminder,
> and [enumerated incidental activity or none]. Restore STOP on exit and retain only private evidence.
> The same invocation may resume after A3 within the approved window.

The owner supplies the reviewed SHA-256 explicitly at execution. It authorizes exactly that file, on this host, within its window:
- STOP is lifted at A5.
- Within A7 the runner recreates STOP before the first reminder, then the owner removes it for the restart.
- STOP is restored before the final Telegram confirmation and verified at A8. On interruption verify STOP immediately and check ownership. A hard kill can prevent cleanup.
- One reminder is sent to the owner's own chat.

It does not authorize production activation, publication, cutover, merge, push or a further run. A run outside the
window, from another revision or host, or with a changed configuration refuses with exit 3 and executes nothing.

## 5. Execute (only after approval)

Enter the independently reviewed digest again after reboot. Use the same R checkout and interpreter.

```bash
V=$HOME/venvs/m2-context-safe/bin/python
read -r -p 'Approved plan SHA-256: ' REVIEWED_PLAN_SHA256
$V -B scripts/l3test.py attended run --plan ~/l3-plan.json --approve "$REVIEWED_PLAN_SHA256"
# A1 prompts for the CMS passphrase (hidden, never stored).
# A3 exits 3: reboot the laptop, log in, run the same command again (resumes at A4 when the boot id changed).
# A7 prints the probe message: send it from the owner's Telegram chat, confirm, and confirm exactly one reminder.
```

**Stop conditions:**
- A0 failures leave the deployment untouched. After A5, failure, terminal hangup and interruption attempt to recreate STOP. Check STOP and health manually on an abnormal exit. After an interrupted A7 inspect the real Telegram and journal outcomes. The runner refuses probe replay. A replacement needs fresh evidence and approval.
- An uncertain delivery is never replayed. The worker refuses to start, and the inspection path in
  [M2_ATTENDED_RELEASE](../M2_ATTENDED_RELEASE.md) applies.

**Review locally** (share only a sanitized extract of hashes, counts and outcomes):
- `<evidence>/l3-attended-report.json`;
- the exit status;
- the A7 confirmation.

The runtime logs and the L3 archive stay private in `<evidence>`.

The personal A1 verifies the archive with the release inventory and history comparator in isolated scratch.
Reuse the BL-16 daily-restore script proof from the seventh rehearsal. The script itself ran against a synthetic
archive only. Keep recovery media and raw logs private. Record the sent message match and receipt counts,
any ambiguous outcome and inspection result, and final parked ownership. The duplicate launch must reach
the sanitized release refusal while the first retains ownership. Its log alone cannot identify the lock cause.

## 6. Separate observations and owner disposition

The driver stops before expiry and does not wait for a maintenance boundary. Schedule the two
remaining observations together in a separately timed owner-approved session if possible.
Under the same release and custody checks, record the IST date, runtime identity, observed
03:30 job start and end, outcome, backup digest, journal continuity and verified restore.
Observe signed expiry without manually parking early. Check that an otherwise due authorized
probe after expiry has no send, receipt or active worker. Restore STOP immediately, inspect
delivery state before any restart, and record rollback readiness and final inventory. Keep
the signed expiry observation separate from the lease-expiry test. A failed observation
leaves the corresponding row open. The owner records OD-19 and integrated disposition.

- **OPS-03:** the 03:30 maintenance observation.
- **OPS-06:** the expiry observation.
- **Level 3:** its disposition and rollback state.
- **Production:** it stays under STOP until separately authorized. Any rollout follows the
  [sole-owner live rollout decision](../M2_ATTENDED_RELEASE.md#sole-owner-live-rollout-decision) and its review,
  recovery-verification, role-separation and custody prerequisites.
