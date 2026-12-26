# Release 2B cloud qualification and monthly lunar projection

The [API-efficient development policy](M2_API_EFFICIENT.md) defers model
qualification and adds an explicit network gate to this historical plan.

The candidate extends `acde326efb42c1b3576c94ca32d78984b7766682`. The tested
runtime revision is `ad074d91df6eeebcddb402892fc0bb8885d610d7`. The previous
2B dispatcher, PG17 and calendar results carry forward. Paid qualification,
personal-data processing and deployment have separate authorization.
[Cloud direction](https://github.com/vasu1765/dincharya-ai/pull/18#issuecomment-7241986722)

## Providers and commercial review

Public rates checked 28 November 2026. Figures are ordinary input, cached
input and generated output per million tokens unless shown otherwise.
SDK installs are unnecessary; adapters use the existing HTTP client.
Public India eligibility does not establish access or the billing terms
of a specific account.

| Provider and model | Reviewed contract and price | India access and data handling |
| --- | --- | --- |
| Sarvam `sarvam-105b` | Chat Completions V2, strict JSON Schema, reasoning disabled. Current introductory rate ₹10 / ₹0.25 / ₹25 before GST. The release budgets at the higher published ₹15 / ₹5 / ₹60 rates as a precaution against conflicting public pages. The model ID is published without a separate snapshot for this endpoint. | Indian pay-as-you-go signup and INR credits. Sarvam advertises ₹100 of trial credits for verified users. The workspace documentation says retention is indefinite until configured. Set the shortest available Model APIs retention and turn organization training off. Confirm the account settings and rate in the dashboard before approval. No residency claim was validated for this account. [API](https://docs.sarvam.ai/api/token-factory/chat-completions) · [Pricing](https://docs.sarvam.ai/api/getting-started/pricing) · [October rates](https://docs.sarvam.ai/changelog/2026/10/10) · [Retention](https://docs.sarvam.ai/api/platform/data-retention) · [Training toggle](https://docs.sarvam.ai/api/platform/faq) |
| OpenAI `gpt-6-luna` | Responses, strict JSON Schema, reasoning disabled. $0.10 / $0.01 / $0.50, with $0.125 per million for cache writes. Use Standard on the global endpoint. The vendor publishes this fixed ID. | India is listed. API data is excluded from training by default. The adapter requests `store: false` and uses standalone foreground requests. Default abuse-monitoring retention can still be up to 30 days. Regional processing requires eligible account controls and a distinct endpoint. Use existing credits. A new prepaid purchase has a $5 minimum. [Model](https://developers.openai.com/api/docs/models/gpt-6-luna) · [India](https://developers.openai.com/api/docs/supported-countries) · [Data controls](https://developers.openai.com/api/docs/guides/your-data) · [Billing minimum](https://help.openai.com/en/articles/8264644-what-is-prepaid-billing) |
| Optional Anthropic `claude-haiku-5-5` | Messages, JSON Schema. $0.10 / $0.01 / $0.50 for input ≤100k tokens. Five-minute/hour cache-write rates are $0.125/$0.20. No explicit caching configured. | India is listed. Commercial data retention depends on product, model and contract. Review applicable retention and any account exceptions separately. Anthropic describes no training without express permission and offers eligible ZDR arrangements. [Model and fixed ID](https://platform.claude.com/docs/en/models/haiku-5-5/migration-guide) · [Pricing](https://platform.claude.com/docs/en/about-claude/pricing) · [Schema](https://platform.claude.com/docs/en/build-with-claude/structured-outputs) · [India](https://platform.claude.com/docs/en/api/supported-regions) · [Data retention](https://platform.claude.com/docs/en/build-with-claude/api-and-data-retention) |
| Google `gemini-3.1-flash-lite` | generateContent, JSON Schema. Paid tier $0.25 / $0.025 / $1.50 for text. Mock-tested adapter only. | India is listed. Free-tier processing can support product improvement. Paid prompts and responses are excluded from product improvement but may be retained for limited abuse checks. Provider terms describe developer/professional use. Verify account eligibility before any later comparison. [Pricing](https://ai.google.dev/gemini-api/docs/pricing) · [Schema](https://aistudio.google.com/docs/structured-output) · [India](https://aistudio.google.com/docs/available-regions) · [Terms](https://aistudio.google.com/docs/terms) |
| OpenAI-compatible and Ollama | Compatible uses Chat Completions strict JSON Schema and a privately allowlisted HTTPS origin. Rates, model identity, location and retention depend on the selected operator. Ollama retains its existing local, digest-pinned adapter. | Compatible is mock-tested only. Acer local model qualification is deferred. |

## Owner checkpoint for the paid benchmark

Recommended approval is Sarvam and OpenAI only with a **₹200 combined usage
ceiling and zero top-ups**. The conservative application reservation is **₹2.16
for the 12 smoke calls**, and **₹48.60 total** for smoke plus the 258 full-run
calls. Adding the optional Anthropic model raises the conservative combined
reservation to **₹86.40** and requires its explicit inclusion. The calculation
uses up to 8,192 input and 256 output tokens per call, a budgeting rate of
₹120/USD, a 30% tax/FX buffer, and the higher reviewed Sarvam tariff for the
ceiling. These are estimates and application reservations. Reconcile the final
report with the providers' usage/cost dashboard before calling it billed cost.
The approval does not cover cash deposits, account auto-recharge, Gemini or
another compatible endpoint.

Use dedicated authorized test projects/keys. Verify each billing balance and
disable auto-recharge in each account. Use a mode-700 state directory on the
local Linux filesystem outside the checkout and every app/operator directory.
The interactive setup reads the keys with hidden input and writes owner-mode
600 files. Keep credentials out of chat, shell arguments and Git. A local
approval binds the exact revision, corpus digest, endpoints, models, rates and
limits. It grants synthetic benchmark use only.

From the clean reviewed branch, with the accepted Python interpreter containing
the existing httpx version and `STATE` set to a fresh absolute private path
whose parent exists, run:

```bash
export PYTHONPATH=.:tests PYTHONDONTWRITEBYTECODE=1
"$PY" -B tests/cloud_benchmark.py plan
"$PY" -B tests/cloud_benchmark.py prepare --state "$STATE"
```

The plan is read-only. The preparation helper takes the explicit digest approval
and both keys without contacting providers. If an optional Anthropic comparison
was separately included, pass `--anthropic` consistently from plan through report.
After the scope has been approved and prepared:

```bash
"$PY" -B tests/cloud_benchmark.py smoke --state "$STATE"
"$PY" -B tests/cloud_benchmark.py full --state "$STATE"
"$PY" -B tests/cloud_benchmark.py report --state "$STATE"
```

The harness requires six semantically correct smoke replies per provider before
starting the full stage. A protected SQLite ledger reserves each call before
opening the socket and rejects stage replay. A missing/uncertain usage response
or rejected HTTP request stops the run. No fallback provider, retries or tools
are configured. The full corpus has 129 invented cases, evenly divided among
English, Hindi and Hinglish. Reports include JSON/schema and semantic results,
clarification and adversarial outcomes, median/p95 latency and billed-token
fields. Raw responses, requests and keys are excluded from the state ledger
and diagnostics. Modifying and cancelling remain deterministic owner-review
actions. Other orchestrators remain gated.

## Runtime authority

The gateway keeps exact commands, signed update verification, provider
selection and deterministic backend validation. Local Ollama is optional.
Cloud cannot use the same benchmark approval in the personal app. Live use
would require an explicitly authorized owner-only profile, per-provider key
and `cloud-live.json` bound to the live release and profile digests. The
business app has durable per-release spending reservations, one background
inference, bounded timeouts and no redirects, ambient proxies or retries.
Context includes only recognized Māsa, Paksha, Tithi and ordinary/Adhika fields.
The model has no execution or database abilities. Known lunar text cannot be
converted into a civil draft by the model. STOP, receipt and worker protections
remain in the established backend.

## Algorithm-level lunar qualification

The independent Delhi Drik windows give 25 published Krishna Dashami intervals
across 2027–2028. The comparison evaluates complete years with both sunrise
models and both month conventions. It uses the publisher's minute-rounded
interval endpoints and the pinned Delhi sunrise hypotheses. This checks civil
selection with independent tithi intervals, not independent direct day labels for
every month. The existing 300-second sunrise guard is strengthened by 60 seconds
for published rounding in this qualification. The pre-existing timing
diagnostics are unchanged.
[2027 intervals](https://www.drikpanchang.com/panchang/tithi/daily/krishna-dashami-date-time.html?year=2027) · [2028 intervals](https://www.drikpanchang.com/panchang/tithi/daily/krishna-dashami-date-time.html?year=2028)

| Coverage | Result |
| --- | --- |
| 2027, both conventions | 11 unambiguous civil days per convention, one repeated interval and one skipped interval withheld. |
| 2028, both conventions | 11 unambiguous civil days per convention. One interval starting 15 August within the sunrise guard was withheld. |
| Identity | Both sunrise models agreed on the logical lunation IDs. No duplicate IDs within a convention. The two conventions retain distinct calendar identities. |
| Historical ordinary/Adhika | Carried 2B evidence covers all 30 tithi ordinals and all 12 selected month names. The added 10 August 2023 public Shravana Adhika Dashami label matched a synthetic event-time sample in both conventions. [Direct Delhi label](https://www.drikpanchang.com/panchang/month-panchang.html?date=10%2F08%2F2023&time-format=24hour) |

Migration 0009 adopts the whole-window evidence as a finite calculation
profile for **monthly ordinary Krishna Dashami, Delhi sunrise, 2027–2028,
Amanta or Purnimanta**, with repeated dates held for review. The native test
regenerates 44 convention/date/identity rows and compares them to both the
reference register and the migration. The database uses this generated
projection, rather than a growing list of individually approved dates. New
profiles need their own source coverage and reviewed migration. The named-month
annual scope still uses the earlier four qualified dates. Adhika scheduling,
Kshaya, other monthly rules, wider annual projection, and festival observance
remain withheld. PAC central-station observations retain their earlier
corroboration role and are not treated as Delhi sunrise.

After a qualified Panchang reading an example request is
`Remind me "Sample" on this tithi every month at 7 AM; Purnimanta; ordinary; review`.
The preview gives the convention, qualified horizon, withheld-date
policy, first occurrence and reminder preference. Scope and approval remain
deterministic in PostgreSQL. The worker materializes the rolling 400-day
horizon through the current occurrence/slot ledger. Duplicate projection,
authenticator replay and cancellation cannot generate another set of slots.

## Verification, migration and rollback

The networkless changed-path runner passed 20 Python tests, all 59 release
artifact checksums, the whole-window astronomy comparison, migrations 0001–0009,
and the monthly SQL fixture. SQL verified gateway-only drafting, foreign
actor and approval-origin denial, replay and rolling projection deduplication,
silent pending state before confirmation, two independent slots per projected
occurrence and no resurrection after cancellation. Exit 0 with unchanged
Docker inventory and disposable cleanup. Paid calls: zero. The 2A runtime,
personal ledger and earlier acceptance suites were left alone.

To verify changed paths from a clean revision, set `REV`, `KERNEL` and
`CERTIFI_WHEEL` to the approved code and public assets, then run
`bash tests/daily_feedback_delta.sh cloud`.

For a separately authorized deployment, use the STOP, ownership checks and
encrypted snapshot procedure in [2B upgrade](DAILY_FEEDBACK_2B.md).
With the operator stopped, verify the exact target and applied register,
then apply only the missing migration(s), in order:

```bash
sha256sum --quiet -c docs/daily-release.sha256
sql=(docker exec -i "$APPROVED_DB_ID" psql -Xq -v ON_ERROR_STOP=1   -U postgres -d dincharya_personal_candidate)
# Apply 0008 only if absent from the reviewed register.
"${sql[@]}" < database/personal/0008_agenda_and_rules.sql
"${sql[@]}" < database/personal/0009_monthly_dashami.sql
```

Verify the scoped function grants and 44-row forecast register. Compare
schedules, occurrences, cursor, attempts and receipts to pre-upgrade counts
before reviewing a fresh authority. These migrations do not seed any approved
owner appointments. Use the approved source export and existing host launcher.

A binary rollback under STOP reuses the previous verified checkout and a
fresh approved authority, with the additive schema left in place. This keeps
approved monthly schedules and history. The earlier bot may label a monthly
rule as lunar once, but the database retains the approved recurrence. If
projection itself requires rollback, keep STOP in place and review affected
future reminders before reactivating any worker. Use authenticated cancellation
when the owner decides to cancel a monthly rule. Do not remove approved or
historical rows, replace the polling cursor, restore a snapshot over newer
receipts, or re-enable uncertain delivery by rolling back the binary.
