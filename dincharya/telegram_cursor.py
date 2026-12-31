"""Use Telegram numbers only to acknowledge this queue, and durable local request ids for actions."""
import hashlib
import json
import time

from dincharya.attended_gateway import identity, positive, private


BATCH_LIMIT = 100
CONFIRM_FOR_SECONDS = 60


def owner_event(update, owner, bot):
    """Return a routable owner message or press. Rejected input cannot consume a valid receipt identity."""
    if not isinstance(update, dict) or not positive(update.get("update_id")):
        return None
    if set(update) == {"message", "update_id"}:
        item = msg = update["message"]
        callback = None
    elif set(update) == {"callback_query", "update_id"}:
        item = callback = update["callback_query"]
        if (not isinstance(item, dict) or not isinstance(item.get("id"), str) or not item["id"]
                or not isinstance(item.get("data"), str) or not item["data"]):
            return None
        msg = callback.get("message")
        if not isinstance(msg, dict) or not identity(msg.get("from"), bot, True):
            return None
    else:
        return None
    if (not isinstance(msg, dict) or not positive(msg.get("message_id"))
            or not identity(item.get("from"), owner, False) or not private(msg.get("chat"), owner)):
        return None
    if callback is None and type(msg.get("date")) is not int:
        return None
    return msg, callback


def event_stamp(update):
    msg = update.get("message")
    stamp = msg.get("date") if isinstance(msg, dict) else None
    return stamp if type(stamp) is int and 0 < stamp < 2**32 else None


def event_key(update, owner, bot):
    """Keep a stable replay key without retaining text, schedule data or button payloads."""
    routed = owner_event(update, owner, bot)
    if routed is not None:
        msg, press = routed
        key = ("callback", press["id"]) if press is not None else ("message", owner, msg["message_id"])
    else:
        # Unroutable input is still terminal. Keep malformed redeliveries separate from a later valid event.
        key = ("other", update)
    return hashlib.sha256(json.dumps(key, separators=(",", ":"), sort_keys=True).encode()).digest()


class Queue:
    """One worker, one in-flight request. Every restart and every empty long poll returns to a non-confirming read."""

    def __init__(self, conn, owner, bot, gate):
        self.conn = conn
        self.actor = owner, bot
        self.gate = gate
        self.confirm = 0
        self.observed_at = 0
        self.reset = None   # a restart may inherit a reset with more buttons queued

    def poll(self, telegram, floor):
        # Confirm only an exact, durably finished head that we just observed, never a saved high number on an idle queue.
        offset = self.confirm if 0 <= time.time() - self.observed_at < CONFIRM_FOR_SECONDS else 0
        self.confirm = 0
        self.duplicate = False
        batch = telegram.poll(offset, limit=BATCH_LIMIT)
        if self.gate("check") < 0:
            raise RuntimeError("Worker stopped during poll")
        if not isinstance(batch, list) or len(batch) > BATCH_LIMIT:
            raise ValueError("Unexpected polling batch")
        if not batch:
            if self.reset is not False:
                self.conn.execute("SELECT beta.poll_drained(%s,%s)", self.actor)
            self.reset = False
            return []
        self.observed_at = time.time()
        ids = [u.get("update_id") if isinstance(u, dict) else None for u in batch]
        if any(type(n) is not int or not 0 < n < 2**63 - 1 for n in ids):
            raise ValueError("Invalid Telegram update number")
        # Inspect the queue before advancing. An acknowledged retry can sit ahead of a different
        # message with a reused number. Only advance over a prefix with no unseen lower or equal id.
        for i, original in enumerate(batch):
            raw = ids[i]
            request, done, recovering = self.conn.execute(
                "SELECT * FROM beta.poll_reserve_v2(%s,%s,%s,%s,%s,%s)", (*self.actor, floor, raw, event_key(original, *self.actor), event_stamp(original))).fetchone()
            if done:
                continue
            if request < floor:
                raise RuntimeError("Incomplete receipt behind the release cursor")
            self.reset = self.reset or recovering
            self.next_offset = raw + 1 if all(n > raw for n in ids[i+1:]) else 0
            return [dict(original, update_id=request)]
        self.duplicate = True
        self.confirm = max(ids) + 1
        return []

    def ack(self, request):
        # The authority gate and receipt transition are in the same durable transaction.
        with self.conn.transaction():
            self.conn.execute("SELECT beta.poll_finish(%s,%s,%s)", (*self.actor, request))
            if self.gate("ack", request + 1) < 0:
                raise RuntimeError("Worker stopped before confirmation")
        self.confirm = self.next_offset
