# API-efficient Dincharya development

Development and CI use mock mode by default. Model qualification is deferred
until core Milestone 2 is accepted. The cloud adapter contracts and synthetic
benchmark corpus remain available. No model providers were called and no
credentials were provisioned in this checkpoint.

## Routing and spending

The gateway verifies the signed relay scope and private Telegram owner before
interpretation. Exact commands and buttons take their existing paths. A
recognized pending reply, such as a time for an outstanding lunar preview,
uses local structured context. Complete deterministic commands and a bounded
set of natural-language reads route straight to Dincharya. An unresolved intent
can make at most one inference under an explicit model policy. The model result
still passes the strict typed validator. Only the deterministic backend makes a
draft, and the existing approval is required for schedule changes.

The ordinal date in a passive appointment request no longer routes to
Panchang. Existing lunar and observance boundaries remain. Date calculation,
calendar astronomy, database reads, reminder claims, confirmations and
response formatting stay on the local path. A provider failure falls back to
a fixed clarification and leaves the reminder worker available.

- The Compose operator defaults to `DINCHARYA_MODEL_MODE=mock`. CI also blocks
  model network clients if someone sets the mode to `live`. Mock mode uses
  injected `httpx.MockTransport` fixtures for model responses and skips local
  provider configuration and credential reads.
- Deferred future live cloud use requires `DINCHARYA_MODEL_MODE=live` outside
  CI, protected provider files, and separate owner consent bound to the live
  release and exact provider profile. The consent adds
  `rates_micro_usd_per_million`. Its four integer fields `regular`, `cached`,
  `written` and `output` specify the account's reviewed price. A profile is
  rejected when its per-request reservation cannot cover the bounded token
  envelope at those rates. Local Ollama remains optional and deferred.
- PostgreSQL retains a per-release request and spending cap. A call consumes
  a reservation before the network request. Migration 0010 settles at most
  one usage receipt for the current reservation. It records aggregate metered
  calls, tokens and estimated cost at the approved rates. Unmetered calls
  retain their full reservation and are visible as a gap between aggregate
  reserved and metered calls. Provider billing is a separate reconciliation.
  The ledger stores no prompts, responses, Telegram IDs or request timestamps.
- Provider calls use single inference, bounded context and response limits,
  compact instructions, no retries and no silent provider substitution.
  Numeric scheduling data and formatting stay deterministic. The synthetic
  benchmark still requires its separate approval, explicit execution option
  and model-network opt-in. This adds no authorization to run it.

## Changed-path verification

Runtime `d5ab17cf6502825e107f8c03f049c2de5bc10ce2` passed the networkless
`tests/daily_feedback_delta.sh intelligence` path with 26 tests, migration
0010, aggregate-metering assertions, the independent Shukla comparison
and unchanged Docker inventory. Tests covered exact and contextual routes with
zero calls, the single unresolved route with an injected interpreter, blocked
model client and credential creation, spent reservation replay, wrong
authority, cost ceilings, unknown completion and the reminder worker during
inference. The Compose model mode addition also passed synthetic config
rendering. The focused runner uses only the pinned public kernel and
astronomy dependency wheel. All earlier acceptance remains recorded under
its original revision.

For the scoped test, use a clean checkout and set `REV`, `KERNEL` and
`CERTIFI_WHEEL` to the reviewed revision and pinned public files. Run
`bash tests/daily_feedback_delta.sh intelligence` on the reviewed daemon.
For a future approved upgrade, apply only missing migrations in order,
including 0010 before cloud activation. Binary rollback leaves 0010 and
the aggregate evidence in place. Follow the STOP, ownership-release and
snapshot procedure in the [2B upgrade notes](DAILY_FEEDBACK_2B_CLOUD.md).

## Calendar qualification and limits

The new comparison uses 25 published New Delhi Shukla Dashami intervals for
2027–2028 and two pinned sunrise hypotheses. The same comparison code works
for either paksha. It uses the published endpoints and independent calculation
under the immutable astronomy model. The result covers all 12 ordinary
month names in both conventions among the eligible dates. No disagreement in
selected civil dates was found outside the guard. In 2027, both conventions
produced ten single-sunrise dates, one repeated interval and one skipped
interval. In 2028 they each produced thirteen single-sunrise dates. The
Shukla sample had no near-sunrise result, so a four-minute boundary case
exercises the positive withholding control. The previous Krishna dataset
already includes a published near-sunrise case. Neither the 300-second rule
nor the 60-second timing diagnostics were weakened.
[2027 Shukla endpoints](https://www.drikpanchang.com/panchang/tithi/daily/shukla-dashami-date-time.html?year=2027) · [2028 Shukla endpoints](https://www.drikpanchang.com/panchang/tithi/daily/shukla-dashami-date-time.html?year=2028)

This adds date and identity evidence for one more ordinal. Complete lunar
scheduling needs dated reference coverage of named-month annual choices and
monthly windows across more ordinals, ordinary/Adhika transitions, both month
conventions, and restart/cancellation behavior under generalized projection.
Selected figures for all 30 ordinals, historical event-instant evidence and
prior Adhika results carry forward. Cross-product coverage is incomplete.
The server still projects only the four qualified named annual dates and the
bounded ordinary Krishna Dashami policy in migration 0009.

For festivals, the read-only `/observance janmashtami 2025` comparison shows
15 August (Drik's Smarta calculation) and 16 August (ISKCON Delhi's Vaishnava
observance) together. IMD records the same day, 4 September, for both in 2026,
so that year is shown once. An unreviewed year is withheld. This gives a
verifiable named Delhi Vaishnava reference and leaves the owner's religious
affiliation unspecified. Festival automation still needs separately
qualified rules for Nishita/Rohini, sunrise/fasting and day-boundary
exceptions, depending on the observance.
[Drik 2025](https://www.drikpanchang.com/dashavatara/lord-krishna/krishna-janmashtami-date-time.html?year=2025) · [ISKCON Delhi 2025](https://www.iskcondelhi.com/events/sri-krishna-janmashtami-2025/) · [IMD 2026](https://packolkata.imd.gov.in/panchang/en/festivals)

## Milestone order

1. Complete Dincharya annual/monthly recurrence qualification using closed
   public windows, direct month labels and separate instant/sunrise cases.
   Require typed rules and stable identities across back-to-back windows.
   Cover admissible Adhika behavior, repeat selection, skipped tithis and
   unsupported cases before extending the approved database write scope.
2. Verify distinct festival policies and consolidated neutral previews across
   agreeing and disagreeing dates. Add approval, cancellation and deduplication
   evidence before enabling festival scheduling.
3. Close the remaining Milestone 2 operational and source gates. The original
   2B provenance manifest still needs owner identification and authorization.
   Existing evidence stays accepted at its original scope.
4. After Milestone 2 acceptance, build one orchestrator at a time from the
   structured mock contract plan in [ROADMAP](ROADMAP.md). Extend the synthetic
   corpus with each accepted route and measure model-call avoidance at the
   authenticated dispatcher. Real live-provider semantic quality, latency
   and cost are evaluated only in the later separately authorized benchmark.
