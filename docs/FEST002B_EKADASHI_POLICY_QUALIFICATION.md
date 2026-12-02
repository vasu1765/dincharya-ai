# FEST-002B — authoritative Ekadashi policy qualification

Status: **policy qualification only.** No evaluator change, astronomy rerun, migration, runtime, database, Docker or live-service change is authorized. This continues FEST-002A on `development/festival-evidence` from `78b84f6be9cbca5b41c09d04e38628d838ff5d4b`.

## Method and evidence limits

This package identifies candidate primary and institutional sources, but does not yet acquire, digest-pin or independently read complete source pages. It must not be used to implement a calendar. Modern calculator pages are corroboration only. No rule is inferred from the 2027 published date list alone.

## Policy matrix

| Rule family | Source and reference | Tradition and applicability | Calculation inputs | Selection conditions | Exceptions and conflicts | Deterministic implementation? |
| --- | --- | --- | --- | --- | --- | --- |
| Smarta date assignment | *Dharma Sindhu*, Kaśinātha Upādhyāya, pariccheda 1, Ekādaśī-nirṇaya, pp. 24–27; 1888 Nirṇaya Sāgar Press edition: [`dharmasindhubykashinathupadhyaya1888nirnaysagarpress_498_a`](https://archive.org/details/dharmasindhubykashinathupadhyaya1888nirnaysagarpress_498_a) | Smarta householders; separate treatment for ascetics in secondary summaries | Local sunrise; Ekādaśī and Dvādaśī intervals; Dashami end; adhika/nyūṇa status; householder/ascetic distinction | Base test is Dashami at sunrise (*sūryodaya-vedha*). When Ekādaśī is adhika, several summaries state that Smarta householders keep the first day while ascetics/Vaiṣṇavas may keep the later day | Full Smarta adhika/nyūṇa table and second independent source are not established here | **No.** Primary text and full case table remain unverified |
| Vaiṣṇava / ISKCON date assignment | *Hari-bhakti-vilāsa*, Gopāla Bhaṭṭa Gosvāmī, vilāsa 12, *ekādaśī-nirṇayaḥ*; Sanskrit text/ṭīkā listed at [Gaudiya Grantha Mandira](https://grantha.jiva.org/index.php?e_no=609); GCal 11 via [GBC Calendar Committee source page](https://vaisnavacalendar.info/about-the-vaisnava-calendar) and [GCAL Windows repository](https://github.com/gopaladasa/GCAL-for-Windows) | Gauḍīya Vaiṣṇava/ISKCON; not generalized to every Vaiṣṇava sampradāya | Local sunrise; Aruṇodaya start (four ghaṭikās before sunrise); Ekādaśī interval; Dvādaśī/Mahādvādaśī classification | Base test is no Dashami at Aruṇodaya. A Dashami-touched Ekādaśī is generally skipped and the fast moves to Dvādaśī/Mahādvādaśī | GCal's exact implementation, edition, location/timezone scope and institutional authorization are not acquired | **No.** Canonical GCal and source-bound rule text remain outstanding |
| Dashami contamination and Aruṇodaya | *Dharma Sindhu*, pariccheda 1, pp. 24–25; *Nirṇaya Sindhu*, Kamalākara Bhaṭṭa, Ekādaśī section, pp. 53–63; 1901 Nirṇaya Sāgar Press edition: [`NZxT_nirnaya-sindhu-by-shri-kamalakara-bhatta-mumbai-1901-nirnaya-sagara-press`](https://archive.org/details/NZxT_nirnaya-sindhu-by-shri-kamalakara-bhatta-mumbai-1901-nirnaya-sagara-press) | Both, but the tested instant differs by tradition | Dashami interval; local sunrise; Aruṇodaya start = sunrise − four ghaṭikās (96 minutes by secondary summaries) | Smarta tests Dashami at sunrise; Vaiṣṇava tests Dashami at Aruṇodaya | The exact Aruṇodaya definition and boundary handling need independent text verification | **No.** Rule direction is identified, but complete source evidence is not |
| Repeated and skipped Tithis | *Nirṇaya Sindhu*, Ekādaśī section, pp. 53–63; secondary summaries of the eighteen śuddha/viddha and adhika/nyūṇa combinations | Both, with different outcomes in repeated/adhika cases | Ekādaśī and Dvādaśī sunrise membership; adhika/nyūṇa/kṣaya state; tradition | Repeated/adhika cases may favor first or later day depending on tradition and status; skipped/kṣaya cases have separate rules | Exact first/second-day mapping is not established independently | **No.** Full table is required before implementation |
| Smarta–ISKCON differences | *Dharma Sindhu*, pp. 24–27; corroborated by secondary summaries at [Mihira](https://mihira.app/blog/smartha-vs-vaishnava-ekadashi), [AstroTathya](https://astrotathya.com/methodology/why-dates-differ/smarta-vaishnava-ekadashi), and [PanchangTime](https://panchangtime.com/methodology/ekadashi) | Smarta householders vs Gauḍīya Vaiṣṇava/ISKCON | Same Tithi and sunrise inputs; different tested instant | They differ chiefly where Dashami ends after Aruṇodaya begins; additional adhika/nyūṇa and Mahādvādaśī rules can also differ | Modern calculator summaries are not source authority | **No.** Source-level case table remains required |
| Named Mahādvādaśī exceptions | *Hari-bhakti-vilāsa*, vilāsa 12; secondary list at [Drik Panchang](https://www.drikpanchang.com/dwadashi/mahadwadashi/pakshavarddhini-mahadwadashi.html); GCal 11 source above | Gauḍīya Vaiṣṇava/ISKCON; other sampradāyas are not assumed identical | Tithi and Dvādaśī interval geometry; Nakṣatra rules; GCal edition | Eight named Mahādvādaśīs are identified: Unmilanī, Vyañjulī, Trispṛśā, Pakṣavardhinī, Jayā, Vijayā, Jayantī and Pāpanāśinī. Tithi-based and Nakṣatra-based causes must not be conflated | Exact verse-level conditions, first/second-day selection and Parana consequences are unresolved | **No.** Canonical GCal and exact Sanskrit conditions are required |
| Parana and Hari Vāsara | *Hari-bhakti-vilāsa*, vilāsa 13, especially 13.241 and 13.258–259, with *Dig-darśinī*; archive scans: [`hbv_vol1`](https://archive.org/details/hbv_vol1), [`hbv_vol2`](https://archive.org/details/hbv_vol2) | Vaiṣṇava/Gauḍīya; other traditions may use different digest texts | Dvādaśī start/end; local sunrise; first quarter of Dvādaśī = Hari Vāsara; Pratahkal/Madhyahna/Aparahna windows | Break on Dvādaśī after local sunrise and after Hari Vāsara, before Dvādaśī ends; preferred Pratahkal, otherwise Aparahna if Madhyahna is to be avoided | Dvādaśī ending before sunrise, extremely short windows and institutional differences are unresolved | **No.** Exact institutional rules and edge cases remain withheld |

## Do the established rules explain the 2027 discrepancies?

They provide a candidate explanation, not a qualification.

- **2027-01-18 / 2027-01-19:** Published Smarta behavior is consistent with an adhika-type Smarta exception in which householders keep the earlier day even though Dashami is present at sunrise. This is *not* sufficient to implement the evaluator.
- **2027-07-29:** The published Smarta date is consistent with a nyūṇa/short-Ekādaśī case, but the exact source condition is not independently established.
- **2027-03-04:** The earlier benchmark discrepancy was a scan-window artifact and does not require a policy explanation.
- No rule was tuned to match either published date.

## Proposed test cases for a future implementation package

1. **Smartā sunrise-positive:** Dashami absent at sunrise; Ekādaśī present; expected Smarta same-day.
2. **Smartā adhika-earlier-day:** Dashami at sunrise, Ekādaśī extends past the next sunrise; require the independently established Smarta rule, not the published date, before selecting.
3. **Vaiṣṇava Aruṇodaya-positive:** Ekādaśī present at Aruṇodaya and sunrise; expected same-day.
4. **Dashami-viddha:** Dashami present at Aruṇodaya but not at sunrise; expected Vaiṣṇava shift only after source-bound confirmation.
5. **Repeated/adhika:** Ekādaśī present at two sunrises; withhold until the tradition-specific first/second rule is independently established.
6. **Skipped/kṣaya:** no Ekādaśī sunrise; withhold until both traditions' skipped rules are established.
7. **Mahādvādaśī-positive:** independently established named case, with explicit Tithi/Nakṣatra input and source binding.
8. **Hari Vāsara-window:** Dvādaśī, sunrise, Hari Vāsara end, Pratahkal end and Dvādaśī end; expected window derived only after source-bound confirmation.
9. **Dvādaśī-before-sunrise:** withhold until the relevant tradition-specific exception is established.
10. **Source-integrity failure:** malformed source, changed digest or unverified edition fails closed.

## Explicit non-goals

No evaluator change, no astronomy rerun, no scheduling activation, no inference of a user's sampradāya, no automatic substitution of Drik ISKCON data for canonical GCal, and no implementation until primary source bytes and institutional authorization are reviewed.
