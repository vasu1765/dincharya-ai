# CX-001 local intent review

The dispatcher uses a bounded action recognizer, parameter extractor, typed
validation and handler registry before its existing local paths and single
model fallback. Read commands, authenticated pending replies and revision
bound rule actions retain their existing entry points. A delayed model result
is rechecked against the original non-affirmative or unsupported request.

The result retains detected duration, location, timezone and observance
terms. A duration needs a duration-aware preview and persistence interface,
including approved snapshots and notification semantics, before it can be
saved. Until then the dispatcher asks for clarification. Location and
timezone changes also require review. Recognition of a lunar rule confers
no calendar scheduling authority. Existing qualified lunar follow-ups
continue through their existing gate.

The independently authored 113-case corpus contains 56 negative or
adversarial examples, 24 read requests, 13 bounded civil creates, 14
other clarification cases and six unresolved inputs. Results were:

- Recognition: 113/113 expected outcomes, including 37 resolved locally.
- Clarification: 70/70 expected cases, including all 56 adversarial inputs.
- Fallback: six of 113 inputs remained unresolved.
- Parameter checks: 50/50 explicit read-kind and civil title/time checks.
- False-positive write proposals: zero in 56 adversarial cases.
- Model avoidance: 107 of 113 corpus inputs resolved or clarified before
  a fallback was offered. This is an offline routing measurement, not a
  production call-rate estimate.

The dispatcher suite additionally checks the owner preview, existing
commands and a deliberately supplied model response for non-affirmative,
duration and unsupported location requests. It records no model calls for
deterministic cases and confirms an unresolved example offers one fallback.
All assertions use synthetic fixtures and a mocked transport.

Focused commands:

    PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=. python -B -m unittest discover -s tests -p 'test_local_intent*.py' -q
    PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=. python -B -m unittest discover -s tests -p test_release_2b_dispatch.py -q

The first command passed nine tests and the second passed fifteen tests.
No database, messaging, Docker or application model calls were made.

Coverage is bounded. The underlying civil grammar does not yet accept all
Hindi and Hinglish word orders, arbitrary timezones, or general duration
persistence. Ambiguous kal requires clarification. Lunar extraction does
not authorize general annual or monthly projection. The registry is an
in-process typed extension point; future domains need explicit contracts and
their own validation. Independent model safety and multilingual evaluation
remain necessary before claiming general language coverage.
