# Archive lifecycle harness (EXPERIMENTAL, NOT EXECUTED)

The current candidate runner uses exact migration bytes, one shared dump snapshot, strict pre-fence refusals and a claim/fence contention test. The historical plans and gaps below describe the original harness checkpoint. See the current native execution draft for invocation and label totals.

**NOT EXECUTED. NON-AUTHORITATIVE.** Nothing in this directory was run. No PostgreSQL server, `psql`, `pg_dump`, `pg_restore`, Docker,
network or Codex was used to write it; the only static checks were `bash -n run_lifecycle.sh` and `python3 -I -c pass`. Every claim
below about behaviour is therefore a claim about the TEXT, expected to contain typos and wrong assumptions until a disposable PG17 run
(explicitly authorized) has produced the 64 labels of `tests/experimental_stage1/archive_lifecycle/EXPECTED_LABELS.txt`.
Synthetic data only. The protected personal database, its archives and any production credential are never referenced.

## What it proves when run (and what it cannot)

A real archive lifecycle on a throwaway PG17 cluster: build a source from the PINNED migrations, take a `pg_dump -Fc` as the backup
role into a private 0700 directory, record its SHA-256, list its TOC, restore by section into FRESH targets, validate BEFORE the fence,
fence only through `e0034_restore.fence_with_validation`, validate after the fence, run `activation_guard` and the real reviewed
activation, and only then write a success marker; defective archives are refused before the fence and their targets dropped.

### Trusted-administrator boundary

A PostgreSQL superuser can edit anything: the fixtures themselves (`lc_05_fixture_builders.sql`) disable the guard trigger and write
evidence rows directly, and nothing in a database can stop that administrator from writing a perfect-looking chain, deleting
`validation_run` through DDL, or disabling the fence trigger. This harness guards against ACCIDENTAL mistakes and UNAUTHORIZED-ROLE
mistakes (a backup role that could write, a bare fence, a stale or missing evidence row, an archive that changed, a clean-looking
post-fence state that hides a violation), never against a malicious superuser. Its evidence is only as good as the administrator's
control of the cluster, the scratch directory and the pins.

## Files

| File | Role |
|---|---|
| `run_lifecycle.sh` | The driver (`set -euo pipefail`, explicit ALLOW flag, refuses personal names / non-local hosts / existing or non-empty targets, requires PG17 `pg_dump`/`pg_restore`/`psql` by version string, cleanup trap). |
| `CONTRACT_ENV.md` | The validated inputs that replace `EXP_MIGRATION_*`. |
| `MIGRATION_PINS.txt` | The ordered 43 migrations with SHA-256 pins (33 personal, 10 experimental). |
| `lc_00_assert_helpers.sql` | `pg_temp` helpers only (`lc_ok`, `lc_eq`, `lc_expect`, `lc_require`); nothing persists, nothing can enter a dump. |
| `lc_05_fixture_builders.sql` | Schema `lc_fix` (dropped before every dump): rule, partner and `mk_chain` builders. |
| `lc_10_seed_base.sql`, `lc_11_seed_bad.sql` | Base source seed (real gateway overlap, elapsed overlap, lunar schedule); defect injection into a CLONE. |
| `lc_20_source_checks.sql` | Source checks before the dump: clean, no evidence, backup role SELECT only. |
| `lc_21_fingerprint.sql`, `lc_22_lunar_fingerprint.sql` | Content fingerprints compared source vs restored. |
| `lc_30..lc_43` | Pre-fence validation, bare-fence refusal, validated fence, post-fence and guard, real activation. |
| `lc_31_prefence_refused.sql`, `lc_50_unsafe_fence_path.sql` | Refusal evidence; the second-restore demonstration that a fence hides future violations. |
| `lc_60_pre0034_archive_checks.sql` | The 0032 archive after restore. |
| `CONTRACT_GAPS.md` | Gaps G1..G9 in the contract (archive digest binding is G1). |
| `MANIFEST.sha256` | `sha256sum` of every file above, the driver and `EXPECTED_LABELS.txt`. The driver requires its own hash independently (`LC_MANIFEST_SHA256`). |
| `PLAN.md` | The plan this directory was built from. |

## Pipeline order

1. **Preflight (no database yet):** ALLOW flag; names; local host; PG17 pins for `pg_dump`/`pg_restore` and a 17 `psql`; archive format
   `custom`; manifest hash; 43 migration hashes against `MIGRATION_PINS.txt` (and `docs/daily-release.sha256` when `LC_REPO_ROOT` is set);
   private 0700 scratch directory outside the repository. Then the cluster guards (version 17, local, no personal database or role).
2. **Schema:** `0001..0032` on `<src>_l32` (the 0032 archive is dumped and restored once, LC-80); `0033` then `e0034_00..09` on a clone
   (`<src>`), each streamed through the verified database-name substitution (G2). Out-of-order and repeat application are refused
   (LC-81, LC-83).
3. **Seed (source only):** real gateway overlap (LC-10), elapsed authorized overlap (LC-11), unrelated lunar schedule (LC-12), guard
   probes (LC-13, LC-14); two clones receive defects: `_bf` (four future faults), `_be` (one elapsed fault).
4. **Source checks and dump:** validator clean, no evidence, backup role reads everything and writes nothing (42501, LC-17..22); dump as the
   backup role with `--role`, mode 0400, SHA-256 recorded (LC-30).
5. **Restore the clean archive:** TOC order (LC-31), pre-data / data / post-data (LC-32), hash unchanged (LC-33), content equals source (LC-34).
6. **Pre-fence validation (clean):** zero violations (LC-40..42). **Bare fence refused** (LC-43). **Validated fence** (LC-44..46).
   **Guard refuses without post-fence evidence** (LC-47), post-fence clean (LC-48), **guard accepts** (LC-49). **Real activation** with the
   archive SHA-256 in the review (LC-50, LC-51, LC-54). **Success marker** (LC-53) and lunar survival (LC-52).
7. **Defective archives:** refused before any fence or evidence row (LC-60..67), targets dropped (LC-68), no marker (LC-69).
8. **Unsafe path (second restores, never the pipeline):** the fence hides the future violations (LC-70) yet the guard refuses (LC-71); an elapsed
   violation is not hidden (LC-72) and the guard refuses (LC-73); no marker can result (LC-74).
9. **Cleanup:** every database, the `personal_*` roles the migrations created, the scratch directory (LC-90..92); label set compared with
   `EXPECTED_LABELS.txt`.

## Scenario list

| Scenario | Where seeded | Expected result |
|---|---|---|
| Valid authorized overlap, future, REAL gateway path | `lc_10` | accepted pre-fence (LC-40, LC-42); disabled by the fence (LC-45) |
| Valid authorized overlap, elapsed (45 days ago) | `lc_10` via fixture | accepted pre-fence (LC-41); stays enabled after the fence, re-checked post-fence |
| Invalid overlap, future (offer never consumed) | `_bf` | `unauthorized_overlap/offer_not_consumed` + `orphan_stamp` (LC-60) |
| Incorrect enabling generation | `_bf` | `generation_mismatch` (LC-61) |
| Missing journal marker | `_bf` | `journal_marker_missing` (LC-62) |
| Journal intent receipt not matching the offer | `_bf` | `journal_intent_missing` (LC-63); exactly 7 violations, valid rows not reported (LC-64) |
| Invalid overlap, elapsed | `_be` | refused (LC-65); not hidden by a fence (LC-72) |
| Fence that would hide a violation | `_rhf` second restore | post-fence 0 (LC-70), guard 42501 (LC-71) |
| Qualified unrelated lunar schedule | `lc_10` | identical rows through restore, fence, activation, never stamped (LC-52) |
| 0032 archive upgraded through 0033 then experimental in order | `_l32` -> `<src>` | LC-80..LC-84 |
| Backup role | source | SELECT everywhere; INSERT/UPDATE/DELETE/TRUNCATE/fence 42501 (LC-17..22) |

## Self-review: every way invalid authorization could still vanish or be mistaken for success

Status words are for THIS directory's design as written; none was observed running.

| # | Way it could vanish or pass | Status | Evidence or remaining gap |
|---|---|---|---|
| 1 | The fence disables future violators before any validation runs | FIXED | The driver validates (`violations('beta')`) before it ever fences and refuses non-zero (LC-66, LC-67); the database layer refuses later even when someone fences anyway (LC-71). |
| 2 | A bare `fence_restore()` | FIXED where the trigger exists | LC-43. OPEN: a restore target that lacks `e0034_prefence_evidence` (a pre-0034 archive restored and never upgraded) would accept a bare fence; the harness fences only upgraded targets and never fences the 0032 restore. |
| 3 | A bare fence AFTER `record_validation('pre_fence')` recorded violations (trigger permits it) | OPEN by design (G4) | Contained at activation only: LC-70, LC-71. A fenced, violation-recorded target is a valid containment state, not a success. |
| 4 | An elapsed violation survives the fence, so post-fence validation is the only gate | FIXED | LC-72, LC-73; the pre-fence evidence also holds it. |
| 5 | Validation evidence of one archive used to activate another | OPEN (G1) | No archive digest in `validation_run`; bound outside it (file SHA, review row, occurrence digest). A wrong digest in the review passes the guard. |
| 6 | Archive content changed after pre-fence validation | PARTLY | The trigger checks `occurrence_digest` and LC-46 compares it with the source; there is NO negative label that changes a row between validation and fence (OPEN). Only `occurrence` rows are digested, not offers, pairs or journal rows. |
| 7 | Success marker written without activation, or from the guard's own `activation` evidence row | FIXED | The guard writes an `activation` row on every accepted call (LC-49); the marker needs the commit row, the review row bound to the archive SHA, clean pre/post/activation rows and an enabled authority (LC-53, LC-74). OPEN: the marker is a scratch file; nothing in the database records it. |
| 8 | Only two of the validator's reasons are injected | OPEN | `no_grant`, `stamp_mismatch`, `digest_mismatch` and a `decision<>accept` intent have no scenario. The validator text is read, not run. |
| 9 | Fixtures disable the guard, so a faulty fixture could mask a faulty guard | PARTLY | The guard is shown to refuse on the source (LC-13, LC-14), re-enabled before every dump (LC-11, LC-23, LC-24, LC-16) and the valid future chain is created by the real gateway path (LC-10). The elapsed valid chain and every defect are administrator-written (G5). |
| 10 | The validator reports zero because evidence is missing | FIXED in text | It fails closed (`evidence_missing`); LC-64 asserts none appear. Not exercised on an archive that lacks the evidence tables. |
| 11 | Archive swapped or truncated between steps | PARTLY | Mode 0400 in a 0700 directory, SHA-256 verified before and after every restore (LC-33) and before the marker; a same-user process could still swap the file during a step. |
| 12 | Backup role able to write | FIXED in text | LC-17..22 with otherwise valid inputs. Native only: the real login path (`scripts/daily-backup.sh`) differs from `--role` (G6). |
| 13 | Dump taken under concurrent writers | OPEN | The harness has none; the native recovery test uses `--snapshot` (not reproduced). |
| 14 | Date window of the lunar calendar | OPEN (G8) | LC-12 fails loudly outside 2027-2028. |
| 15 | The restore helpers still fence bare | OPEN (G7) | Not changed, not called. |

### What remains native-only

Everything above: no statement of this directory has been parsed by PostgreSQL. In particular unproven: the `pg_restore --list` entry text the
awk classifier and the guard-trigger match assume (TOC description and tag format), the `pg_restore --verbose` message strings, `psql` `\gset`/`\if`
behaviour with the quoting used, the `ui_draft_v2` result column names the real chain reads (`proposal`, `ticket`), whether
`personal_backup` really holds SELECT on every relation of both schemas, the CREATE DATABASE ... TEMPLATE clone with the database ACL, the
role removal at cleanup, and the claim that restoring data before post-data keeps the stamped overlaps loadable. Python gateway/journal custody (checkpoint, tip,
owner signature) is not exercised: the activation digests other than the archive SHA-256 are synthetic constants.

## Running it (only when explicitly authorized, on a throwaway PG17 cluster)

```
LC_ALLOW=I_UNDERSTAND_DISPOSABLE_TARGETS_ONLY LC_RUN_ID=a1b2c3 \
LC_SOURCE_DB=rh_disposable_a1b2c3_src LC_RESTORE_DB=rh_disposable_a1b2c3_dst \
LC_MIGRATION_DIR=<repo>/database/personal LC_EXPERIMENTAL_MIGRATION_DIR=<repo>/database/experimental/stage1/migration \
LC_MANIFEST_SHA256=<the independently retained sha256 of MANIFEST.sha256> \
LC_PG_DUMP_VERSION=17.x LC_PG_RESTORE_VERSION=17.x LC_ARCHIVE_FORMAT=custom LC_BACKUP_ROLE=personal_backup \
LC_SCRATCH_PARENT=<private dir outside the repo> PGHOST=<socket dir> PGPORT=<port> PGUSER=<throwaway superuser> \
bash run_lifecycle.sh
```
