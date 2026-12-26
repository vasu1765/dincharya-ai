# LUNAR-SUCCESSOR-03: exact review identity enforcement

Base: `9fac720` (LUNAR-SUCCESSOR-02). Independent review accepted the astronomical qualification and lunar integration. This task corrects one defect only: `lunar_fixture.review_pins()` did not enforce, for each of incident, guard and overlap, the exact record path, anchor, verdict and the digest of the artifact the review qualifies. No fixture, evidence or review-pins bytes changed.

## Correction

`check_review_reference` now takes each review's identity from `REVIEW_IDENTITY` (incident: independent-review.json#incident_inventory QUALIFIED, binds incident_inventory_sha256; guard: #guard PASS, binds guard_expectation_sha256; overlap: independent-review-overlap-successor.json#overlap QUALIFIED, binds overlap_qualification_sha256). It refuses substituted references, zero or non-hex or wrong-length digests, and any anchor digest that differs from the pinned artifact digest. Regression tests: `ReviewReferenceEnforcementTests.test_substituted_references_are_refused` and `test_each_review_must_bind_its_own_pinned_artifact_digest` (failed on 9fac720 with 7 failures, pass now).

## Candidate

The candidate is the first commit, `bcad59944d917bb855b020ae893835f67549866b`. This document is a second, doc-only commit and is not the candidate.

| Item | Value |
| --- | --- |
| lunar approval digest | `efe3a600457ec6cbe5d886c2719ed59b906ae4aec9d840e7a07038e2900fcee8` |
| civil-functional approval digest | `295c41e98c5beeb3443ebec1cd7abbce1f63d8eb31aa4e3f27b26647b3e247d7` |
| lunar template_digest | `9d7af1254a805ce83cb495be544aba2f920a2f69ab50f8a9b0ff9ba808392f57` |
| civil template_digest | `3e4f9de89e8d41e316c06d0ee4d26591fc046903b6e27acb7a69db4f7e69ffe8` |
| source_sha256 | `fefe713011b5758a53a332271c76bb9d8d08cc1bc52c35e7dbbcfff28c8486dc` |
| fixture_index_sha256 | `72236b1a885923dfc84923b9dcb6e5d753a66e28b5e12c8787b164d9de61fad8` (unchanged) |
| calendar_review_pins_sha256 | `208fd48db18c304d23408bdc36c78643a8f2e78df49f26fe0d9f17ef050c3f17` (unchanged) |

Rendered offline with `python3 -B -m tools.uat.isolated --repo . --candidate bcad59944d917bb855b020ae893835f67549866b --plan-mode lunar-functional plan` (and `civil-functional`).

## Changed file blob hashes (at the candidate)

| Path | Git blob |
| --- | --- |
| tools/uat/isolated/lunar_fixture.py | `a52575168eba9f5bcd5cad6ea80baea9371ab111` |
| tests/test_uat_lunar_functional.py | `84d9b0cc6bca6035923b261ed707d6a306bf2a67` |

## Gates

Not adopted. Native lunar may run only on an IST date in 2026-12-21..2027-01-02, after owner adoption and an exact owner grant of the approval digest above. This was prepared independently of Telegram and the VM because the window is finite. Nothing here authorizes native execution; Acer remains under its exact invocation gate.
