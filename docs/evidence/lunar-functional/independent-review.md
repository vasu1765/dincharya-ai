# Independent fixture review — M2-PANCHANG-CLOSURE-01

**PASS for the offline fixture review.** Codex GPT-6 independently qualifies the proposed incident inventory for PR #51 at `22d4905c96e93ccc7f99671333e66bbc48fc78e4`. All 240 incident and forecast hashes and the overlap qualification match. The native oracle review is based on source and exact fixture data. The positive in-horizon PAN-07 Adhika journey remains open.

## Inventory and guard

| Check | Result |
| --- | --- |
| Public inputs | Kernel and all six wheel hashes match `ephemeris.json`. Kernel size is 32,726,016 bytes. Asset and wheel directories are both mode 0700. |
| Incident | 120/120 hashes match. The inventory file SHA-256 is `3244f114a20280884eb69522ac8f5947345ae6256549519cb05de092705a2d0f`. All 60 rule/window and qualification bindings checked. Both conventions together have 188 selected, 8 skipped, 8 repeated and 0 guarded rows. Minimum selected margin is 761 s. |
| Forecast | 120/120 hashes match. There are 544 selected, 28 skipped, 16 repeated and 4 guarded rows. Minimum selected margin is 500 s. |
| Guard | Independently selected `purnimanta-19`, which is absent from the manifest's forecast profiles. The April 24 anchor has one in-interval sunrise. The April 25 sunrise hypotheses follow the 05:42:15.178 IST exit by 241.055 s and 255.221 s. Both trigger the 300 s guard. Drik's 2027 PDF has ordinal 19 on April 24 and 20 on April 25 and 26. It agrees with all eight selected dates and shows the separate July 22–23 repeat. The pinned HTML and PAC editions end in March. Guard file SHA-256 is `ca1a153a66ddfcf3143d0fad38d14f175fc9ac9ac0f63fb2db5b4b0c31d7713b`. |
| Overlap | `purnimanta-11` covers `[2026-12-12, 2027-02-01)`, inside the distinct incident window. It selects December 20 and January 19. The incident profile also selects February 17. The overlap qualification is `07344d0d3ab71f832acbf271ffa3d9e3e63eb21d6d2e5000539a94ee15be86de`. |

The independent script reconstructed the incident rows from 102 daily Drik HTML sunrise labels, with agreement on all 74 dates also covered by the 2027 PDF. It used exact astronomical crossings to identify skipped anchors, tested both sunrise hypotheses against the 300 s guard, and advanced the two month sequences at their respective new- and full-moon boundaries. The sequences agree with all five direct Drik month-label observations used, including the December 2 seed and December 8 Amavasya. Both ordinal-11 profiles select December 20, January 19 and February 17. Both ordinal-26 profiles select December 4, January 3 and February 2 and withhold March 3–4 with March 3 as the anchor. This confirms all four hard-coded profile expectations.

PAC Central contributed 102 sunrise rows and 102 transition observations. Every Central ordinal agrees at its printed station sunrise. All endpoint residuals were within the separate 90 s diagnostic, with a maximum of 33.173 s. Three comparisons required explanation.

| Day | Explanation |
| --- | --- |
| December 8, 2026 | PAC labels sunrise ordinary Margashirsha while still showing ordinal 30. PAC places the new moon at 06:22 IST on December 9 and the calculation places it at 06:21:51 IST. Drik explicitly gives Kartika Amanta and Margashirsha Purnimanta on December 8. The early PAC Amanta rollover is a publisher label discrepancy. |
| December 24, 2026 | The 06:58:14 IST transition into ordinal 16 falls between the Central 06:38 and Delhi 07:10:56 sunrises. Central selects ordinal 15 and skips 16. Delhi skips 15 and selects 16. |
| January 10, 2027 | The 07:07:46 IST transition into ordinal 3 falls between the Central 06:43 and Delhi 07:15:12 sunrises. Central repeats ordinal 2 on January 9–10 and selects 3 on January 11. Delhi selects 2 on January 9 and repeats 3 on January 10–11. |

## Historical values and native oracle

| Expected value | Result |
| --- | --- |
| December 7, 2023 at 04:30 IST | Confirmed ordinal 25, Krishna Dashami, ordinary Kartika Amanta and Margashirsha Purnimanta. Drik brackets the instant with 03:04 IST that day and 05:06 IST the next day. |
| January 10, 2026 instant and sunrise | Confirmed ordinal 23, Krishna Ashtami, at noon and ordinal 22, Krishna Saptami, at sunrise. The 08:24 IST transition separates the observations. Both are ordinary Pausha Amanta and Magha Purnimanta. |
| December 3, 2026, November 23, 2027 and November 12, 2028 | All three ordinary Purnimanta Margashirsha Krishna Dashami direct selections reproduced and match the personal annual references. All six Magha legacy direct assessments return `unqualified`. |
| January 28 and 29, 2027 | Confirmed January 28 for the sunrise interpretation and January 29 for the instant interpretation. The CAL-007 matrix binds the independent input that gives these outcomes. The four annual rehearsal profile and qualification pairs reproduce exactly, including the two Purnimanta native fixtures. |
| August 25, 2031 | Confirmed Amanta Adhika Bhadrapada Shukla Saptami, with a 24,840 s published margin and exact Adhika rehearsal profile and qualification hashes. The supplied publisher extracts give historical Adhika evidence. The 2031 date is algorithm-qualified. |

- `LUN-AMBIGUOUS` starts from successful incident single and pair controls. Both Shukla profiles have future selected starts, and January 3 supplies a future Krishna start in their common intersection with the incident Krishna profile. Adding the overlap exercises the single and pair ambiguity refusals, with no draft writes allowed by the oracle.
- `LUN-WITHHELD` checks the pinned Shravana Krishna Ekadashi skip on July 29 and the Shravana Shukla Trayodashi repeat on August 14–15. The calculated intervals and PDF support both. It verifies the reviewed guard anchor as withheld and approval of exactly the eight independently selected starts. Materialization checks bind each actual occurrence to a forecast identity with a selected date.
- The annual assertions have the correct source bases, dates and admissions. The December 2023 lookup itself checks only the displayed clock. Its subsequent legacy draft checks the correct source rule, while direct validation of the displayed tithi is a minor oracle gap. The 2031 cutoff demonstrates eligibility near the Adhika date, and the allowed December clock exercises refusal.
- The clock is valid on IST dates December 12–19, ending at midnight December 20. December 3 and 4 are elapsed and the positive December 20 and later dates remain future. The 400-day limits range from January 16 to January 23, 2028. The November 2028 and August 2031 dates lie beyond that range. All 14 lunations intersecting the union contain one sidereal solar ingress. An additional 72 annual Adhika searches across all months, both conventions and the three year segments returned empty. This clock cannot supply the outstanding positive PAN-07 journey.

## Offline reproduction

From the exact repository checkout, the following commands completed using the packet paths. Each regeneration created its own directory. The two comparison scripts write row-level results to `inventory-comparison.json` and `annual-comparison.json`.

```bash
git rev-parse HEAD
git --no-optional-locks status --porcelain=v1

scratch=$SCRATCH
out="$scratch/review/out"
astro="$scratch/astro-venv/bin/python"
assets=$ASSETS
export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=.:tests OPENBLAS_NUM_THREADS=1

"$astro" -B --version
stat -c '%a %F %n' "$assets" "$assets/wheels"
sha256sum "$assets/de440s.bsp" "$assets"/wheels/*.whl \
  "$scratch/review/in/incident-inventory.json" docs/evidence/forecast-2027/inventory.json
mkdir -m 700 "$out/regen"
"$astro" -B tests/calendar_publication_inventory.py "$out/regen/incident" \
  "$assets/de440s.bsp" "$assets/wheels" 2026-12-04 2027-03-16
"$astro" -B tests/calendar_publication_inventory.py "$out/regen/forecast" \
  "$assets/de440s.bsp" "$assets/wheels" 2027-03-16 2028-01-01
"$astro" -B tests/prepare_lunar_functional_fixtures.py --prepare-overlap "$assets" "$out/regen/overlap"
"$astro" -B "$out/compare_inventory.py"
"$astro" -B "$out/compare_annual.py"
sha256sum "$out/guard-expectation.json" "$out/regen/overlap/overlap.qualification"
```

Python reported 3.12.3. The repository status was clean at the reviewed commit. The regeneration and comparison commands exited 0.
