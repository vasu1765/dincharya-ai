"""Ordinary sentences in English, Hindi and Hinglish through the real worker, a disposable database and the local Bot API.
Invented data only. Run: scripts/l2test.py --suite language. The learning schema is installed; learning starts off, as for `study`.

To add a case for a work package of M4: write a function that takes `env`, use the helpers below and those
of ux.py (`tap` presses an answer button), and add it to CASES under its NL- id from docs/engineering/M4-ASSIGNMENTS.md. Never copy a
sentence from tests/corpus/unseen.json: its texts stay unread."""
from datetime import datetime, timedelta

from . import study
from .cases import IST, buttons, by_title, check, confirmation, press, unsettled
from .ux import ask, proposals, tag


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
    quiet(env, "Play some music", "I can’t help with that")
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
    quiet(env, f"Schedule {t} or tea tomorrow at 5 PM", "Which activity")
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


def learn_or_schedule(env):
    """Learning something at a given time is neither a goal nor a schedule until the owner says which."""
    study.on(env)
    t = tag()
    quiet(env, f"I want to learn {t} tomorrow at 6 AM", "learning goal", "calendar")
    check(env.q("SELECT count(*) FROM adhyayan.goal WHERE title LIKE %s", (f"%{t}%",)) == [(0,)], "saved as a goal")
    ask(env, f"I want to learn {t}", "By when?")
    ask(env, "/abort")


CASES = [("NL-HINDI-DAILY", hindi_daily), ("NL-HINGLISH-DAILY", hinglish_daily), ("NL-REFUSE", refuse), ("NL-QUOTED-TITLE", quoted_title),
         ("NL-QUOTED-COMMAND-WORDS", command_words_in_title), ("NL-LEFT-OVER-WORD", left_over_word),
         ("NL-HINDI-READ", hindi_read), ("NL-HINDI-LUNAR", hindi_lunar), ("NL-LEARN-OR-SCHEDULE", learn_or_schedule)]
