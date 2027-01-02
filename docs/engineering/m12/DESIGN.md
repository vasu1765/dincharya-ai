# M12: design of changes, reminders and connection

Look: [screens.html](screens.html) (its words are from before the review of 2 January 2027; this text and the app count), one file, opens in any browser. Invented data. It extends the accepted [M11 design](../m11/DESIGN.md): same colours, type, bar and components.
Contracts: `WRITES.md` for changes, `NOTIFY.md` for reminders, `CONNECT.md` for the connection, each on the branch of its package until the merge. Where a contract says something else, the contract wins.

## 1. Decisions

| Question | Decision | Why |
| --- | --- | --- |
| Shortest way | **Add, type "Dentist tomorrow 4 pm", Preview, Confirm**: three taps and one line | The laptop reads the sentence with the rules of Telegram. The phone reads nothing |
| One line or fields | One form. Its first field takes a whole sentence. As soon as a date, a time or a repeat is chosen below, the field is called "Title" and says so | No second screen, no switch to understand |
| Something unclear | The laptop's question ("Is that 4 AM or 4 PM?") stands under the line, with its answers as buttons | The form stays |
| Check before saving | One page **"Review changes"** (called "check" below) for every change: create, change, pause, resume, cancel, skip, move, bring back, settings. In the Assistant the same block stands in the conversation | One thing to learn. A page and not a sheet: at 200 % a sheet has no room, and Back leads to the filled form |
| One date or all | Two titled groups in the schedule: **"This date: Thu, 4 March"** and **"All dates"** | The owner sees what it applies to before the tap, and is not asked afterwards |
| Overlaps | All are listed in the check with their number, above the buttons. The button then says **"Save anyway"**. If it cannot be saved, there is "Change the time" instead | Nothing is saved over something unseen |
| Dates of a repeat | Only in the check, from the laptop | No calculation in Kotlin |
| Date, time | Material 3 dialogs, with typing as their own alternative | Known, and read by TalkBack |
| Send | Always visible; grey, and "off" for TalkBack, while the field is empty | Review |
| Connection | Words beside the cloud on Today and Assistant: "Connected, 12:10 PM". Offline the yellow line says it, and the cloud is crossed out | Said once, not twice |
| Choice of channel, appearance, hidden amounts | Count at once, without the check | They change no schedule |

Not in the first release, because the contract has no field for it yet: pause until a date, changing a lunar schedule. The lunar schedule says "To change it, cancel it and add it again."

## 2. Navigation

New addresses. Each belongs to the entry of the bar from which it was opened, and Back returns there.

| Address | Screen | Opened from |
| --- | --- | --- |
| `schedule/new`, `schedule/new?date={date}` | New schedule | Add on Today, in the calendar (a day gives its date) and in All schedules |
| `schedule/{id}?starts={instant}` | Schedule, with that date on top | Entry in Today or Calendar, "Next up", notification |
| `schedule/{id}/change` | The same form, filled | "Change" |
| `settings/reminders` | Reminders on this phone | Settings, and the line on Today when something is missing |
| `settings/edit/{name}` | One shared setting | Its line in Settings |

"Repeats", "Reminders" and "Length" are pages inside the form, and "Check" is its last step. They are no addresses, so nothing can open them without a form.

## 3. Form

| Line | Default | Choice |
| --- | --- | --- |
| What and when / Title | empty, keyboard open | up to 80 characters as a title, 1,000 as a sentence |
| Date | not chosen; from a calendar day: that day | date dialog |
| Time | not chosen | time dialog, typing possible |
| Repeats | no | see below |
| Length | the usual one of Settings, by name | none, 15, 30, 45 min, 1 h, other |
| Reminders | the usual ones of Settings | several: at start, 5, 15, 30 min, 1 h, 1 day before, other; none |

- **Repeats:** no · every day · every week (weekdays) · every month (one or more days, last day, or "second Wednesday") · every year · on a lunar day. With "every 2 weeks" and an end: never, on a date, after a number.
- **Lunar:** Paksha (Shukla, Krishna, both), Tithi by number and name, every lunar month or once a year in a named month, and what happens when a Tithi falls on two days. Month names and Adhika come from Settings and are named below the lines.
- Day 29, 30 or 31 asks one more thing: "In short months: last day, or leave out".
- What was left at its default is not sent, so the laptop uses its own value.
- Something missing is said at its line when Preview is pressed. Preview itself is never grey.
- **The form is never lost**: not by rotation, by another app in front, by a lost connection or by a refusal. Back with something typed asks "Discard this?".

## 4. Check

Order: "No changes made yet", title, what is now and what is new (only what differs), time, first dates, end, reminders, overlaps, notes of the laptop, buttons, "You can answer until 12:24 PM". Dates stand in full, with the year. If the phone is not in Indian time, the page says "IST" in its title.

| Change | Title | Buttons |
| --- | --- | --- |
| create, change, move, bring back, settings | name, or "Move Walk once" | Don't save · **Confirm** |
| with overlaps | the same, and every overlap with date, time and name | Don't save · **Save anyway** |
| pause, resume, skip | "Pause Walk", "Skip Walk once" | Don't save · **Confirm** |
| cancel | "Cancel Walk?" | Keep it · **Cancel the schedule** |

Pause, resume, skip, move and cancel show the schedule or the date and one sentence on what happens, such as "All dates from now on end, and no more reminders come. What was before stays in the history."

After Confirm the buttons give way to one line: "Dentist is saved. Confirmed at 12:11 PM", with "Open the schedule" and "Add another". A tap while an answer is awaited does nothing, and each tap has one number that the laptop takes only once.

## 5. When something comes between

| What happens | What is said | What can be done |
| --- | --- | --- |
| No connection when Preview is pressed | "No connection to the laptop. Your entries stay here." It does not say "nothing was saved": that is only known before Confirm | Try again. Nothing is sent later by itself |
| The bot is stopped on the laptop | "You can read everything, but changes need the bot, and it is not running on the laptop. Nothing was saved. Your entries stay here." | Start it, then try again |
| The laptop has not answered yet | "Still working on it." after one second | wait; Back is possible |
| Connection lost after Confirm | "I don't know yet whether this was saved. The phone asks the laptop again by itself and saves nothing twice." If the service is stopped: "The laptop is there, but its service does not run" | Check save status. No second Confirm |
| The laptop did not run it in time | "The laptop did not do this. Nothing was changed." | Try again, with a new number |
| Preview expired (15 minutes) | "Nothing was saved. This preview was open until 12:24 PM." | The new preview, or the form |
| Changed meanwhile, in Telegram or here | "This was changed in the meantime. Nothing was saved." and the new check with today's values | Confirm the new one, or the form |
| Confirmed or declined elsewhere | "It is saved already." or "This was declined." | Open the schedule |
| Schedule is gone | "This schedule was changed or cancelled." | the list |
| A lunar schedule, and Settings has no choice of the months | "Choose how the months are named and which months count, once for all lunar schedules: Settings, Lunar months." | The form waits under Today |
| Error on the laptop | "The laptop reports an error. Look at the schedule before you try again." | Open the schedule |
| App closed while an answer was awaited | On the next start the app asks for the answer and shows it in the same place. On Today it asks for a minute if the laptop does not know the change, then says "was not saved" | Close |

Red is used for the sentence only, never for a button.

## 6. Today, Calendar, Assistant

- **Next up** opens the schedule at that date, like the line in the list. Below the title: "in 50 min". Whether this phone rings stands on the page for reminders.
- **Add** stands at the bottom right as one button with its word. It has its own row below the list and covers no line.
- **Legend**, once under the month until it is closed, later behind "What do the signs mean?": "Moon: the Tithi at sunrise. Dots: appointments; three dots mean three or more. Diamond: festival." TalkBack reads the exact number in any case.
- **Hidden amounts** are hidden in every list and title of Today, Calendar, Schedules, Check and Assistant. In a field that is being edited the owner sees what is typed. The note under the switch says so.
- **Assistant:** a wish to change something no longer gives a sentence for Telegram, but the check in the conversation. Questions of the bot are buttons. Only the newest check of a conversation has buttons. An earlier one says how it ended, here or in Telegram: saved, declined, expired, changed in the meantime, replaced by a newer one; or "No changes made yet" with "Check it again".
- **Waiting to sync:** if Done or Later waits for a connection, Today says "Waiting to sync: Done for Team call, 9:31 AM" and opens the page of the reminders.

## 7. Reminders on this phone

- **Where reminders come:** Telegram only · This phone first, Telegram as backup · Both at the same time. After the choice of the phone, Android asks for the permission. Refused: Telegram goes on alone, and the page says so and opens the settings of Android.
- **What the backup is**, in the choice itself: "Synced reminders can ring offline if Android allows alarms and notifications. With the laptop online, Telegram sends a backup after 90 seconds without confirmation. You may get both. Done counts once."
- **This phone:** next reminder, how many are set, when it was checked with the laptop, what waits to be sent. What is missing stands as a line with the way to repair it: notifications off, channel off, battery limited, chosen on another phone, not confirmed by the laptop.
- Two plain sentences: "The alarm sign at the top of the screen is normal: a reminder is set." "The morning message and the reflection question stay in Telegram for now."
- If something is missing later, Today has one line above the list: "This phone may not ring. Telegram sends the reminders."
- **Notification:** title; "5:30 PM to 6:10 PM · in 15 min"; **Later 10 min · Later 1 hour · Done**. A study session has no Done; a tap opens it. Done in one channel counts for both. With hidden amounts the locked screen says only "Reminder".

## 8. Settings and connection

- "Saved in Dincharya" becomes lines to press: language, lunar months (names, Adhika, Tithi on two days), usual reminders, usual length, morning message (time or off), Routines and Bills on or off. Each opens one page with its choice, then the check. Place is fixed. Learning and Reflection show their state; they start with their own first goal or time.
- **Pairing:** the laptop shows a picture, the camera app of the phone opens Dincharya with it, and the owner presses Connect. Address and token can also be typed. Then the page shows state, address, last interruption, Check now, Connect again, Disconnect. These lines are for looking, not for daily use.

## 9. Accessibility

| Point | Rule |
| --- | --- |
| Line with a value | one item: "Time, 5:30 PM, button". Not chosen is said as "not chosen" |
| Weekdays | all seven in one row, 48 dp high, from 360 dp; "Monday, selected". With large text they wrap |
| Check | the title is a heading; each line is one sentence; overlaps are read before the buttons |
| Results | said once by themselves (`liveRegion`), also "I don't know yet" |
| 200 % | names above values, buttons below each other with Confirm on top, everything scrolls; the button at the bottom takes its own room and covers nothing |
| Colour | chosen has weight and, for choices, a radio or check sign as well |

## 10. Words

| English | Hindi | Hinglish |
| --- | --- | --- |
| Add | जोड़ें | Jodein |
| New schedule | नया शेड्यूल | Naya schedule |
| What and when | क्या और कब | Kya aur kab |
| Title | शीर्षक | Title |
| Or choose the details | या विवरण चुनें | Ya details chunein |
| Preview | जाँचें | Check karein |
| Review changes | बदलाव जाँचें | Badlaav dekhein |
| No changes made yet | अभी कोई बदलाव नहीं हुआ | Abhi koi badlaav nahi hua |
| Check save status | सेव की स्थिति जाँचें | Save ka status dekhein |
| Confirm · Don't save | पुष्टि करें · सेव न करें | Confirm · Save na karein |
| Save anyway | फिर भी सेव करें | Phir bhi save karein |
| This date · All dates | यह तारीख़ · सभी तारीख़ें | Yeh tareekh · Sabhi tareekhein |
| Move · Skip · Bring back | बदलें · छोड़ें · वापस लाएँ | Badlein · Chhodein · Wapas layein |
| Pause · Resume | रोकें · फिर शुरू करें | Rokein · Phir shuru karein |
| Cancel the schedule · Keep it | शेड्यूल रद्द करें · रहने दें | Schedule cancel karein · Rehne dein |
| No connection to the laptop. Your entries stay here. | लैपटॉप से कनेक्शन नहीं है। आपका लिखा यहीं है। | Laptop se connection nahi hai. Aapka likha yahin hai. |
| I don't know yet whether this was saved. | अभी पता नहीं कि यह सेव हुआ या नहीं। | Abhi pata nahi ki yeh save hua ya nahi. |
| Next up | इसके बाद | Iske baad |
| Later 10 min · Later 1 hour · Done | 10 मिनट बाद · 1 घंटे बाद · हो गया | 10 min baad · 1 ghante baad · Ho gaya |
| This phone first, Telegram as backup | पहले यह फ़ोन, ज़रूरत पर Telegram | Pehle yeh phone, zaroorat par Telegram |
| Waiting to sync | सिंक होना बाकी है | Sync hona baaki hai |

Text that the bot writes itself (notes, questions, refusals) comes in the language the bot has. Lines that the app can build from the values of the preview follow the saved language.

## 11. Pictures for the tests

Form empty and filled, Repeats weekly and lunar, Check with and without overlaps, unknown result, Schedule with a date, Reminders, Settings, Today and Assistant with the connection, legend: light; some dark, Hindi, Hinglish, 200 % and 320 dp as in M11 section 10.
