# Experimental recovery script (Stage 1)

**NOT EXECUTED. EXPERIMENTAL. NOT AUTHORITATIVE. Not applied to Acer or the protected environment.**
Any eventual authoritative replacement of `scripts/daily-restore.sh` requires release review and owner approval.

`daily-restore.experimental.sh` is a copy of `scripts/daily-restore.sh` (base 8e12b24) that adds the Stage 1 restore validator
(`database/experimental/stage1/restore/e0034_restore_validator.sql`) and the consolidated migration (path supplied at run time).
It was only syntax-checked with `bash -n`. `DIFF_FROM_ORIGINAL.md` lists every change with reasons and SHA-256 values;
`original.diff` is the raw `diff -u`.

## Flow (original safety steps keep their order)

1. Gates: `RESTORE_EXPERIMENTAL_ALLOW=disposable-only`; `EXP_TARGET_DB` named `rh_disposable_*` and free of personal, dincharya,
   candidate, prod, live, template; pinned validator and migration SHA-256 values.
2. Original checks: container isolation (tmpfs, no network, pinned image and label), empty target, tmpfs scratch, archive digest, decrypt, `pg_restore -l`, roles, `pg_restore -e -1`.
3. Pre-fence: install validator, install fence precondition, record `pre_fence` evidence bound to the archive digest; refuse on any violation.
4. Validated fence (refuses without that evidence), then `enabled == 0`.
5. Apply migration under the fence, record `post_fence` evidence, run `activation_guard('beta')`, re-check `enabled == 0`.

The script never enables authority. Inputs: container ID, ciphertext, SHA-256, recipient PEM, key, plus the `EXP_*` variables
(`EXP_TARGET_DB`, `EXP_VALIDATOR_SQL/_SHA256`, `EXP_MIGRATION_SQL/_SHA256`). Running it needs separate written authorization and a
disposable PostgreSQL 17 container.
