# CAL-007 named-month and historical event evidence

Eight ordinary annual rule profiles qualified offline for the exact Delhi
window **[1 January, 29 March 2027) IST**. These profiles represent two
invented historical event instants, both conventions and two event-basis
choices. They establish finite named-month forecast coverage.

| Invented historical input | Independent annual rule | Selected future date |
| --- | --- | --- |
| 2 January 2026, noon IST | Pausha Shukla Chaturdashi in both conventions, with either event basis | 21 January 2027 |
| 10 January 2026, noon IST | Pausha Krishna Saptami in Amanta and Magha Krishna Saptami in Purnimanta using historical sunrise | 28 January 2027 |
| 10 January 2026, noon IST | Pausha Krishna Ashtami in Amanta and Magha Krishna Ashtami in Purnimanta using the event instant | 29 January 2027 |

The independent inventory derives the historical rule from the complete
publisher phase interval and explicit month classification. For a sunrise
basis it also requires the Delhi published sunrise and corresponding ordinal.
Both publisher minute bands and the astronomy hypotheses must clear the
300-second guard. The 90-second endpoint diagnostic is applied separately to
historical and future bounds. Stable lunation identities differ both across
years and, for the Krishna examples, across conventions. The maximum future
endpoint residual was 29.664 seconds. Repeated and skipped outcomes retain
review/withhold semantics in the inherited inventory contract.

An invented 26 May 2026 example independently identified Adhika Jyeshtha,
Shukla Ekadashi. Both conventions and both historical basis checks agreed.
It remains historical research. The paired publisher sources supply no
direct qualified future Adhika forecast for these rules. Ordinary months are
never substituted for an Adhika request. Kshaya, unresolved neighboring
Purnimanta intercalary conversions, broader annual windows and other named
month/ordinal combinations remain withheld.

The [coverage](evidence/cal007/coverage.json),
[independent observations](evidence/cal007/independent.json) and
[result digests](evidence/cal007/matrix.json) bind exact artifacts.
Use the same pinned CAL-006 inputs and a fresh directory, replacing
`tests/cal006_inventory.py` with `tests/cal007_anniversary.py` in the
three-phase command. Compare the three JSON evidence files in
`docs/evidence/cal007/`. The historical observations use the independently
published 1947 and 1948 [IMD PAC](https://packolkata.imd.gov.in/panchang/en/panchang)
editions and the pinned Delhi observations named in the evidence.

45 focused regressions passed. These results supply no runtime publication,
owner approval or religious observance authority.
