# M11: design of the Android app

Look: [screens.html](screens.html), one file, opens in any browser. This page says what it means and what M12 to M17 add.
M11 reads only. The app shows what the database already knows through the same functions as Telegram, and nothing else.

## 1. Decisions

| Question | Decision | Why |
| --- | --- | --- |
| Bottom bar (owner) | **Today, Calendar, Assistant, Areas, Settings.** Full: a later feature goes inside one of them | Decided 1 January 2027 |
| Schedules | One line **"All schedules"** under the Day, Week, Month switch, at the same place in all three views | A fourth part of the switch gives 82 dp each on a 360 dp phone: too narrow from about 130 % text. A line of its own fits at 200 % |
| The five parts | The calendar part (Dincharya) is the app itself. Learning, Routines, Bills and Reflection are in **Areas**, and each has a line on Today | One tap from Today, two from anywhere else |
| Assistant | The bot's present parser with the app as its screen. No language model before M18, and it does not look like one | One set of rules for both channels |
| Connection | The cloud icon at the top right of Today opens the connection part of Settings | The state is always in view |
| Dynamic colour | **Off** | Each part has a fixed colour, and contrast is checked once for fixed values |
| Light and dark | Follows the phone; Settings can fix light or dark | Wish of the owner |
| Recognisable idea | The day as an almanac shows it: the moon of the Tithi beside each date, and sunrise and sunset as real lines in the list, with a night colour before and after | It is information, not decoration. Everything else stays plain |
| Changes in M11 | A screen has no button that does nothing. One sentence names the Telegram command, and only where the owner would look for a button | M12 to M16 replace that sentence by the real action |
| Tablet, landscape | Content at most 600 dp wide, centred | One phone is the target |

## 2. Navigation

```
Today ──────── event → Schedule · line of a part → that part · cloud icon → Settings, connection
Calendar ───── Day | Week | Month; a day in Week or Month → Day; event → Schedule
               All schedules → Schedule
Assistant ──── link in an answer → day, Schedule, part
Areas ──────── Learning → Goal · Routines → Routine · Bills · Reflection
Settings ───── Connect again · All details (status)
```

- The bar stays visible on detail screens. Each bar entry keeps its own place and scroll position. Back goes up, then to Today, then out of the app.
- Opening Areas again shows the last open part. Pressing Areas once more goes to its list.
- Pull down refreshes. The app also refreshes when it comes to the front and the data is older than 60 seconds.
- Widgets (M17) and notifications (M12) open these same screens, so each screen has a route.
- A screen opened from another entry (a schedule from Today) stays in that entry, and Back returns there.
- While the keyboard is open the bar is hidden.

| Entry | Routes |
| --- | --- |
| Today | `today` |
| Calendar | `calendar/day/{date}`, `calendar/week/{date}`, `calendar/month/{month}`, `calendar/schedules`, `schedule/{id}` |
| Assistant | `assistant`, `assistant?text={text}` (fills the field, sends nothing) |
| Areas | `areas`, `area/learning`, `area/learning/{goal}`, `area/routines`, `area/routines/{id}`, `area/bills`, `area/reflection` |
| Settings | `settings`, `settings/connection`, `settings/status` |

## 3. States that every screen has

| State | What is shown |
| --- | --- |
| Loading, nothing saved yet | The screen title and three grey lines, still (no shimmer), after 300 ms. After 5 s also "Still loading." |
| Loading with saved data | The saved data at once, and a thin progress line under the title |
| Empty | One sentence and one example that works in Telegram |
| Part off | Name of the part, "… are off", what it does, the command that turns it on, "Earlier … are kept". Its line on Today disappears. In Areas it stays, with "Off" |
| Offline | Saved data with the line **"Offline · as of 8:10 AM"**. From another day: "Offline · as of Wed, 3 Mar, 8:10 AM". "Now", "over", "tomorrow" and "was due" are recalculated with the phone's clock in IST |
| Offline, nothing saved for this view | "This was not saved on the phone. It needs the connection to the laptop." and **Try again** |
| Data of another day on Today | The saved agenda of the new day if there is one (Today saves seven days ahead); otherwise "No saved list for today." Never yesterday's list under today's date |
| Error from the laptop | "The laptop answered, but this could not be read." and **Try again**. Saved data stays visible |
| Laptop reached, bot stopped | Data is normal; on Today one line: "Reminders are stopped. See Settings." |
| Token wrong or missing | Full screen: "This phone is not connected to your laptop yet.", opens the connection screen |

One part that fails does not hide the others: its line on Today says "not available now".

## 4. Screens

### Today (home)
**Purpose:** what comes next today, and what needs attention, in one look.

| Shown | Data in plain words | Source today |
| --- | --- | --- |
| Date, weekday | Date in IST | phone clock |
| Moon and Tithi | Tithi at sunrise, the next Tithi and its time | `/panchang` |
| "2 earlier today" | Number of entries that are over; a press opens the list | agenda of today |
| Now, then the rest | Time, title, end or nothing, "next topic" for a study session | agenda, learning note |
| Sunset (and sunrise, if ahead) | Time, to the minute | `/panchang` |
| Learning | Topics due for revision | as in the morning message |
| Routines | Marked days and goal, this week (on Monday: last week) | as in the morning message |
| Bills | Open since …, due today or tomorrow. Nothing of that kind: "No bill is open." | as in the morning message |
| Reflection | "Question at 9:30 PM" | reflection status |

- **Above the list, only if there is something:** "2 reminders may not have arrived", "1 date on hold", "Approval ends on 4 Feb". Each opens `settings/status`.
- **Empty:** "No appointments today." The parts stay below.
- An entry without a length counts as over after its start. More than 15 entries: "More appointments exist."

### Calendar
**Purpose:** any date, with its appointments and its lunar day.

| View | Shown |
| --- | --- |
| Day | Tithi at sunrise, when the next begins, lunar month with the saved convention, place. Then the day's list: night, sunrise, entries, now (today only), sunset, night. Festival with its tradition and source. Length of each entry |
| Week | Seven days from Monday, as one list: weekday, date, small moon, then entries with time and title. "Nothing planned" on an empty day. Today is marked |
| Month | Grid from Monday: date, moon of the Tithi at sunrise, up to three dots for entries. Below: Ekadashi, Purnima, Amavasya and festivals of the month by name |

- **"All schedules"** stands under the switch in every view. It scrolls away with the content.
- **Arrows** change the day, week or month; swipe does the same. Pressing the title goes to today.
- **Uncertain Tithi:** no moon in the grid; in the day "Uncertain. The Tithi changes too close to sunrise to name one." Never an estimate. A Tithi at two sunrises is named once with both dates.
- **Festivals** only from the checked table. A month without one shows none; a year without a table says "No checked festival dates for 2029."
- **Past days:** the moon and Panchang always. Appointments too, as far back as they were kept.
- **Panchang not available:** the appointments stay, and "Tithi and sunrise are not available now." The list is then without sun lines and night colour.
- **Offline:** saved are the seven days ahead with entries, and this month and the next with moons.

### All schedules, and one schedule with its reminders
**Purpose:** everything that is planned, and the reminder detail. Opened from Calendar.
- **List:** title, repeat in words, next date, reminders. Grouped: "This week", "Later", "Paused" (title only; no more is stored in the present answer), "No date planned yet". Field on top filters by title.
- **One schedule:** repeat and time, length, next date, reminders ("15 min before, at start"), yesterday's result (sent, unconfirmed, missed, failed), skipped or moved dates ahead, the part it belongs to (routine, bill or goal) with its present count. Lunar schedules also: Tithi, Paksha, month convention, what happens when a Tithi falls on two days, last checked date, dates left out.
- **Empty:** "No schedules yet. In Telegram, send: Schedule Walk every day at 6:30 AM".
- **No longer there:** "This schedule was changed or cancelled." and the list.
- **Instead of buttons:** "To change, pause or cancel it, use /rules in Telegram."

### Areas
Four lines: icon, name, one fact as on Today, or "Off". Order fixed: Learning, Routines, Bills, Reflection.

### Learning (Adhyayan)
**Purpose:** where each goal stands and what is next.
- **List:** topics due for revision with "since". Per goal: title, "by 30 June 2027", topics done of all, minutes reported, next session or "plan paused" or "none planned", next topic.
- **Goal:** topics in order with "done", "in progress", "not started", "skipped", last quiz score, next revision; references (title, kind; a link opens the browser); latest reports with date, result, minutes.
- **Empty:** "No goals yet. In Telegram, send: /learn Linear algebra". **Off:** `/settings study on`.
- Saved question cards are not shown: no function lists them, and drawing one counts as use.

### Routines (Arogya)
**Purpose:** this week in days, without judgement.
- **Shown:** per routine the marked days of the goal, seven places Monday to Sunday (marked, not marked, planned, nothing planned), "Not marked: Wed", minutes reported, your own steps. Below: last week.
- "Not marked" says nothing about what happened. No streak, percentage, red or praise. More than the goal is shown as it is: "6 of 5 days".
- **Empty:** "No routines yet. In Telegram, send: Track yoga, 5 times a week". **Off:** `/settings arogya on`.

### Bills (Vittiya)
**Purpose:** what is open, what comes, what was paid.
- **Shown:** Open (name, due date, oldest first), Coming within 31 days, Paid in a year (name, number of payments, sum), change of year with an arrow. With "Show bill amounts" off, each amount is "₹ ••••"; a tap shows that one until the screen is left.
- No overall sum and no expected amount: neither exists. Single payments with their amounts are not listed, because no function returns them.
- One line: "Done on a reminder does not mean paid."
- **Empty:** "No bills yet. In Telegram, send: Track the electricity bill". Nothing open: "No bill is open." **Off:** `/settings vittiya on`.

### Reflection (Atma-Chintan)
**Purpose:** the time, the questions, two counts.
- **Shown:** time or "off", Written and Not today in the last seven days, the questions with numbers, the privacy sentence.
- No day by day record, no graph, no evaluation. The title and text are not shown in the preview of recent apps (`FLAG_SECURE` on this screen only).
- **Empty:** "No questions yet. In Telegram, send: /chintan add What went well today?" **Off:** questions stay visible, with "No question is asked. To start, send: /chintan time 9:30 PM".

### Assistant
**Purpose:** ask in one's own words instead of looking for the screen.

**Form.** The conversation runs from top to bottom, the field stands below it, above the bar. The question is on the bar colour at the right with its time. The answer is plain text on the ground at the left, without a name, picture or effect. The answer follows the question in one piece. After 300 ms a thin progress line stands under the title, after 10 s "No answer yet." and **Try again**; asking again is harmless, because it only reads.

| You ask about | Example | Link under the answer |
| --- | --- | --- |
| A day | "What do I have tomorrow?" | Open 5 March |
| Yesterday | "What did I have yesterday?" | Open 3 March |
| Panchang, a Tithi | "What is the Tithi today?", "When is the next Ekadashi?" | the day named |
| Festivals | "Which festivals are coming?" | the month of the first one |
| Schedules | "Show my schedules" | All schedules, or the one named |
| Routines | "How often did I do yoga this week?" | Routines |
| Bills | "Which bills are open?" | Bills |

- **Answer text** is the bot's own text, in the language the bot gives it. Everything around it (examples, hints, links, buttons) follows the saved language.
- **Wish to change something:** "I can't change anything from the app yet. Send this in Telegram:", the sentence exactly as typed, and **Copy**. Nothing is saved, not even a draft. This also covers reports ("did yoga 40 minutes"), payments, settings, `/recall` and `/quiz`, because all of them write.
- **The bot needs to know which one is meant** ("Kal"): the choices as buttons. Each sends the full question again.
- **Cannot help:** the bot's sentence "I can't help with that. I keep your calendar and answer Panchang questions.", then three examples. **Part off:** the sentence of section 3 with the command and Copy.
- **Long answer:** the first 12 lines, then "Show all 24 lines", which opens it in place. Nothing scrolls inside something else. A new answer is placed so that its question is at the top.
- **Empty:** one sentence and six examples. They only name parts that are on. A tap sends the example. After the first question they are behind "Examples" at the top right.
- **Offline:** the offline line; earlier answers stay readable with their time. The question stays in the field with "No connection to the laptop. Your question is still here." and **Try again**. It is never sent later by itself.
- **Send** appears when the field has text. Enter makes a new line; at most 1,000 characters, as many lines as needed up to six, then the field scrolls.
- **Kept:** nothing. The conversation is there until the app is closed; no question is stored on the phone or the laptop. Amounts in answers follow "Show bill amounts".

**How it grows.** One entry holds: id, time, question, and a list of blocks. M11 knows the blocks `Text`, `Link`, `CopyForTelegram`, `Choices`. An unknown block shows "Update the app to see this."

| Milestone | Addition |
| --- | --- |
| M12 preview | Block `Preview`: "Not saved yet", title, now and new, reminders, overlaps, **Don't save** and **Confirm**, "You can answer until 12:24 PM". It takes the place of `CopyForTelegram` |
| M12 rules | Only the two buttons decide; a typed "yes" does not. A newer preview for the same wish takes the buttons off the older one. Out of time: "This has expired" and **Ask again**. Decided in Telegram first: the result is shown, without buttons. Offline: no Confirm |
| M12 result | The buttons give way to "Confirmed at 11:53 AM" and a link. Lost connection after Confirm: "I don't know yet whether this was saved." The app asks again with the same id and never confirms twice |
| M12 elsewhere | A change started on another screen shows the same `Preview` block in a sheet |
| M18 voice | A microphone stands where Send is while the field is empty. The words go into the field; you read them and press Send |

### Settings
**Purpose:** is everything working, and how is it set. One page, in this order.

| Block | Shown | Can be changed in M11 |
| --- | --- | --- |
| Connection | "Connected" or "Offline", last successful read; "Token saved on this phone" or "missing" | **Connect again** opens address, token (pasted, never shown again) and **Test** |
| Reminders and laptop | Bot running or stopped, waiting to be sent, may not have arrived (7 days), last backup, end of the approval, marked from 5 days before | **All details** opens the full status: titles and times, missed while off, replies not confirmed, dates on hold, weekly restore check, backup copy |
| Saved in Dincharya | Language, place, lunar months, usual reminders, morning message, parts that are on | No. "To change these, use /settings in Telegram." |
| On this phone | Appearance: Follow the phone, Light, Dark. **Show bill amounts**: on at first | Yes, at once, without Confirm: these two belong to the phone only |
| | App version. **Delete saved data**, with the time of the last save | Asks first. Deletes copies and the conversation, not the token and nothing on the laptop |

**Offline:** blocks one and four work; two and three show the saved values under the offline line.

### Where confirmed changes attach later
Every change opens the same `Preview` block and ends with Confirm. No screen needs a new place.

| Screen | M12 | M13 to M16 | M17, M18 |
| --- | --- | --- | --- |
| Today | Add button at the bottom right; Later and Done in an entry; things without a date as a group under the list | One action in the line of each part: Log, Recall, Pay, Write | Morning, evening, weekly view as a switch under the date; widgets |
| Calendar day | Move and Skip in an entry; Add on a free time; overlaps; Nakshatra in the header | Entries of the parts with their icon | |
| Calendar week, month | Press and hold a day: Add | No change | |
| All schedules | Add button | Filter by part | |
| One schedule | Change, Skip, Move, Pause, Cancel as lines in place of the Telegram sentence | The line of its part gets that part's action | |
| Assistant | `Preview` and result in the conversation | The same for logs, payments, cards | Voice button |
| Areas | | M15: Bills becomes "Money" | "Reviews" as fifth line |
| Learning | | M14: Report, Recall, Quiz at the top of a goal; cards inside a topic; several sessions under "Next session" | Study reports |
| Routines | | M13: Log on each routine; sets, distance, pace inside it; meals, weight, water, sleep as further rows; trends as second view | Health Connect |
| Bills | | M15: Pay on an open bill; expected amount at the right; switch Bills, Ledger, Invoices under the title; payments behind each name | |
| Reflection | | M16: Write under the time; weekly intention under the counts. The privacy sentence changes then | |
| Settings | Saved settings become editable lines; notifications as a new block | M16: app lock under "On this phone" | What is kept offline |

## 5. What the API changes for the screens

[API.md](API.md) closes the gaps that today's Telegram functions have:

| Point | In M11 |
| --- | --- |
| An entry and its schedule | Each entry carries the id of its schedule, so a tap always opens the right one |
| Long ranges | One question covers up to 42 days, past days included, so the month shows dots for every day |
| Reminders | Each entry carries its reminders and their state |
| Tithi takes time to calculate | The month shows dates first, moons as they arrive |
| Assistant | Needs one more read-only address: question in, blocks out (`Text`, `Link`, `Choices`, `CopyForTelegram`). The question goes in the body, so it is in no address or log |
| Saved settings | Language, place, lunar months, usual reminders, morning message and parts need an address of their own |
| Week marks of a routine | The seven places need each day's "planned" and "marked" (`beta.routine_days` has both), not only the count |
| Paused schedules | Only the title is known, so only the title is shown |
| Single payments, daily reflection marks and the card list | Not shown in M11; they come with M14 to M16 |

## 6. Design system

### Colour
Material 3 roles, fixed values. Contrast is against Ground / Night; text needs 4.5, signs and lines 3.0.

| Role (Compose name) | Light | Contrast | Dark | Contrast |
| --- | --- | --- | --- | --- |
| Ground (`surface`, `background`) | `#F4F6F4` | | `#101817` | |
| Bar, fields (`surfaceContainer`) | `#E7ECEA` | | `#1C2725` | |
| Night (own) | `#E2E7F0` | | `#0A0F1A` | |
| Text (`onSurface`) | `#14211F` | 15.3 / 13.4 | `#E2EAE7` | 14.7 / 15.7 |
| Second text (`onSurfaceVariant`) | `#4A5A57` | 6.7 / 5.9 | `#A9B8B4` | 8.8 / 9.3 |
| Edge of a control (`outline`) | `#6F7F7B` | 3.9 / 3.4 | `#83938F` | 5.6 / 6.0 |
| Divider (`outlineVariant`) | `#CBD5D1` | decoration | `#34413F` | decoration |
| Main and calendar (`primary`) | `#0B5B60` | 7.2 / 6.3 | `#7FD0CF` | 10.2 / 10.8 |
| Text on main (`onPrimary`) | `#FFFFFF` | 7.8 on it | `#00373A` | 7.4 on it |
| Selected (`primaryContainer`) | `#CDE7E6` | | `#134E52` | |
| On selected (`onPrimaryContainer`) | `#06363A` | 10.1 on it | `#CDE7E6` | 7.2 on it |
| Learning | `#43509E` | 6.7 / 5.9 | `#B4BFFF` | 10.2 / 10.8 |
| Routines | `#3F6B22` | 5.8 / 5.1 | `#A8D585` | 10.7 / 11.4 |
| Bills | `#8F4A12` | 6.1 / 5.4 | `#F2B583` | 10.1 / 10.7 |
| Reflection | `#7D3F70` | 6.9 / 6.0 | `#EDB2DE` | 10.3 / 11.0 |
| Sunrise, sunset | `#865800` | 5.7 / 5.0 | `#F0B840` | 10.0 / 10.6 |
| Error (`error`) | `#A9291F` | 6.4 / 5.6 | `#FFB4A9` | 10.6 / 11.3 |
| Offline line | `#4A3600` on `#F5E7C3` | 9.4 | `#F3E0AE` on `#40330F` | 9.5 |
| Moon, lit / dark side | `#FFFFFF` / `#3B5054` | | `#EFE9D2` / `#33444A` | |

- `secondary` and `tertiary` get the values of `primary`, so no library colour appears by accident. No elevation tint.
- A part's colour is used for its icon, its marks and one status word. Never for a whole surface or a title.
- Red is for errors of the app or laptop only. An open bill is not an error. Colour never stands alone: there is always a word or a shape.

### Type
Two free families from Ek Type under the SIL Open Font License 1.1, each with Latin and Devanagari of one design. Bundled as files, no download at run time; the licence text goes into the app.

| Use | Compose role | Font | Size / line, sp |
| --- | --- | --- | --- |
| Date, month, large number | `headlineLarge` | Anek Devanagari SemiBold | 34 / 40 (Hindi 34 / 46) |
| Screen title, due day | `headlineSmall` | Anek Devanagari SemiBold | 24 / 32 |
| Goal, routine | `titleLarge` | Anek Devanagari SemiBold | 20 / 28 |
| Entry title | `titleMedium` | Mukta Medium | 16 / 24 |
| Running text, values | `bodyLarge` | Mukta Regular | 16 / 24 |
| Second line, time, section | `bodyMedium`, `labelLarge` | Mukta Regular, Medium or SemiBold | 14 / 20 |
| Weekday, bar, lines with a time | `labelMedium` | Mukta Medium or SemiBold | 13 / 20 |

- Nothing smaller than 13 sp. No capitals-only text, no letter spacing: both harm Devanagari.
- Line height never clips: `includeFontPadding = false`, `LineHeightStyle` centred, and the 46 sp line for large Hindi.
- Files: Mukta Regular, Medium, SemiBold and Anek SemiBold. To check at the build: size (expected under 2 MB) and that amounts align (`tnum`); if not, amounts are only right-aligned.

### Space, shape, icons, motion
- Steps of 4 dp: 4, 8, 12, 16, 24, 40. Screen margin 16. Time column 72. Between groups 20.
- Lists with dividers, not cards. Radius 12 for fields, the view switch and the selected day; 16 for the marked bar entry; 28 for sheets; full round for day marks.
- Material Symbols Rounded, 24 dp, weight 400, only the used ones as vector files (Apache 2.0): `today`, `calendar_month`, `event_repeat`, `category`, `school`, `self_improvement`, `receipt_long`, `edit_note`, `chat_bubble`, `settings`, `send`, `content_copy`, `search`, `cloud_done`, `cloud_off`, `lock`, `check`, arrows.
- The moon is drawn in code from the Tithi number (1 to 30), lit from the right while waxing, as seen from India. Sizes 16, 20, 36, 48.
- Motion: the standard fade between screens, nothing else. None when the phone has animations switched off.

## 7. Accessibility

| Point | Rule |
| --- | --- |
| Touch | At least 48 × 48 dp. Month day: 46 to 48 wide and 64 high on a 360 dp phone |
| Text at 200 % | Nothing is cut. From 130 % the time stands above the title and a value below its name. The month grid keeps its columns: date at most 150 %, no dots; the list below grows fully. Bar labels at most 120 %, because five entries have 72 dp each. Copy, and Confirm with Don't save, go below each other |
| Order | A day is a list, so TalkBack reads it in the order of time, sunrise and sunset included |
| One item, one sentence | `mergeDescendants` on each entry: "5:30 PM to 6:10 PM, Walk" |
| Marks as words | "Thursday 4 March, today, Krishna Ekadashi, 5 appointments"; "Wednesday, not marked"; "3 of 8 topics done", the pieces are not read one by one |
| Cloud icon | "Connected, as of 12:10 PM. Opens connection" or "Offline, as of 8:10 AM. Opens connection" |
| Headings, moon | Date, titles and groups are marked as headings. The moon is silent when the Tithi stands beside it |
| Conversation | Question and answer are one item each: "You, 12:04 PM: …". A new answer is announced once. Focus stays in the field |
| Hidden amount | "Amount hidden. Double tap to show" |
| Offline line | Announced once (`liveRegion = Polite`) |

## 8. Language

- The app follows the **saved language** of `/settings` (English, Hindi, Hinglish), not the phone. Before the first connection: Hindi if the phone is Hindi, else English. A change in Telegram shows after the next refresh.
- Resources: `values` (English), `values-hi`, `values-b+hi+Latn` (Hinglish). The API sends values, so a text exists once, in the app. Two exceptions come as finished text: the repeat in words and the Assistant's answers.
- The app is complete in all three. The bot is not: many of its replies are English only. That is no reason to mix in the app.
- **Follows the language:** labels, weekdays, months, Tithi names, states, TalkBack texts. **Stays as typed:** titles, topics, steps, questions, bill names. **Same in all:** digits 0 to 9, "6:30 AM", ₹ with Indian grouping (₹1,24,000), IST, commands.
- Names of the parts: Learning, Routines, Bills, Reflection · पढ़ाई, रूटीन, बिल, चिंतन · Padhai, Routine, Bill, Chintan. Bar: आज, कैलेंडर, सहायक, हिस्से, सेटिंग · Aaj, Calendar, Sahayak, Hisse, Settings. The line in Calendar: सभी शेड्यूल · Sabhi schedule.
- Hindi text in the app carries its language mark, so TalkBack uses a Hindi voice. Hinglish uses the English (India) voice.

### Wording
1. The words of the bot: "not marked", "open", "was due", "may not have arrived", "on hold", "no longer tracked". The Sanskrit part names appear only in `/settings` commands.
2. Short sentences, present tense, no exclamation, no praise, no blame.
3. An error says what happened and what to do. Codes appear only in Settings, All details.
4. A missing fact is named as missing. Never a zero, a dash or an estimate in its place.
5. A button says what it does. "Confirm" and "Don't save" stay the same words as in Telegram from M12 on.

## 9. Components

| Composable | Use | Built on |
| --- | --- | --- |
| `DincharyaTheme` | Colours, type, shapes; `LocalExtraColors` for parts, night, sun, moon | `MaterialTheme` |
| `AppScaffold`, `MainBar` | Frame, five entries | `Scaffold`, `NavigationBar` |
| `DateHeader`, `PartTopBar`, `ConnectionButton`, `StaleBanner` | Large date or title, cloud icon, offline line | `Row`, `TopAppBar`, `Surface` |
| `ScreenState` | Loading, empty, off, error, data: one place for section 3 | `Box`, sealed class |
| `MoonDisc`, `TithiRow` | Moon from 1 to 30, with its text | `Canvas` |
| `DayList` with `EventRow`, `SunLine`, `NowLine` | Night, sun lines, now, entries | `LazyColumn` |
| `ViewSwitch`, `AllSchedulesRow` | Day, Week, Month (later Bills, Ledger, Invoices); the line under it | `SingleChoiceSegmentedButtonRow`, `ListItem` |
| `MonthGrid`, `MonthDay`, `LunarDateRow` | Month | `Column` of `Row`s |
| `PartRow` | Line on Today, in Areas and in a schedule | `ListItem` |
| `ScheduleRow`, `FactRow` | Lists and "name: value" | `ListItem`, `Row` |
| `GoalBlock`, `TopicRow`, `StepBar`; `WeekMarks`, `StepsList`; `DueRow`, `PaidRow`; `CountPair`, `QuestionRow` | Learning; Routines; Bills; Reflection | `Column`, `Row`, `Canvas` |
| `Conversation`, `QuestionItem`, `AnswerItem` | The Assistant; `AnswerItem` draws a list of blocks | `LazyColumn` |
| `AnswerBlock`: `TextBlock`, `LinkBlock`, `CopyBlock`, `ChoicesBlock` | Kinds of answer | sealed interface |
| `AskField`, `ExampleChips` | Field with Send, examples | `OutlinedTextField`, `FlowRow` of `SuggestionChip` |
| `SettingsGroup`, `ChoiceRows`, `SwitchRow`; `Amount` | Settings; ₹ with Indian grouping, or hidden | `Column`, `RadioButton`, `Switch`; `Text` |
| `TelegramHint` | The command instead of an action. Removed part by part in M12 to M16 | `Text` |

From M12: `PreviewBlock` as a further `AnswerBlock`, `PreviewSheet` around the same block, `AddButton`. Nothing in the list above has to change for them.

## 10. Six reference states for screenshot tests

Fixed clock, invented data of `screens.html`, 360 × 800 dp, compared as images.

| # | Screen | Light or dark | Language, text size | Covers |
| --- | --- | --- | --- | --- |
| 1 | Today, 4 Mar 2027, 12:10 PM, connected | light | English, 100 % | Sun line, night, now, all four parts |
| 2 | Calendar, March 2027 | dark | English, 100 % | Moons, dots, Tithi on two sunrises, festival |
| 3 | Calendar, day 4 Mar 2027 | light | Hindi, 100 % | Devanagari, line heights, sunrise and sunset |
| 4 | Routines with Yoga and Walk | light | English, 200 % | Large text, week marks, steps |
| 5 | Today, offline as of 8:10 AM, bills off | dark | Hinglish, 100 % | Offline line, missing part, recalculated "now" |
| 6 | Assistant: a day, Shukla Ekadashi, a wish to change with Copy | light | English, 100 % | Conversation, link, Copy, field, five entries |

## 11. Decided by the owner (1 January 2027)

The look is approved. The bar is Today, Calendar, Assistant, Areas, Settings; schedules are in Calendar. Bill amounts are visible, and "Show bill amounts" in Settings hides them. No open question.

## 12. Changes after the product review of 1 January 2027

The look stays. These points win over older sentences on this page.

| Point | Decision |
| --- | --- |
| What is next | The entry that is running or comes next is one highlighted row at the top of Today: time, title, "in 40 min". Nothing else gets a card |
| Problems | Lines that need action (reminders not confirmed, dates on hold, approval ending, overdue bill) stand above the lines of the parts |
| More than 15 entries | "All appointments of today" opens the day in Calendar. Nothing is hidden without a way to it |
| Over is not done | An entry whose time has passed is "over". "Done" appears only when Done was pressed. Reminder states stay apart: sent, not confirmed, missed, failed |
| Offline | The phone's clock moves only "now" and "over". Reminder state, bills and bot status keep "as of"; nothing says that something is healthy, paid or sent now |
| Bar with large text | No limit at 120 %. Labels grow and may take two lines; when they do not fit, the bar shows icons and the label of the chosen entry. TalkBack always reads every name |
| Widths | 320, 360 and 412 dp, with long Hindi words and 200 % text |
| Touch | At least 48 × 48 dp. Month cells at 320 dp are about 45 dp wide, so there the grid uses the full width and cells are at least 56 dp high |
| Moon | A sign for the Tithi, not a picture of the real moon. TalkBack reads the Tithi; the day view has the words beside it |
| Month without colour | TalkBack reads the number of entries; today has an outline and bold text; festivals have a sign and their name below |
| Panchang of a day | Tithi at sunrise, when the next begins, place and "Indian time", and "uncertain" where it is |
| Names of the parts | Areas shows both: **Learning** · Adhyayan, **Routines** · Arogya, **Bills** · Vittiya, **Reflection** · Atma-Chintan |
| Hidden amounts | On Today, Bills and in answers of the Assistant, also for TalkBack |
| No data | "Not read yet", "nothing recorded" and a real 0 are three different texts |
