# M4 shared natural language: specification and work plan

**Status: prepared for a decision, 26 December 2026.** M4 starts when the owner assigns it, after the M3 release. This document changes no behaviour.
Goal: Dincharya understands ordinary English, Hindi and Hinglish sentences for every domain, asks one short question when something is
missing, and still changes nothing without the owner's Confirm button.

## 1. Where we stand

[`tests/corpus/language.json`](../tests/corpus/language.json) holds 400 invented sentences with what the owner would mean by each.
`scripts/corpus-report.py` sends them through today's real message handler, with no database, network or model.

| | Cases | Right | Asks | Wrong | Unsafe |
| --- | --- | --- | --- | --- | --- |
| All | 400 | 73 | 318 | 9 | 0 |
| English | 263 | 60 | 195 | 8 | 0 |
| Hindi | 61 | 5 | 56 | 0 | 0 |
| Hinglish (including mixed script) | 75 | 8 | 66 | 1 | 0 |
| One Tamil sentence | 1 | 0 | 1 | 0 | 0 |

- *Asks* means nothing was drafted but the reply was not the helpful one. 247 of the 318 are a plain "did not understand" reply.
- *Unsafe* means a draft was prepared where the owner wanted none. Accepted release `902282c` has four such cases. They are fixed on this branch (section 7).
- A draft is only a preview. None of these cases can save anything by itself.

**The 188 deferred observations.** All 188 were recovered, not only their counts. Running the comprehension evaluator of 11 December again at `ab314ce` gives
exactly 106 language, 26 multilingual, 34 intelligence and 22 usability findings. Two of them repeat another sentence, so they are 186 cases. They are test
sentences written for that review, some adapted from the owner's handoff examples. They are **not** messages the owner sent to the bot. The other
214 cases are 41 more sentences from the same review and 173 authored cases, of which 14 come from the earlier model benchmark.

## 2. The pipeline today

One message passes these steps in `LiveReview.message` (`dincharya/daily_live.py`). The first step that claims it answers.

| Step | Code | Notes |
| --- | --- | --- |
| 1. Not text, too long, several lines | `daily_live.py` | Fixed reply |
| 2. Learning (M3 only) | `adhyayan/gateway.py`, `adhyayan/intent.py` | Runs first. Commands always; sentences only when learning is on and no calendar question is open |
| 3. `/abort`, open clock question | `feedback_intent.pending_clock` | Only for a tithi reminder |
| 4. Lunar sentence or answer | `lunar_natural.parse` | The one real conversation: asks field by field, expires after 15 minutes |
| 5. Festival refusal, `/settings` | `feedback_intent`, `preference_review` | |
| 6. Repeating Gregorian rule | `gregorian_intent` | Own grammar, before the general recogniser |
| 7. General recogniser | `local_intent.recognize` | Action words, negation, one-off, daily and weekly forms |
| 8. Read phrases, commands, Panchang questions, birthdays | `daily_queries`, `historical_intent` | Read phrases match in full only |
| 9. Last civil attempt | `beta_preview.preview`, `recurring_intent.parse_recurring` | Its error text is the reply the owner sees most |

A preview is stored by `reserve_preview` and saved only by its button.

**Model boundary.** `dincharya/intent_model.py` accepts one typed intent, checks it and turns it into a request text that goes through the steps above. The model
cannot draft, confirm or read anything. `model_candidate` offers a message only when no local parser recognised it. `model_mode.py` keeps the network off, so
today no model is ever asked. The intent cannot carry a duration, reminder minutes, several weekdays, a yearly or interval rule, a settings change or any change to
an existing schedule.

**What is structurally missing**

1. Several parsers each own dates, times, titles and negation, so a phrase works in one and fails in another.
2. Only a lunar request keeps the answered fields. For "Schedule a meeting tomorrow", the reply "11 AM" is lost.
3. The last preview is not remembered, so "make it 8 instead" has nothing to change.
4. Learning sentences run before calendar sentences with their own rules. "I want to learn yoga tomorrow at 6 AM" becomes a goal called "yoga tomorrow at 6 AM".

## 3. Target

```
message ─ exact command or button ─ open question or last draft ─ local parsers ─ (optional) model proposal
                                                     │
                      one typed Intent ─ check ─ ask one question │ answer │ preview ─ Confirm button
```

### 3.1 One registry of intents

A new module `dincharya/intents.py`: a dictionary from intent name to its fields, which of them are required, the question for each missing one, and the
handler. A domain registers its own entries. Names are those of the corpus:

| Group | Intents |
| --- | --- |
| Read | `agenda_today`, `agenda_tomorrow`, `agenda_upcoming`, `agenda_day`, `agenda_search`, `availability`, `conflicts`, `rules`, `status`, `settings`, `gregorian_date`, `panchang`, `lunar_search`, `observance`, `help`, `explain` |
| Create | `civil_once`, `civil_daily`, `civil_weekly`, `civil_monthly`, `civil_yearly`, `lunar_monthly`, `lunar_annual`, `lunar_this_year` |
| Change | `modify`, `cancel`, `pause`, `resume`, `modify_occurrence`, `cancel_occurrence`, `settings_change` |
| Learning (M3) | `study_goal`, `study_plan`, `study_report`, `study_review`; existing slash commands keep their parser |
| Conversation | `aborted`, and the refusals `out_of_scope`, `use_button`, `not_supported_yet` |

An intent is a small frozen dataclass: name, fields, and where each field came from (said now, said earlier, preference, default). The preview names anything that
was not said now.

### 3.2 Order of resolution

1. Exact command or button. Never reinterpreted.
2. Open question: the reply is read only as an answer to it. A complete new request replaces it. Anything else closes it with one line.
3. Last draft: a change phrase edits that draft.
4. Local parsers. All of them read the same normalised text and return candidates. One complete candidate wins.
   Two different candidates become a question, never a silent choice.
5. Optional model, only when step 4 returns nothing. It proposes one typed intent, which goes through the same checks as step 4.
6. Otherwise one honest reply with two examples close to what was asked.

Negation, conditions, questions and quoted speech are decided once, before step 4, for every domain. A phrase quoted as a title is data and is never searched for
action words. Today the bot advises quoting a title and then still refuses "Don't forget passport" in quotes.

### 3.3 Conversation memory

Kept in the process only, never in the database, at most one of each, all cleared by `/abort`:

| Item | Holds | Lifetime |
| --- | --- | --- |
| Open question | Partial intent and the field asked | 15 minutes, or the next complete request |
| Last draft | Typed intent of the newest preview and its token | Until confirmed, rejected or replaced, at most 15 minutes |
| Last shown | The numbered rules or appointments just listed, or the last Panchang date | 15 minutes |

After a restart the bot forgets and says "I no longer have that request. Please send it again." A read question in between ("what is the tithi today?") does not
close an open question. "Cancel that" means the last draft if one is open, otherwise an item just shown, otherwise a question.

### 3.4 Questions with buttons

One question at a time, for the first missing field, showing what is already understood: `Meeting · Sat 12 Dec · which time?` with a few choices where they
are real (`AM` / `PM`, the matching appointments, `Today` / `Tomorrow`). Typing the answer always works too. A choice button only fills a field. It is
visibly different from Confirm and cannot save anything. Use the shared button helpers of the UX stream.

### 3.5 Changing an existing schedule

- **A draft that is not confirmed yet** ("make it 8 instead", "aur Thursday bhi"): build the changed intent, withdraw the old draft, show a new preview.
- **A saved schedule** ("move my yoga to 7"): find active rules by title words, weekday and time. One match gives the existing replacement preview for that rule and
  revision. Several give buttons. None gives a short list.
- "Only next Monday" uses the existing skip and move of one occurrence. If the sentence does not say whether one day or the whole series is meant, ask.
- Cancelling everything always asks, and never works as one action.
- All of these use today's preview, conflict check, revision check and Confirm. No new way to write.

### 3.6 Hindi and Hinglish

One normaliser before all parsers, plain tables and no new package:

- **Text:** Unicode NFC, Devanagari digits, punctuation, common spelling variants (`subh`, `baje/bje`, `somvar/somwaar`, `tmrw`). The title is always cut from the original text.
- **Word boundaries:** `\w` leaves out Hindi vowel signs, so patterns need the full Devanagari range. This made Hindi lunar requests naming अमावस्या fail (section 7).
- **Vocabulary to typed words:** weekdays, months, parts of the day, action verbs including the polite and infinitive forms (`रखना है`, `karna hai`, `laga do`, `yaad dilana`).
- **Numbers:** one to sixty in words; `saade` +30, `sava` +15, `paune` −15, `dedh` 1:30, `dhai` 2:30; as a time and as a length ("dedh ghante").
- **Word order:** find date, time, length and reminder anywhere in the sentence. What is left, without the verb, is the title. This replaces one pattern per phrase.
- **Kal and parso:** a schedule can only be in the future, so in a request to schedule they mean tomorrow and the day after. The preview shows the
  date. In a question the verb decides (`thi` past, `hai/hoga` today or later). Without a clear verb, ask.
- **Bare hours:** `subah/shaam/raat/dopahar` decide. "6 baje" alone asks with two buttons. "8 baje kar do" keeps the morning or evening of the draft it changes.
- Replies stay in the language of the settings. The parser accepts all three regardless.

### 3.7 When to stop and ask

No score from 0 to 1. A request is acted on only if every word was used: as a field, as the title, or as a known filler. A left-over date, number, place, negation or
condition word means a question. This one rule removes seven of the nine wrong results of section 1. Specifically:

- never drop part of a request ("except Nirjala", "2 days before");
- never use an ordinary tithi or a guessed date for a festival;
- "yes" or "confirm it" as text never confirms: point to the button;
- a request with two complete items gives two previews; one with an unclear item asks before drafting any.

### 3.8 Checks and approval

The intent is checked again after any source, including a model: real date, future, length 1–1440 minutes, reminder limits, Delhi only, existing rule and revision.
Then conflicts, preview and Confirm as today. No parser, answer button or model can approve.

## 4. Model: privacy and cost

| | Would see | Cost | Assessment |
| --- | --- | --- | --- |
| None (default) | Nothing | None | Covers the largest part: most failures are missing vocabulary and missing memory |
| Local (Ollama) | The sentence, on the laptop only | None. Memory, and 1–5 seconds a message | Qwen2.5 3B understood 3 of 10 requests in the [earlier test](DAILY_FEEDBACK_RELEASE_2.md) and left the laptop 0.4 GB of free memory. Larger ones were never measured |
| Owner's subscription | The sentence leaves the laptop | Within the plan, if its terms allow use by a program | Not verified. Needs a check of the terms first |
| Paid API | The sentence leaves the laptop | Per call | Excluded by the standing owner decision |

Whatever is chosen, a model may receive only the one sentence and, for a tithi follow-up, the lunar month, paksha and tithi. Titles are part of the sentence, so any
option outside the laptop means personal text leaves it. It never receives the agenda, rules, settings, ids, history or learning records. It is called at most
once per message, never for a negated or quoted sentence, and any error gives the normal "please rephrase" reply. Everything stays mock-only until the owner decides.

## 5. Festivals (after the language work)

Two different things, never mixed: **ordinary lunar recurrence** ("yoga on every Ekadashi", available today) and **observance** ("fast on Ekadashi", "Diwali"), which
follows a tradition's rule and can fall on another day than the plain tithi.

- **Uses, in this order:** (a) "When is Diwali next year?", read-only; (b) festival-relative, "2 days before Diwali at 9 AM"; (c) a yearly reminder; (d) Ekadashi fasting days.
- **Intent:** `festival_relative` with festival, days (−30 to +30), time and title. It resolves to **one civil date in the preview**, saved as an ordinary one-off schedule.
  A yearly form proposes the next date each year for approval. It never repeats a Gregorian date by itself.
- **Data:** the pinned Skyfield and DE440s calculation, the existing evaluator `prototypes/panchang/festivals.py`, and a reviewed table of published Delhi dates.
  `daily_observance.py` already works this way for Janmashtami 2025 and 2026.
- **Qualification**, following the [algorithm policy](M2_CALENDAR_ALGORITHM_POLICY.md): one written rule per festival and tradition (which moment counts, what happens on
  a tie), checked against at least ten past Delhi years of published dates kept apart from development, plus tie, repeated and skipped-tithi cases. Once a family passes, future
  dates need no publisher check and are labelled "calculated". A year inside the sunrise guard or with a tie is withheld with its reason.
- **Traditions:** where Smarta and Vaishnava dates differ, show both by name (D14). None is assumed.
- **First set:** Ram Navami, Maha Shivaratri, Ganesh Chaturthi, Diwali (Lakshmi Puja), Janmashtami. Holi needs Bhadra evidence, so its first dates come from the reviewed table.
- **Excluded:** Parana and Hari Vasara times, Mahadvadashi, Arunodaya rules beyond research, Kshaya months, regional variants, places other than Delhi, muhurta advice.
- Until then the bot says plainly that festival dates are not available yet. A festival word in the title of a dated request stays an ordinary schedule (BL-10).

## 6. Work packages

Do them in order. Every package keeps the baseline test green: nothing unsafe, no crash, no case worse than before. Targets count *right* cases of the named
categories. Before each package someone who does not write the parser adds 20 unseen sentences for it. These must reach the target minus 10 points, so
the corpus is not merely memorised.

| | Package | Size | Needs | Target |
| --- | --- | --- | --- | --- |
| WP1 | Registry, normaliser, one check for negation, quotes and left-over words; honest refusals. The old parsers become candidates behind it | M | M3 and UX merged | negation, quoted, confirm, out-of-scope 85%; nothing wrong in single messages |
| WP2 | Shared date, time, number, length and reminder reading, any word order, three languages; reads and settings | L | WP1 | create, datetime, reminder, read, settings, panchang 80%; Hindi and Hinglish each 75% |
| WP3 | Open question and last draft for all intents, with buttons | M | WP2 | incomplete, followup, edit-draft 85% |
| WP4 | Find and change saved schedules; one occurrence; availability; clashes | M | WP3 | manage, question, hypothetical 80% |
| WP5 | Several items in one message; learning intents moved into the registry | S | WP3 | several 75%; study 90% |
| WP6 | Decide on a model from the cases still failing. If wanted: extend the typed intent, measure offline, add behind the existing switch | S to measure, M to add | WP5, decision 5 | +10 points on the unseen sentences, no unsafe case, no loss elsewhere, or it is not added |
| WP7 | Festivals (a) and (b) for the first set | L | WP2, decision 6 | festival 80%; every published test date matched or withheld |
| WP8 | Real-database and Telegram journeys, owner's personal run | S | WP5 | M4 exit |

**M4 exit without WP6 and WP7:** at least 85% of the 364 cases marked `M4` right (61 today), Hindi and Hinglish each at least 80%, nothing wrong or unsafe, no model used.
Festivals can be a separate release.

Main risks: a wider grammar can start to accept what it should refuse, which the left-over-word rule and the negative cases catch; three streams edit
`daily_live.py`, so WP1 starts only after they are merged and moves routing out of that file; memory of a draft can be stale, so each edit withdraws the old one first.

## 7. Defects found while preparing

| Found in `902282c` | Example | State |
| --- | --- | --- |
| A refusal became the activity title of a draft (4 cases) | "Schedule no meetings tomorrow at 5 PM", "Mujhe yoga nahi karna har din 6 am" | Fixed here in `local_intent.py` and `gregorian_intent.py` |
| Hindi lunar requests naming अमावस्या were refused with "Give one answer", because its last letters read as या ("or") | "हर अमावस्या सुबह 6 बजे ध्यान करना है" | Fixed here in `lunar_natural.py` |
| Unread date words stay in the title and the date is wrong or guessed (4 cases) | "two days after tomorrow" gives tomorrow; "last Friday" gives next Friday; "a week from today" gives today | **Open.** Five added words (last, by, from, before, after) in `recurring_intent.DATE_RESIDUE`, but that file is byte-pinned (decision 7) |
| Part of a lunar request is dropped | "every Ekadashi except Nirjala", "2 days before every Purnima" | Open, WP1 |
| Two smaller guesses | An activity called "something"; "yoga ya gym" taken as one title | Open, WP1 |
| An answer goes to the wrong question | "Schedule a call tomorrow", then a tithi question, then "at 3 PM" asks the Panchang | Open, WP3 |

## 8. Owner decisions

**Answered on 27 December 2026 (D31): all seven as recommended.** One clarification to question 5: a local model is evaluated after the improved parser has
been measured, for the remaining sentences and for Adhyayan's explanations and assessments.

Seven questions. You can answer "all as recommended", or name the ones you want different.
"Today" is what the Milestone 3 candidate really does. It was run on 26 December 2026 with the corpus clock (Friday 11 December 2026, 11:30), without a
database or a model. Where sections 3 to 6 say something else, this section and the [work packages](engineering/M4-ASSIGNMENTS.md) are right.

Nothing here can save by itself. Every choice ends in a preview with the weekday and date, and only Confirm saves.
"The general reply" below means: "Use a daily or weekly rule, every year on MM-DD, …". It does not help you. PR #59 gives it better words, with two examples.

### 1. Does *kal* mean tomorrow, and *parso* the day after, when you schedule?

- **Examples:** "Kal subah 6 baje yoga schedule karo". "Parso subah 6 baje yoga schedule karo".
- **Today:** the first asks "Kal can mean two days. Which day do you mean?" with the buttons *Tomorrow, Sat, 12 Dec* and *Today, Fri, 11 Dec*.
  The second gets the general reply. So do "Kal subah 6 baje yoga rakh do" and "कल सुबह 6 बजे योग रखो".
- **If yes:** a preview for Sat, 12 Dec at once, with the line "Kal = tomorrow". Parso gives Sun, 13 Dec.
- **If no:** the bot asks each time, for both words.
- **Recommended: yes, but still ask between midnight and 4 AM.** You cannot schedule yesterday, so only tomorrow is left; after midnight people often mean
  the day that has just begun.
- **The risk of yes:** if you mean another day and press Confirm without reading the date, the reminder comes on the wrong day. Nothing else warns you.
- **The cost of no:** one more tap for every kal or parso.
- A question such as "Kal ki tithi batao" has no clear tense. The bot asks there in both cases.

### 2. Is "Can you schedule …?" a request?

- **Examples:** "Can you schedule yoga tomorrow at 6 AM?". "Can you remind me to call the bank tomorrow at 5 PM?".
- **Today:** the first asks "Do you want me to schedule this?" with one button, *Yes, show me the preview*.
  The second gets "Please state explicitly if you want to create or change a schedule."
- **If yes:** the preview comes at once, when the activity, day and time are all there. If one is missing, the bot asks for it.
- **If no:** the button stays, and is added for "remind me".
- **Recommended: yes**, for can, could, would and will *you*. The preview already asks the same question.
- **The cost of no:** one more tap each time. It is not safer.
- "Should I …?" and "Can I …?" stay questions and never give a preview.

### 3. What if the time has no AM or PM?

- **Examples:** "Schedule yoga tomorrow at 6". "Yoga tomorrow at 6". A change: "Schedule yoga tomorrow at 7 AM", then "make it 8 instead".
- **Today:** the first asks "Is that 6 AM or 6 PM?" with two buttons. The second and the change get the general reply.
- **If the bot always asks:** the same two buttons for every form, also in Hindi and Hinglish.
- **If the bot guesses** (for example 7 to 11 is morning, 1 to 6 is evening): "yoga at 6" becomes 6 PM. That is often wrong.
- **Recommended: ask for a new schedule. For a change, take the nearer time if it is at most two hours away, otherwise ask.** A wrong half of the day
  is easy to miss in a preview.
- **The earlier text was wrong here.** It kept the old half of the day. Then 11 AM and "make it 1" would become 1 AM. With the new rule it is 1 PM,
  7 AM and "make it 8" is 8 AM, and 5 PM and "make it 11" asks.
- **The cost of guessing:** no tap, but some reminders twelve hours wrong.

### 4. What if one message holds two or three schedules?

- **Examples:** "Schedule yoga tomorrow at 6 AM and tea at 7 AM". "Kal 7 baje subah walk aur shaam 6 baje gym schedule karo".
- **Today:** the first gets "Please clarify the extra scheduling details." The second gets the general reply. Nothing is drafted.
- **Choice A, a list first:** "I found 2: yoga, Sat 6 AM · tea, Sat 7 AM", with one button for each. Each button opens its normal preview.
- **Choice B, all previews at once:** two or three previews from one message.
- **Choice C, refuse clearly:** "Please send one schedule at a time."
- **Recommended: A, up to three.** The database allows one preview per message, and a button press counts as its own message, so A needs no database change.
- **The earlier text was wrong here.** It recommended B without saying that B needs a database migration.
- **The cost of the others:** B saves one tap per item but needs the migration. C is the least work, but you type everything again.
- If an item is unclear, the list says which one and asks about it. "ya" or "or" between two activities is a question, not two items.

### 5. Should a language model help?

- **Example:** "Set aside an hour for reading on Saturday after lunch".
- **Today:** no model is used. The general reply.
- **No model:** the M4 parser learns "set aside" and asks "What time?", because "after lunch" is not a time.
- **A local model:** it may suggest 2 PM. It takes 1 to 5 seconds and most of the free memory. The one tested earlier understood 3 of 10 requests.
- **Your subscription or a paid service:** your sentence leaves the laptop. Paid use is already excluded by your standing decision.
- **Recommended: none.** Most failures are missing words or missing memory, and ordinary code fixes those. After WP5 we look at what still fails and ask you
  only if a local model could help.
- **The cost of choosing one now:** more work, slower replies, and guesses that you must check.

### 6. Festivals: when, and which first?

- **Examples:** "When is Diwali in 2027?". "Remind me 2 days before Diwali at 9 AM".
- **Today:** both get "Lunar and festival scheduling is withheld in the personal beta." This is misleading: ordinary tithi schedules do work.
  Only `/observance janmashtami 2025` and `2026` give festival dates. "Schedule Diwali dinner on 2027-10-29 at 7 PM" works, because you give the date.
- **Choice A, a small table of published dates:** the bot answers both examples for the years in the table. For other years it says it has no date.
- **Choice B, calculated dates:** any year, but each festival needs a written rule and at least ten past years to check against.
- **Choice C, not in M4:** only the misleading reply is corrected.
- **Recommended: A, as a small package after WP2 that does not delay the M4 release.** First Diwali, Janmashtami, Ram Navami, Maha Shivaratri and Ganesh
  Chaturthi. Where traditions differ, both dates are shown and you choose.
- **Section 5 looks too heavy here.** It plans B. For one person, five festivals mean about five dates to check each year. The repository already has
  published dates for all five in 2027 except Diwali, and for Janmashtami only the Smarta date.
- **The cost of the others:** A needs new dates once a year. B is the largest package in M4. C means you look up each date yourself.

### 7. Must every later change of `recurring_intent.py` have its own approval record?

- **Example:** "Schedule yoga two days after tomorrow at 6 AM".
- **Today:** the candidate still previews the wrong day, Sat, 12 Dec, with the title "yoga two days after".
  You have approved the correction (PR #59). It comes with one new record in the M3 release and then the bot refuses this sentence.
- **What is left to decide:** M4 changes this file again, in WP1 and WP2. It also changes `beta_preview.py` and `tests/test_beta_cycle1.py`, which have the same lock.
- **If a record each time:** each change needs new checksums in three places and your approval. Without them the tests fail.
- **If the lock is dropped:** these files change like all other code: tests, the corpus and a review.
- **Recommended: drop the lock for these three files after the M3 release.** It proves which bytes you approved for M2, not that the parser is right; it kept
  a known wrong-day error open.
- **The cost of keeping it:** at least two extra approvals in M4. The lock on the database files and on all other files stays in both cases.
