# M2 conflict override: Stage 1 packet (civil only)

For current experimental implementation and the planned real-schema run, see
[the engineering checkpoint](M2_STAGE1_ENGINEERING_RECORD.md) and
[the native execution draft](M2_STAGE1_NATIVE_DRAFT.md). This packet records
the historical prototype design and authorization request.


DESIGN AND UNEXECUTED PROTOTYPE. Base `b077201`. Supersedes nothing; narrows `M2_CONFLICT_OVERRIDE_ARCHITECTURE.md` rev 3 to civil scope after the two binding Codex verdicts. No migration, no execution, no implementation is authorized by this file.

## A. Bounded Stage 1 architecture

- **Tables (new).** `override_offer` (owner, bot, epoch, preview call, proposal and revision, target and revision, candidates, digest, `pair_count`, `served` pages, `expires`, state `offered|consumed|stale|expired|declined`, own `attempts`, `consumed_xid`); `override_pair` (offer, ord, frozen both-side local date, time, duration, reminder offsets, partner row id and enable generation, provisional new-side rule and start, `new_occ`/`new_gen` filled once with the real values); `override_marker` links journal operation to offer. `occurrence` gains `generation` (+1 per false-to-true) and server-assigned `override_offer`.
- **Constraints.** `beta_active_start` and `beta_active_duration` recreated under their names with `AND override_offer IS NULL`; un-narrowed lookup indexes for guard and planner; one open offer per proposal.
- **Triggers, in order.** (1) `occurrence_before`, the only BEFORE INSERT/UPDATE scheduling trigger: STEP1 snapshot duration and `ends` from the rule, STEP2 guard (isolation check, advisory lock, partner scan, exact-pair match, stamp, bind real id and generation). It replaces the `snapshot_duration` trigger (0011:134); the function stays. `fence_generic_enable` (0012:421) is kept. (2) Immutability triggers on offer and pair. (3) No AFTER fill: BEFORE INSERT already sees `NEW.id` (prototype check T02c).
- **Functions.** Planner (VOLATILE, read-only, shared by preview, offer and guard predicates); `make_offer`; `details` (10 per page, cap 50); `consume`; `violations()`; replaced `check_activation_plan`.
- **Grants.** SECURITY DEFINER, pinned search_path; EXECUTE to the gateway role only; no application DML; SELECT for `personal_backup`.
- **Journal kinds.** `approval_consumption` gains `accept_override`; no new event in Stage 1. Readers ship first.
- **Lock order, all writers.** Advisory 18890421, then proposal `FOR UPDATE`, then offer, then occurrence rows. Writers: gateway decision, worker projection, change/replace, maintenance. Direct DML must take the advisory lock first; a row trigger cannot enforce that for an UPDATE already holding the row lock.
- **Snapshot.** A lock never refreshes a snapshot. Planner and guard scan run VOLATILE after the lock under READ COMMITTED; any other isolation raises 25000.

## B. Resolution matrix (V1 = verdict.md, V2 = verdict2.md)

| ID | Resolution and mechanism | Evidence | Status |
|---|---|---|---|
| V1-1 stale snapshot | Lock first; VOLATILE scan after; non-RC refused | T04a-f | RESOLVED-IN-DESIGN |
| V1-2 broad approval | Pair-exact grants, consumed only in the consuming transaction, server stamp, disable always allowed | T02,T03,T06,T07 | RESOLVED-IN-DESIGN |
| V1-3 rehearsal | Read-only planner shared with materialization, civil | Equivalence vs real functions | PROTOTYPE-EVIDENCE-PENDING |
| V1-4 stale burns retry | Offer-level attempts, marker per operation, proposal retry untouched | T08 | RESOLVED-IN-DESIGN |
| V1-5 restore | Validate before fence, recheck at activation | Real dump-section proof | PROTOTYPE-EVIDENCE-PENDING |
| V1-6 what owner saw | Frozen pairs, digest, equality at consume, bound offsets | T08 | RESOLVED-IN-DESIGN |
| V1-7 recurrence | Civil replace in scope; later occurrences not | Stage 2 | DEFERRED-TO-STAGE-2-OR-3 |
| V1-8 preview vs SQL | One predicate pair; interior points not conflicts (D3) | T01d,T05d | RESOLVED-IN-DESIGN |
| V1-9 rollback | Disable offers, keep guard and readers; downgrade only with zero stamped enabled rows | Reader compatibility run | PROTOTYPE-EVIDENCE-PENDING |
| V2-1 future write path | Interface F.2 | Stage 2 | DEFERRED-TO-STAGE-2-OR-3 |
| V2-2 lunar transitions | Not in scope; H1 (paired granularity) needs an owner decision | Owner decision | UNRESOLVED |
| V2-3 replay and retry | Replay only if operation, epoch, decision, receipt, owner match; zero writes; stale terminal | T08d-o | RESOLVED-IN-DESIGN |
| V2-4 trigger order | One combined trigger, snapshot then guard; disabled insert clears stamp | T05b,c,h,i | RESOLVED-IN-DESIGN |
| V2-5 episode identity | Row id plus generation both sides; fresh generation per enable; recreated rows new ids | T06,T07b-e | RESOLVED-IN-DESIGN |
| V2-6 restore erases | T09 order: validate, then fence, then validate, then activate | T09b-j; real restore | PROTOTYPE-EVIDENCE-PENDING |
| V2-7 disclosure | Both sides local date, time, duration, offsets, NOT NULL; unserved pages block | T08k-m; UI render test | RESOLVED-IN-DESIGN |
| V2-8 direct writes | Advisory-first rule, grants, guard refuses non-RC | Deadlock test, grant audit | PROTOTYPE-EVIDENCE-PENDING |
| V2-9 archive lineage | Section E manifest path | Rehearsal run | PROTOTYPE-EVIDENCE-PENDING |

Counts: RESOLVED-IN-DESIGN 9, PROTOTYPE-EVIDENCE-PENDING 6, DEFERRED 2, UNRESOLVED 1. "Resolved in design" is not proof.

Restore order (V1-5, V2-6): `pg_restore` (`daily-restore.sh:34`), then validate every enabled pair and every stamp against offer, marker, digest and journal evidence, then `fence_restore` (`0020:28-35`), then re-validate, then activation recheck of fenced state and invariant. Fencing first disables future rows and erases evidence (T09e). Stamp clearing on disable is the same hazard.

## C. Prototype and scenarios

Source: `prototypes/conflict_override_stage1/{schema.sql,run_prototype.sh,README.md,tests/00-10}`; `schema.sql` is 257 lines; all unexecuted. Expected results when run: T01 ordinary overlap rejected (23P01, 23505), interior point accepted; T02 authorized overlap accepted with real ids bound; T03 third overlap, stamped-only overlap, forged stamp rejected; T04 queued writer rejected after A commits, RR/SERIALIZABLE refused; T05 different-start duration rejected, single trigger, snapshot before guard; T06 insert, update, disable, re-enable (generation 2 needs a fresh offer); T07 recreated rule, re-occupied partner and new generation inherit nothing; T08 stale and expired change nothing, replay exact; T09 validator flags invalid pairs before fence, fence erases future evidence, activation refuses; T10 approved overlap survives allowed updates. All 92 labels print PASS.

## D. Proposed disposable execution authorization request

Run `ALLOW_EXECUTE=1 timeout 600 ./run_prototype.sh` once, by the operator only, after PM/owner approval.
- **Image.** Local image ID `sha256:ff87138949ad9a46f32ff23bd6852b52ce024a13dffe9b4087be98292cdd3b4f`, the one pinned at `tests/native_fresh_recovery.sh:9`, `--pull never`. No registry digest exists in the repository; none is invented.
- **Isolation.** `--network none` (stricter than a dedicated network; no published ports), data on tmpfs, no volumes, `no-new-privileges`, random password never printed, label `org.dincharya.cd-proto=<nonce>`, no compose file.
- **Resources.** 512 MiB (swap equal), 1 CPU, 256 pids, 600 s wall clock.
- **Cleanup.** Remove by recorded id after label check (`rm -fv`); container, volume and network inventories compared before and after.
- **Non-interference.** The script names no existing container. Operator records the ids of `dincharya-personal-db-1`, `dincharya-personal-relay-1`, `dincharya-ai-postgres-1`, `dincharya-ai-n8n-1` before and after; they must be unchanged. No `psql` to any existing database; no network.
- **Stop.** Any FAIL or missing label, inventory difference, timeout or unexpected resource: stop, clean up, report. One run; a second needs fresh authorization.

## E. Proposed Stage 1 migration contract

Number: TBD pending lineage verification at the start of implementation (`0001..0033` contiguous here; not the rev 3 `0034`). Contents: section A objects; `CREATE OR REPLACE` of `materialize_candidate` (civil use of the planner), `journal_replay_decision` (match decision kind), `check_activation_plan`; no lunar function replaced. **Historical migrations `0001`-`0033` are immutable and never edited**; `docs/daily-release.sha256` is only extended. Upgrade path: authenticated fresh-cluster restore, versioned role and migration manifest, ordered `0032`, `0033`, then this migration, pre-upgrade checkpoint verified, activation blocked until `violations()` is empty. Rehearsal gap: `tests/native_fresh_recovery.sh:266` applies `0001..0030` and adds `0031`-`0033` only in replacement/publication modes (268-273), with no step for this migration; `daily-restore.sh:33` creates a fixed role list; both need manifest-driven updates.

## F. Interfaces for later stages

1. **Occurrence inventory (Stage 2/3).** `occurrence_before` and `violations()` cover any writer; planner takes candidates plus optional replaced rule, so a caller needs no guard change.
2. **Journaled write entry point (Stage 2).** `consume(op, owner, offer, decision, receipt)`: reserves nothing, writes marker, materializes exactly the frozen candidates. Stage 2 adds a review-bound offer kind and a journal event; replay and attempts logic is reused.
3. **Lunar batch-atomic (Stage 3).** Planner accepts a candidate batch; one offer, all or nothing (`consume` aborts if any disclosed pair is unbound).
Stage 1 guarantees: no enabled overlap without exact grant, grants bound to row id and generation, per-offer attempts, replay without writes, one lock order.

## G. Remaining architecture risks

1. H1 paired lunar granularity needs an owner decision.
2. No unsolicited notice channel exists (H2).
3. Database default isolation and the row-lock-then-advisory ordering of direct UPDATEs cannot be enforced by the trigger.
4. Planner equivalence with real materializers is unproven.
5. `claim()` versus `fence_restore` lock inversion (pre-existing) untouched.
6. Pair cap 50 and page size 10 are unconfirmed.

## H. Recommended next independent review

Stage 1 only; Codex `gpt-6.2-sol` high; after the section D run passes. Evidence first: passing log, the prototype source hash, a real-schema planner equivalence test, a restore-order rehearsal plan, and the lock-order audit. Cycle 1 of 2.
