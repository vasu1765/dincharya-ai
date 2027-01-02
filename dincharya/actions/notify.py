"""What the phone says about reminders: the chosen channel, the alarms it has set, and the receipts shown, Done and Later.
Contract: docs/engineering/m12/NOTIFY.md section 3. The database decides; each receipt counts once (e0051)."""
from datetime import datetime
from uuid import UUID

from dincharya import daily_notice, telegram_ui as ui
from dincharya.actions import Invalid, Kind, Refused
from dincharya.feedback_intent import IST

CHANNELS = ("telegram", "phone_first", "both")
MOST = 200              # alarms of one phone
SHORT, LONG = 60, 7 * 86400


def _only(fields, *names):
    extra = set(fields) - set(names)
    if extra:
        raise Invalid(f"{sorted(extra)[0]} is not known here")


def _uuid(fields, name):
    try:
        if isinstance(fields.get(name), str):
            return str(UUID(fields[name]))
    except ValueError:
        pass
    raise Invalid(f"{name} must be a UUID")


def _number(value, name):
    """The id of a reminder, which is text in the API."""
    if isinstance(value, str) and value.isascii() and value.isdigit() and 0 < len(value) < 19 and int(value):
        return int(value)
    raise Invalid(f"{name} must be the id of a reminder")


def check_channel(fields):
    _only(fields, "channel", "phone")
    if fields.get("channel") not in CHANNELS:
        raise Invalid("channel must be telegram, phone_first or both")
    return dict(channel=fields["channel"], phone=_uuid(fields, "phone"))


def check_armed(fields):
    _only(fields, "phone", "reminders")
    ids = fields.get("reminders")
    if not isinstance(ids, list) or len(ids) > MOST:
        raise Invalid(f"reminders must be a list of at most {MOST}")
    return dict(phone=_uuid(fields, "phone"), reminders=sorted({_number(value, "reminders") for value in ids}))


def check_receipt(*more):
    def check(fields):
        _only(fields, "phone", "reminder", "at", *more)
        try:
            at = datetime.fromisoformat(fields.get("at"))
            if at.tzinfo is None or not 2020 <= at.year <= 2100:
                raise ValueError
        except (TypeError, ValueError):
            raise Invalid("at must be a time with its offset") from None
        clean = dict(phone=_uuid(fields, "phone"), reminder=_number(fields.get("reminder"), "reminder"), at=at.isoformat())
        if "minutes" in more:
            if type(fields.get("minutes")) is not int or fields["minutes"] not in (10, 60):
                raise Invalid("minutes must be 10 or 60")
            clean["minutes"] = fields["minutes"]
        if fields.get("repeat") is not None:
            clean["repeat"] = _uuid(fields, "repeat")
        return clean
    return check


def _result(outcome):
    return dict(type="reminder", outcome=outcome)


def run_channel(do, fields):
    do.conn.execute("SELECT beta.choose_phone(%s,%s,%s,%s)", (do.owner, do.bot, fields["channel"], UUID(fields["phone"])))
    return _result("stored")


def run_armed(do, fields):
    mine, = do.conn.execute("SELECT beta.arm_phone(%s,%s,%s,%s)", (do.owner, do.bot, UUID(fields["phone"]), fields["reminders"])).fetchone()
    if not mine:
        raise Refused("changed", "Reminders are not set for this phone.")
    return _result("stored")


def run_receipt(what):
    def run(do, fields):
        repeat = fields.get("repeat")
        outcome, title, starts, again, messages, replaced = do.conn.execute(
            "SELECT * FROM beta.phone_press(%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (do.owner, do.bot, UUID(str(do.action)), UUID(fields["phone"]), fields["reminder"], what, datetime.fromisoformat(fields["at"]),
             fields.get("minutes"), repeat and UUID(repeat))).fetchone()
        if what != "shown" and outcome == "stored":
            _tell_telegram(do.review, what, daily_notice.reminder_text(title, starts), again, messages or (), replaced or ())
        return _result(outcome)
    return run


def _tell_telegram(review, what, text, again, messages, replaced):
    """The messages of this reminder say what was pressed on the phone. A failed edit changes nothing: a press there counts once as well."""
    done = what == "done"
    line = "Done on the phone." if done else f"Again at {ui.clock(again.astimezone(IST))} on the phone." if again else None
    for message in messages if line else ():
        daily_notice._edit(review, message, f"{text}\n{line}", [] if done else [[daily_notice.DONE]])
    for message in set(replaced) - set(messages):
        daily_notice._edit(review, message, f"{text}\n{'Done on the phone.' if done else daily_notice.REPLACED}", [])


KINDS = {
    "reminder.channel": Kind(check_channel, run_channel, lifetime=SHORT),
    "reminder.armed": Kind(check_armed, run_armed, lifetime=SHORT),
    "reminder.shown": Kind(check_receipt("repeat"), run_receipt("shown"), lifetime=LONG),
    "reminder.done": Kind(check_receipt(), run_receipt("done"), lifetime=LONG),
    "reminder.later": Kind(check_receipt("minutes"), run_receipt("later"), lifetime=LONG),
}
