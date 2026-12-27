"""Telegram UX journeys through the real worker, a disposable database and the local Bot API. Invented data only.
Run: scripts/l2test.py --suite ux. The cases build on each other's schedules only through their own unique titles."""
from datetime import datetime, timedelta
import re

from dincharya import telegram_ui as ui

from . import cases
from .cases import IST, approve, buttons, by_title, check, clarify, confirmation, occurrences, press, rule, say, texts, unsettled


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


CASES = [("UX-CLARIFY-MISSING-TIME", clarify), ("UX-CLARIFY-BUTTON", clarify_buttons), ("UX-CLARIFY-TYPED", clarify_typed),
         ("UX-CLARIFY-OLD", clarify_old), ("UX-CLARIFY-OTHER", clarify_other), ("UX-CONFIRMATION", confirmation_text),
         ("UX-AGENDA", agenda), ("UX-FILTERS", filters), ("UX-SUN", sun), ("UX-SETTINGS", settings_help),
         ("UX-CLAUSE-KEPT", clause_kept), ("UX-SAME-NAME", same_name), ("UX-REMINDER-WORDS", reminder_words),
         ("UX-MODIFY-NEW-REQUEST", modify_new_request), ("UX-CANCEL-PAUSED", cancel_paused),
         ("UX-SKIP-PLAIN", skip_plain)]
