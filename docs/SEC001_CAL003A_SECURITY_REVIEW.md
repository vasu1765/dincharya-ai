# SEC-001 — independent CAL-003A security review

Reviewed revision: `8f120ad88c4152cc87eb1eed685012353d0c705e`.
Review branch: `review/cal003a-security`.

This was a static review of the requested lunar migrations, offline qualification
code, acceptance SQL and controlled-admission document, plus the directly
referenced `beta.owned` and bundle-validation helpers. No acceptance test,
astronomy code, database, Docker, credentials or live service was executed.
No application code or SQL was changed.

## Result

The reviewer/publisher/gateway separation, exact artifact binding, lock sharing,
replay prevention and current-database withdrawal fences are present. Five
issues remain. SEC-001-01 is release-blocking **if synthetic and qualified
profiles can share a live-enabled database**; it is not evidence of current
live activation. SEC-001-04 is a restore concern, not a reproduced defect.

## Findings

### SEC-001-01 — Synthetic profiles remain eligible for ordinary scheduling

- **Severity / status:** High before live activation; confirmed code behavior,
  conditional on synthetic and qualified profiles sharing that database.
- **References:** `database/personal/0012_generic_lunar.sql:83-146` admits
  `scope="synthetic"`; `database/personal/0014_lunar_lookup.sql:14-22` and
  `database/personal/0012_generic_lunar.sql:161-180` select profiles without
  checking scope; `database/personal/0015_lunar_members.sql:95-105` requires
  equal pair provenance but not qualified scope.
- **Failure scenario:** The publisher admits a synthetic profile without a
  reviewer grant. The gateway lookup and single-profile draft can still select
  it, and two synthetic members can form a pair. Owner approval is still
  required, but the resulting appointment need not have reviewer-qualified
  evidence. Thus reviewer separation protects qualified publication, not the
  complete live scheduling boundary.
- **Existing mitigation:** No live activation is authorized by CAL-003A. Every
  scheduling proposal requires an owner decision. Pair provenance prevents a
  synthetic member being mixed with a qualified member, and qualified
  publication itself cannot use the synthetic function
  (`database/personal/0016_qualified_lunar.sql:75-94`).
- **Recommended correction:** Store admission scope as a typed column and make
  live lookup/draft entry points require `qualified`. Keep synthetic admission
  and UI grants confined to an explicitly synthetic database/schema or test
  role. Do not rely only on the JSON artifact's scope string.
- **Proposed regression test:** Admit synthetic, qualified and mixed pairs.
  Assert live lookup returns only qualified profiles; single and pair drafts
  cannot activate synthetic-only or mixed members; the qualified positive case
  still activates only after owner approval.

### SEC-001-02 — An expired grant cannot be safely reauthorized

- **Severity / status:** Medium availability and authorization-lifecycle gap;
  confirmed and explicitly left open by the design document.
- **References:** `database/personal/0016_qualified_lunar.sql:12-22` makes
  profile and candidate digests unique and grants immutable;
  `database/personal/0016_qualified_lunar.sql:45-50` always inserts a new row;
  `database/personal/0016_qualified_lunar.sql:64-70` rejects expired grants.
  `docs/CAL003A_CONTROLLED_ADMISSION.md:54-56` defers reauthorization policy.
- **Failure scenario:** A grant expires before publication while no profile is
  published. The old grant correctly fails, but a fresh reviewer authorization
  for the same exact profile or candidate hits a unique constraint. Update and
  delete are also blocked. There is no supported path to recover without DDL or
  changing reviewed bytes, tempting unsafe out-of-band repair.
- **Existing mitigation:** Expiry, the shared advisory lock, immutable history
  and the published-profile check prevent use of the old grant and replay.
- **Recommended correction:** Add an append-only, reviewer-authorized grant
  version with its own digest, review time and supersession relationship.
  Permit a new version only after explicit re-review; retain expired history,
  serialize issuance with the existing lock, and continue using the immutable
  profile/withdrawal records as the final replay fence.
- **Proposed regression test:** Let grant v1 expire unpublished; reject
  publication with v1, authorize v2 for the same bytes, and publish once with
  v2. Verify v1 remains unusable and neither v2 nor a later grant can replay
  after publication or withdrawal.

### SEC-001-03 — Forecast completeness is procedural, not machine-enforced

- **Severity / status:** Medium qualification-integrity limitation; confirmed
  from the code, but requiring bad or mistaken reviewer inputs rather than a
  publisher/gateway authorization bypass.
- **References:** `dincharya/lunar_qualification.py:62-79` compares only the
  supplied candidate and inventory and requires one remaining usable row;
  `dincharya/lunar_qualification.py:81-95` performs structural validation but
  does not re-project. The referenced validator checks row shape and
  uniqueness, not completeness (`dincharya/lunar_persistence.py:76-101`).
- **Failure scenario:** A selected or guarded forecast is omitted from both the
  candidate and independent inventory, and dependent digests are recomputed.
  If the remaining rows are valid and one usable date remains, the comparisons
  can succeed. The omission is then absent from the qualified profile and the
  withheld count. Altering only one input is detected; agreeing incomplete
  inputs are not.
- **Existing mitigation:** The reviewer must independently reproduce the
  candidate and establish inventory completeness
  (`docs/CAL003A_CONTROLLED_ADMISSION.md:20-32`). Exact candidate, inventory,
  profile, source and engine digests are bound by the receipt and grant.
- **Recommended correction:** Reproduce the full projection in the verified
  pinned environment as part of qualification and compare the complete ordered
  outcome set, including withheld rows. Alternatively, verify a separately
  pinned reproduction attestation that cryptographically binds the environment
  and complete projection; document that matching artifacts alone are not
  sufficient.
- **Proposed regression test:** Remove a selected row, then a withheld row,
  from both candidate and inventory and recompute their internal hashes. The
  corrected qualification must reject both cases even though the two inputs
  agree and valid coverage remains.

### SEC-001-04 — Restore can roll back withdrawal and grant state

- **Severity / status:** Medium theoretical restore/authority-epoch concern;
  not reproduced and explicitly pending acceptance.
- **References:** Grants have only digest fields and `expires_at`
  (`database/personal/0016_qualified_lunar.sql:12-22`); profile and withdrawal
  immutability is enforced only by current-database triggers
  (`database/personal/0012_generic_lunar.sql:56-75`). The qualified artifacts
  and grants carry no authority epoch. Backup receives the grant rows
  (`database/personal/0016_qualified_lunar.sql:23`), but restore rehearsal is
  pending (`docs/CAL003A_CONTROLLED_ADMISSION.md:68-77`).
- **Failure scenario:** Restoring a backup taken before withdrawal removes the
  withdrawal tombstone, making the profile visible again. Restoring after grant
  issuance but before publication can restore a still-unexpired grant and permit
  publication that the later timeline had withdrawn or superseded. Current-table
  digest checks cannot detect a rolled-back timeline.
- **Existing mitigation:** Grants expire within 24 hours, ordinary proposals
  remain owner/epoch-bound, and no restore or live publication is authorized by
  this review. Backup includes the relevant tables when their state is present.
- **Recommended correction:** Define a restore barrier: keep publisher/gateway
  disabled, advance or revalidate the authority epoch, replay an independent
  append-only withdrawal/publication ledger, and require fresh epoch-bound
  reviewer authorization before enabling admission. Specify which ledger
  survives restore rather than assuming database triggers do so.
- **Proposed regression test:** In an isolated synthetic restore rehearsal,
  publish and withdraw, restore a pre-withdrawal backup, and prove lookup and
  projection stay fenced until explicit reauthorization. Also restore a
  post-grant/pre-publication backup and reject stale-grant publication.

### SEC-001-05 — Negative acceptance does not cover several stated fences

- **Severity / status:** Low test-assurance gap; confirmed by inspection, with
  no claim that the untested controls currently fail.
- **References:** `tests/lunar_qualification_acceptance.sql:1-82` checks role
  privileges, missing/altered/expired grants and replay;
  `tests/lunar_qualification_acceptance.sql:84-140` checks one positive pair and
  withdrawal. It has no cross-grant, scope-separation, pair-negative,
  concurrency or restore cases.
- **Failure scenario:** A later migration could accidentally grant a wrapper to
  PUBLIC, accept a profile with another profile's grant, mix provenance, or
  partially activate a conflicting pair without this focused acceptance
  detecting it.
- **Existing mitigation:** `ALTER DEFAULT PRIVILEGES` revokes new function
  execution from PUBLIC (`database/personal/0001_civil.sql:17-18`), and the
  current implementations contain the relevant digest, provenance and locking
  checks. The existing suite covers replay and current-database resurrection.
- **Recommended correction:** Add focused negative tests without broadening
  live authority: PUBLIC/member-role execution, left-profile/right-grant
  substitution, altered provenance, synthetic-only and mixed pairs, unequal
  pair provenance/windows, same-day pair collision, one-member coverage loss,
  and concurrent authorize/publish/withdraw races. Include SEC-001-01 through
  SEC-001-04 regressions when their policies are implemented.
- **Proposed regression test:** Each case must fail closed with no partial
  profile, member, occurrence or sending slot; the existing qualified positive
  case and legacy synthetic fixture must retain their explicitly scoped
  behavior.

## Controls verified without an additional finding

1. **Privilege separation and ACLs:** Authorization and publication require the
   exact `session_user` role and separate EXECUTE grants
   (`database/personal/0016_qualified_lunar.sql:25-31,52-58,134-137`). The
   publisher has no grant-table INSERT. NOLOGIN roles and no seeded logins leave
   production provisioning explicitly separate. Persistent default privileges
   close the normal PUBLIC function grant even where 0015 has no local REVOKE.
2. **Exact profile and qualification binding:** Raw-byte SHA-256 checks, unique
   JSON keys, exact receipt fields and grant/profile equality bind the reviewed
   bytes (`database/personal/0016_qualified_lunar.sql:32-50,59-80`). The
   publisher cannot substitute another digest or profile under the same grant.
3. **Replay and withdrawal:** Publication and synthetic admission share lock
   `18890421` with authorization, withdrawal, drafting and projection. Existing
   profile digests fail qualified replay even after withdrawal; generic
   occurrences cannot be re-enabled. Pair withdrawal fences every member.
4. **Complementary approval:** Pair lookup requires complementary ordinals,
   equal non-rule/non-forecast artifact provenance, intersecting coverage and
   no shared future appointment start. Projection is transactional, and a
   rolling conflict withholds the new batch and leaves a sticky review marker
   (`database/personal/0015_lunar_members.sql:82-148,153-215`). No pair-atomicity
   defect was confirmed, but the negative tests above remain necessary.
5. **Synthetic/qualified artifact separation:** The two publication functions
   require different exact field sets and scopes. Pair artifact comparison
   prevents mixed-scope pairs. SEC-001-01 records the remaining live lookup
   boundary rather than claiming that qualified SQL accepts synthetic bytes.

## Release recommendation

Keep CAL-003A draft and unactivated. Resolve or explicitly accept SEC-001-01
before any live-enabled database can contain synthetic profiles, define safe
reauthorization and restore policy, and add the negative acceptance cases.
Independent scientific review and the pending native/restore acceptance remain
separate requirements; this document grants no publication or deployment
authority.
