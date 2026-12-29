# Three parser files without an approval lock

**27 December 2026.** Owner decision D31 (question 7 of the [M4 specification](../M4_INTELLIGENCE_SPEC.md)) ends the byte comparison for exactly these files:

- `dincharya/recurring_intent.py`
- `dincharya/beta_preview.py`
- `tests/test_beta_cycle1.py`

They now change like all other code: tests, the language corpus and a review. Their tests stay.

The other 69 reviewed files stay locked. `scripts/review-source-adoption.py --verify-m2-closeout` still compares them, and all migration files.
The earlier records are unchanged, and show the last bytes that were approved one by one: `docs/evidence/m2-source-disposition.json`,
`docs/m2-release-readoption.json` and `docs/evidence/l1l2/candidate-readoption-delta.json`.
