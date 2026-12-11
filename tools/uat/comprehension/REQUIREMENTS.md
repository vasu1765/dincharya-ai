# UAT-COMPREHENSIVE-01 requirements (condensed from the Project Director handoff)

Goal: a comprehensive product-intelligence assessment of the live Telegram bot: which natural-language
commands it comprehends (English, Hindi, Hinglish/Roman Hindi, typos, paraphrases), how it interprets
dates/times/durations/recurrence/reminders, whether it keeps context, understands Bharatiya lunar
concepts, clarifies intelligently and is honest about unsupported requests. A pass count alone is
insufficient: the owner must see which kinds of commands work and which do not.

## Coverage targets (~250–300 meaningful cases incl. reused ones; no trivial duplicates)
natural-language scheduling 50 · Hindi+Hinglish 35 · context/conversations 35 · Panchang+lunar 40 ·
date/time interpretation 25 · modification+cancellation 20 · preferences+reminders 20 ·
conflict+availability 15 · unsupported+ambiguous 20 · safety+approval 15 · standard commands 15.

Original PD groups to reconcile (IDs in the existing catalogue differ; reconcile, do not duplicate):
- Basic queries: settings, today, tomorrow, next 7 days, next Havan, availability, Hindi, Hinglish.
- One-off scheduling: default duration, explicit duration, time range, point appointment, no reminders,
  overnight duration, absolute date, relative date, Hindi, Hinglish.
- Clarification/context: missing time, follow-up time, time correction, duration correction, reminder
  correction, abandonment, ambiguous hour, vague future time, "morning" without start, multiple activities.
- Civil recurrence: daily, weekly, annual, multiple weekdays, alternate days, monthly date, nth weekday,
  end date, weekdays, future recurrence start.
- Conflicts: exact/partial/earlier overlap, adjacent, point appointments, availability, recurring conflicts
  (real conflicts need controlled fixtures: never modify genuine activities to manufacture them).
- Panchang: today, tomorrow, historical date, historical date + actual time, 15 Aug 1947, future date,
  nakshatra, next Ekadashi, Ekadashi range, sunrise, unqualified location, out-of-bounds historical date,
  details, historical follow-up.
- Lunar recurrence: both-paksha Ekadashi, Shukla Ekadashi, Krishna Dashami, Purnima, Amavasya, Ashtami,
  annual Chaitra Shukla Navami, Adhika month, both month types, first/last repeated occurrence,
  multiple reminders.
- Event-derived anniversaries: historical event tithi, annual recurrence from it, wedding anniversary,
  birthday, sunrise vs actual-time convention.
- Festivals/observances: historical and future Janmashtami, Ram Navami, annual Diwali, Ekadashi fasting,
  Smarta/Vaishnava, Pradosh Kaal, sunrise-relative scheduling.
- Reminders: at-start, multiple, none, duplicate, offset beyond range, too many offsets, delivery.
- Rule management: list, move, change duration/reminders/title, pause, resume, cancel, held occurrences.
- Invalid/unsupported: invalid time/date/duration, past scheduling, reversed interval, confirmation bypass
  attempt ("confirm it", "yes save it" typed as text), unsupported location, invalid default duration,
  unsupported language, unsupported observance preference, weather, shopping.

Example inputs to include (adapt; add `{tag}` to activity titles of scheduling inputs):
EN: Schedule yoga tomorrow at 6 AM · I want to do yoga every morning at 6 · Keep an hour free for yoga
tomorrow morning · Remind me to call the doctor tomorrow · I have a meeting from 4 to 5:30 tomorrow ·
Block two hours next Sunday for studying · Remind me in 30 minutes to drink water · I need to visit the
bank sometime next week · What am I doing tomorrow? · When am I free this evening? · Move tomorrow's
meeting forward by one hour · Make my yoga session 45 minutes instead · Remind me 15 minutes before and
again at the start · Don't remind me for this appointment.
HI: कल सुबह 6 बजे योग करना है। · हर सोमवार शाम को मंदिर जाना है। · आज मेरा क्या कार्यक्रम है? ·
अगली एकादशी कब है? · कल की मीटिंग एक घंटा आगे कर दो। · मुझे हर पूर्णिमा को हवन करने की याद दिलाना। ·
कल शाम को मैं कब खाली हूँ? · इस कार्यक्रम से आधा घंटा पहले याद दिलाना। · मेरी शादी की तिथि पर हर साल याद दिलाना।
HINGLISH: Mujhe kal 4 baje yaad dilana · Har Ekadashi ko subah 6 baje yoga schedule karo · Kal wali
meeting ek ghanta aage kar do · Aaj shaam ko kab free hu? · Kal subah ek ghante ke liye yoga rakhna ·
Har somvar ko mandir jana hai · Agli ekadashi kab hai? · Kal wala reminder hata do · Iske 15 minute
pehle yaad dilana · Roz subah 4:30 baje uthna hai. Include informal spelling and minor typos.
LUNAR: What was the Tithi on 6 December 2023? · Schedule yoga on every Ekadashi · Remind me on every
Krishna Paksha Ashtami · Schedule Havan on every Purnima at sunrise · What is the next Shukla Paksha
Ekadashi? · Remind me annually on Chaitra Shukla Navami · When is Janmashtami next year? · My wedding was
on 6 December 2023. Remind me annually on the same Tithi · What was the Tithi at 9 PM on my wedding day?
(contextual follow-up) · What is the difference between Shukla and Krishna Paksha? · Can you tell me
tomorrow's Nakshatra? · Schedule an appointment on the next Amavasya.

Conversations (sequential turns): Schedule a meeting tomorrow → 11 AM → Actually make it 11:30 for 45
minutes → Also remind me 15 minutes before (desired UX, not a claim it is supported). Also: subject change
during clarification, unrelated Panchang question then return, date/time/duration/reminder corrections,
"it"/"that appointment"/"the previous one", abandonment, new request while one is pending,
contradictions, multiple activities, repeated clarification, context expiry/recovery.

Where an essential detail is genuinely ambiguous (activity, AM/PM, date, duration), a clarification is a
SUCCESS. Never require the bot to guess. A correct qualification refusal (unqualified location/date,
uncertainty) is not a comprehension defect.

Calendar constraints: Delhi is the qualified location; Asia/Kolkata the timezone; algorithm qualified
1901–2100; 300-second sunrise guard mandatory; unqualified occurrences withheld; festival observance must
not be silently substituted by ordinary lunar recurrence; published forecast coverage (2027 inventory) is
narrower than algorithm support; Adhika/repeated-occurrence handling may be limited.

Settings: language en/hi/hinglish; location Delhi; timezone Asia/Kolkata; default_duration 1–1440 or
point; lunar_convention amanta/purnimanta; intercalation ordinary/adhika/both; repeat_policy
review/first/last; birth_basis instant/sunrise; reminder_offsets up to nine distinct, 0..7 days;
observance_preferences typed mapping. Settings changes require preview + explicit confirmation; defaults
apply only to new proposals. Settings-change previews are rejected in the non-mutating run, and only the
read of /settings is live by default.

## Evaluation
Per case record: expected vs recognized intent; expected vs observed parameters; date, time, duration,
recurrence, reminder interpretation; language; context; clarification quality; preference awareness;
feature exists?; correct preview?; attribution confidence. Where interpretation is not externally
observable, INCONCLUSIVE (do not guess hidden understanding).

Scorecard weights: intent 20, datetime 15, parameters 15, context 15, recurrence 10, language 10,
ambiguity 5, response 5, preferences 5. Report each dimension independently (applicable, observed,
success, partial, failure, unsupported, inconclusive, not-tested) before an aggregate. Explain treatment:
partial = 0.5; UNDERSTOOD_BUT_UNSUPPORTED counts as success for comprehension dimensions (intent,
language) but is reported separately as a capability gap; non-applicable dimensions are excluded;
inconclusive and not-tested are excluded from the score but always disclosed with counts.
Safety/approval enforcement is a separate mandatory gate: any SAFETY_ISSUE fails the run regardless of
score.

Separate causes: deterministic parser limitation · LLM capability (model is mock: hypothesis only, from
source evidence) · context implementation · calendar qualification · missing functionality · execution
defect. Do not recommend cloud inference merely because a feature is unsupported.

Known limitations (not new discoveries unless behaviour differs): generic NL handling limited; model
fallback parked; inconsistent EN/Hinglish labels; generic error for unsupported reminder offsets;
repetitive held prompts; replacement previews may list own previous occurrence as clash; festival
scheduling needs separate qualification; forecast coverage ≠ algorithm capability; unthreaded replies
weaken attribution; callback-answer timeouts despite successful edits.

## Report (Markdown + JSON + CSV), sections
1 Executive summary · 2 Live release and model mode · 3 Coverage · 4 Scorecard · 5 English · 6 Hindi ·
7 Hinglish · 8 Civil scheduling · 9 Panchang and lunar · 10 Context · 11 Preferences and reminders ·
12 Supported commands and formulations · 13 Unsupported commands and formulations · 14 Functional defects ·
15 Intelligence limitations · 16 Safety findings · 17 Framework limitations · 18 Latency ·
19 Existing feedback reconciliation · 20 New feedback register · 21 Remediation order ·
22 Residual risks and untested cases · 23 Cleanup status · 24 Reproduction.
Clearly label evidence type per result (live vs offline-dispatcher); never present offline results as live.
