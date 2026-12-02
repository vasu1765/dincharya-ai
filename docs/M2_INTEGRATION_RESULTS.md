# INTEGRATE-001 results

The integration branch combines these exact source revisions.

- Documentation baseline 4e791063c05c3316f210368c81ba4a2bf717bb66.
- Duration and local intent PR #20 d3e1e8fc547f78a353fdc6c788c259083edb0b4b.
- Pure preference contract PR #21 a460c38aea8a6f81896db465eef5614cf4a60fcf.
- Independent calendar evidence PR #22 5ad627c445f1fe6f1077a5283c4d7d40fe505f6f.

Their respective common ancestors with the documentation baseline are
4f7d398e17cc2555dbc258553078ed88b5437d05,
2785922908d74e53af74b2b39c15f7cd4068af75 and
00b0f99025e12568bc00b2819426ac8df2b8be7e.

The PR #19 parser tests are identical in PR #20. The local intent module
contains PR #19's implementation plus the duration routing extension.
No independent parser replay was needed.

The three source heads are merge parents. Task-register conflicts retained
the newer baseline entries. Handoff conflicts retained all three candidates'
evidence. The release checksum manifest now includes the calendar qualification
files and preference contract, and the two changed calendar test hashes were
regenerated. Historical manifests remain untouched.

All files under prototypes/panchang from PR #22 match its source tree.
Existing calendar qualification and scheduler authority remain unchanged.
The 2026–2027 comparison is partial calculation evidence and does not grant
blanket scheduling qualification. No generic lunar persistence or preference
persistence is included.

Focused offline checks used the previously prepared Python environment:

    for pattern in 'test_local_intent*.py' test_release_2b_dispatch.py test_duration.py test_daily_review.py test_recurring.py test_preferences.py test_independent_references.py; do
      PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 PYTHONPATH=. python -B -m unittest discover -s tests -p "$pattern" -q || exit
    done

Fifty-eight tests ran successfully, with one declared skip for public inputs.
The independent extractor's pinned public-source reproduction and expensive
astronomical calculations were not rerun. The calendar artifacts and the
previously tested duration migration and synthetic SQL fixtures are unchanged.
The combined release manifest and code assembly are new, so integrated PG17
acceptance, gateway–worker races, fresh install, encrypted restore and binary
rollback need separate scoped execution and approval. Source adoption,
qualification policy, settings persistence and owner activation remain open.
See M2_INTEGRATION_PLAN.md and M2_REMAINING_GATES.md.
