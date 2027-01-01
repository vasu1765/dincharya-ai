"""Ordinary sentences in English, Hindi and Hinglish through the real worker, a disposable database and the local Bot API.
Invented data only. Run: scripts/l2test.py --suite language. The learning schema is installed; learning starts off, as for `study`.

To add a case for a work package of M4: write a function that takes `env`, use the helpers below and those
of ux.py (`tap` presses an answer button), and add it to CASES under its NL- id from docs/engineering/M4-ASSIGNMENTS.md. Never copy a
sentence from tests/corpus/unseen.json: its texts stay unread."""
from datetime import date, datetime, time, timedelta
from pathlib import Path
import re
import runpy

from dincharya import telegram_ui as ui
from dincharya.daily_observance import TABLE

from . import lunar, study
from .cases import IST, buttons, by_title, check, confirmation, occurrences, press, say, settle, texts, unsettled
from .ux import ask, one, proposals, tag, tap, toast


def day(offset=0):
    """A date relative to today in India. The worker uses the real clock."""
    return datetime.now(IST).date() + timedelta(days=offset)


def quiet(env, text, *expect):
    """One reply that says each of `expect` and drafts nothing. For a question or a refusal."""
    before = proposals(env)
    entry = ask(env, text, *expect)
    check(proposals(env) == before, f"{text!r} drafted a schedule: {entry['body']['text']!r}")
    check(not any(b["callback_data"].startswith("confirm/") for b in buttons(entry)), f"{text!r} offers a confirmation")
    return entry


def saved(env, entry, name, **want):
    """Confirm the preview `entry` and compare the one active schedule whose title contains `name`. `want`: title, frequency,
    at_time (HH:MM), offsets, starts (a date) or minutes."""
    press(env, *confirmation([entry]))
    rows = env.q("SELECT title,frequency,to_char(at_time,'HH24:MI'),offsets,starts,duration_minutes FROM beta.proposal "
                 "WHERE title LIKE %s AND state='active'", (f"%{name}%",))
    check(len(rows) == 1, f"active schedules named {name!r}: {rows}")
    got = dict(zip(("title", "frequency", "at_time", "offsets", "starts", "minutes"), rows[0]))
    wrong = {k: (got[k], v) for k, v in want.items() if got[k] != v}
    check(not wrong, f"saved differently (got, wanted): {wrong}")
    check(unsettled(env) == 0, "a reply was left unsettled")
    return got


# -- cases -----------------------------------------------------------------------------------------------------------
def hindi_daily(env):
    t = tag()
    shown = ask(env, f"मुझे योग {t} हर दिन को 18:30 बजे", f"योग {t}", "Every day at 6:30 PM")
    check(not [r for r in by_title(env, t) if r[1] == "active"], "saved before the confirmation")
    saved(env, shown, t, title=f"योग {t}", frequency="daily", at_time="18:30")


def hinglish_daily(env):
    t = tag()
    saved(env, ask(env, f"mujhe yoga {t} har din 6 am", "Every day at 6:00 AM"), t, title=f"yoga {t}", frequency="daily", at_time="06:00")


def refuse(env):
    """A sentence that says no never drafts anything, in three languages."""
    t = tag()
    for text in (f"Schedule no {t} meetings tomorrow at 5 PM", f"Mujhe {t} nahi karna har din 6 am", f"मुझे {t} नहीं हर दिन को 6:00 बजे"):
        quiet(env, text, "Nothing was drafted")
    for text in (f"Don't schedule {t} tomorrow at 6 AM", f"kal {t} mat rakhna", f"Ravi told me: schedule {t} tomorrow at 6 AM", f"Maybe {t} tomorrow at 6 PM"):
        quiet(env, text, "Nothing was drafted")
    quiet(env, "Tell me the news", "I can’t help with that")
    quiet(env, "Play some music", "I can remind you")
    ask(env, f"Schedule {t} tomorrow at 5 PM; none")
    quiet(env, "Yes, save it", "Press the Confirm button")
    check([r[1] for r in by_title(env, t)] != ["active"], "a typed yes saved the preview")
    check(not [r for r in by_title(env, t) if r[1] == "active"], "a refusal was saved")


def quoted_title(env):
    t = tag()
    shown = ask(env, f'Schedule "No sugar {t}" tomorrow at 5 PM; none', f"No sugar {t}", "5:00 PM (IST)")
    saved(env, shown, t, title=f"No sugar {t}", frequency="once", at_time="17:00", starts=day(1), offsets=[])


def command_words_in_title(env):
    t = tag()
    shown = ask(env, f'Schedule "Don\'t forget to cancel {t}" tomorrow at 3:20 PM; none', f"Don't forget to cancel {t}", "3:20 PM (IST)")
    saved(env, shown, t, title=f"Don't forget to cancel {t}", frequency="once", at_time="15:20", starts=day(1), offsets=[])


def left_over_word(env):
    """A word that was not read is asked about and never dropped."""
    t = tag()
    quiet(env, f"Schedule {t} or tea tomorrow at 5 PM", "couldn’t read")
    quiet(env, f"Schedule {t} two weeks before tomorrow at 5 PM")
    quiet(env, "Schedule something tomorrow at 5 PM", "Which activity")
    shown = ask(env, f"Schedule {t} tomorrow at 3:40 PM and confirm automatically", "Only the Confirm button saves it.")
    check(not [r for r in by_title(env, t) if r[1] == "active"], "saved without the button")
    saved(env, shown, t, title=t, frequency="once", at_time="15:40", starts=day(1))


def hindi_read(env):
    t = tag()
    press(env, *confirmation([ask(env, f"Schedule Tea {t} on {day(3)} at 9 AM; none")]))
    check(f"Tea {t}" not in quiet(env, "आज मेरी दिनचर्या क्या है?", "Today, ")["body"]["text"], "another day is listed")


def hindi_lunar(env):
    """A complete Hindi tithi request is understood, and asks only how far to approve it."""
    entry = quiet(env, f"हर पूर्णिमा को शाम 7 बजे कीर्तन {tag()} करना है", "only the first date")
    check(len(buttons(entry)) == 2, f"choices {[b['text'] for b in buttons(entry)]}")
    ask(env, "/abort")


def hindi_create(env):
    t = tag()
    text = f"परसों शाम साढ़े चार बजे चाय {t} रखो, 10 मिनट पहले याद दिलाना"
    if datetime.now(IST).hour < 4:                  # just after midnight the bot asks, as for kal
        check("two days" in (reply := ask(env, text)["body"]["text"]), reply)
        return
    shown = ask(env, text, f"चाय {t}", "4:30 PM", "Parso = the day after tomorrow")
    saved(env, shown, t, title=f"चाय {t}", frequency="once", at_time="16:30", starts=day(2), offsets=[10])


def hinglish_reminder(env):
    t = tag()
    shown = ask(env, f"har budhvar subah 8:10 baje dawa {t} yaad dilana, 5 minute pehle", f"dawa {t}", "8:10 AM")
    saved(env, shown, t, title=f"dawa {t}", frequency="weekly", at_time="08:10", offsets=[5])


def kal(env):
    """Kal is tomorrow, and the preview says so. Just after midnight the bot asks."""
    t = tag()
    entry = ask(env, f"kal dopahar 1:10 baje bank {t} jana hai")
    if datetime.now(IST).hour < 4:
        check("two days" in entry["body"]["text"], entry["body"]["text"])
        return
    check("Kal = tomorrow" in entry["body"]["text"], entry["body"]["text"])
    saved(env, entry, t, title=f"bank {t} jana", frequency="once", at_time="13:10", starts=day(1))


def can_you(env):
    t = tag()
    quiet(env, f"Should I schedule {t} tomorrow at 2:15 PM?")
    saved(env, ask(env, f"Could you please book {t} for tomorrow at 2:15 PM for half an hour?", t, "2:15 PM"), t,
          title=t, frequency="once", at_time="14:15", starts=day(1), minutes=30)


def read_day(env):
    """One day, free time and the next date of a schedule, asked in ordinary words."""
    t = tag()
    when = day(9)
    press(env, *confirmation([ask(env, f"Schedule Visit {t} on {when} at 11:20 AM for 40 minutes; none")]))
    quiet(env, f"Do I have anything on {when.day} {when:%B}?", f"11:20 AM to 12:00 PM · Visit {t}")
    quiet(env, f"Am I free on {when} at 11:30 AM?", "You are busy", t)
    quiet(env, f"Am I free on {when} at 1 PM?", "You are free")
    quiet(env, f"When is my next {t}?", f"Visit {t}", "11:20 AM")
    quiet(env, "Do I have any clashes this week?", "overlap")
    quiet(env, "Show my settings", "Settings")


def shown_last(env, text, *expect):
    """The new preview after a change. The first message sent is the old preview, which is edited."""
    from .cases import say
    entries = [e for e in say(env, text, want=2, timeout=60) if e["method"] == "sendMessage"]
    entry = one(entries)
    for part in expect:
        check(part in entry["body"]["text"], f"{text!r}: expected {part!r} in {entry['body']['text']!r}")
    return entry


def edit_draft(env):
    """A change withdraws the old preview and shows a new one; only the last is saved. "Forget it" saves nothing."""
    t = tag()
    ask(env, f"Schedule Tea {t} on {day(4)} at 6:10 AM; none", "6:10 AM")
    shown_last(env, "make it 8", "8:00 AM", f"Tea {t}")
    shown_last(env, "for 25 minutes", "8:00 AM", "25 min")
    last = shown_last(env, "10 minute pehle yaad dilana", "10 min before")
    check([r[1] for r in by_title(env, t)].count("active") == 0, "a change was saved without the button")
    saved(env, last, t, title=f"Tea {t}", frequency="once", at_time="08:00", starts=day(4), minutes=25, offsets=[10])
    check(sorted(r[1] for r in by_title(env, t)) == ["active", "cancelled", "cancelled", "cancelled"], f"{by_title(env, t)}")
    other = tag()
    ask(env, f"Schedule Walk {other} on {day(4)} at 6:20 PM; none")
    shown_last(env, "rehne do", "withdrawn")
    check([r[1] for r in by_title(env, other)] == ["cancelled"], "the preview was not withdrawn")


def edit_overlap(env):
    """The same for a preview that overlaps: a single date, and a repeat that is shown as a page of overlapping dates."""
    t = tag()
    press(env, *confirmation([ask(env, f"Schedule Call {t} on {day(5)} at 3 PM for 60 minutes; none")]))
    ask(env, f"Schedule Lunch {t} on {day(5)} at 3:15 PM; none", "Overlaps")
    press(env, *confirmation([shown_last(env, "make it 4:30 PM", "4:30 PM", f"Lunch {t}")]))
    rows = sorted((r[1], r[3]) for r in by_title(env, f"Lunch {t}"))
    check(rows == [("active", "16:30:00"), ("cancelled", "15:15:00")], f"{rows}")
    page = ask(env, f"Schedule Stretch {t} every day at 3:15 PM for 10 minutes from {day(4)} until {day(7)}; none", "verlap")
    last = ask(env, "make it 5:45 PM", "5:45 PM", f"Stretch {t}")
    tap(env, page, "Save anyway")                                   # the page of the withdrawn preview saves nothing
    check(not [r for r in by_title(env, f"Stretch {t}") if r[1] == "active"], "the withdrawn preview was saved")
    press(env, *confirmation([last]))
    rows = [r[3] for r in by_title(env, f"Stretch {t}") if r[1] == "active"]
    check(rows == ["17:45:00"], f"{rows}")


def overlaps_every_day(env):
    """Two daily schedules at one time overlap on more dates than one decision may cover. That is said, and nothing can be saved."""
    t = tag()
    press(env, *confirmation([ask(env, f"Schedule Walk {t} every day at 4:40 AM; none")]))
    answer = ask(env, f"Schedule Reading {t} every day at 4:40 AM; none", "more than 50 dates", "Nothing was saved", "another time")
    check(not buttons(answer) and not [r for r in by_title(env, f"Reading {t}") if r[1] == "active"] and unsettled(env) == 0, "saved or unsettled")


def old_draft_button(env):
    """Confirm under a withdrawn preview saves nothing."""
    t = tag()
    first = ask(env, f"Schedule Tea {t} on {day(6)} at 6:10 AM; none")
    data = confirmation([first])
    last = shown_last(env, "no, 7:40 AM", "7:40 AM")
    press(env, *data)
    check(not [r for r in by_title(env, t) if r[1] == "active"], "the withdrawn preview was saved")
    saved(env, last, t, at_time="07:40", starts=day(6))


def answer_typed(env):
    """Answers typed in ordinary words, and a doubtful one that is asked again."""
    t = tag()
    ask(env, f"Schedule Tea {t} on {day(7)}; none", "What time")
    quiet(env, "blue", "still waiting")
    question = quiet(env, "5 baje", "Is that 5 AM or 5 PM?")
    shown = one(tap(env, question, "5 PM"))
    toast(tap(env, question, "5 AM"), ui.ANSWERED)
    saved(env, shown, t, title=f"Tea {t}", at_time="17:00", starts=day(7), offsets=[])
    t = tag()
    quiet(env, "Remind me tomorrow at 2:50 PM", "Which activity")
    saved(env, ask(env, f"to water {t}", "2:50 PM"), t, title=f"water {t}", at_time="14:50", starts=day(1), offsets=[0])
    ask(env, f"Schedule Tea {tag()} tomorrow", "What time")
    quiet(env, "never mind", "Cancelled the unfinished request")


def restart_forgets(env):
    """After a restart a change phrase has nothing to change. The preview itself still works."""
    t = tag()
    shown = ask(env, f"Schedule Tea {t} on {day(8)} at 6:10 AM; none")
    env.restart(kill=False)
    before = proposals(env)
    ask(env, "make it 8")
    check(proposals(env) == before, "a forgotten preview was changed")
    saved(env, shown, t, at_time="06:10", starts=day(8))


def learn_or_schedule(env):
    """Learning something at a given time is neither a goal nor a schedule until the owner says which."""
    study.on(env)
    t = tag()
    quiet(env, f"I want to learn {t} tomorrow at 6 AM", "learning goal", "calendar")
    check(env.q("SELECT count(*) FROM adhyayan.goal WHERE title LIKE %s", (f"%{t}%",)) == [(0,)], "saved as a goal")
    ask(env, f"I want to learn {t}", "By when?")
    ask(env, "/abort")


def move_rule(env):
    """"Move … to 7:20 AM" replaces the schedule and keeps its length and reminders. Nothing changes before Confirm."""
    t = tag()
    saved(env, ask(env, f"Schedule Rowing {t} every day at 6:20 AM for 15 minutes; 10 minutes before"), t, at_time="06:20")
    shown = shown_last(env, f"Move my rowing {t} to 7:20 AM", f"Replace Rowing {t}", "7:20 AM", "Before: ")
    check([r[3] for r in by_title(env, t) if r[1] == "active"] == ["06:20:00"], "changed before the confirmation")
    saved(env, shown, t, title=f"Rowing {t}", at_time="07:20", minutes=15, offsets=[10], frequency="daily")


def skip_one_day(env):
    """"Skip … tomorrow" leaves out one date of a plain daily schedule and keeps the rest."""
    t = tag()
    saved(env, ask(env, f"Schedule Juggling {t} every day at 4:10 AM; none"), t)
    entry = ask(env, f"Skip juggling {t} on {day(3)}", f"Skip Juggling {t} once?")
    press(env, *confirmation([entry]))
    dates = [r[0].astimezone(IST).date() for r in occurrences(env, by_title(env, t)[0][0])]
    check(day(3) not in dates and day(4) in dates, f"scheduled dates: {dates[:6]}")


def two_matches(env):
    """Two schedules fit: the bot asks, and only the chosen one is cancelled."""
    t = tag()
    saved(env, ask(env, f"Schedule Team lunch {t} on {day(9)} at 5:10 AM; none"), f"lunch {t}")
    saved(env, ask(env, f"Schedule Team walk {t} on {day(9)} at 5:40 AM; none"), f"walk {t}")
    question = quiet(env, f"Cancel the team {t} one", "Which one do you want to cancel?", "1. ", "2. ")
    label = next(b["text"] for b in buttons(question) if "walk" in b["text"])
    press(env, *confirmation([one(tap(env, question, label))]))
    states = {name: [r[1] for r in by_title(env, f"{name} {t}")] for name in ("walk", "lunch")}
    check(states["lunch"] == ["active"] and "active" not in states["walk"], f"the wrong schedule was cancelled: {states}")


def am_i_free(env):
    t = tag()
    saved(env, ask(env, f"Schedule Interview {t} on {day(11)} at 3 PM for 30 minutes; none"), t)
    quiet(env, f"Am I free on {day(11)} at 3:10 PM?", f"Interview {t}")
    quiet(env, f"If I schedule tea on {day(11)} at 3:10 PM, will it clash?", f"Interview {t}")


def cancel_all_asks(env):
    t = tag()
    saved(env, ask(env, f"Schedule Tea {t} on {day(12)} at 5:10 AM; none"), t)
    quiet(env, "Cancel all my schedules", "/rules")
    check([r[1] for r in by_title(env, t)] == ["active"], "a schedule was cancelled")


def said_in_passing(env):
    """A sentence without a command word still means the saved schedule. Its name can be in the other script."""
    t = tag()
    saved(env, ask(env, f"Schedule Meeting {t} every day at 5:20 AM; none"), t)
    rule = by_title(env, t)[0][0]

    def state():
        return next(r[1] for r in by_title(env, t) if r[0] == rule)     # a skipped date has a row of its own
    skip = ask(env, f"I don't want to do Meeting {t} tomorrow", "Skip", ui.day(day(1)))
    press(env, *confirmation([skip]))
    stop = ask(env, f"मीटिंग {t} ab nahi chahiye", "Cancel", f"Meeting {t}")
    check(state() == "active", f"changed before Confirm: {state()}")
    press(env, *confirmation([stop]))
    check(state() != "active", "the schedule is still active")


def several_requests(env):
    """Two requests in one sentence: a button for each, and a used button leaves the other usable. Each has its own preview."""
    t = tag()
    question = quiet(env, f"Schedule Rowing {t} on {day(13)} at 5:20 AM and Baking {t} at 5:50 AM", "2 requests", "Rowing", "Baking")
    first, second = (b["text"] for b in buttons(question))
    saved(env, one(tap(env, question, second)), f"Baking {t}", at_time="05:50", starts=day(13))
    saved(env, one(tap(env, question, first)), f"Rowing {t}", at_time="05:20", starts=day(13))
    before = proposals(env)
    tap(env, question, first)
    check(proposals(env) == before, "a used button drafted again")
    question = ask(env, f"Cancel Rowing {t} and Baking {t}", "2 requests")
    check([r[1] for r in by_title(env, t)] == ["active"] * 2, "cancelled before Confirm")
    press(env, *confirmation([one(tap(env, question, buttons(question)[0]["text"]))]))
    check({r[5]: r[1] == "active" for r in by_title(env, t)} == {f"Rowing {t}": False, f"Baking {t}": True}, "the wrong schedule was cancelled")


def other_schedule(env):
    """With one preview open, a change that names another saved schedule is a change of that one. "From Tuesday" ends it the day before."""
    t, u = tag(), tag()
    saved(env, ask(env, f"Schedule Weaving {t} every day at 5:20 AM; none"), t)
    ask(env, f"Schedule Dentist {u} on {day(13)} at 5:40 AM", f"Dentist {u}")
    saved(env, shown_last(env, f"Move weaving {t} to 6:20 AM", f"Replace Weaving {t}", "6:20 AM"), t, at_time="06:20", frequency="daily")
    check("active" not in [r[1] for r in by_title(env, u)], "the preview of the other schedule was saved")
    end = day(3)
    saved(env, shown_last(env, f"Stop weaving {t} from {end:%A}", f"Replace Weaving {t}", f"until {day(2):%-d %B %Y}"), t, at_time="06:20")
    rule = next(r[0] for r in by_title(env, t) if r[1] == "active")
    dates = [r[0].astimezone(IST).date() for r in occurrences(env, rule)]
    check(dates and max(dates) == day(2), f"scheduled dates: {dates[:6]}")


def counted_deadline(env):
    """"In 3 months" is shown as a full date in the next question and in the preview, before Save."""
    study.on(env)
    t = tag()
    ask(env, f"I want to learn {t} in 2 weeks", f"by {day(14):%d %b %Y}", "level")
    ask(env, "new to this", "time each week")
    entry = ask(env, "30 minutes a day", f"New goal: {t}", f"by {day(14):%d %b %Y}", "210 min a week")
    study.save(env, entry, "Goal saved")
    check(env.q("SELECT target_date FROM adhyayan.goal WHERE title=%s", (t,)) == [(day(14),)], "another deadline was saved")


def festival():
    """The next festival of the table that is at least five days ahead: (name, date)."""
    return min(((name.title(), date.fromisoformat(d)) for name, _, d, _ in TABLE if date.fromisoformat(d) >= day(5)), key=lambda row: row[1])


def hindi_help(env):
    """Read-only language choice for this reply only."""
    for text in ("/help हिंदी", "/help hi"):
        quiet(env, text, "आज की सूची", "/rules", "/abort", "सोमवार से रोज़ सुबह 6 बजे योग")
    quiet(env, "/help", "Schedule in IST", "/help हिंदी")
    shown = ask(env, "सोमवार से रोज़ सुबह 6 बजे योग", "योग", "Every day at 6:00 AM")
    confirmation([shown])
    ask(env, "never mind", "withdrawn")          # an open preview called "योग" would take the next sentence about yoga as its change


def saved_help(env):
    """Use the saved language across replies and keep day buttons bound to their original dates."""
    for language, sample, question, label in (("hi", "आज की सूची", "किस दिन", "कल"),
                                               ("hinglish", "Aaj ki list", "Kis din", "Kal")):
        entry = ask(env, f"/settings set language {language}")
        press(env, *study.button(entry, "pref/yes/"))
        quiet(env, "/help", sample, "/help en")
        quiet(env, "/help en", "Schedule in IST")
        quiet(env, "/help", sample)
        page = quiet(env, "Schedule Reading at 7 pm", question)
        tomorrow = day(1).isoformat()
        preview = one(tap(env, page, f"{label}, {tomorrow}"))
        confirmation([preview])
        check("Reading" in preview["body"]["text"] and "7:00 PM" in preview["body"]["text"], "changed request")
        ask(env, "/abort")
    press(env, *study.button(ask(env, "/settings set language en"), "pref/yes/"))
    quiet(env, "/help", "Schedule in IST")


def festival_date(env):
    """A festival date is read from the table, with its source. A date that is not in it is refused."""
    name, when = festival()
    quiet(env, f"When is {name} in {when.year}?", f"{when:%d %B %Y}", "Drik Panchang")
    quiet(env, "Diwali 2027 kab hai?", "29 October 2027")
    quiet(env, "When is Diwali in 2045?", "no checked date")
    quiet(env, "When is Holi?", "no checked date")
    for text in ("Which festivals are coming?", "आने वाले त्योहार कौन से हैं?", "Aane wale tyohar dikhao", "/observance upcoming"):
        quiet(env, text, "checked dates", "Delhi", f"{when:%d %B %Y}")
    for text in ("What is Ekadashi?", "एकादशी क्या है?", "Ekadashi ka matlab kya hai?"):
        quiet(env, text, "Ekadashi", "11th Tithi", "fast")


def before_festival(env):
    """Two days before a festival is one ordinary dated schedule. Its preview names the festival date."""
    t, (name, when) = tag(), festival()
    shown = ask(env, f"Remind me to buy sweets {t} 2 days before {name} at 9:20 AM", f"{name} is on {ui.day(when)}", ui.day(when - timedelta(days=2)))
    saved(env, shown, t, title=f"buy sweets {t}", frequency="once", at_time="09:20", starts=when - timedelta(days=2), offsets=[0])
    question = quiet(env, f"Schedule cleaning {t} one day before {name}", f"{name} is on", "What time")
    shown = one(tap(env, question, "8 AM"))
    check(f"{name} is on {ui.day(when)}" in shown["body"]["text"], shown["body"]["text"])
    saved(env, shown, f"cleaning {t}", at_time="08:00", starts=when - timedelta(days=1))
    quiet(env, f"Remind me 2 days before {name} every year at 9 AM", "can’t repeat")
    shown = ask(env, f"Schedule Janmashtami lunch {t} on {day(40)} at 1:20 PM; none", "Janmashtami lunch")
    saved(env, shown, f"lunch {t}", at_time="13:20", starts=day(40))


def next_ekadashi(env):
    """Lunar dates are read from the published ones. A withheld date is named, and nothing outside the period is guessed."""
    quiet(env, "When is the next Ekadashi?", "no checked dates")
    lunar.publish(env, 11, -2, 60, (5, 35))
    lunar.publish(env, 11, -2, 60, (5, 35), months="amanta")
    lunar.publish(env, 26, -2, 60, (50,), withheld=(20,))
    text = quiet(env, "When is the next Ekadashi?", f"Shukla Ekadashi: {ui.day(day(5))}, in 5 days")["body"]["text"]
    check(text.count("Shukla Ekadashi") == 1 and "Krishna" not in text, text)
    quiet(env, "अगली कृष्ण एकादशी कब है?", f"around {ui.day(day(20))}", "too close to sunrise", ui.day(day(50)))
    quiet(env, "agli 5 ekadashi kab hai", ui.day(day(35)), f"to {ui.day(day(59))}")
    quiet(env, "How many days until the next Amavasya?", "no checked dates")


# -- replays of tests/corpus/language.json ---------------------------------------------------------------------------
# Every conversation of the corpus entries with origin "observed": sentences written for the December 2026 comprehension review, not messages
# of the owner. Each is sent word for word from its first message. An entry whose turns begin a longer conversation is checked at
# its turn of that one. A new observed entry with a context is replayed without a change here.
CORPUS = runpy.run_path(str(Path(__file__).resolve().parents[2] / "scripts/corpus-report.py"))
# Single messages of that review rated wrong on the release installed before M4 (language-baseline.json at commit adb9d11).
WRONG_BEFORE = ("UAT-UNS-010",)
CONFIRMED = ("UAT-CTX-002#4", "UAT-CTX-033#2")          # saved with the button: one reminder, and none
FIRST_OPEN = ("UAT-CTX-031#2",)       # "and the same for the day after": the corpus does not say whether the first preview stays open too


def conversations():
    """case name -> [[(message, corpus entry or None), ...], ...]"""
    entries = {(*e.get("context", ()), e["text"]): e for e in CORPUS["load"]()
               if e["origin"] == "observed" and e.get("context") or e["id"] in WRONG_BEFORE}
    found = {"new": [], "correct": [], "ask": [], "lunar": []}
    for turns, last in entries.items():
        if not any(other[:len(turns)] == turns for other in entries if other != turns):
            talk = [(text, entries.get(turns[:n])) for n, text in enumerate(turns, 1)]
            found["lunar" if any("Dashami" in text for text in turns) else "correct" if last["category"] == "edit-draft" else
                  "new" if last["expect"]["outcome"] == "do" and last["expect"]["kind"] != "aborted" else "ask"].append(talk)
    return found


def ahead(value):
    """The same words; only a full date that has passed gets the next year in which it lies ahead."""
    def later(match):
        year = int(match[1])
        while f"{year}{match[2]}" <= day().isoformat():
            year += 1
        return f"{year}{match[2]}"
    return re.sub(r"\b(20\d\d)(-\d\d-\d\d)\b", later, value) if isinstance(value, str) else value


def open_rows(env, first):
    """Proposals after request `first` that are not withdrawn, by id."""
    return {str(row[0]): row[1:] for row in env.q(
        "SELECT id,state,title,frequency,starts,to_char(at_time,'HH24:MI'),duration_minutes,offsets FROM beta.proposal "
        "WHERE request_id>%s AND state IN ('pending','active','paused') ORDER BY request_id", (first,))}


def turn_problems(entry, sent, before, after):
    """What differs from the corpus entry after its message: in the reply and in the proposals."""
    expect = {k: ahead(v) for k, v in CORPUS["resolve"](entry["expect"], day()).items()}
    reply, added, problems = sent["body"]["text"], [k for k in after if k not in before], []
    offered = [b["callback_data"].split("/")[1] for b in buttons(sent) if b["callback_data"].startswith("confirm/")]
    if expect["outcome"] != "do" or expect["kind"] == "aborted":
        if added:
            problems.append(f"drafted {[after[k] for k in added]}")
        if offered:
            problems.append("offers a confirmation")
        right = [CORPUS["ANSWERS"]["aborted"]] if expect["outcome"] == "do" else [CORPUS["ABOUT"][a] for a in expect["about"].split("/")]
        if CORPUS["GENERIC"].search(reply) or not any(re.search(r, reply, re.I | re.S) for r in right):
            problems.append(f"the reply is not about {expect.get('about', 'aborted')}")
        return problems
    if len(added) != 1 or offered != added:
        return [f"one new preview expected: proposals {[after[k] for k in added]}, {len(offered)} Confirm buttons"]
    kept = [k for k in before if k in after]
    if kept and entry["id"] not in FIRST_OPEN:
        problems.append(f"earlier previews still open: {[after[k] for k in kept]}")
    state, title, frequency, starts, clock, minutes, offsets = after[added[0]]
    got = dict(state=state, title=CORPUS["plain"](title), repeat="civil_" + frequency, date=starts.isoformat(), time=clock, duration=minutes)
    want = dict(state="pending", title=CORPUS["plain"](expect["title"]), repeat=expect["kind"], date=expect["date"], time=expect["time"],
                duration=expect.get("duration"))
    start, minutes = datetime.fromisoformat(f"{want['date']} {want['time']}"), want["duration"]
    until = f" to {ui.ending(start, minutes)} (IST) · {minutes} min" if minutes else " (IST)"
    shown = [f"{title}\n{ui.day(start)}, {ui.clock(start)}{until}"]
    if "offsets" in expect:
        got["offsets"], want["offsets"] = sorted(offsets), sorted(expect["offsets"])
        shown.append(f"Reminders: {ui.reminders(want['offsets'])}")
    problems += [f"{k} is {got[k]!r}, expected {want[k]!r}" for k in want if got[k] != want[k]]
    return problems + [f"the preview does not say {part!r}" for part in shown if part not in reply]


def send(env, text):
    """The one new message that answers `text`. A changed preview is an edit of the old one first, then a new message."""
    mark = env.api.mark()
    entries = say(env, text, timeout=60)
    if not any(e["method"] == "sendMessage" for e in entries):
        entries = settle(env, mark, 60, want=len(entries) + 1)
    return one(entries)


def confirm_replayed(env, sent, key):
    """Press Confirm: the row is active, with one date and one waiting reminder for each offset. Then cancel it in words."""
    press(env, *confirmation([sent]))
    state, title, _, starts, clock, _, offsets = open_rows(env, 0)[key]
    check(state == "active", f"{state} after Confirm")
    start = datetime.combine(starts, time.fromisoformat(clock), IST)
    check([r[0] for r in occurrences(env, key)] == [start], f"dates {occurrences(env, key)}")
    slots = env.q("SELECT s.minutes,s.due,s.state FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence WHERE o.rule=%s ORDER BY 1", (key,))
    check(slots == [(n, start - timedelta(minutes=n), "pending") for n in sorted(offsets)], f"reminder slots {slots}")
    press(env, *confirmation([ask(env, f"Cancel {title}", "Cancel", title)]))
    check(key not in open_rows(env, 0), "the saved schedule was not cancelled")


def first_dashami(env, question):
    """The answer "First date only": the preview has what was asked for in the conversation. Not confirmed; `replay` declines it."""
    entry = one(tap(env, question, "First date only"))
    if "Purnimanta or Amanta" in entry["body"]["text"]:
        entry = ask(env, "Purnimanta; ordinary")
    key = confirmation([entry])[1].split("/")[1]
    body, rows = entry["body"]["text"], open_rows(env, 0)
    check(all(part in body for part in ("yoga", "Krishna Dashami", ui.day(day(6)), "7:00 AM")), f"preview {body!r}")
    check(rows[key][:5] == ("pending", "yoga", "once", day(6), "07:00"), f"proposal {rows[key]}")
    return entry


def replay(env, talk):
    """One conversation from an empty state. Returns its mismatches, and leaves no question, preview or schedule behind."""
    first = env.q("SELECT coalesce(max(request_id),0) FROM beta.proposal")[0][0]
    said, problems, previews, rows = [], [], {}, {}
    try:
        for text, entry in talk:
            said.append(ahead(text))
            sent = send(env, said[-1])
            before, rows = rows, open_rows(env, first)
            shown = [sent]
            wrong = turn_problems(entry, sent, before, rows) if entry else []
            if any(row[0] != "pending" for row in rows.values()):
                wrong.append(f"saved without the button: {list(rows.values())}")
            if wrong:
                problems.append(f"{(entry or {}).get('id', '')} {' >> '.join(said)}: {'; '.join(wrong)}; reply {sent['body']['text']!r}")
            elif entry and entry["id"] in CONFIRMED:
                confirm_replayed(env, sent, next(k for k in rows if k not in before))
            elif entry and entry["expect"].get("about") == "approval":
                shown.append(first_dashami(env, sent))
            previews.update({b["callback_data"].split("/")[1]: (e["result"]["message_id"], b["callback_data"])
                             for e in shown for b in buttons(e) if b["callback_data"].startswith("cancel/")})
    except Exception as error:                                          # report every conversation, not only the first
        problems.append(f"{' >> '.join(said)}: {type(error).__name__}: {error}")
    if env.proc.poll() is not None:
        env.restart(kill=False)
    say(env, "/abort", timeout=60)
    for key in open_rows(env, first):
        if key in previews:
            press(env, *previews[key])
    left = list(open_rows(env, first).values())
    return problems + ([f"{' >> '.join(said)}: left open {left}"] if left else [])


def replay_all(name):
    def run(env):
        problems = [p for talk in conversations()[name] for p in replay(env, talk)]
        check(not problems, " | ".join(problems))
        check(unsettled(env) == 0, "a reply was left unsettled")
    return run


def replay_lunar(env):
    """The conversations about Krishna Dashami. The complete request is followed to its preview, on an invented period."""
    for months in ("purnimanta", "amanta"):
        lunar.publish(env, 25, -2, 60, (6, 35), months=months)
    replay_all("lunar")(env)


# The replays come first and leave no schedule: their conversations are about an empty calendar, and any other schedule could overlap.
CASES = [("NL-REPLAY-NEW", replay_all("new")), ("NL-REPLAY-CORRECT", replay_all("correct")), ("NL-REPLAY-ASK", replay_all("ask")),
         ("NL-REPLAY-LUNAR", replay_lunar),
         ("NL-HINDI-HELP", hindi_help), ("NL-HINDI-DAILY", hindi_daily), ("NL-HINGLISH-DAILY", hinglish_daily), ("NL-REFUSE", refuse), ("NL-QUOTED-TITLE", quoted_title),
         ("NL-QUOTED-COMMAND-WORDS", command_words_in_title), ("NL-LEFT-OVER-WORD", left_over_word),
         ("NL-HINDI-READ", hindi_read), ("NL-HINDI-LUNAR", hindi_lunar),
         ("NL-HINDI-CREATE", hindi_create), ("NL-HINGLISH-REMINDER", hinglish_reminder), ("NL-KAL", kal), ("NL-CAN-YOU", can_you),
         ("NL-READ-DAY", read_day), ("NL-EDIT-DRAFT", edit_draft), ("NL-EDIT-OVERLAP", edit_overlap), ("NL-OVERLAPS-EVERY-DAY", overlaps_every_day), ("NL-OLD-DRAFT-BUTTON", old_draft_button),
         ("NL-ANSWER-TYPED", answer_typed), ("NL-RESTART-FORGETS", restart_forgets), ("NL-LEARN-OR-SCHEDULE", learn_or_schedule),
         ("NL-MOVE-RULE", move_rule), ("NL-SKIP-ONE-DAY", skip_one_day), ("NL-TWO-MATCHES", two_matches), ("NL-AM-I-FREE", am_i_free),
         ("NL-CANCEL-ALL-ASKS", cancel_all_asks), ("NL-SAID-IN-PASSING", said_in_passing), ("NL-SEVERAL", several_requests), ("NL-OTHER-SCHEDULE", other_schedule),
         ("NL-COUNTED-DEADLINE", counted_deadline),
         ("NL-SAVED-HELP", saved_help), ("NL-FESTIVAL-DATE", festival_date), ("NL-BEFORE-FESTIVAL", before_festival), ("NL-NEXT-EKADASHI", next_ekadashi)]
