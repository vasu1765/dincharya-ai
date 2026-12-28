# Personal requirements B: Arogya, Atma-Chintan, Vittiya

**Status: analysis for a decision, 28 December 2026. Nothing here is assigned or built.** Based on the Milestone 5 candidate `5de2867`, which is not yet approved
for installation. "Today" below means that candidate. Limits that apply to everything: one user and the simplest working solution (D26), no language model (D32).

Marks: **[R]** is written in the repository. **[S]** is my suggestion. **[T]** I tried: the sentence went through the real message handler with
invented data (`World` in `scripts/corpus-report.py`; no database, no network).

## 1. What the repository already says [R]

| Part | Statement | Source |
| --- | --- | --- |
| All | Order after Milestone 2: Adhyayan, Arogya, Atma-Chintan, Vittiya | `docs/ROADMAP.md:314`, `docs/DECISIONS.md:127-129`, `docs/INTEGRATED_PERSONAL_BETA.md:118-119` |
| All | Optional; "part of the personal vision" (M7 to M9); the order is planning and the owner can change it | `docs/COMMERCIAL_MVP_ROADMAP.md:21-26` |
| All | One new part per milestone, on the existing approval and gateway | `docs/ROADMAP.md:55-58` |
| All | No passive tracking; no personal routines fixed in the code; settings list the enabled parts | `docs/COMMERCIAL_MVP_ROADMAP.md:33-34`, `docs/M5_PLAN.md:42` |
| All | Telegram bot messages are not end-to-end encrypted; sensitive content "needs separate channel/processing review" | `docs/COMMERCIAL_MVP_ROADMAP.md:34` |
| All | Later setting groups "wellness, accountability, invoice settings"; no health profiling; no free personal text in the settings history | `docs/M2_PREFERENCES_DESIGN.md:24` |
| Arogya | "Optional wellness, yoga, nutrition; separate health safety/privacy scope" | `docs/COMMERCIAL_MVP_ROADMAP.md:21` |
| Arogya | First version: "Reviewed wellness routines and opt-in reminders". Separate routine requests from requests for diagnosis or treatment | `docs/ROADMAP.md:63` |
| Arogya | "Wellness routines and simple logs. Most of it can already be done with ordinary schedules", size M, after the daily companion | `docs/M5_PLAN.md:13,16` |
| Atma-Chintan | "Optional explicit private reflection and accountability; no passive tracking" | `docs/COMMERCIAL_MVP_ROADMAP.md:22` |
| Atma-Chintan | First version: "Explicit private reflection prompts and bounded, opt-in records" | `docs/ROADMAP.md:64` |
| Vittiya | "Optional owner-reviewed invoices and financial administration; separate financial privacy and approval scope" | `docs/COMMERCIAL_MVP_ROADMAP.md:23` |
| Vittiya | First version: "Owner-entered budgets and reviewed review-reminder templates". Investment requests are unsupported | `docs/ROADMAP.md:65` |

**Only in Git history or on an unmerged branch,** so weaker than the table above:

- First roadmap, 12 November (`62e96e6:docs/ROADMAP.md:20-23`): Arogya is fitness and nutrition, Atma-Chintan "accountability/reflection", Vittiya "recurring
  invoices and approvals".
- 4 December (`a86503a:docs/M2_DIRECTOR_BASELINE.md:22`): introduce one at a time. "Vittiya prepares drafts for the single issuer and requires approval before finalizing or sending."
- 11 December (`6bfc7b3:docs/product/ROADMAP.md:11`): the owner puts core features of the parts before language intelligence; look at a separate screen
  (frontend) again after Adhyayan and core Arogya.

**Two gaps in the record.** Vittiya is described in two ways: invoices (November, M9) and budgets (`ROADMAP.md:65`). Ordinary bills are named nowhere; they are
my suggestion. The limits in the assignment for this document (no medicine dosing advice, no bank access, no payments) are not in the repository yet either.

## 2. What ordinary schedules already cover, so needs no new part

| Wish | Today | |
| --- | --- | --- |
| Yoga or walk each day, with a length | "Remind me to do yoga every day at 6 AM for 30 minutes" · "Roz subah 6 baje yoga yaad dilana" | [T] |
| Yoga on Ekadashi | "Schedule Yoga every Shukla Ekadashi at 6 AM"; it asks once about later dates | [T] |
| Medicine the owner names | "Remind me to take medicine at 9 AM and 9 PM every day" (two previews) · "roz raat 9 baje dawai yaad dilana" | [T] |
| Water at fixed times | "… every day at 11 AM, 2 PM and 5 PM". "Every 2 hours" is **not** understood | [T] |
| Time to reflect | "Remind me to reflect every day at 9:30 PM" | [T] |
| Monthly bill or invoice day | "Remind me about the electricity bill every month on the 5th at 10 AM, 2 days before" · "Har mahine 5 tarikh ko subah 10 baje bijli ka bill yaad dilana" | [T] |
| Yearly renewal, weekly money review | "Schedule Insurance renewal every year on 03-15 at 10 AM; 7 days before, 1 day before" · "Remind me to review expenses every Sunday at 7 PM" | [T] |

Skipping one day, moving, pausing, Later and Done, `/today`, `/week`, the morning message and the export work for all of these.

- **Trap:** "Schedule Yoga every day at 6 AM" makes a calendar entry with *no* reminder, so no message and no Done button. Say "Remind me", add "; at start", or set
  `reminder_offsets`. [T]
- **What is really missing:** (1) no report of what was done, (2) no amounts or notes: a title of 80 characters is the only text, (3) no "still open" after the day has passed,
  (4) no changing question or prompt. "Did yoga for 30 minutes", "Paid electricity bill 1240" and "How often did I do yoga this week?" all get the general help reply. [T]
- **A useful find:** Done on an ordinary reminder is already stored with its time and its reminder (`beta.daily_notice`, `closed='done'`, `pressed_at`, `slot`, in
  `e0040_00_daily_companion.sql`). Nothing shows or exports it. `docs/M5_PLAN.md:38` recommends that Done keeps no history, so using it needs the owner's yes (question 1).

## 3. Common base [S]

- **Reuse:** `daily_live.py` (routing), `local_intent.py` and `plain_text.py` (reading), `telegram_ui.py` (buttons, `fit`), `daily_notice.py` (Done, morning message), `preference_review.py`
  and `preferences.py` (`/settings`), `personal-export.py` (one `PARTS` entry per table), the nightly backup and the release and rehearsal tools. The model to copy is `dincharya/adhyayan/`, much smaller.
- **Each part is off until switched on.** The database accepts only `[]` or `["adhyayan"]` in `enabled_domains` (`e0040`, `valid_preferences`; also `DOMAINS` in `preferences.py`), so the first part must widen it.
- **Not in the journal,** as learning data (D29): these records can never cause a reminder. Every reminder stays an ordinary confirmed schedule.
- **Records are saved at once, with an Undo button,** instead of preview and Confirm. Schedules, routines, bills and settings keep the preview. This differs from learning (question 2).
- **Order of reading:** a record is taken only if the *whole* sentence fits and the name is known. "Paid leave tomorrow at 10 AM" must stay a calendar entry [T]. With learning on, "Yoga ho gaya 30
  minute" is claimed by learning today ("I can't find a topic called Yoga") [T]; a routine with that name must win, and a name that is both must be asked.
- **Every part needs** one migration, read access for `personal_backup`, export entries, an upgrade rehearsal, and rollback together with the database snapshot.
- **Sizes** (my estimates, tests included): S up to about 400 lines, M 400 to 1,000, L more. For comparison, the M5 companion was planned at about 700.

## 4. Arogya: wellness, yoga, nutrition

**Purpose:** see whether the routines I chose really happen, without having a doctor or a coach in the bot.

**An ordinary week** [S]

| You | Bot |
| --- | --- |
| "Track yoga, 5 times a week" · "Yoga track karo, hafte mein 5 baar" | Preview: "Routine: Yoga · goal 5 a week · counts Done on: do yoga, every day 6:00 AM." Confirm / Reject |
| Press **Done** on the 6:00 AM reminder | "Done." as today; it now counts |
| "Did yoga for 40 minutes" · "Yoga ho gaya 40 minute" | "Saved: Yoga · today · 40 min." Undo |
| "Lunch: dal, roti, salad" | "Saved: Lunch · today · dal, roti, salad." Undo. No calories and no judgement |
| "How often did I do yoga this week?" · "Is hafte kitni baar yoga kiya?" or `/arogya` | "Yoga: 4 of 5 this week · 2 h 10 min reported. Not marked: Tue, Thu." |
| "Sir dard hai, kya loon?" | "I can't give health or medicine advice. Please ask a doctor or pharmacist. I can remind you of something you decide." |

**Smallest useful version:** routines linked to a schedule, the Done count, one typed record ("did … minutes"), `/arogya` for this week and last week, and one line in the morning message.
**Second step:** meal notes, a list of poses or steps in the owner's own words shown by `/arogya yoga`, and water or sleep as a number. Not planned: calories, food tables, photos, wearables.

**New**
- Module `dincharya/arogya.py`. It changes no reminder and no worker code.
- `arogya.routine`: name, weekly goal, state, linked schedule. The link is to the schedule and follows a replacement as `adhyayan.goal_of` does. The title is not enough: "Remind me to do yoga" is saved as "do yoga" [T].
- `arogya.log`: routine, day, minutes, note (200 characters), typed time, removed time.
- Done presses are read from `beta.daily_notice`, one per date, never copied. A press and a typed record for the same date count once.

**Limits**
- No diagnosis, treatment, dose, interaction or diet advice, and no "you should". The refusal is a fixed text for a short word list in English, Hindi and Hinglish. The list will miss some sentences; those get
  the general help reply, which is also not advice.
- A medicine reminder is an ordinary reminder with the owner's own words. The bot never suggests, checks or changes a dose. After a missed one it says only "not marked", never "take it now".
- "Not marked" never means "not done": a missing press proves nothing, and nothing is guessed from silence.

**Size:** S for the smallest version, M with the second step.
**Done when:** the week's count equals the Done presses plus typed records in the database; two reminders of one date count once; a replaced schedule keeps its history; a skipped date is not
"not marked"; Undo removes the record from the count; all advice sentences in the test list are refused; with the part off, all existing replies are unchanged; the records are in the export and in a restored backup.

## 5. Atma-Chintan: private reflection

**Purpose:** a quiet daily moment with a question I chose, and an honest weekly look at my own intentions.

**Should the text go through Telegram? Recommended: no.** [S]
- What is sent to a bot is readable by Telegram and stays in the chat on every device. Deleting it in the bot's database does not delete it there.
- It would also be in every backup until that backup is removed, and in clear text in the export folder. The relay is set to keep no messages (`ops/daily-relay-executions.env`), but that solves only one step.
- The bot refuses messages with line breaks or more than 1,000 characters, and sentences over 400 (`daily_live.py:256,513`). It is a poor place to write.
- So: the bot asks and counts; the owner writes on paper or in a local file. The bot stores the date, the question and the button pressed, and no free text.

**An ordinary week** [S]

| You | Bot |
| --- | --- |
| "Ask me every day at 9:30 PM" · "Roz raat 9:30 baje poochna" (after `/chintan`) | Preview with the time and your questions. Confirm / Reject |
| (9:30 PM) | "What went well today? Write it in your notebook." **Written** · **Not today** |
| "Add question: Where was I impatient?" · "Sawal jodo: aaj kis baat par gussa aaya?" | Preview, then "Added. 4 questions, asked in turn." |
| "Intention this week: no phone after 10 PM" · "Is hafte ka sankalp: raat 10 ke baad phone nahi" | Preview, then "I ask you on Sunday." |
| (Sunday) | "No phone after 10 PM: kept?" **Yes** · **Partly** · **No** |
| `/chintan` · "Is hafte chintan kitni baar?" | "Written on 5 of 7 days. Intention: partly kept." |

**Smallest useful version:** the owner's own list of questions asked in turn, the two buttons, and `/chintan`. The weekly intention is the second step.
The questions and intentions do pass through Telegram, so `/chintan` says once: "Write nothing here that Telegram must not see."

**New**
- Module `dincharya/chintan.py` and a setting `reflection_time`, off by default.
- `chintan.question` (text up to 200 characters, position, state) and `chintan.day` (day, question, answer `written` or `not today`); later `chintan.intention`.
- One new `kind` in `beta.daily_notice` for the evening question. It reuses the rule "never sent twice, and an unknown outcome is not repeated". `UNIQUE(epoch,day)` must then become unique per kind.

**Limits:** no reading, scoring or summary of feelings; no streaks and no reproach after a missed day; no question the owner did not write (a starter list may be offered in the preview); no answer means nothing is recorded; not a help in a
crisis, and the help text says so.

**Size:** S, or M with intentions. **Done when:** one question a day and never two, also after a restart; the questions rotate in order; a pressed button counts once; `off` stops it at once; a test shows that an ordinary message is never stored; the
export has dates and buttons.

**Honest view:** "Remind me to reflect every day at 9:30 PM" already gives most of this today. New are only the changing question and the weekly count.

## 6. Vittiya: personal finance administration

**Purpose:** know which bills are paid, which are open, and what they cost, without the bot touching any money.

**An ordinary week** [S]

| You | Bot |
| --- | --- |
| "Track the electricity bill" · "Bijli ka bill track karo" | Preview: "Bill: Electricity · due every month on the 5th (from your schedule)." Confirm / Reject |
| "Paid electricity bill 1240" · "Bijli ka bill bhar diya 1240" | "Saved: Electricity · due 5 Jan · paid today · ₹1,240." Undo |
| `/bills` · "Kaunse bill baaki hain?" | "Open: Internet, due 8 Jan · Rent, was due 1 Jan. Paid this month: 1 · ₹1,240." |
| (morning message) | "Bills: Rent open since 1 Jan · Internet due tomorrow" |
| "How much was electricity this year?" · "Is saal bijli ka kitna bill aaya?" | "Electricity 2027: 3 paid · ₹3,910 · lowest ₹1,240, highest ₹1,390." |
| "Send 500 to Asha" · "Should I buy gold?" | "I can remind you, but not pay." (it offers the reminder already today [T]) · "I give no investment advice." |

**Smallest useful version:** bills linked to an existing schedule, paid with an amount, open bills in `/bills` and in the morning message, and a yearly total per bill.
**Second step, choose one (question 5):** *invoices* as a register (number, client label, amount, to prepare / sent by me / paid), where the owner writes and sends the invoice; or *monthly budgets* with "Spent 450 on groceries" · "Kirana par 450 kharch
kiye". Budgets work only if nearly every expense is typed, so I would not start with them, although `ROADMAP.md:65` names them first.

**New**
- Module `dincharya/vittiya.py`, with one strict amount reader: ₹, Rs, commas and two decimals; no "1.2k" and no guess when a sentence has two numbers.
- `vittiya.bill` (name, linked schedule, state) and `vittiya.payment` (bill, due date, paid day, amount in paise, note, removed time). One payment per due date; part payments wait until needed.
- Done on a bill reminder does not mean paid. The bot says so once and offers "Paid …".

**Limits:** no bank, card, UPI or e-mail access; no reading of SMS; no payment, transfer or payment link; no investment, tax or loan advice; no exchange rates. Text with a long number (12 digits or more) is refused, so that no card or account number is
stored. Totals are the owner's own entries, not accounts for a tax office.

**Size:** M for bills; another M for invoices as a register or for budgets; L if the bot should write and send invoices.
**Done when:** each due date is open or paid, never both; an open bill stays visible after its date until it is paid or skipped; totals equal the sum of the exported rows to the paisa; "Paid leave tomorrow at 10 AM" is still a calendar entry; a wrong amount can be undone; moving or
replacing the schedule loses no payment; payment, bank and investment requests are refused in all test sentences.

## 7. Recommended order [S]

0. **First nothing new.** Install Milestone 5 when approved and use ordinary reminders for yoga, bills and reflection for about four weeks. What still annoys you then is the real requirement.
1. **Arogya, smallest version (S).** The Done presses already exist, it changes no reminder, and it builds the common base: switches, records with Undo, export. All earlier records also name it first.
2. **Vittiya, bills (M).** It gives the most that schedules cannot do: "still open" and amounts. It comes second because wrong amounts are worse than a wrong yoga count, so the base should be proven.
3. **Atma-Chintan (S).** It adds the least to an ordinary reminder, and it depends on a private decision about Telegram.

This swaps the last two compared with `ROADMAP.md:314`. If unpaid bills are a real problem now, start with Vittiya; the base then moves there and Arogya becomes smaller. Build one part at a time and use it for two weeks before the next. If the four weeks show no
need for a part, do not build it; all three are optional.

## 8. Questions only the owner can answer

1. **May Done on a reminder count as "did it" for the routines you choose?** Recommended: yes, only for those; for all others Done still only closes the message.
2. **May small records be saved at once with Undo, instead of preview and Confirm?** Recommended: yes for records, no for schedules, bills and settings.
3. **Where do you write your reflections?** Recommended: outside Telegram; the bot stores only the date and the button.
4. **Which health facts may be stored at all?** Recommended: routines, minutes and meal notes; no weight, illness, medicine history or test results for now.
5. **What is Vittiya for you: bills, invoices you issue, or budgets?** Recommended: bills first, then invoices as a register if you issue any; no budgets.
6. **The order: Arogya, Vittiya, Atma-Chintan?** Recommended: yes, after about four weeks with Milestone 5.
