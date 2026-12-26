# M2-L1-L2 — consolidated execution authorization (Package E)

This document grants nothing. It assesses the bounded authorization broker,
keeps OD-09 in force and groups every exact grant that the Level 1 and
Level 2 programme needs into one owner request. Exact digests are filled
in from the final reviewed candidate (see the readiness section at the end).

## Bounded broker assessment

The OD-21 bounded native-authorization design ([recurrence engineering
record](M2_RECURRENCE_EXTENSION_ENGINEERING.md)) is blocked for adoption:
its three automatic cycles are consumed and its rule for product-authority
and relay-policy changes under an existing grant has two conflicting
readings. This programme does not open new cycles on it.

An externally enforced boundary is also not available on Acer today:

| Broker requirement | Acer as configured | Consequence |
| --- | --- | --- |
| No agent-controlled approval, verifier or oracle | Coding agents run as `vasu1765`, which is in the `docker` group and owns the repository and launcher | An agent could invoke Docker or edit the verifier directly; nothing outside the agent enforces the broker |
| Immutable trusted launcher and ledger | Same user can write both | Not immutable relative to the agent |
| Single active run and nonrefundable budget | Possible in code only | Enforced only by the code the agent can change |
| Stop/revoke | Owner can stop processes | Available, but not a substitute for the above |

Enforcement would need a separate OS account or VM that alone holds the
Docker socket, the trusted launcher, the budget ledger and the evidence
store, with the coding account limited to submitting immutable candidate
commits. That is an infrastructure change outside this programme. Until it
exists and is independently qualified, **exact per-invocation OD-09 grants
remain mandatory**.

## Handoff reduction within OD-09

OD-09 does not require one owner message per grant. The owner may approve
several exact grants together if each one names its own profile, candidate,
plan digest, limits, network scope and expiry. Each grant is still consumed by
exactly one invocation, runs serially on Acer, is not retried after an
uncertain side effect or cleanup failure, and is not extended to any other
profile. A networked Telegram grant is never satisfied by a networkless
native grant, and the reverse is also true.

The request below is therefore one message with independent exact grants.
Execution follows the listed order. A failure stops the dependent later
grants (marked) and leaves independent ones executable.

## Consolidated request (filled at readiness)

See the [consolidated readiness report](M2_L1_L2_READINESS.md#consolidated-owner-request) for the exact grants (G1–G3 now, G4–G11 follow-on).
