# Milestone 2 calendar completion review

## OC-001 independent future-edition extension

[OC-001](OC001_CALENDAR_QUALIFICATION.md) adds independent complete PAC 1947/1948 editions and continuous primary Delhi grids for 2026–2027, with reusable extraction and focused offline comparisons. The 2023 PAC row and a new 8 December 2026 PAC month-label discrepancy remain preserved with explicit dispositions. A 2026–2027 Delhi daily/Purnimanta calculation-qualification candidate is supported only for unguarded outcomes, with both-convention evidence in 2026 and limited 2027 Amanta naming coverage; 2028–2030, complete direct annual-name coverage, persistent integration and scheduling release remain withheld. Earlier accepted fixtures and gates below remain unchanged.


This checkpoint starts from `bbdca4f1b0f0849afc357e628103c93c54a6338c`.
It carries forward deterministic-first routing, mock-only development,
migration 0010, and the recorded daily-release and operational evidence.

## Generic projection and qualification

`LunarProjector` takes a typed rule and an exclusive-end civil search window.
A monthly rule omits the month. An annual rule names one Māsa and uses a
bounded civil-year search. Both use the same code and two pinned Delhi sunrise
hypotheses. Select any of the 30 Tithis by Paksha and number, either month
convention, and ordinary, Adhika, or an explicit policy for both. The supported
calculation envelope is 1901–2099 Delhi civil years with a maximum 366-day
request. An annual civil window may contain distinct lunar-year occurrences.
The engine preserves them by lunation identity.

Birthdays and anniversaries can derive the same typed rule from an explicit
historical event instant or the separate sunrise basis. The pinned civil and
astronomical guards apply before a rule or candidate is returned. Candidates
carry stable lunation identities and reasons for review. A first or last
repeat choice keeps the same identity. A skipped or uncertain Tithi does not
produce a selected date. Review records are anchored to one window so two
adjacent windows cannot each report the same unresolved occurrence. Profiles
that disagree about window membership fail closed. Kshaya and unresolved
intercalary transitions are withheld.

There are no date-lookup branches per Tithi, and no new one-Tithi migration.
The previously accepted Dashami dates are retained as regression evidence.
The generic API returns calculations and withheld outcomes. The existing
scheduler and worker require an approved rule/profile and still own all
persistent occurrence, notification and receipt writes.

### Independent reference evidence

The repository-owned extractor recognizes the editions by SHA-256 and reads
only the named public PDFs with pypdf 6.1.1. It exports factual day and endpoint
fields. The second PAC edition was set aside as the holdout before comparison.
PAC dates identify Central Station sunrise, so its labels are checked at its
own printed sunrise and its geocentric endpoints are evaluated separately.
Drik's Delhi grid supplies a second publisher and direct civil sunrise labels.
Raw publication results stay in the versioned fixture, including discrepancies.
Regenerating the fixture from the pinned PDFs reproduced it byte for byte.

| Published evidence | Outcome |
| --- | --- |
| PAC 1945 SE calibration, 22 March 2023–20 March 2024 | 360 matched, four guarded and one ordinal disagreement. All 30 ordinals and 12 ordinary month names represented after checks. 28 distinct Adhika ordinal observations. 371 endpoints, max difference 37.058 s and none over 90 s. |
| PAC 1946 SE holdout, 21 March 2024–21 March 2025 | 363 matched, three guarded, zero disagreement. All 30 ordinals and 12 ordinary month names represented. No Adhika cases in this edition. 371 endpoints, max difference 34.073 s and none over 90 s. |
| Independent Drik Delhi 2023 grid | 361 matched, four guarded, zero disagreement outside the guard across the published dawn and both modeled dawns. |
| Parameterized month projection, April 2023–March 2024 | 678 selected candidates, 30 skipped, 24 repeated requiring policy and 10 withheld for boundary uncertainty across the two conventions. All 24 month/convention pairs represented. |

The 27 December 2023 PAC calibration row labels the tithi Shukla Pratipada.
The same edition's preceding entry records the Purnima ending at 06:03 IST
on the 27th, about 37 minutes before its printed sunrise. The Delhi grid
reports Krishna Pratipada, which agrees with the calculation. This is consistent
with a PAC paksha transcription or printing issue. The raw row and discrepancy
are retained, with publication withheld. The established timing evidence and
300-second sunrise guard remain in force.
[PAC 1945 archive](https://packolkata.imd.gov.in/download/EnglishRP2324.zip) ·
[PAC 1946 archive](https://packolkata.imd.gov.in/download/EnglishRP2425.zip) ·
[Drik 2023 Delhi grid](https://www.drikpanchang.com/download/hindu-calendar/2023/delhi/purnimanta/Hindu-Calendar-2023.pdf)

**Range decision.** The historical grid gives substantial independent
evidence. Its end date does not qualify arbitrary future dates. Direct
Purnimanta month labels remain sampled rather than complete, the holdout
contains no Adhika lunation, and the original inputs do not cover every
month/tithi/policy combination. No new generic scheduling range is released.
The prior four annual examples and finite 2027–2028 Dashami proof retain
their original scope in the development candidate. They do not define the
generic architecture. To publish a projected range, independently validate
the intended future horizon and complete profile-pinned database ingestion
with reviewed changes, cancellation, concurrent materialization, and
history-preserving rollback.

## Festival-rule framework

The offline `FestivalCalendar` uses the same pinned sky and month labels, then
evaluates the festival's own civil or ritual window under both hypotheses.
It distinguishes sunrise, Arunodaya, a Madhyahna point or window, Aparahna,
Nishita, Pradosha and daytime solar ingress. Missing ritual facts, tied days
and unclear overlaps return review. Evidence passed into the research evaluator
is a test input. A production caller would need to bind it to a reviewed
profile and verified publisher artifact.

| Priority profile | Changed-path evidence | Remaining acceptance |
| --- | --- | --- |
| Smarta and ISKCON Vaishnava Ekadashi | Published clear Smarta day matched. Synthetic Dashami contamination distinguishes the Arunodaya rule. Same-date results can consolidate with neutral labels. | Independently sourced Vaishnava cases and Mahadvadashi, repeated-day or Parana exceptions. No assumption that any Vaishnava rule equals ISKCON. |
| Ram Navami | 15 April 2027 matched a clear Chaitra Navami at the Madhyahna moment. | Repeated, partial and tradition-specific tie cases. |
| Krishna Janmashtami | 2025–2026 independent tradition-date comparisons carry forward. The computed 2027 case correctly requires review. | Smarta Nishita/Rohini tie cases and a complete ISKCON/Gaudiya selection policy. |
| Maha Shivaratri | 6 March 2027 matched, using the night window after civil midnight. | Overlap/tie cases and a second independent edition. |
| Holika Dahan and Holi | Holika withheld without Bhadra evidence. Holi uses the civil day after a selected Holika date only when that evidence is available. | Positive Bhadra and permitted exception evidence. |
| Diwali | Pradosha predicate and required Lakshmi Puja evidence tested with synthetic windows. | Cross-year source coverage, regional tie policies and actual selected windows. |
| Chaitra and Sharad Navaratri, Vijayadashami | Distinct explicit profiles for sunrise/Ghatasthapana and Aparahna. | Independent dated ordinary and tie cases for each calendar. |
| Raksha Bandhan | Aparahna and Bhadra fact required. | Validate alternate windows and Bhadra exceptions against independent sources. |
| Ganesh Chaturthi | 4 September 2027 matched using a clear guarded Madhyahna overlap. | Two-pattern and repeated-day independent evidence. |
| Makar Sankranti | 14 January 2027 night ingress withheld. The publication lists observance on 15 January. | Regional Punya Kaal and day-after policies. |

Festival scheduling remains inactive. The previous published Janmashtami
lookup is still read-only. Independent dates and method locations are recorded
in [observance-validation.json](../prototypes/panchang/observance-validation.json).
[Ekadashi](https://www.drikpanchang.com/vrats/ekadashidates.html?geoname-id=1261481&year=2027) ·
[Ram Navami](https://www.drikpanchang.com/dashavatara/rama-navami/rama-navami-date-time.html?geoname-id=1261481) ·
[Shivaratri](https://www.drikpanchang.com/festivals/maha-shivaratri/maha-shivaratri-date-time.html?geoname-id=1273294) ·
[Ganesh Chaturthi](https://www.drikpanchang.com/festivals/ganesh-chaturthi/ganesh-chaturthi-date-time.html?year=2027) ·
[Makara](https://www.drikpanchang.com/sankranti/makar-sankranti-date-time.html?geoname-id=1273294)

## Focused verification

Both network-disabled runtime modes passed at `f65b4f4dd53482fd1dd51e6b2f68d26c81b97cab`.
The calendar mode verified the three published grids, 44 accepted Dashami
rows, three previously approved ordinary annual examples, and the held-out
and exceptional cases. The observance mode passed four tests covering six
lunar publication cases, the night-time Makara case and synthetic tradition
and tie comparisons. Both runs exited 0 and verified unchanged Docker
inventory after cleanup. All 74 release checksums, the explicit source
scanner, Python and shell syntax, and the Git diff check passed.

## Consolidated Milestone 2 exit matrix

| Original acceptance scope | Verified evidence | Outstanding gate or owner decision |
| --- | --- | --- |
| Baseline, branch and PR #1 | Merge, owner-approved first reminder and 429 safety carried forward. | No new baseline merge needed. Preserve acceptance pins. |
| 2B source reproduction, versions and activation | Repository-owned artifacts have an explicit review/adoption route and supplemental register. | Owner identifies and authorizes original manifest or approves an exact documented disposition of reviewed artifacts. Keep historical workflows, private state and original Code evidence distinct. |
| 2C execution/migration infrastructure | Applicable pinned synthetic and exact-schema evidence from prior cycles carries forward. | Close selective checksum-corruption and source/adoption questions against affected release artifacts. Full old suites need only material changes. |
| 2D Gregorian and managed edits | Approval, stale snapshots, conflict checks, occurrence/series identity, legacy boundaries, recurrence intervals and rollback matrix passed in covered fixtures. | Adopted managed workflow integration still depends on 2B source disposition. Preserve reviewed horizons and overnight limits. |
| 2E delivery/reconciliation | Receipts, retries, leases, replay prevention, audited positive reconciliation in synthetic PG and restart recovery passed. | Production reconciliation remains fenced pending separate authority and review. Quarantine remains in force. No resend/reset. |
| 2F historical Panchang and personal recurrence | Prior historical/live readings preserved. Generic guarded computation, independent full-grid and exact prior-date regressions are separate evidence. | No new broad scheduling range. Held-out direct naming and future date coverage, additional Adhika transitions, scoped persistent integration and owner approval remain required. |
| 2F traditions and observances | Distinct windows and neutral comparison, with clear and withheld examples verified offline. | Approve exact named Delhi tradition/rule profiles after missing ritual exception and source tests. Feature activation is a separate review. |
| 2G Telegram and orchestration | Scoped synthetic and bounded live acceptance, signed relay, one worker, restart, owner identity, receipt and immutability controls already accepted. | The new calendar engine has no live projection wiring. Add changed-path approval/recovery/duplicate checks before a release. Real messages require specific owner authorization. |
| 2H operations and daily release | Cycle 4/6/7 exact-schema passes, laptop Stage 1, Stage 2 physical/recovery and independent **synthetic** restore, and Release 2A daily use carry forward. | Separately approve calendar rollout, current personal backup/restore and independent monitoring requirements. Prior observer tail gap and deferred personal off-device qualification remain documented. |
| Models and later orchestrators | Deterministic-first path, mock policy and 0010 accounting carried forward. | Qualification stays deferred. Complete Milestone 2 before later domains. |

This checkpoint is eligible for code review. The changed paths introduce no
schema migration, messaging or activation. For a separately authorized future
rollout, preserve receipts and cursor, enable STOP, verify both ownership
locks are released, take a verified encrypted snapshot, and compare scoped
permissions and histories before and after cutover. The code-only rollback is
the previous verified revision under the existing operator shutdown/startup
procedure. Generic profile publication requires its own sandbox acceptance of
withdrawal, already-materialized slots, restart and independent restore.
See [existing rollback](DAILY_FEEDBACK_2B_CLOUD.md) and
[operations evidence](LAPTOP_STAGE2_RESULTS.md).
