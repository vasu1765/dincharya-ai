# FEST-001B — bounded Ekadashi source qualification (2027)

Status: **source qualification and fixture only.** No engine implementation, scheduling activation, migration, transport or live delivery is authorized. This continues FEST-001A on branch `development/festival-evidence` and builds on OC-001 commit `5ad627c445f1fe6f1077a5283c4d7d40fe505f6f`.

## Acquired sources

| Source | Publisher | Edition | URL | SHA-256 | Coverage |
| --- | --- | --- | --- | --- | --- |
| `drik_smarta_2027` | Drik Panchang | 2027 Ekadashi Fasting days for New Delhi | `https://www.drikpanchang.com/vrats/ekadashidates.html?geoname-id=1261481&year=2027&time-format=24hour` | `995884be680588dcf7317304a845742003002676c357b22dd9e5b71f2aa91927` | 25 rows, 2027-01-03 to 2027-12-23 |
| `drik_iskcon_2027` | Drik Panchang | 2027 ISKCON Ekadasi Fasting list for New Delhi | `https://www.drikpanchang.com/iskcon/iskcon-ekadashi-list.html?year=2027&time-format=24hour` | `66e0fc230312a4f1c0abfa2de300b4432fa17e16f7d54bbc5415d2825bc116c2` | 25 rows, 2027-01-03 to 2027-12-23 |
| `iskcon_gurugram_2027` | ISKCON Gurugram – Sri Sri Radha Damodar Mandir | ISKCON Vaishnava Calendar 2026 & 2027; Gaurabda 540/541 | `https://www.iskcongurugram.com/vaishnava-calendar/` | `61e3a3de52c2c59b5bde253345a88630eab11819a9419b05716e1d0eaa3a8864` | 25 rows, 2027-01-03 to 2027-12-23 |

The Gurugram page is an official ISKCON temple publication using standard GCal rules, but it is **not** the canonical GBC GCal edition. Canonical GCal acquisition and direct comparison remain unresolved.

## Shat Tila correction

The 2027 Shat Tila example is **Krishna Ekadashi, ordinal 26**, observed on **2027-02-02**. This is recorded in the fixture and in the FEST-001A plan. The earlier 2026-01-14 example remains a separate published fact and is not reinterpreted. Source-bound published rows remain distinct from synthetic test cases.

## Agreement and difference matrix

| Comparison | Agreement | Difference |
| --- | --- | --- |
| Drik ISKCON 2027 vs ISKCON Gurugram 2027 | 25/25 dates and 25/25 Parana windows | none |
| Drik Smarta 2027 vs Drik ISKCON 2027 | 21 shared dates | Smarta-only dates: 2027-01-18, 2027-06-14, 2027-07-29, 2027-10-25. ISKCON-only dates: 2027-01-19, 2027-06-15, 2027-07-30, 2027-10-26. |

Mahadvadashi date labels are recorded for each source, but no Mahadvadashi or Parana rule is inferred from the dates alone.

## Remaining limitations

- Canonical ISKCON/Gaudiya GCal edition is not acquired or digest-pinned.
- Independent Smarta corroboration beyond Drik is still required.
- Source usage and redistribution permissions remain under review.
- No ritual engine, Mahadvadashi rule, Parana rule or scheduling activation is implemented.

## Focused verification

`tests/test_ekadashi_2027_evidence.py` passes 6 focused offline tests. It validates fixture/source binding, 25 unique 2027 rows per source, the corrected Shat Tila Paksha/ordinal, ISKCON/Gurugram date and Parana agreement, explicit Smarta/ISKCON date differences and unresolved requirements. No engine code or astronomy execution is involved.
