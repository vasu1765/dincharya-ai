"""Telegram UX journeys through the real worker, a disposable database and the local Bot API. Invented data only.
Run: scripts/l2test.py --suite ux. The cases build on each other's schedules only through their own unique titles."""
from datetime import datetime, timedelta
import json
import re
import time

from dincharya import telegram_ui as ui

from . import cases
from .cases import IST, approve, buttons, by_title, check, clarify, confirmation, next_minute_due, occurrences, press, rule, say, texts, unsettled


def tag():
    """A unique word without digits: a digit in a title could be a date or a time."""
    return cases.tag().translate(str.maketrans("0123456789", "ghijklmnop"))


def one(entries):
    """The single message a request got."""
    sent = [e for e in entries if e["method"] == "sendMessage"]
    check(len(sent) == 1, f"expected one message, got {texts(entries)}")
    body = sent[0]["body"]
    check(ui.units(body["text"]) <= 4096, "message too long")
    check(all(len(b["callback_data"].encode()) <= 64 for b in buttons(sent[0])), "callback data too long")
    return sent[0]


def ask(env, text, *expect):
    entry = one(say(env, text, timeout=60))
    for part in expect:
        check(part in entry["body"]["text"], f"{text!r}: expected {part!r} in {entry['body']['text']!r}")
    return entry


def tap(env, entry, name):
    data = next((b["callback_data"] for b in buttons(entry) if b["text"] == name), None)
    check(data, f"no {name!r} button: {[b['text'] for b in buttons(entry)]}")
    return press(env, entry["result"]["message_id"], data)


def toast(entries, text):
    check([e["method"] for e in entries] == ["answerCallbackQuery"] and entries[0]["body"]["text"] == text,
          f"expected only the notice {text!r}: {[(e['method'], e['body'].get('text')) for e in entries]}")


def proposals(env):
    return env.q("SELECT count(*) FROM beta.proposal")[0][0]


def clarify_buttons(env):
    """AM or PM by button: it leads to the ordinary preview, and pressing it again changes nothing."""
    t, before = tag(), proposals(env)
    question = ask(env, f"Schedule Yoga {t} tomorrow at 6; none", "Is that 6 AM or 6 PM?")
    check(proposals(env) == before, "a question created a schedule")
    shown = one(tap(env, question, "6 PM"))
    day = datetime.now(IST).date() + timedelta(days=1)
    check(f"Yoga {t}\n{ui.day(day)}, 6:00 PM (IST)" in shown["body"]["text"], f"preview {shown['body']['text']!r}")
    toast(tap(env, question, "6 PM"), ui.ANSWERED)
    toast(tap(env, question, "6 AM"), ui.ANSWERED)
    check(proposals(env) == before + 1, "a repeated answer created another preview")
    press(env, *confirmation([shown]))
    found = by_title(env, t)
    check(len(found) == 1 and found[0][1] == "active" and found[0][3] == "18:00:00", f"schedule {found}")
    check(unsettled(env) == 0, "a reply was left unsettled")


def clarify_typed(env):
    """The same questions answered by typing: day, then time."""
    t = tag()
    ask(env, f"Schedule Dentist {t}", "Which day?")
    ask(env, "tomorrow", "What time should it start?")
    shown = ask(env, "5:30 PM", f"Dentist {t}", "5:30 PM (IST)")
    press(env, shown["result"]["message_id"], next(b["callback_data"] for b in buttons(shown) if b["callback_data"].startswith("cancel/")))
    check(by_title(env, t)[0][1] == "cancelled", "preview not declined")


def clarify_old(env):
    """A new request replaces the question, and a restart forgets it. Old buttons say so and do nothing."""
    t, before = tag(), proposals(env)
    first = ask(env, f"Schedule Walk {t} tomorrow at 7", "7 AM or 7 PM")
    ask(env, "/help")                                   # reading something else keeps the question open
    second = ask(env, f"Schedule Walk {t} tomorrow at 7", "7 AM or 7 PM")
    toast(tap(env, first, "7 AM"), ui.EXPIRED)
    env.restart(kill=False)
    toast(tap(env, second, "7 AM"), "This question has expired. Please send the request again.")
    toast(press(env, second["result"]["message_id"], "ask/zzz/99999"), ui.EXPIRED)
    check(proposals(env) == before and unsettled(env) == 0, "an old button changed something")
    ask(env, "/help", "Schedule")


def clarify_other(env):
    """Reminder time, date order and the approval scope of a lunar request."""
    t = tag()
    entry = ask(env, f"Schedule Tabla {t} on 05/06/2027 at 7 PM; none")
    check(len(buttons(entry)) == 2, f"date order options {[b['text'] for b in buttons(entry)]}")
    entry = ask(env, f"Schedule Puja {t} every Shukla Ekadashi at 6 AM; none")
    asked = 0
    while buttons(entry) and not any(b["callback_data"].startswith("confirm/") for b in buttons(entry)) and asked < 4:
        entry, asked = one(tap(env, entry, buttons(entry)[0]["text"])), asked + 1
    check(asked >= 1 and "no checked dates" in entry["body"]["text"], f"lunar answers ended at {entry['body']['text']!r}")
    check(not by_title(env, t), "a question or an unavailable lunar schedule was saved")


def confirmation_text(env):
    """The preview and the edited confirmation name everything that is saved, and leave out what was not given."""
    t = tag()
    shown = ask(env, f"Schedule Yoga {t} every Monday, Wednesday and Friday at 7 PM for 45 minutes until 2028-06-30; 15 minutes before",
                f"Yoga {t}", "Every Mon, Wed and Fri at 7:00 PM, until 30 June 2028", "First dates: ", "Duration: 45 min, until 7:45 PM",
                "Reminders: 15 min before")
    done = texts(press(env, *confirmation([shown])))
    check(any(x.startswith(f"Confirmed · Yoga {t}\nEvery Mon, Wed and Fri at 7:00 PM, until 30 June 2028") for x in done), f"{done}")
    check(occurrences(env, by_title(env, t)[0][0]), "no dates")
    plain = ask(env, f"Schedule Call {t} tomorrow at 11 AM; none", "Reminders: none")
    for word in ("Duration", "unspecified", "revision", "Rule ID", "occurrence"):
        check(word not in plain["body"]["text"], f"{word!r} in {plain['body']['text']!r}")
    press(env, *confirmation([plain]))


def agenda(env):
    t = tag()
    approve(env, f"Schedule Lunch {t} tomorrow at 1 PM for 30 minutes; none")
    approve(env, f"Schedule Call {t} tomorrow at 5 PM; none")
    body = ask(env, "/tomorrow", "Tomorrow, ")["body"]["text"]
    lines = body.split("\n")
    check(f"1:00 PM to 1:30 PM · Lunch {t}" in lines and f"5:00 PM · Call {t}" in lines, f"agenda {body!r}")
    check("unspecified" not in body, "an absent length is mentioned")
    week = ask(env, "/week", "Next 7 days", f"5:00 PM · Call {t}")["body"]["text"]
    check(ask(env, "what's on this week")["body"]["text"] == week, "the question and the command differ")
    ask(env, "/today", "Today, ")


def filters(env):
    t = tag()
    approve(env, f"Schedule Reading {t} every Sunday at 8 AM; none")
    approve(env, f"Schedule Standup {t} every day at 10 AM; none")
    named = ask(env, f"/rules reading {t}", f"1. Reading {t}", "Every Sunday at 8:00 AM")["body"]["text"]
    check("Standup" not in named, f"filter by name {named!r}")
    weekly = ask(env, "/rules weekly", f"Reading {t}")["body"]["text"]
    check(f"Standup {t}" not in weekly, "a daily schedule is listed as weekly")
    ask(env, "/rules nothing-like-this", "No active schedule matches")
    shown = one(say(env, f"Pause Standup {t}"))
    press(env, *confirmation([shown]))
    check(rule(env, by_title(env, f"Standup {t}")[0][0])[0] == "paused", "not paused by name")
    ask(env, "/rules paused", f"Standup {t}")
    check(f"Standup {t}" not in ask(env, "/rules")["body"]["text"], "a paused schedule is listed as active")
    both = ask(env, f"Cancel {t}", "Which one do you want to cancel?") if len(
        [r for r in by_title(env, t) if r[1] == "active"]) > 1 else one(say(env, f"Cancel Reading {t}"))
    check(buttons(both), "no way to continue")


def sun(env):
    """Sunrise and sunset beside the Tithi, for a remembered date, a detailed one and today."""
    text = ask(env, "What was the tithi in Delhi on 2023-12-06?")["body"]["text"]
    check(re.search(r"Sunrise: 7:0\d AM · Sunset: 5:2\d PM\nTithi at sunrise: Krishna Navami", text), f"historical {text!r}")
    check("Sunrise: 7:0" in ask(env, "/details What was the tithi in Delhi on 2023-12-06?")["body"]["text"], "no sunrise in the details")
    today = ask(env, "/panchang")["body"]["text"]
    check(re.search(r"Sunrise: \d:\d\d AM · Sunset: \d:\d\d PM", today), f"today {today!r}")


def clause_kept(env):
    """A limit after a semicolon is asked about and saved, not left out."""
    t = tag()
    entry = ask(env, f"Schedule Yoga {t} every 2 weeks on Friday at 4:10 AM; for 3 times", "for 3 times")
    shown = one(tap(env, entry, "Yes, for 3 times"))
    press(env, *confirmation([shown]))
    check(len(occurrences(env, by_title(env, t)[0][0])) == 3, f"dates {occurrences(env, by_title(env, t)[0][0])}")


def same_name(env):
    """Two schedules with one title and time: numbered, told apart by their length, and named again before confirming."""
    t = tag()
    for length in ("30 minutes", "60 minutes"):
        entry = one(say(env, f"Schedule Tea {t} on {'Monday' if length[0] == '3' else 'Tuesday'} at 3:15 AM for {length}; none"))
        press(env, *confirmation([entry]))
    entry = ask(env, f"Cancel Tea {t}", f"1. Tea {t}", f"2. Tea {t}", "30 min", "1 hour")
    number = next(b["text"][0] for b in buttons(entry) if b["text"][0] + ". " in entry["body"]["text"]
                  and "1 hour" in entry["body"]["text"].split(b["text"][0] + ". ")[1].split("\n")[1])
    ask(env, f"Tea {t}", ui.UNCLEAR)
    shown = ask(env, number, f"Cancel Tea {t}?", "1 hour")
    press(env, *confirmation([shown]))
    left = ask(env, f"/rules tea {t}", "30 min")["body"]["text"]
    check("1 hour" not in left, f"the wrong schedule was cancelled: {left!r}")


def reminder_words(env):
    """The full title wins; words that may mean only the reminders are asked about before anything is drafted."""
    t = tag()
    approve(env, f"Schedule Gita {t} every day at 6 AM; 15 minutes before")
    approve(env, f'Schedule "Gita {t} Reminder" every day at 9 PM; none')
    before = proposals(env)
    shown = ask(env, f"Cancel Gita {t} Reminder", f"Cancel Gita {t} Reminder?", "9:00 PM")
    press(env, shown["result"]["message_id"], next(b["callback_data"] for b in buttons(shown) if b["callback_data"].startswith("cancel/")))
    entry = ask(env, f"Stop Gita {t} reminders", "only the reminders")
    check(proposals(env) == before + 1, "a question drafted a change")
    entry = one(tap(env, entry, "Only the reminders"))
    check(f"Changing: Gita {t}\n" in entry["body"]["text"] and proposals(env) == before + 1, f"{entry['body']['text']!r}")


def modify_new_request(env):
    """A new request while a replacement waits for its time is handled as a new request."""
    t = tag()
    approve(env, f"Schedule Sitar {t} every day at 8 PM; none")
    rule_id = by_title(env, t)[0][0]
    ask(env, f"/modify {rule_id} Schedule Sitar {t} tomorrow", "What time should it start?")
    entry = ask(env, "I want to learn Algebra")
    check("Sitar" not in entry["body"]["text"] and not any(b["callback_data"].startswith("confirm/") for b in buttons(entry)),
          f"swallowed: {entry['body']['text']!r}")
    ask(env, "5:30 PM")                                     # the question is closed
    check(len(by_title(env, t)) == 1, "a replacement was drafted")


def settings_help(env):
    entry = ask(env, "/settings", "Usual reminders")
    ask(env, "/settings help", "Purnimanta", "Amanta", "Adhika")
    entry = ask(env, "/settings default_duration", "length")
    check(buttons(entry), "no values to choose")
    shown = one(tap(env, entry, buttons(entry)[0]["text"]))
    done = press(env, shown["result"]["message_id"], buttons(shown)[0]["callback_data"])
    check(any("Settings approved" in x for x in texts(done)) and unsettled(env) == 0, f"{texts(done)}")


def cancel_paused(env):
    """A paused schedule is cancelled from the paused list or by its name, without resuming it, and stays cancelled."""
    t = tag()
    approve(env, f"Schedule Walk {t} every day at 2:05 AM; none")
    approve(env, f"Schedule Swim {t} every 2 weeks on Friday at 2:10 AM; none")
    for name in ("Walk", "Swim"):
        press(env, *confirmation([one(say(env, f"Pause {name} {t}"))]))
        check(by_title(env, f"{name} {t}")[0][1] == "paused", f"{name} not paused")
    listed = ask(env, "/rules paused", f"Walk {t}", f"Swim {t}")
    first = one(tap(env, listed, f"Cancel Walk {t}"))
    check(f"Cancel Walk {t}?" in first["body"]["text"], f"preview {first['body']['text']!r}")
    kept = next(b["callback_data"] for b in buttons(first) if b["text"] == "Keep it")
    press(env, first["result"]["message_id"], kept)
    check(by_title(env, f"Walk {t}")[0][1] == "paused", "Keep it changed the schedule")
    press(env, *confirmation([one(tap(env, ask(env, "/rules paused"), f"Cancel Walk {t}"))]))
    env.restart(kill=False)
    press(env, *confirmation([one(say(env, f"Cancel Swim {t}"))]))
    for name in ("Walk", "Swim"):
        state = [r[1] for r in by_title(env, f"{name} {t}") if r[1] in ("active", "paused")]
        check(state == [] and not occurrences(env, by_title(env, f"{name} {t}")[0][0]), f"{name} not cancelled: {state}")
    check(unsettled(env) == 0, "unfinished replies")


def skip_plain(env):
    """One date of a plain daily and a plain weekly schedule is skipped or moved; the other dates and a restart keep it so."""
    t, today = tag(), datetime.now(IST).date()
    approve(env, f"Schedule Row {t} every day at 1:05 AM for 20 minutes; at start")
    approve(env, f"Schedule Ride {t} every {today + timedelta(days=3):%A} at 1:40 AM for 20 minutes; none")
    row, ride = by_title(env, f"Row {t}")[0][0], by_title(env, f"Ride {t}")[0][0]
    days = lambda key: [s[0].astimezone(IST).replace(tzinfo=None) for s in occurrences(env, key)]
    at = lambda n, h, m: datetime(today.year, today.month, today.day, h, m) + timedelta(days=n)
    before = days(row)
    press(env, *confirmation([ask(env, f"/skip-occurrence {row} {today + timedelta(days=2)} 01:05", f"Skip Row {t} once?")]))
    check(days(row) == [d for d in before if d != at(2, 1, 5)], "more or less than one date skipped")
    left = env.q("SELECT count(*) FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence WHERE o.rule=%s AND o.starts::date=%s::date "
                 "AND NOT o.enabled AND s.state<>'cancelled'", (row, at(2, 1, 5)))[0][0]
    check(left == 0, "a skipped date still has a reminder")
    ask(env, f"/move-occurrence {row} {today + timedelta(days=4)} 01:05 {today + timedelta(days=5)} 01:05", "already has a date at that time")
    ask(env, f"/move-occurrence {row} {today + timedelta(days=4)} 01:05 {today + timedelta(days=3)} 01:45", "overlaps something else")
    weekly = days(ride)
    press(env, *confirmation([ask(env, f"/move-occurrence {ride} {today + timedelta(days=3)} 01:40 {today + timedelta(days=4)} 02:40", "once?")]))
    check(days(ride) == sorted([d for d in weekly if d != at(3, 1, 40)] + [at(4, 2, 40)]), "the weekly date did not move")
    env.restart(kill=False)
    press(env, *confirmation([one(say(env, f"Pause Row {t}"))]))
    press(env, *confirmation([one(tap(env, ask(env, "/rules paused"), f"Resume Row {t}"))]))
    check(days(row) == [d for d in before if d != at(2, 1, 5)], "the skipped date came back")
    violations = env.q("SELECT kind,reason FROM e0034_restore.violations('beta')")
    check(violations == [], f"restore check {violations}")
    check(unsettled(env) == 0, "unfinished replies")


def starts(env, key):
    """The future dates of one schedule, as local date and time."""
    return [s[0].astimezone(IST).replace(tzinfo=None) for s in occurrences(env, key)]


def at(n, hour, minute):
    today = datetime.now(IST).date()
    return datetime(today.year, today.month, today.day, hour, minute) + timedelta(days=n)


def change_date(env, key, old, new=None):
    """Skip one date of a schedule, or move it to `new`."""
    words = f"/{'move' if new else 'skip'}-occurrence {key} {old:%Y-%m-%d %H:%M}" + (f" {new:%Y-%m-%d %H:%M}" if new else "")
    press(env, *confirmation([ask(env, words, "once?")]))


def clean(env, lost=0):
    violations = env.q("SELECT kind,reason FROM e0034_restore.violations('beta')")
    check(violations == [], f"restore check {violations}")
    check(unsettled(env) == lost, "unfinished replies")


def replace_after_skip(env):
    """A schedule with skipped and moved dates is replaced. The preview says which single-date changes are lost."""
    t = tag()
    approve(env, f"Schedule Oboe {t} every day at 2:20 AM; at start")
    approve(env, f"Schedule Harp {t} every 2 weeks on {at(3, 0, 0):%A} at 2:50 AM; none")
    oboe, harp = by_title(env, f"Oboe {t}")[0][0], by_title(env, f"Harp {t}")[0][0]
    change_date(env, oboe, at(2, 2, 20))
    change_date(env, oboe, at(3, 2, 20), at(3, 2, 35))
    change_date(env, oboe, at(3, 2, 35), at(4, 2, 38))                       # moved twice: only where it is now counts
    before = starts(env, oboe)
    ask(env, f"Change Oboe {t}", "Send the new version in full")
    shown = ask(env, f"Replace with Schedule Oboe {t} every day at 2:25 AM; at start", "Single-date changes are not kept",
                f"Skipped: {ui.day(at(2, 0, 0))}, 2:20 AM", f"Moved: {ui.day(at(3, 0, 0))}, 2:20 AM to {ui.day(at(4, 0, 0))}, 2:38 AM")
    check("2:35 AM" not in shown["body"]["text"] and "more" not in shown["body"]["text"], f"{shown['body']['text']!r}")
    press(env, shown["result"]["message_id"], next(b["callback_data"] for b in buttons(shown) if b["callback_data"].startswith("cancel/")))
    check(starts(env, oboe) == before, "Cancel changed the schedule")
    for n in (5, 6):
        change_date(env, oboe, at(n, 2, 20))
    ask(env, f"Change Oboe {t}", "Send the new version in full")
    shown = ask(env, f"Replace with Schedule Oboe {t} every day at 2:25 AM; at start", "and 1 more")
    press(env, *confirmation([shown]))
    new = next(r[0] for r in by_title(env, f"Oboe {t}") if r[1] == "active")
    check(new != oboe and not starts(env, oboe), "the old schedule still has dates")
    check(all(at(n, 2, 25) in starts(env, new) for n in range(2, 8)), "the new schedule misses a date")
    shown = ask(env, f"/modify {new} Schedule Oboe {t} every day at 2:30 AM; at start", "2:30 AM")
    check("Single-date" not in shown["body"]["text"], "names changes that do not exist")
    first = starts(env, harp)[0]            # two weeks count from this week's Monday, so it can be 3 or 10 days away
    moved = first + timedelta(days=2, minutes=5)
    change_date(env, harp, first, moved)
    ask(env, f"Change Harp {t}", "Send the new version in full")
    press(env, *confirmation([ask(env, f"Replace with Schedule Harp {t} every 2 weeks on {at(3, 0, 0):%A} at 2:50 AM; none", "Moved: ")]))
    new = next(r[0] for r in by_title(env, f"Harp {t}") if r[1] == "active")
    check(starts(env, new)[0] == first and moved not in starts(env, new), f"{starts(env, new)[:3]}")
    env.restart(kill=False)
    check(starts(env, new)[0] == first and not starts(env, harp), "a restart changed the dates")
    clean(env)


def replace_length(env):
    """The one ordinary refusal left says what is missing."""
    t = tag()
    approve(env, f"Schedule Viola {t} every day at 3:05 AM for 5 minutes; none")
    ask(env, f"Change Viola {t}", "Send the new version in full")
    ask(env, f"Replace with Schedule Viola {t} every day at 3:06 AM; none", "The current schedule lasts 5 min", "for 5 minutes")


def moved_paused(env):
    """Pause and resume keep a skipped and a moved date. A paused schedule with a moved date can be cancelled."""
    t = tag()
    approve(env, f"Schedule Flute {t} every day at 3:10 AM; at start")
    key = by_title(env, f"Flute {t}")[0][0]
    change_date(env, key, at(2, 3, 10))
    change_date(env, key, at(3, 3, 10), at(3, 3, 12))
    before = starts(env, key)
    approve(env, f"Schedule Visit {t} on {at(2, 0, 0):%Y-%m-%d} at 3:10 AM; none")       # uses the skipped time
    press(env, *confirmation([one(say(env, f"Pause Flute {t}"))]))
    press(env, *confirmation([one(tap(env, ask(env, "/rules paused"), f"Resume Flute {t}"))]))
    check(starts(env, key) == before, "resume changed the dates")
    open_slots = env.q("SELECT count(*) FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence WHERE o.rule=%s AND s.state='pending' "
                       "AND o.starts>now()", (key,))[0][0]
    check(open_slots == len(before), f"{open_slots} reminders for {len(before)} dates")
    press(env, *confirmation([one(say(env, f"Pause Flute {t}"))]))
    approve(env, f"Schedule Errand {t} on {at(3, 0, 0):%Y-%m-%d} at 3:12 AM; none")      # uses the moved time while paused
    refused = one(tap(env, ask(env, "/rules paused"), f"Resume Flute {t}"))
    check("overlap" in refused["body"]["text"], f"{refused['body']['text']!r}")
    press(env, *confirmation([one(say(env, f"Cancel Flute {t}"))]))
    check(by_title(env, f"Flute {t}")[0][1] == "cancelled" and not starts(env, key), "not cancelled")
    clean(env)


def skip_yearly(env):
    """The one coming date of a yearly schedule is moved, then skipped, and does not come back."""
    t = tag()
    approve(env, f"Schedule Gala {t} every year on {at(40, 0, 0):%m-%d} at 3:20 AM; none")
    key = by_title(env, f"Gala {t}")[0][0]
    check(starts(env, key)[0] == at(40, 3, 20), f"{starts(env, key)}")
    later = starts(env, key)[1:]
    change_date(env, key, at(40, 3, 20), at(42, 3, 25))
    check(starts(env, key) == [at(42, 3, 25)] + later, f"moved {starts(env, key)}")
    change_date(env, key, at(42, 3, 25))
    env.restart(kill=False)
    check(starts(env, key) == later, f"skipped {starts(env, key)}")
    ask(env, f"/rules gala {t}", f"Gala {t}")
    clean(env)


def skip_held(env):
    """A date that is on hold is answered through its question. The question is asked again when another change ended its buttons."""
    t = tag()
    approve(env, f"Schedule Choir {t} every day at 3:30 AM; none")
    key = by_title(env, f"Choir {t}")[0][0]
    held, name = at(5, 3, 30), f"Guests {t}"
    # As when a date first comes within reach after the other appointment was made.
    env.admin.execute("DELETE FROM beta.occurrence WHERE rule=%s AND starts=%s", (key, held.replace(tzinfo=IST)))
    approve(env, f"Schedule {name} on {held:%Y-%m-%d} at 3:30 AM; none")

    def projected():
        mark = env.api.mark()
        env.restart(kill=False)
        time.sleep(4)
        return [e for e in env.api.since(mark, ("sendMessage",)) if f"Choir {t}" in e["body"]["text"]]

    question = projected()
    check(len(question) == 1 and "on hold" in question[0]["body"]["text"], f"{texts(question)}")
    ask(env, f"/skip-occurrence {key} {held:%Y-%m-%d %H:%M}", "on hold because of an overlap", "press Review", "Skip")
    dismissed = tap(env, question[0], "Dismiss")
    check("Review" in dismissed[0]["body"]["text"], f"{dismissed}")
    tap(env, question[0], "Review")                          # /held asks again although this question is still open
    listed = ask(env, "/held", f"Choir {t}", "is on hold")
    check("more" not in listed["body"]["text"] and [b["text"] for b in buttons(listed)] == ["Review"], f"{listed['body']}")
    # The worker dies while the question is on its way, so Telegram delivers the same /held again (TD-01).
    env.api.add_fault("deliver-kill", contains="is on hold")
    mark = env.api.mark()
    env.api.user_send("/held")
    check(env.api.wait_for(mark, lambda e: "is on hold" in e["body"].get("text", ""), 40), "no question")
    env.proc.wait(10)
    env.restart(kill=False)
    time.sleep(5)
    after = env.api.sent_texts(mark)                        # the crash is told: "My answer from ... may not have arrived"
    check(len([x for x in after if "is on hold" in x]) == 1 and all("My answer from" in x for x in after[1:]), f"a repeated /held: {after}")
    listed = ask(env, "/held", f"Choir {t}", "is on hold")
    check({b["text"] for b in buttons(one(tap(env, listed, "Review")))} == {"Approve", "Skip", "Details"}, "Review gave no answer buttons")
    change_date(env, key, at(6, 3, 30))
    again = projected()
    check(len(again) == 1 and "on hold" in again[0]["body"]["text"], f"not asked again: {texts(again)}")
    offer = one(tap(env, ask(env, "/held", f"Choir {t}"), "Review"))
    tap(env, offer, "Skip")
    ask(env, "/held", "Nothing on hold needs an answer now.")
    check(not projected(), "asked after Skip")
    press(env, *confirmation([one(say(env, f"Pause Choir {t}"))]))
    press(env, *confirmation([one(tap(env, ask(env, "/rules paused"), f"Resume Choir {t}"))]))
    check(held not in starts(env, key) and at(6, 3, 30) not in starts(env, key) and at(7, 3, 30) in starts(env, key), "wrong dates")
    clean(env, lost=1)                                       # the one the worker died on


def move_near(env):
    """A date is moved so near that its reminder time has passed: the preview says that no reminder comes, and so does the confirmation."""
    t, lost = tag(), unsettled(env)
    approve(env, f"Schedule Cello {t} every day at 3:40 AM; 1 day before")
    approve(env, f"Schedule Tabla {t} every day at 3:44 AM; 5 minutes before")
    cello, tabla = by_title(env, f"Cello {t}")[0][0], by_title(env, f"Tabla {t}")[0][0]
    soon = datetime.now(IST).replace(second=0, microsecond=0, tzinfo=None) + timedelta(minutes=57)
    none = "No reminder will be sent for this date."
    shown = ask(env, f"/move-occurrence {cello} {at(3, 3, 40):%Y-%m-%d %H:%M} {soon:%Y-%m-%d %H:%M}",
                "Too late for this date, not sent: 1 day before", none)
    done = press(env, *confirmation([shown]))
    check(any("Moved once" in x and none in x for x in texts(done)), f"{texts(done)}")
    check(soon in starts(env, cello), "not moved")
    shown = ask(env, f"/move-occurrence {cello} {at(4, 3, 40):%Y-%m-%d %H:%M} {at(4, 3, 50):%Y-%m-%d %H:%M}", "once?")
    check("Too late" not in shown["body"]["text"] and none not in shown["body"]["text"], f"{shown['body']['text']!r}")
    # In time in the preview, too late at the tap.
    near = datetime.now(IST).replace(second=0, microsecond=0, tzinfo=None) + timedelta(minutes=6)
    shown = ask(env, f"/move-occurrence {tabla} {at(3, 3, 44):%Y-%m-%d %H:%M} {near:%Y-%m-%d %H:%M}", "once?")
    check(none not in shown["body"]["text"], f"{shown['body']['text']!r}")
    time.sleep(max(0, (near - timedelta(minutes=5) - datetime.now(IST).replace(tzinfo=None)).total_seconds()) + 1)
    done = press(env, *confirmation([shown]))
    check(any("Moved once" in x and none in x for x in texts(done)), f"{texts(done)}")
    clean(env, lost)


def held_not_sent(env):
    """/held could not send its question: the answer page that is already open still works."""
    t, lost = tag(), unsettled(env)
    approve(env, f"Schedule Sitar {t} every day at 3:55 AM; none")
    key = by_title(env, f"Sitar {t}")[0][0]
    held = at(5, 3, 55)
    env.admin.execute("DELETE FROM beta.occurrence WHERE rule=%s AND starts=%s", (key, held.replace(tzinfo=IST)))
    approve(env, f"Schedule Lunch {t} on {held:%Y-%m-%d} at 3:55 AM; none")
    env.restart(kill=False)
    time.sleep(4)
    offer = one(tap(env, ask(env, "/held", f"Sitar {t}", "is on hold"), "Review"))
    env.api.add_fault("drop", contains="is on hold")
    say(env, "/held", timeout=60)
    check(env.q("SELECT o.state FROM beta.occurrence_offer o WHERE o.rule=%s", (key,)) == [("offered",)], "the open answer page was closed")
    ask(env, "/date")
    tap(env, offer, "Skip")
    check(env.q("SELECT decision FROM beta.occurrence_decision d JOIN beta.occurrence_review r ON r.id=d.review WHERE r.rule=%s", (key,))
          == [("skipped",)], "the open answer page did not work")
    clean(env, lost)


def status_health(env):
    """/status shows the facts of the host script. Without them, or with a broken file, the bot starts, answers and sends as before."""
    t, lost, path = tag(), unsettled(env), env.stage.root / "host-status.json"
    unknown = "Last backup, maintenance and restore check: not known"
    ask(env, "/status", "Reminders waiting to be sent: ", unknown, "Approval ends: ")
    done = datetime.now(IST).replace(hour=3, minute=31, second=0, microsecond=0)
    path.write_text(json.dumps(dict(maintenance=done.timestamp(), check=done.timestamp(), passed=None)))
    ask(env, "/status", f"Last backup and maintenance: {ui.day(done)}, 3:31 AM", "Weekly restore check: FAILED", "Last passed: never")
    path.write_text("{")
    env.restart(kill=False)
    due = next_minute_due()
    approve(env, f"Schedule Bell {t} on {due:%Y-%m-%d} at {due:%H:%M}; at start")
    ask(env, "/status", unknown)
    key, end = by_title(env, f"Bell {t}")[0][0], time.monotonic() + 150
    while cases.slot_state(env, key) != ["sent"] and time.monotonic() < end:
        time.sleep(1)
    check(cases.slot_state(env, key) == ["sent"], f"the reminder did not come: {cases.slot_state(env, key)}, worker {env.proc.poll()} {env.worker_cause()}")
    path.unlink()
    clean(env, lost)


CASES = [("UX-STATUS-HEALTH", status_health),        # first: a killed worker of a later case can end the bot after two minutes
         ("UX-CLARIFY-MISSING-TIME", clarify), ("UX-CLARIFY-BUTTON", clarify_buttons), ("UX-CLARIFY-TYPED", clarify_typed),
         ("UX-CLARIFY-OLD", clarify_old), ("UX-CLARIFY-OTHER", clarify_other), ("UX-CONFIRMATION", confirmation_text),
         ("UX-AGENDA", agenda), ("UX-FILTERS", filters), ("UX-SUN", sun), ("UX-SETTINGS", settings_help),
         ("UX-CLAUSE-KEPT", clause_kept), ("UX-SAME-NAME", same_name), ("UX-REMINDER-WORDS", reminder_words),
         ("UX-MODIFY-NEW-REQUEST", modify_new_request), ("UX-CANCEL-PAUSED", cancel_paused),
         ("UX-SKIP-PLAIN", skip_plain), ("UX-REPLACE-AFTER-SKIP", replace_after_skip), ("UX-REPLACE-LENGTH", replace_length),
         ("UX-MOVED-PAUSED", moved_paused), ("UX-SKIP-YEARLY", skip_yearly), ("UX-SKIP-HELD", skip_held),
         ("UX-MOVE-NEAR", move_near), ("UX-HELD-NOT-SENT", held_not_sent)]
