# Synthetic worker archive: independent qualification and G4–G6 plans

**Reviewer:** Claude coordinator, the cross-provider reviewer; Package A was implemented by Codex.
**Source:** G1 `native-worker-source` under OD-25 (governance `75bb886`), candidate `ed534b5e9bf195b4b9b6c5ad29a94a437f390a0d`, exit 0, [report](../native/G1-report.json).
**Method:** the review followed the checklist in `NATIVE-WORKER.md` § Independent archive review, at the candidate.
**Handling:** the TOC, baseline and review SQL were read as text. Nothing was replayed. The raw archive stays outside Git (see Storage below).

PD direction (OD-25): the SQL-seeded approach is accepted, subject to this qualification.

## Verdict: QUALIFIED. Pins adopted for G4–G6 plan rendering.

| Check | Result |
| --- | --- |
| Source run | Exit 0. One owned PostgreSQL container was removed, the scoped inventory is empty and the host run root was removed. The independent host Docker inventory is unchanged. |
| TOC | Only `beta` TABLE DATA entries (including `gregorian_occurrence_edit`) and four SEQUENCE SET entries. No unexpected entry types. |
| Exclusions | `lunar_reference`, `monthly_dashami_calendar`, `lunar_rule_member`, `lunar_profile_scope` and `pre_activation_key_fence` are all absent. |
| Rows | Exactly five non-empty tables, one row each; every other table-data entry is empty. See Rows below. |
| Sequences | `occurrence_id_seq` and `slot_id_seq` = 1, `is_called=true`. `cutover_release_generation_seq` and `recorded_message` = 1, `is_called=false`. |
| Baseline | Database `dincharya_personal_candidate`. System identifier `7719032956567093290` equals the G1 report. The epoch, owner, bot, cursor 0 and prior digest match the rows and seed. |
| Provenance | The prior digest `c73a82e3…b1db` equals `sha256("UAT worker source legacy daily release")`, as defined by the seed. |
| Personal data | None. Identities are the synthetic `900000000101` and `900000000102`, and every value comes from the reviewed seed. |
| Storage | All files are mode 0600 in an owner-only mode-0700 directory outside every Git checkout. The archive is 21,323 bytes, under the 1 MiB cap. |
| Restore prerequisite | `/usr/bin/openssl` is 3.0.13, which meets the 3.0+ requirement. |

### Rows

| Table | Checked values |
| --- | --- |
| `authority` | Enabled; recipient `900000000101`; bot `900000000102`; lookback 5 min; epoch `8aac5f5b…` |
| `live_release` | Profile `daily`; cursor 0; started; window 29 Dec 2025 – 5 Jan 2026 |
| `proposal` | `UAT Archived Missed`; request ID 1; revision 1; once; 1 Jan 2026 at 09:00 IST (03:30 UTC); offsets `{0}`; active |
| `occurrence` | ID 1; enabled; generation 1 |
| `slot` | ID 1; due at the occurrence; pending; 0 attempts; lease, retry, deadline, chat and message all null |

## Adopted pins

| Pin | SHA-256 |
| --- | --- |
| Raw archive `civil-worker.pgcustom` | `f1ea975527902754173addf712c5dd128cf741b0f663bd9c3c7c5cf5fbab7f4b` |
| Beta history | `1df79f0c4e55d12b82023a17eae50b8a8ef66d2a37aee57b12f6e0bb93c94c7f` |
| TOC | `b2b36514405ab7537fb5889152f3b3ad557ff1955522feb3a4a412cdcb612f41` |
| Baseline file | `dc5c071719e5730f5f807405230f948b7fcef60b3f2e96f080a7347957f21c9b` |
| Review SQL | `c194e14124b6256ac5fe7fea2027ecf13148836690a5645ca2ba92a92d71b556` |

## G4–G6 exact plans (rendered, NOT executed)

All three plans were rendered offline from the same immutable export of `ed534b5`, with both pins bound into each template. Each requires its own fresh exact owner grant.

| Grant | Profile | Template digest | **Approval digest** |
| --- | --- | --- | --- |
| G4 | `civil-worker` | `6deaed2eb399d0e1109fdb4fb3cfe2afcc308e929fcba3f57746189722bba91b` | `5a7f7bf28df25328c2a7a272d51acefbdfb5e96111f3328408fb62dc9fc9f3c4` |
| G5 | `civil-worker-pre-send` | `ca62489fe18e2c45c151b26cd957bb780df0666946c3ce916872e7ff049334ac` | `b37208a08360f56a14164e25f1dbccb462bbc25668bf2426588414c215267868` |
| G6 | `civil-worker-unknown` | `5c2cb07dfee9adb0528be26d9cf344a14dfa07680504b169370590fce5a74131` | `d9cec2862ee7e2bca14da1903a566a7b6d16317c6d690bfe0a9035a1132bbe23` |

Rendered plans: [civil-worker](plan-civil-worker.json) · [pre-send](plan-civil-worker-pre-send.json) · [unknown](plan-civil-worker-unknown.json).

Pre-send and unknown delivery are both expected to end conservatively, as **uncertain**. The reservation is retained, there is no positive receipt and the reopened worker is fenced. Per OD-25 this is retained quarantine; no retryable pre-send path is claimed. Recovery and absence of unsafe duplicate sends are asserted by `WORKER-DUPLICATE`, `WORKER-INTERRUPTED` and the fenced restarts.

At execution, the owner's archive path is passed with `--worker-archive`, pointing at the mode-0700 review directory. The launcher re-verifies the raw pin before restore.
