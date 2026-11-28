# Daily-use Feedback Release 2B

The [cloud and monthly follow-up](DAILY_FEEDBACK_2B_CLOUD.md) supersedes this
checkpoint's provider preference and monthly coverage limits. The results
below document the earlier release pin.

This isolated candidate starts from Release 2A `b28771d31dac87e90d8e82a57fb0938e14f99611`.
The tested runtime source is `8644e9b5066bba41e6c42757916e82795e679d0c`.
The source review used the consolidated feedback and the approved provider architecture.
[Owner feedback](https://github.com/vasu1765/dincharya-ai/pull/18#issuecomment-7241455300)
[Provider decision](https://github.com/vasu1765/dincharya-ai/pull/18#issuecomment-7238772247)

## Dispatcher and schedule review

Release 2A's exact `/today` route ran before free-text dispatch. Its relative-date
Panchang fallback did not reliably normalize contractions and could classify a
Gregorian date request as astronomical. Release 2B recognizes complete common
read requests in English, Hindi and Hinglish before the typed provider path.
Civil date reads use the IST clock alone. Agenda reads return scheduled
occurrences. Lunar reads go through the existing guarded Delhi lookup. Exact
commands and known read requests skip inference. Other paraphrases use a
configured provider, whose schema now distinguishes date, agenda, rules,
help, status and Panchang. On invalid output the gateway asks for clarification.

The signed relay and private sender checks remain the entry gate. The asynchronous
provider returns fields to a typed validator and a fixed intent router. Only the
existing backend can create a draft, and a draft still needs a valid owner
decision. The model has no directly executable action types, database permission
or authority to calculate a tithi. Provider work stays separate from reminder
claim and settlement. The existing single-inference, timeout, local model pin,
explicit OpenAI policy and spend reservation remain in effect.

The agenda groups entries by IST date. In `/today`, “Time elapsed” describes
the appointment time and does not track activity. `/rules` lists up to 100
active rules, six per page. It shows cadence, time, reminder offsets and the
next materialized occurrence when available. The latest page's action tokens
exist only in memory for 15 minutes and are bound to the owner, bot, original
message and rule revision. Modify asks for a complete replacement within five
minutes, then shows a new confirmation. A replacement command without that
context cannot create a new appointment. Cancel also presents a second review.
PostgreSQL checks the target revision under lock when creating the draft and
again on confirmation. Lunar rules have a Cancel button and require a separately
reviewed replacement rather than a civil conversion. The older UUID commands
remain available for existing clients.

## Acer model qualification

The revised benchmark supplies 26 synthetic cases to each model under two
equivalent conditions: the full production schema and a compact optional-field
experiment. Both use Ollama's native structured-output format, 2,048 context
tokens, zero temperature, one inference at a time and the same production
semantic validator. The compact response is padded with empty fields for scoring.
The compact experiment is not selected as a production profile. Invalid JSON,
schema errors, semantic validation failures and task misunderstandings are scored
separately. Cases cover all three languages, active/passive language, dates,
ambiguous inputs, owner context, read-command equivalence and adversarial input.
The harness records model digests, GPU/offload, minimum free RAM, cold/warm
latency and timing of a synthetic reminder worker tick.

| Model | Acer evidence | Qualification |
| --- | --- | --- |
| Qwen2.5 3B | Earlier 10-case run: 4 passed the validator and 3 were semantically correct. About 4.94 s cold, 0.77–1.19 s warm, 2.09 GB model offloaded. Free RAM fell to 394 MiB during that earlier run. | Revised 26-case comparison pending. |
| Qwen2.5 7B Instruct Q4_K_M | Earlier download stopped for RAM pressure before inference. | Pending. |
| Qwen3 4B | No comparable inference result. | Pending. |

The 2B host check measured 2,334 MiB free RAM and 6,141 MiB total NVIDIA VRAM
with no reported GPU use. The existing 3,072 MiB start guard prevented a
new run. A minimum of 1,536 MiB is checked between requests during execution.
Syntax, schema and mocked local/OpenAI behavior passed. No model is selected
for activation and no paid API was called. When Acer has sufficient headroom,
run `python3 -B tests/benchmark_daily_intents.py` from the exact checkout
using the accepted Python environment and WSL interop. Evaluate both profiles
on every pinned model before selecting a local provider.

## Delhi lunar qualification

| Evidence | Result | Scheduling consequence |
| --- | --- | --- |
| 30 direct Delhi sunrise dates, one for each Shukla and Krishna tithi ordinal | Both sunrise models matched all 30 published labels. The guarded sample derivations all succeeded. | Ordinal coverage only. |
| Named month coverage | Carried evidence covers all 12 month names in both pakshas. The 47 direct PAC Amanta labels and 47 inferred Purnimanta labels retain their different evidentiary status. Five earlier direct Purnimanta labels and two newly checked Delhi dates corroborate selected conversions. | The full month × paksha × tithi × convention combinations are still unqualified. |
| Historical event-time, annual and Adhika | Carries forward the ordinary Purnimanta 2026–2028 checks, the Amanta 2027 fixture, and the separate historical instant and Adhika research checks. | Automatic annual projection remains limited to the four existing registry rows. These fixtures do not qualify general Adhika recurrence. |
| Monthly, repeated and skipped | The new monthly research check spans two Krishna Dwadashi intervals, with a direct July 2027 Dwadashi match. Repeated and skipped fixture results require review. A date computed outside the registry cannot enter the approval flow. | General monthly scheduling stays disabled. |
| Sunrise uncertainty, Kshaya and observances | The existing 300-second guard, dual-model selection and disallowed ambiguous policies continue. Timing diagnostics retain their earlier results. | No date guess, Gregorian substitution or festival scheduling. |

The fixture records PDF page numbers, its existing SHA-256 and direct date
labels. PAC corroborates month/geocentric evidence; its central-station
sunrise is kept separate from Delhi. The remaining qualification work is to
check dated cross-convention and year-to-year cases beyond this matrix,
especially Adhika, near-sunrise transitions and independently sourced runs
of the same monthly rule. Passing a representative sample does not by itself
activate wider writes.
[Delhi 2023 day grid](https://www.drikpanchang.com/download/hindu-calendar/2023/delhi/purnimanta/Hindu-Calendar-2023.pdf)
[Delhi 27 July 2027](https://www.drikpanchang.com/panchang/month-panchang.html?date=27%2F07%2F2027&lang=en)
[Delhi 30 July 2027](https://www.drikpanchang.com/panchang/month-panchang.html?date=30%2F07%2F2027&time-format=12hour)
[IMD Rashtriya Panchang](https://mausam.imd.gov.in/responsive/rashtriyPanchang.php)

When an independently verified occurrence is clearly in the past, the bot offers
a separate next-year preview. A known skipped or repeated tithi, an ambiguous
calculation and a year without validated evidence each have a distinct outcome.
The normal runtime checks the registered evidence before expensive assessment.
An offline diagnostic can evaluate other dates without producing a candidate.

## Focused native evidence

The accepted image pins and exact public ephemeris/wheel passed the scoped Docker
run at the runtime source revision above. All 50 release checksums matched.
The signed dispatcher and recording transport, provider contract, transport
read-retry, no-write-retry and approval tests executed 45 tests with zero skips.
The networkless PG17 fixture installed 0001–0008. It checked role isolation,
100-rule pagination, time filtering, stale revisions, forged message origin,
declined and confirmed cancellation, and preservation of elapsed history.
The isolated astronomy child passed the matrix and the additional Delhi cases.
Exit status was 0. Fixture cleanup and the Docker inventory comparison passed.

For a focused verification, set `REV` to a clean candidate revision and
`KERNEL`/`CERTIFI_WHEEL` to the pinned public assets. Run
`bash tests/daily_feedback_delta.sh release2b`. Earlier live and infrastructure
acceptance was carried forward. Acer closed-lid reliability remains deferred.

## Upgrade and rollback for separate owner review

1. Review the complete candidate manifest and exact target. Keep LLM configuration
   absent. Stop the operator with the existing STOP procedure and verify both
   ownership locks are free. Confirm the provisioned PG17 image, volume and
   applied 0001–0007 pins. Record aggregate baseline counts for schedules,
   occurrences, slots, approvals, deliveries and uncertainty.
2. Take and verify a fresh owner-authorized encrypted pre-change snapshot using
   the established local backup and fenced restore procedure. Preserve the
   current polling cursor and database volume.
3. Apply 0008 once through the approved administrator connection. The additive
   migration creates three gateway-only functions and does not change any
   stored scheduling or delivery rows.

   ```bash
   sha256sum --quiet -c docs/daily-release.sha256
   docker exec -i "$APPROVED_DB_ID" psql -Xq -v ON_ERROR_STOP=1 \
     -U postgres -d dincharya_personal_candidate < database/personal/0008_agenda_and_rules.sql
   ```

4. Verify the three functions, gateway-only grants and unchanged aggregate counts
   while stopped. Use the existing owner-only release helper to prepare a
   manifest for the approved 2B revision and export. After exact manifest
   approval, use the existing daily host launcher for controlled startup.

   ```bash
   bash scripts/daily-host.sh "$APPROVED_2B_REV" "$APPROVED_2B_ENV" daily
   ```

5. To roll back, reapply STOP and verify exclusive ownership is released. Keep
   the database, cursor and history. Migration 0008 only adds entry points,
   so restore the verified 2A export and environment, use fresh owner authority
   for its approved revision and start with the same launcher at the 2A checkout.
   Do not use the older 2-to-1 compatibility SQL, which disables lunar
   projection. Use a fenced snapshot restore only for an independently reviewed
   recovery that accounts for activity since the snapshot.
