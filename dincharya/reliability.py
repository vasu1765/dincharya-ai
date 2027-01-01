"""What Telegram did not confirm, what came too late, and messages from the time the bot was off. The database decides what is told
and that it is told once (e0041_00); see docs/engineering/M6-RELIABILITY.md. Nothing here may stop or delay the ordinary reminders."""
from datetime import datetime, timezone
import sys

import httpx

from dincharya import telegram_ui as ui
from dincharya.authority_journal import InvalidTransition
from dincharya.daily_review import Unconfirmed
from dincharya.feedback_intent import IST
from dincharya.journal_delivery import Claim, NotSent
from dincharya.lunar_continuity import _not_sent

EVERY = 5       # seconds between looks
QUIET = 60      # after an unconfirmed message or an error, before the next message about it
IN_A_ROW = 3    # unconfirmed messages, after which reminders wait
HOLD = 120      # less than the five minutes after which a reminder is too late
IDLE = 30       # without a look at Telegram: ask for a sign of life before sending
LISTED = 30
OFF_MESSAGE = "I was off when you wrote. Please send it again."
OFF_PRESS = "I was off when you pressed a button. Please press it again."
LATE_MESSAGE = "That message reached me more than a minute late, so I did nothing. Please send it again."
CLOCK_MESSAGE = "The laptop’s clock is behind, so I did nothing. Please send it again in a few minutes."
AHEAD = 50      # seconds by which the laptop's clock may be behind Telegram's; the signed envelope allows 60


def configure(review):
    review.reliable = review.daily and review.journal_application is not None and review.conn.execute(
        "SELECT to_regprocedure('beta.take_trouble(bigint,bigint)') IS NOT NULL").fetchone() == (True,)


class AskAgain(Exception):
    """The answer of a gap certainly was not sent. The message stays in Telegram's queue."""


def settle_interrupted(gateway, worker, journal):
    """Before anything is sent: a crash left a reminder or a reply open. The journal entry and the row must be the same attempt, or
    nothing is closed and the runtime stops. The table of crash points is in docs/engineering/M6-RELIABILITY.md."""
    if worker.execute("SELECT to_regprocedure('beta.settle_interrupted(uuid,text)') IS NOT NULL").fetchone() != (True,):
        return
    from dincharya.journal_replacement import assert_replacement_stream
    assert_replacement_stream(gateway, journal)
    entry = journal.interrupted_reminder()
    row = worker.execute("SELECT * FROM beta.interrupted_reminder(%s)", (entry and entry["object"]["attempt_lease"],)).fetchone()
    claim = sending = verdict = None
    if row is not None:
        epoch, rule, starts, minutes, lease, attempt, sending = row
        claim = Claim(str(epoch), str(rule), starts.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), minutes, str(lease), attempt)
    if entry is not None and (claim is None or (claim.epoch, claim.journal_object()) != (entry["authority_epoch"], entry["object"])):
        raise InvalidTransition("The open journal entry and the interrupted reminder are not the same attempt")
    if sending:
        outcome = "uncertain" if entry is not None else journal.attempt_outcome(claim.epoch, claim.journal_object())
        verdict = {None: "unclaimed", "rejected": "rejected"}.get(outcome, "uncertain")      # `sent` too: its message number is not stored
    if entry is not None:
        journal.close_interrupted(entry["operation_id"])
    if worker.execute("SELECT beta.settle_interrupted(%s,%s)", (claim.lease if sending else None, verdict)).fetchone() != (True,):
        raise InvalidTransition("The interrupted reminder was not closed")


def resume_pause(review, now):
    """The pause after three unconfirmed messages, from the stored outcomes. `now` is a monotonic time."""
    if review.reliable:
        lost, ago = review.conn.execute("SELECT * FROM beta.lost_in_a_row(%s,%s)", (review.owner, review.bot)).fetchone()
        review.tg.lost, review.tg.lost_at = lost, now - ago if lost >= IN_A_ROW else -HOLD      # fewer: nothing waits, only the count goes on


def may_send(tg, now):
    return tg.lost < IN_A_ROW or now - tg.lost_at >= HOLD


def _event(title, at, now):
    local, today = at.astimezone(IST), now.astimezone(IST).date()
    return f"{title}, " + (f"{local.day} {local:%b}, " if local.date() != today else "") + ui.clock(local)


def _lines(rows, now, later=False):
    """One line per event, oldest first, however many reminders it had."""
    events = sorted({(at, title) for title, at in rows})
    lines = [_event(title, at, now) + (" (still to come)" if later and at > now else "") for at, title in events[:LISTED]]
    return lines + ([f"and {len(events) - LISTED} more"] if len(events) > LISTED else [])


def trouble_text(rows, now):
    """`rows` of (kind, title, time)."""
    of = {kind: [(title, at) for k, title, at in rows if k == kind] for kind in ("held", "reply", "late")}
    parts = []
    if of["held"]:
        held = _lines(of["held"], now)
        parts.append(f"This may not have arrived: {held[0]}\nI don’t send it again." if len(held) == 1 else
                     "\n".join(["These may not have arrived:", *held, "I don’t send them again."]))
    if of["reply"]:
        last = max(at for _, at in of["reply"]).astimezone(IST)
        parts.append(f"My answer from {ui.clock(last)} may not have arrived. Check /rules, or send your message again.")
    if of["late"]:
        parts.append("\n".join(["You missed these reminders. They were too late to send:", *_lines(of["late"], now, True)]))
    return ui.fit("\n\n".join(parts))


def _log(error):
    from dincharya.daily_live import model_failure
    model_failure(error, "trouble_notice")


def send_trouble(review, now):
    """Send the one message about new trouble. It is marked as told first, so an unknown outcome is never followed by a second one;
    /status still shows the facts. `now` is a monotonic time."""
    if not review.reliable or now < review.trouble_after or review.tg.lost and now - review.tg.lost_at < QUIET:
        return
    review.trouble_after = now + EVERY
    who = review.owner, review.bot
    try:
        rows = review.conn.execute("SELECT * FROM beta.take_trouble(%s,%s)", who).fetchall()
        if not rows:
            return
        try:
            review.record("sendMessage", dict(chat_id=review.owner, text=trouble_text([row[1:] for row in rows], datetime.now(IST))))
        except Exception as error:
            _log(error)
            review.trouble_after = now + QUIET
            if _not_sent(error):
                review.conn.execute("SELECT beta.untake_trouble(%s,%s,%s)", (*who, rows[0][0]))
    except Exception as error:
        _log(error)
        review.trouble_after = now + QUIET


def not_read(reason):
    """An update that is not acted upon leaves a trace in the log, without anything from it."""
    print(f"update=not_read reason={reason}", file=sys.stderr, flush=True)


def was_off(review, update, pressed, text=None):
    """The one answer to the messages and button presses of a gap. They are never acted upon. `text`: another reason than a gap."""
    ticket, = review.conn.execute("SELECT beta.off_answer(%s,%s,%s)", (review.owner, review.bot, update)).fetchone()
    if ticket is None:
        return
    try:
        review.emit(ticket, "sendMessage", dict(chat_id=review.owner, text=text or (OFF_PRESS if pressed else OFF_MESSAGE)))
    except (Unconfirmed, NotSent) as error:
        refused = isinstance(error, NotSent)        # by the database or the journal: the runtime ends, and the next start asks again
        if not refused and not isinstance(error.__cause__, (NotSent, httpx.ConnectError, httpx.ConnectTimeout)):
            raise
        review.conn.execute("SELECT beta.off_release(%s,%s,%s)", (review.owner, review.bot, ticket))
        if refused:
            raise
        raise AskAgain("The answer was not sent") from error


def looked(review, caught_up):
    """True while the bot catches up after more than a minute without a look at Telegram."""
    return review.reliable and review.conn.execute(
        "SELECT beta.looked(%s,%s,%s)", (review.owner, review.bot, caught_up)).fetchone()[0]


def unconfirmed(review, update, error):
    """A reply without a confirmation. One that has no row in the database gets one, so the owner hears of it."""
    _log(error)
    if isinstance(error, httpx.HTTPError):
        who = review.owner, review.bot
        ticket, = review.conn.execute("SELECT beta.ui_reply(%s,%s,%s)", (*who, update)).fetchone()
        if ticket is not None:
            review.conn.execute("SELECT beta.ui_finish(%s,%s,%s,%s,%s)", (*who, ticket, False, None))


def status_lines(review, now):
    """The held and missed reminders of the last seven days for /status."""
    rows = review.conn.execute("SELECT * FROM beta.recent_trouble(%s,%s)", (review.owner, review.bot)).fetchall()
    of = {kind: [(title, at) for k, title, at in rows if k == kind] for kind in ("held", "reply", "late")}

    def named(kind):
        lines = _lines(of[kind], now)
        return f"{len({(title, at) for title, at in of[kind]})}" + "".join(f"\n  {line}" for line in lines[-10:])

    return (f"Reminders that may not have arrived (last 7 days): {named('held')}\n"
            f"Reminders missed while I was off (last 7 days): {named('late')}\n"
            f"Replies Telegram did not confirm (last 7 days): {len(of['reply'])}")
