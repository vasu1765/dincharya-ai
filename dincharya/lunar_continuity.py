"""Tell the owner before the checked dates of a lunar rule end, and what a continuation added. The database decides what is
due and which periods follow (e0039_01); see docs/engineering/LUNAR-CONTINUITY.md."""
from datetime import timedelta
from uuid import UUID

import httpx

from dincharya import telegram_ui as ui
from dincharya.attended_gateway import identity, positive, private

EVERY = 60      # seconds between looks at the calendar
RETRY = 300     # after Telegram certainly got nothing


def message(row):
    """(text, button rows) of one reserved notice."""
    from dincharya.daily_live import lunar_repeat
    (_, kind, rule, title, at, frequency, ordinal, month, paired, end, next_end, continues, added, held, first, last) = row
    covered = ui.long_day(end - timedelta(days=1))
    paksha = "both" if paired else "shukla" if ordinal <= 15 else "krishna"
    repeat = lunar_repeat(frequency, (ordinal - 1) % 15 + 1, month, paksha=paksha) + f" at {ui.clock(at)}"
    if kind == "continued":
        lines = [f"{title} now continues until {covered}.", repeat]
        if added:
            lines.append(f"{added} date{'s' if added != 1 else ''} added, {ui.day(first)}" + (f" to {ui.day(last)}." if last != first else "."))
        if held:
            lines.append(f"{held} date{'s are' if held != 1 else ' is'} on hold because of an overlap. I ask about that separately.")
        if not added and not held:
            lines.append("No date falls in the added time.")
        return "\n".join(lines), [[("Cancel this schedule", f"lunar/cancel/{rule}")]]
    lines, rows = [f"The checked dates of {title} end on {covered}.", repeat], []
    after = "After that it has no more dates or reminders. "
    if next_end is not None:
        until = next_end - timedelta(days=1)
        lines.append(after + f"Later dates are ready: continue until {ui.long_day(until)}?")
        rows = [[(f"Continue until {until.day} {until:%b} {until.year}", f"lunar/next/{rule}")]]
    elif continues:
        lines.append("Later dates are not ready yet. It continues by itself when later dates are added.")
    else:
        lines.append(after + f"Later dates are not ready yet. Send the request again after {covered}.")
    return "\n".join(lines), rows


def _not_sent(error):
    """True when Telegram certainly did not get the message: STOP, no connection, or a refusal."""
    return (isinstance(error, (RuntimeError, httpx.ConnectError, httpx.ConnectTimeout))
            or isinstance(error, httpx.HTTPStatusError) and error.response.status_code < 500)


def send_notice(review, now):
    """Send the one notice that is due. True once its delivery is stored. `now` is a monotonic time. The reservation and
    the start of sending are committed first, so an unknown outcome is never followed by a second message."""
    if not getattr(review, "lunar_continuity", False) or now < review.lunar_notice_after:
        return False
    try:
        row = review.conn.execute("SELECT * FROM beta.reserve_lunar_notice(%s,%s)", (review.owner, review.bot)).fetchone()
    except Exception as error:          # reminders matter more than this message
        from dincharya.daily_live import model_failure
        model_failure(error, "lunar_notice")
        review.lunar_notice_after = now + RETRY
        return False
    if row is None:
        review.lunar_notice_after = now + EVERY
        return False
    text, rows = message(row)
    body = dict(chat_id=review.owner, text=text)
    if rows:
        body["reply_markup"] = ui.keyboard(rows)
    sent = None
    try:
        if review.conn.execute("SELECT beta.start_lunar_notice(%s,%s,%s)", (review.owner, review.bot, row[0])).fetchone() != (True,):
            review.lunar_notice_after = now + EVERY
            return False                # not started: due again
        reply = review.record("sendMessage", body)
        result = reply["result"]
        if (reply["ok"] is True and positive(result["message_id"]) and private(result["chat"], review.owner)
                and identity(result["from"], review.bot, True) and result.get("text") == text):
            sent = result["message_id"]
    except Exception as error:
        if _not_sent(error):
            review.conn.execute("SELECT beta.finish_lunar_notice(%s,%s,%s,%s)", (review.owner, review.bot, row[0], None))
            review.lunar_notice_after = now + RETRY
        return False
    if sent is None:
        return False
    return review.conn.execute("SELECT beta.finish_lunar_notice(%s,%s,%s,%s)",
                               (review.owner, review.bot, row[0], sent)).fetchone() == (True,)


def callback(review, request, query, now):
    """The buttons of these notices. They name the rule, so they still work after a restart."""
    origin = query.get("message") if isinstance(query, dict) else None
    if (not isinstance(origin, dict) or not identity(query.get("from"), review.owner, False) or not private(origin.get("chat"), review.owner)
            or not identity(origin.get("from"), review.bot, True) or not positive(origin.get("message_id"))):
        return "denied"
    try:
        _, action, raw = query["data"].split("/")
        rule = UUID(raw)
    except ValueError:
        return "denied"
    if str(rule) != raw or action not in ("next", "cancel") or not getattr(review, "lunar_continuity", False):
        return "denied"
    if action == "next":
        return review.draft_lunar_next(request, rule, now)
    found = next((row for row in review.active_rules() if row[0] == rule), None)
    if found is None:
        return review.reply(request, "That schedule is no longer active. See /rules.")
    return review.rule_choice(request, "cancel", rule, found[1], now)
