# Milestone 2 final engineering checkpoint

Implementation source `64b4c89e0fada345556ed38774e9f0fa600bdbd4` on
`development/m2-integrated`. Draft [PR #23](https://github.com/vasu1765/dincharya-ai/pull/23)
remains the review target. This checkpoint incorporates the owner policy from
`c3ba0a447896ae0ebe1bd9a43b95c44e64ae36c0` and preserves original acceptance.
The [exit matrix](M2_REMAINING_GATES.md) records the remaining release gates.

## Source adoption and security

All 72 original entries were rehashed and mapped to the current Git tree.
Sixty-seven were unchanged and five changed. The earlier owner disposition
still verified for 20 artifacts in its original scope. The new
[exact disposition proposal](M2_SOURCE_DISPOSITION_PROPOSAL.md) holds the
artifact-level decision, n8n lineage, exclusion effects and current digests.
The owner still needs to record the decision and review the exact inactive
relay and identity/role provisioning before promotion.

Migration 0028 adds an algorithm evidence class to the existing exact-digest
reviewer grant and journal-bound publisher functions. The prior direct evidence
class, immutable grants and expiry, reviewed role boundaries, epoch checks,
withdrawals and owner confirmation remain in use. The application's proposal
preview identifies whether the rule uses the astronomical algorithm or a
publisher-corroborated forecast. Migration 0029 grants the backup role read
access to the transient recovery table for a complete schema archive. The
observer exposes aggregates and carries no backup, publication or write role.

## Calendar scope and evidence

The [algorithm policy](M2_CALENDAR_ALGORITHM_POLICY.md) replaces mandatory
publisher corroboration of each future window with historical and structural
qualification of the algorithm family. The checked-in [scope candidate](evidence/algorithm/scope.json)
binds engine `5e1942e08cd5578377ac8b081b0adaac7fe74cea7073d741221f9a4a1dd16077`,
DE440s and six dependency wheel digests, verified installed code, Delhi
28.6139° N/77.2090° E, IST, both sunrise hypotheses and the historical evidence
matrix. Scope SHA-256 is `c42d4cdfed7ffa8a3bf795a4272d2cea59f1a8d80aa5d65b9db77056e6de2f49`.
The calculation contract accepts finite windows of at most 366 days within
1 January 1901 through 31 December 2099 IST. Tests sample the range. The range
is the engine's input boundary and does not certify every year or exceptional
case. No real reviewer grant or publication was issued.

| Exercise | Observed |
| --- | --- |
| Ordinary monthly | All 30 ordinals under both Amanta and Purnimanta in the 2031 January–March window, 30 disjoint complementary pair checks and six reproducible split-window identity checks. Across the ordinary and historical/annual trial windows, 172 selected, six skipped, four guarded, four unsupported and two repeated dispositions were recorded. |
| Named annual and historical event basis | Four CAL-007 held-out mappings reproduced, including the 28/29 January 2027 separation of sunrise and instant examples. Four corresponding annual 2044 forecast checks passed. |
| Intercalary | Four direct historical label comparisons reproduce the 2023 Adhika Shravana examples in both conventions using two ordinals and both Pakshas. Ten 2031 Adhika candidate profiles matched monthly and annual rule selection and excluded the ordinary profile's lunations. A separate Adhika case was skipped under both sunrise hypotheses. The future dates carry algorithm provenance. |
| Runtime and recurrence | An exact reviewer/publisher path admitted two invented algorithm member profiles and one direct-class fixture. One owner approval created two first-only occurrences. A distinct automatic approval added four occurrences, two rolling runs added zero duplicates, six at-start slots were reserved, an overlapping batch was rolled back and withdrawal fenced all member occurrences. An altered algorithm scope was denied. |

The existing 300-second sunrise guard remains mandatory. Forecast selection
also rounds a fractional margin down before admission and withholds any whole
second margin at or below 300. Retain the 90-second publisher diagnostic where
comparisons exist. Future comparison is optional. New forecasts are not
independently corroborated solely because their algorithm is reviewed. Runtime
projection rolls within the separately admitted, owner-reviewed profile window.
Extending coverage requires a newly reviewed bounded profile and owner decision.
Kshaya, ambiguous month classification, unimplemented exceptional cases and
paths outside the pinned range continue to withhold.

### Religious observance limits

The new ordinary Ekadashi predicate evaluates Smarta at sunrise and the
Gauḍīya/ISKCON Aruṇodaya condition across both Delhi hypotheses. Clear
Dashami contamination can produce a later Dvadashi candidate when the next
Arunodaya and sunrise are both unambiguous. Repeated/skipped Ekadashi,
exceptional Dvadashi and borderline geometry are withheld. This is a bounded
fasting-date predicate for review. Its output cannot activate a reminder.
The complete Mahadvadashi exception table and tradition-specific Parana/Hari
Vasara windows remain unimplemented. Other festival research retains its
existing limits. [Hari-bhakti-vilāsa 12.328, 12.333–334](https://www.anantasatsang.org/scripture/radha-bhakti/hari-bhakti-vilasa/vilasa-12),
[Smarta and Vaishnava dawn criteria traced by P. V. Kane](https://vishvasa.github.io/kalpAntaram/dharmaH/nibandhaH/en/kANe/history/v5p1/1_Vratas_and_Utsavas/05_ekAdashI/),
[GCal maintainer's edition evidence](https://github.com/gopaladasa/GCAL-for-Windows).

Both predicates matched the independently published Delhi Mohini date of 8 May
2025. In the June 2025 Nirjala example the Smarta result was 6 June, and the
ISKCON calculation withheld the Dvadashi exception rather than guessing the
institutional 7 June date. The published Mohini Parana windows differ. The
ordinary fasting-date comparison supplies no Parana verdict. [Drik Mohini](https://www.drikpanchang.com/ekadashis/mohini/mohini-ekadashi-date-time.html?year=2025),
[ISKCON Delhi Mohini](https://www.iskcondelhi.com/events/mohini-ekadashi-2025/),
[Drik June calendar](https://www.drikpanchang.com/calendars/hindu/hinducalendar.html?year=2025),
[ISKCON Delhi Nirjala](https://www.iskcondelhi.com/events/pandava-nirjala-ekadashi-2025/).

## Operational acceptance

The backup adapter takes the existing gateway, worker and authority locks
non-blockingly and exports a repeatable-read, read-only PostgreSQL snapshot.
It verifies STOP before and after streaming and binds a canonical database
operation digest and ciphertext SHA-256 to the independently pinned journal.
An interrupted dump may leave encrypted orphan bytes. No journal checkpoint
or retention eligibility exists for them. A successful copy requires a
signed exact restore review before retention planning. The 7 daily / 4
weekly policy is a non-destructive plan. The adapter can report maintenance,
database outage, unconfirmed tip and overdue scrub without revealing contents.
The launcher rejects missing, mismatched or expired custody, stale scrub,
changed authorization bytes, and incorrect roles before initializing
Telegram transport. It preserves the existing STOP and time fences.

Use the [single attended provisioning checklist](OPS003_LOCAL_CHECKPOINTS.md#attended-provisioning-before-personal-beta).
The native fixture used the review-pinned container's actual PG17 client for
export, with the application holding the snapshot. The host-side `PgDump17`
wrapper's pin and process interface passed a separate synthetic executable
fixture. The actual installed executable, independent custody medium, host
power setup and separately managed daily cadence need target-specific review.

## Corrected defects

The launcher now keeps one exact independently bound custodian through
preflight and runtime binding. It rejects edited approval bytes before any
transport initialization. During a backup the observer distinguishes the
backup login's locks from the ordinary poller/worker view. The native archived
publication test initially failed before send because the new fixture's pin
file lacked owner-only permissions. Using the existing durable private writer
fixed the fixture. The first algorithm fixture stopped because it omitted the
existing required first/automatic clarification. The corrected test exercises
that interaction and preserves the application requirement.

## Exact validation

- Native `algorithm` and `journey` at `a95232f4d365883acf8eac216b1899f43f9a9204`
  exited 0 with inventory equality through migrations 0001–0029. The archived
  grant was unexpired yet denied in the renewed epoch with zero publication
  markers and zero profiles. The same recovery journey preserved withdrawal,
  burned approval, receipt and uncertainty results and made exactly one fake
  transport call across both clusters.
- Native `checkpoint` at `64b4c89e0fada345556ed38774e9f0fa600bdbd4` exited 0.
  Lock contention refused backup, one interrupted attempt produced no
  checkpoint, one actual PG17 dump produced one pinned encrypted archive,
  the observer distinguished its maintenance lock, and one independently
  fenced restore was verified before retention eligibility. Containers, volumes, networks and images matched after cleanup.
- The 89 affected application and custody tests and five focused observance
  tests passed at the final source. The original 660 resolved tests carry forward at
  `ca1005801fea0e19949346d24c35fb16f44d95a1` within their tested scope.
  The exact affected-path offline commands follow. All 225 release checksums
  matched. No previous broad suite or accepted physical test was replayed.

```bash
# Use the reviewed local SDK overlay and Python for these focused checks.
PYTHONPATH="$SDK_OVERLAY:.:tests" "$PYTHON" -B -m unittest \
  test_operational_adapters test_daily_checkpoint test_journal_runtime \
  test_segmented_journal test_authority_journal test_lunar_algorithm \
  test_lunar_qualification test_release_2b_dispatch test_observance_policy_gate test_beta_archive

# Use the reviewed isolated astronomy Python with the exact installed wheel set.
PYTHONPATH=.:tests "$ASTRONOMY_PY" -B -m unittest test_ekadashi_policy
for phase in lunar_algorithm lunar_adhika ekadashi_policy; do
  PYTHONPATH=.:tests OPENBLAS_NUM_THREADS=1 "$ASTRONOMY_PY" -B \
    "tests/${phase}_rehearsal.py" "$KERNEL" "$WHEELS" > "$EVIDENCE_DIR/$phase.json"
done
```

The engine tests use invented scheduling inputs and public calendar evidence.
None of this engineering acceptance modifies a private ledger, enables live
messaging, installs a scheduled backup or publishes a real calendar profile.
