"""The morning message, and Later and Done on ordinary reminders. The database decides what is due (e0040_00); see
docs/engineering/M5-COMPANION.md. Nothing here may stop or delay the ordinary reminders."""
from datetime import datetime

from dincharya import telegram_ui as ui
from dincharya.attended_gateway import identity, positive, private
from dincharya.feedback_intent import IST
from dincharya.lunar_continuity import _not_sent

EVERY = 5       # seconds between looks
RETRY = 60      # after an error; for one message, when Telegram certainly got nothing
FRESH = 30      # the prepared morning text is sent within this time, or prepared again
CALENDAR = 10   # seconds for its calendar lines
DONE = ("Done", "rem/done")
BUTTONS = ui.keyboard([[("Later 10 min", "rem/10"), ("Later 1 hour", "rem/60"), DONE]])
NO_CALENDAR = "Tithi and sunrise are not available now. Try /panchang."
UNKNOWN = "I can’t match this message to a reminder. See /today."
REPLACED = "Replaced by a newer Later."
GONE = "This schedule was cancelled or changed. No later reminder."
BACKUP = "Backup: your phone has not confirmed this reminder."


def reminder_text(title, starts):
    return f"{title} · {starts.astimezone(IST):%d %b %Y, %I:%M %p} IST"


def _now():
    return datetime.now(IST)


def _log(error):
    from dincharya.daily_live import model_failure
    model_failure(error, "daily_notice")


def morning_text(review, now):
    """/today with the Tithi and the sun. The calendar may fail, the rest is still sent."""
    from dincharya.daily_queries import agenda
    day = now.astimezone(IST).date()
    rows = review.conn.execute("SELECT * FROM beta.ui_agenda_v2(%s,%s,%s,%s,%s)", (review.owner, review.bot, day, day, True)).fetchall()
    text = agenda(rows, now, "/today") + (review.study.agenda_note(now) if review.study is not None else "")
    try:
        answer = review.lookup(f"{day.isoformat()} Delhi", False, seconds=CALENDAR)["text"]
        calendar = "\n".join(line for line in answer.split("\n") if line.startswith(("Sunrise: ", "Tithi at sunrise: ")))
    except Exception as error:
        _log(error)
        calendar = ""
    text = ui.fit(text, 3600)
    try:
        text += f"\n\n{line}" if review.arogya is not None and (line := review.arogya.morning_line(now)) else ""
    except Exception as error:
        _log(error)
    try:
        if getattr(review, "vittiya", None) is not None and (line := review.vittiya.morning_line(now)):
            text = ui.fit(text + "\n\n" + line, 3900)
    except Exception as error:
        _log(error)
    return text + "\n\n" + (calendar or NO_CALENDAR)


def send_due(review, now):
    """Send the one message that is due. True once its delivery is stored. `now` is a monotonic time. The start of sending is
    committed first, so an unknown outcome is never followed by a second message; /status counts it. A message that failed waits
    for its own next attempt and holds up no other."""
    if not review.daily_notices or now < review.daily_notice_after:
        return False
    review.daily_notice_after = now + EVERY
    try:
        return _send(review, now)
    except Exception as error:
        _log(error)
        review.daily_notice_after = now + RETRY
        return False


def _send(review, now):
    who = review.owner, review.bot
    review.daily_notice_retry = {ticket: at for ticket, at in review.daily_notice_retry.items() if at > now}
    row = review.conn.execute("SELECT * FROM beta.reserve_daily_notice(%s,%s,%s)", (*who, list(review.daily_notice_retry))).fetchone()
    if row is None and getattr(review, "chintan", None) is not None:
        row = review.conn.execute("SELECT * FROM beta.reserve_reflection(%s,%s,%s)", (*who, list(review.daily_notice_retry))).fetchone()
    if row is None:
        return False
    try:
        return _deliver(review, now, who, *row)
    except Exception as error:
        _log(error)
        review.daily_notice_retry[row[0]] = now + RETRY
        return False


def _prepared(review, now, ticket, day):
    """The morning text, or None after preparing it: the loop first looks after ordinary reminders, then this message is due again."""
    clock, ready = _now(), review.daily_notice_text
    review.daily_notice_text = None
    if clock.date() != day:             # just after midnight: this day is over
        return None
    if ready and ready[0] == ticket and 0 <= (clock - ready[1]).total_seconds() < FRESH:
        return ready[2]
    review.daily_notice_text = ticket, clock, morning_text(review, clock)
    review.daily_notice_after = now
    return None


def _deliver(review, now, who, ticket, what, day, title, starts, origin):
    if what == "cancelled":
        if origin is not None:      # None: Later was pressed on the phone
            _edit(review, origin, f"{reminder_text(title, starts)}\n{GONE}", [])
        return False
    body = dict(chat_id=review.owner)
    if what == "reflection":
        from dincharya.chintan import BUTTONS as marks, prompt
        body.update(text=prompt(title), reply_markup=marks)
    elif what == "morning":
        body["text"] = _prepared(review, now, ticket, day)
        if body["text"] is None:
            return False
    else:
        body.update(text=reminder_text(title, starts) + (f"\n{BACKUP}" if origin is None else ""), reply_markup=BUTTONS)
    if review.conn.execute("SELECT beta.start_daily_notice(%s,%s,%s)", (*who, ticket)).fetchone() != (True,):
        return False
    try:
        reply = review.record("sendMessage", body)
    except Exception as error:
        if _not_sent(error):
            review.conn.execute("SELECT beta.finish_daily_notice(%s,%s,%s,%s)", (*who, ticket, None))
        raise
    result = reply["result"]
    if not (reply["ok"] is True and positive(result["message_id"]) and private(result["chat"], review.owner)
            and identity(result["from"], review.bot, True) and result.get("text") == body["text"]):
        raise ValueError("Daily message receipt mismatch")
    return review.conn.execute("SELECT beta.finish_daily_notice(%s,%s,%s,%s)", (*who, ticket, result["message_id"])).fetchone() == (True,)


def _edit(review, message, text, rows):
    """A pressed reminder says what happens next. A failed edit changes nothing."""
    try:
        review.record("editMessageText", dict(chat_id=review.owner, message_id=message, text=text, reply_markup=ui.keyboard(rows)))
    except Exception as error:
        _log(error)


def callback(review, query):
    """Later or Done. The database finds the reminder by the pressed message, so the buttons work after a restart."""
    origin = query.get("message") if isinstance(query, dict) else None
    if (not isinstance(origin, dict) or not identity(query.get("from"), review.owner, False) or not private(origin.get("chat"), review.owner)
            or not identity(origin.get("from"), review.bot, True) or not positive(origin.get("message_id"))
            or query.get("data") not in ("rem/10", "rem/60", "rem/done") or not review.daily_notices):
        return "denied"
    title = line = replaced = None
    try:
        outcome, again, title, starts, replaced = review.conn.execute(
            "SELECT * FROM beta.press_reminder(%s,%s,%s,%s)",
            (review.owner, review.bot, origin["message_id"], query["data"].removeprefix("rem/"))).fetchone()
    except Exception as error:
        _log(error)
        outcome = "failed"
    at = f"at {ui.clock(again.astimezone(IST))}" if title and again else "now"
    if outcome in ("set", "already"):
        line = f"Again {at}."
    elif outcome == "next":
        line = f"Your next reminder for this comes {at}."
    elif outcome in ("done", "closed"):
        line = "Done."
        try:
            if getattr(review, "vittiya", None) is not None:
                line += review.vittiya.done_note(title, starts)
        except Exception as error:
            _log(error)
    elif outcome == "gone":
        line = GONE
    notice = {"already": f"Already set: again {at}.", "closed": "Already closed.", "covered": "Already closed.",
              "sent": "I already sent this reminder again.", "unknown": UNKNOWN,
              "old": "This reminder is too old. Please schedule it again.",
              "failed": "That did not work. Please press again."}.get(outcome, line)
    try:
        review.notice(query, notice)
    except Exception as error:
        _log(error)
    if line:        # also for a repeated press: the first one may have ended before its edit
        _edit(review, origin["message_id"], f"{reminder_text(title, starts)}\n{line}",
              [[DONE]] if outcome in ("set", "already", "next") else [])
    for message in filter(None, replaced or ()):        # None: a Later of the phone, which has no message
        _edit(review, message, f"{reminder_text(title, starts)}\n{'Done.' if outcome in ('done', 'closed') else REPLACED}", [])
    return outcome


def status_note(review):
    """The line in /status, only when something was not confirmed."""
    if not review.daily_notices:
        return ""
    lost, = review.conn.execute("SELECT beta.unconfirmed_daily_notices(%s,%s)", (review.owner, review.bot)).fetchone()
    if lost and getattr(review, "chintan", None) is not None:
        return f"\nDaily messages and later reminders that may not have arrived (last 7 days): {lost}"
    return f"\nMorning messages and later reminders that may not have arrived (last 7 days): {lost}" if lost else ""
