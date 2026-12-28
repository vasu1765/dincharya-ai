# What is still open for one owner, part A: Dincharya and Adhyayan

**Analysis, 28 December 2026,** at `5de2867` (Milestone 5 candidate). It decides nothing and changes no code. "Open" means checked in the code, not copied from a list.

**How checked:** reading the code, and about 160 example sentences through the real message handler with a stand-in database (`scripts/corpus-report.py`).
No Docker, no real database, no look at the installed system. M4 and M5 are candidates: "done" means in this code, not used by the owner yet.

**Language corpus now:** 425 of 427, first review 651 of 657, second review 399 of 430, learning 215 of 215. Nothing wrong or unsafe. 39 cases still get a question.
The free sentences of this check did find wrong previews outside the corpus (item 6).

## 1. Still useful, by daily value

Size: S up to a day, M a few days, L more. DB = a database change.

| # | What the owner would notice | Why | Size | DB | Depends on | Source |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | One message without an answer from Telegram no longer switches the bot off | A reminder, or an ordinary reply, whose result is unknown (4-second limit) ends all operation. `enable` and `renew` then refuse (for a reminder, `upgrade` too). I found no owner command that clears it | M | yes | Decision 1 | BL-11, M5-COMPANION §3 |
| 2 | After the laptop wakes: "You missed: Medicine 8:00, Call Ravi 9:30" | Reminders more than 5 minutes late are cancelled without a word. `/status` does not count them | M | yes | Decision 2 | M2-DEFERRED "Laptop asleep", M2-EXIT |
| 3 | A message sent while the bot was off gets "I was off, please send it again" | Messages older than 60 seconds are dropped in silence (`daily_live.dispatch`) | S | no | none | M2-DEFERRED "Laptop asleep" |
| 4 | A copy of the encrypted backup outside the laptop | By the documents, every backup and the recovery passphrase are on the one laptop. `daily-drive-upload.py` exists, but nothing runs it | S | no | Decision 3 | D25, DAILY_RELEASE |
| 5 | A Telegram message for every stop, not only failed maintenance | Other stops show only a Windows message, so silence looks like "no reminders" | S | no | none | M5-HEALTH limits |
| 6 | "Schedule yoga for 10 days every day at 6 AM" ends after 10 days | Today: title "yoga for 10 days", no end. Without "Schedule", or with the days at the end, it is right. "Every Tuesday in January to call Ravi": title "January to call Ravi", no end. The preview shows it, but it is easy to miss | S | no | none | M5_PLAN P6 |
| 7 | More everyday sentences understood | Of the 39: "Ravi ke saath wali meeting cancel", "शाम की सैर सात बजे कर दो", "dentist ... Thursday" in Hindi, "What do I have tomorrow and when is Diwali?", "I finished A and B". About 15 are worth it; the rest ask rightly | M | no | real use | M5_PLAN P6; R2-082, 088, 108, 109, 115, 141, 209 |
| 8 | After Confirm, a repeating schedule still shows its reminders | Confirm replaces the preview, and only one-time schedules keep the line | S | perhaps | none | UX-08 |
| 9 | "When is sunrise tomorrow?" is simply answered | The reply begins "I don't have sunrise times yet" and then shows them (`questions.unanswered`) | S | no | none | PAN-13 |
| 10 | Change the time or reminders of a lunar schedule | Today: cancel it and make it again (`daily_choices.py`) | M | yes | none | M2-DEFERRED limitations |
| 11 | "I studied Vectors yesterday, 40 min" | A report always counts for today, so its revision date is a day late | S | no | none | M3 specification J4 |
| 12 | See the saved references of a topic | `/resource` saves them, but only `/explain` shows them, and that has text for a few invented topics only | S | no | none | M3 specification J2, J9 |
| 13 | `/quiz` with the owner's own questions and answers | `/quiz` and `/explain` say "not available" for every real topic. Own cards need no model | M | yes | Decision 4 | BL-34, D32, COMMERCIAL "flashcards" |
| 14 | "What did I have yesterday?" and which reminders came | Past days are refused; "What did I do on Monday?" shows the coming Monday | M | yes | after 2 | M5_PLAN question 3 |
| 15 | A study plan with two times: Mon 7 PM, Sat 10 AM | One plan per goal, one time per plan | M | yes | none | M3 decision A-1 |
| 16 | "This Ekadashi has no certain date" before the day | Withheld dates give no reminder. For 2028 this includes two Ekadashis (5 April, 13 November) | M | yes | none | CALENDAR-REFRESH |
| 17 | More festivals, and "Which festivals are coming?" | The table has seven. Holi, Navratri, Karva Chauth, Dhanteras are refused; there is no list by date | S | no | Decision 5 | M4-RELEASE limits, BL-28 (dates only) |
| 18 | Lunar schedules with an end, an exception, or "one day before" as the event | Refused with a clear reason. "1 day before" as a reminder works | M | yes | 10 | M4-festival-07, M2-DEFERRED no. 6 |
| 19 | "What is Ekadashi?", Nakshatra, Pradosh Kaal | Only general lunar words are explained; the other two need a checked calculation | M | no | none | PAN-08, UAT-PAN-L-021 |
| 20 | Lunar titles as typed: "Yoga", not "yoga"; "Truth or Dare" accepted | `lunar_natural.py` lowers all text; quotes do not help there. Ordinary schedules are right | S | no | none | M2-DEFERRED no. 4, TD-03 |
| 21 | "Send me the morning message at 7" works | Only `/settings set morning_message 7:00 AM` does. The other settings can be changed in words | S | no | M5 installed | PREF-02 |
| 22 | Lunar dates for 2028 | Dates end on 31 December 2027. All is prepared; the owner must approve and publish by 2 November 2027 | S | no | none | BL-15, PAN-10 |
| 23 | Old backups are removed | Nothing is deleted. `daily-retention.py` only prints names | S | no | 4 | M2-EXIT |
| 24 | Replies in Hindi | The language setting changes only settings and confirmation buttons. Requests work in all three languages | L | no | none | BL-21, TD-06 |
| 25 | The bot still hears you after a week without use | Telegram may restart its message numbers; lower numbers stop the bot. Not seen yet; M5 use makes an idle week rare | S | perhaps | none | BL-18 |

**Suggested order:** 1 to 5 as one small reliability release; then 6, 8, 9, 11, 12, 20, 21 together, because none needs the database (check 8); then the rest by real use.

### Waits only for the owner, no work

- M3: confirm the two original goal messages (M3-RELEASE step 4). M4 and M5: install and try them. M4 step 11 also covers the Ekadashi check (PAN-15, BL-13).
- OPS-06: the first real end of an approval, 1 February 2027. OPS-03: maintenance at exactly 03:30; on 28 December it ran at 05:43 because the laptop slept.

### Done, although a list still calls it open

| Item | Where |
| --- | --- |
| NLP-01, 02, 04, 05, 07 (reading ordinary sentences) and BL-20, BL-22 | `intents.py`, `plain_text.py`, `read_fields.py`, `conversation.py`; the corpus results above |
| REM-06 reminders changed in words | `find_schedule.py`: "Change Yoga reminder to 30 minutes before" |
| PREF-02, except item 21 | `questions.py`: "Set my default duration to 45 minutes" |
| UX-03 plain replies, mostly | Questions name the word that was not read. "I can't help with that" with one fixed example is still the reply to about a third of the 39 cases (item 7) |
| Two or three requests in one message; kal and parso; "Can you ..." | `several.py`, `read_fields.py` |
| Festival dates and "2 days before Diwali" | `daily_observance.py`, 2026 to 2028 |
| Diwali puja every year on a fixed date | Works with the title in quotes; decided in D28 |
| Lunar schedules that ended in silence (part of PAN-10) | `lunar_continuity.py`, `e0039_01` |
| Cancel a paused schedule or plan; skip one date | `e0039_00`, `e0039_02`, `e0039_03` |
| TD-04 declined words in a title | "Schedule call off the bet tomorrow at 5 PM" |
| BL-14, BL-16, BL-17, BL-19 | As the backlog says |
| M5 P1 to P5 | `daily_notice.py`, `e0040_00`, `personal-operate.py`, `personal-export.py`, `refresh-lunar-calendar.py` |

## 2. No longer needed

| Item | Reason |
| --- | --- |
| COMMERCIAL M5: tenants, quotas, consent, threat review | One user for good (D26) |
| COMMERCIAL M6 and M10: beta, onboarding of others, prices, support | One user (D26) |
| BL-24, PREF-04 guided first setup | The one user is set up; `/settings` explains itself |
| BL-26, TD-07 second calendar check in SQL | Extra protection without a practical case (D26) |
| BL-27, TD-08 automatic repair of a broken publication | Happens once a year with help present; the tool stops and says why |
| BL-28 fasting rules, Mahadvadashi, Parana, Kshaya | Large, no request; the bot says to follow your own calendar |
| BL-30, BL-31, BL-32 old M2 evidence texts and test journeys | M2 is accepted. One banner is enough (section 3). `/abort` is now covered by the language suite |
| BL-33 one lost expiry warning | Accepted (D32) |
| BL-34 model for unread sentences, explanations and assessments | Deferred until better hardware or a cloud decision (D32) |
| Quizzes and explanations from a model, uploaded documents, assessment | Need a model (D32). Item 13 is the version without one |
| Exam preparation, certification paths, voice, collaboration | For a product; ordinary goals and topics cover one owner |
| A-6 study sessions on lunar dates | No request; an ordinary lunar schedule does it |
| WhatsApp design (D25), n8n workflows, 2B source adoption, HYBRID agents | The bot runs without them; HYBRID is parked |
| Places other than Delhi | Not requested; needs new checked calendars |

## 3. Contradictions between documents to correct

1. **AGENTS, ROADMAP and COMMERCIAL_MVP_ROADMAP** call the commercial roadmap "current" or "controlling". D26 and M5_PLAN contradict its M5, M6 and M10. Mark it as history.
2. **Backlog BL-24, BL-26, BL-27** still name "M5 trust" or "M6". The M5 candidate is the daily companion instead.
3. **M2-DEFERRED-RECONCILIATION** says the installed release is `902282c`, "Partly 9, Not done 3", festivals refused, and that lunar rules end quietly. True on 27 December, not for M4.
4. **M2-REQUIREMENTS-RECONCILIATION** still counts 24 deferred. By the code only parts of UX-03, UX-08, PAN-08, PREF-02, PAN-10 and NLP-05 (reply language) are left, and PREF-04 is dropped.
5. **M3-ADHYAYAN-ASSIGNMENTS** says "not installed" and "a paused plan must be resumed before it can be cancelled". It was installed on 27 December, and M4 cancels a paused plan.
6. **AGENTS, ACTIVE_TASKS, AGENT_CONTEXT** say `ad4bb3f` is approved; M3-RELEASE says installed on 28 December. HANDOFF and ROADMAP are older still: M3 "assigned".
7. **M2-EXIT and `status`** say "solve the cause, then run enable". For an unknown delivery no procedure exists (item 1).
8. **D25** makes off-device backups mandatory for unattended operation. The bot runs unattended without one (item 4).
9. **M4 specification 3.6** says replies stay in the language of the settings. They are English (item 24).
10. **M5_PLAN** says "not assigned" while M5-RELEASE is a finished candidate. The owner's choice of option A is not recorded in DECISIONS.
11. **M2_REMAINING_GATES** and COMMERCIAL still say M2 is "engineering complete" with personal acceptance pending (BL-31).

## 4. Owner decisions

| # | Question | Recommendation |
| --- | --- | --- |
| 1 | After a message with an unknown result: stop everything (today), or go on? This changes BL-11 (D28) | **Go on.** Never send that one again, and say "This may not have arrived: Yoga 6:00 AM" |
| 2 | Late reminders after the laptop slept: only list them, or also send them late? And later a small machine that is always on? | **One list after waking,** no late sending. Decide about a machine after a month of seeing how much is missed |
| 3 | Where may the encrypted backup be copied? | **Your own Google Drive folder,** once a night, since the script exists. Keep the recovery passphrase on paper too |
| 4 | `/quiz` and `/explain` without a model | **Own question cards** in a later release. Until then take both out of the help text |
| 5 | Which festivals matter to you? | Name them once. **Holi with both dates shown,** and Navratri, Karva Chauth, Dhanteras if two sources agree |

## 5. Gaps that no list mentions (my own suggestions)

| | Suggestion | Today | Size | DB |
| --- | --- | --- | --- | --- |
| G1 | **Things without a date.** "Buy milk" goes on a short list, shown in the morning message, with Done | "I can't help with that" | M | yes |
| G2 | **Pause with an end.** "Pause yoga until Monday" starts again by itself | It pauses, and says you must resume it yourself. Easy to forget | M | yes |
| G3 | **Long notice.** "Passport expires on 20 March 2027, remind me 1 month before" | Reminders reach back 7 days at most; "1 month before" is not read | S to M | yes |
| G4 | **At sunrise or sunset.** "Light the diya at sunset every day" | Asks for a clock time; the bot already calculates sunset for Delhi | M | yes |
| G5 | **Several times a day.** "Drink water every 2 hours from 9 to 7" | Refused; up to three fixed times work, each with its own Confirm | M | yes |
