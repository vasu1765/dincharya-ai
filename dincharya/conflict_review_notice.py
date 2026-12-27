"""Reserve and acknowledge a recurring-conflict notice through an owned gateway."""

from zoneinfo import ZoneInfo

from dincharya import telegram_ui as ui


def question_text(title, starts, count):
    local = starts.astimezone(ZoneInfo("Asia/Kolkata"))
    return (f"Scheduling conflict · {title}\n{ui.day(local)}, {ui.clock(local)} (IST) overlaps something else and is on hold."
            + (f" So {'is' if count == 2 else 'are'} {count - 1} more date{'s' if count > 2 else ''}." if count > 1 else ""))


def send_next_review_notice(connection, transport, owner, bot, *, review_entry=False, on_acknowledged=None):
    """Return True for a stored acknowledgement, False for no confirmed send.

    The reservation commits before transport. An uncertain send or a lost
    acknowledgement leaves the durable reservation ineligible for another push.

    `review_entry=True` attaches a "Review" button (callback `ovr|<review id>`) so the owner can open the offer of
    that review from the notice, and a "Dismiss" button (callback `ovd|<review id>`) that closes a held paired review
    once it can no longer be decided; the transport then receives the buttons as a third argument. `on_acknowledged(review,
    message_id)` runs only after the database stored the acknowledgement (e.g. ActionRouter.register_notice).
    """
    if not connection.autocommit or connection.info.transaction_status != 0:
        raise ValueError("Review notice requires an idle autocommit connection")
    row = connection.execute(
        "SELECT * FROM beta.reserve_occurrence_review_notice(%s,%s)",
        (owner, bot),
    ).fetchone()
    if row is None:
        return False
    review, ticket, title, starts, count = row
    args = (owner, question_text(title, starts, count))
    if review_entry:
        from dincharya.conflict_action_routing import make_action_data
        args += ([("Review", make_action_data("review", str(review))),          # raises before send on a bad review id
                  ("Dismiss", make_action_data("dismiss", str(review)))],)
    try:
        receipt = transport.send(*args)
    except Exception:
        return False
    message = receipt.get("message_id") if isinstance(receipt, dict) else None
    if type(message) is not int or message <= 0:
        return False
    stored = connection.execute(
        "SELECT beta.finish_occurrence_review_notice(%s,%s,%s,%s)",
        (owner, bot, ticket, message),
    ).fetchone() == (True,)
    if stored and on_acknowledged is not None:
        on_acknowledged(str(review), message)
    return stored
