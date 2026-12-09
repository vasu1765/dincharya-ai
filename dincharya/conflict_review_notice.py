"""Reserve and acknowledge a recurring-conflict notice through an owned gateway."""

from zoneinfo import ZoneInfo


def send_next_review_notice(connection, transport, owner, bot):
    """Return True for a stored acknowledgement, False for no confirmed send.

    The reservation commits before transport. An uncertain send or a lost
    acknowledgement leaves the durable reservation ineligible for another push.
    """
    if not connection.autocommit or connection.info.transaction_status != 0:
        raise ValueError("Review notice requires an idle autocommit connection")
    row = connection.execute(
        "SELECT * FROM beta.reserve_occurrence_review_notice(%s,%s)",
        (owner, bot),
    ).fetchone()
    if row is None:
        return False
    _, ticket, title, starts, count = row
    local = starts.astimezone(ZoneInfo("Asia/Kolkata"))
    subject = "Occurrence" if count == 1 else f"{count} occurrences"
    try:
        receipt = transport.send(owner, f"Scheduling conflict · {title}\n{subject} withheld · {local:%d %b %Y, %H:%M} IST")
    except Exception:
        return False
    message = receipt.get("message_id") if isinstance(receipt, dict) else None
    if type(message) is not int or message <= 0:
        return False
    return connection.execute(
        "SELECT beta.finish_occurrence_review_notice(%s,%s,%s,%s)",
        (owner, bot, ticket, message),
    ).fetchone() == (True,)
