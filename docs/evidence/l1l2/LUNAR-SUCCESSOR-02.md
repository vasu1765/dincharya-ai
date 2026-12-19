# LUNAR-SUCCESSOR-02: review evidence persisted and candidate rendered

Status: source qualification recorded. This is NOT owner adoption and NOT native authorization.

## Basis

LUNAR-SUCCESSOR-01 at `2a7d77d2291a91effdc9ff65db6a2ac214c3c464` passed independent source and astronomical qualification by Codex (independent cross-provider review), per the Project Director disposition: 16 of 16 focused tests; seven public astronomy assets; 42 independently calculated dates; 73 matching publisher observations; Krishna Ekadashi 2027-01-03; Shukla Ekadashi 2027-01-19; conflict partner 2027-01-03 at 14:30 IST; SQL withheld count one. Fixture index sha256 `72236b1a885923dfc84923b9dcb6e5d753a66e28b5e12c8787b164d9de61fad8`, re-verified against `tools/uat/isolated/fixtures/lunar/index.json` before this work. The reviewer's raw report is not available in the repository; the record transcribes only the disposition's facts.

## Changes

- New record `docs/evidence/lunar-functional/independent-review-overlap-successor.json` (sha256 `83b09ad8224e22b6bf96b1dfdce91bd823094b8fe69dd25bab4e3d0f7837b68f`): verdict QUALIFIED, overlap profile `1037a332691955c30258e4c1a3822e324adaf7f782d5c482023d9d0fed1aeb70`, qualification `8aaed93a82a071508668666fa56732d063c0c5fd5a9f897d1e50d3440222469e`, adoption and native authorization not granted.
- `review-pins.json`: only `overlap_review` changed, from the PENDING placeholder to an exact path, sha256, `#overlap` anchor and QUALIFIED reference.
- `lunar_fixture.review_pins(raw, repo)` now refuses any review reference that is a placeholder or PENDING, lacks the required verdict (QUALIFIED for incident and overlap, PASS for guard, in both the reference and the record anchor), points at a missing file, has a differing sha256, or names an absent anchor. The overlap record must also bind the pinned overlap qualification digest. `lunar_fixture.load`, plan rendering (through `load`) and `tests/prepare_lunar_functional_fixtures.py` use it. Negative tests are in `ReviewReferenceEnforcementTests`.

## Candidate

The candidate is the first commit, `6d70b1cb8ac7eb81d6e3a74f535665b048d8c799`. This document is a second, doc-only commit and is not the candidate.

Rendered with `python3 -B -m tools.uat.isolated plan --plan-mode lunar-functional --candidate 6d70b1cb8ac7eb81d6e3a74f535665b048d8c799` (offline, no native resource used):

| Item | Value |
| --- | --- |
| lunar approval digest | `90aa0c4ec9ff1985effd6971c66133f7a58ae62968f3d9b4da7b3ab843fd978b` |
| civil-functional approval digest (same candidate) | `88cd665db4cae809f964576437d6c2d0284865df9f79becb6f279475a31ccb7c` |
| source_sha256 | `82907433e16be70174f378ac36c3bf284aee35569c6ea3bcc102019eb8f36577` |
| fixture_index_sha256 | `72236b1a885923dfc84923b9dcb6e5d753a66e28b5e12c8787b164d9de61fad8` |
| calendar_review_pins_sha256 | `208fd48db18c304d23408bdc36c78643a8f2e78df49f26fe0d9f17ef050c3f17` |

## Gates

Native lunar may run only on an IST date in 2026-12-21..2027-01-02, and only after owner adoption and an exact owner grant of the approval digest above. Nothing here adopts the pack or authorizes execution; Acer remains under its exact invocation gate.
