"""Messages and presses in the order of Telegram's queue. Telegram can start its update numbers lower after a week without updates, so a
number only confirms what was just read, and the database recognizes each input by its own id (e0048_00). See docs/engineering/R1-RELEASE.md."""
import hashlib
import json
import time

from dincharya.attended_gateway import positive

LIMIT = 100             # everything that waits, so that a lower number behind the first one is seen before anything is confirmed
CONFIRM_WITHIN = 60     # seconds after reading; later the laptop may have slept, so the next look confirms nothing


def event_key(update):
    """The same message or press has the same key under every update number. An input without these ids is known only as a whole."""
    press = update.get("callback_query")
    item = press if "callback_query" in update else update.get("message")
    try:
        key = (["press", item["from"]["id"], item["id"]] if press is not None else
               ["message", item["from"]["id"], item["chat"]["id"], item["message_id"]])
    except (KeyError, TypeError):
        key = ["other", update]
    return hashlib.sha256(json.dumps(key, separators=(",", ":"), sort_keys=True).encode()).digest()


class Queue:
    """Every look asks for all that waits, except the one right after an input was finished: that confirms it."""

    def __init__(self, conn, owner, bot, gate):
        self.conn, self.who, self.gate = conn, (owner, bot), gate
        self.confirm = self.following = self.read_at = 0

    @staticmethod
    def installed(conn):
        return conn.execute("SELECT to_regprocedure('beta.poll_reserve(bigint,bigint,bigint,bigint,bytea)') IS NOT NULL").fetchone() == (True,)

    def poll(self, telegram, floor):
        """At most one input, under its request number. None: only finished ones came again, and the next look confirms them."""
        offset = self.confirm if 0 <= time.time() - self.read_at < CONFIRM_WITHIN else 0
        self.confirm = 0
        batch = telegram.poll(offset, limit=LIMIT)
        self.read_at = time.time()
        if not isinstance(batch, list) or not all(isinstance(u, dict) and positive(u.get("update_id")) for u in batch):
            raise ValueError("Unexpected polling batch")
        numbers = [u["update_id"] for u in batch]
        for n, update in enumerate(batch):
            request, done = self.conn.execute("SELECT * FROM beta.poll_reserve(%s,%s,%s,%s,%s)",
                                              (*self.who, floor, numbers[n], event_key(update))).fetchone()
            if not done and request >= floor:       # one that was passed over stays so
                self.following = numbers[n] + 1 if all(later > numbers[n] for later in numbers[n + 1:]) else 0
                return [dict(update, update_id=request)]
        if batch:
            self.confirm = max(numbers) + 1
            return None
        return []

    def ack(self, request):
        """The input and the release cursor are finished together, or both stay open and Telegram keeps the input."""
        with self.conn.transaction():
            self.conn.execute("SELECT beta.poll_finish(%s,%s,%s)", (*self.who, request))
            self.gate("ack", request + 1)
        self.confirm = self.following
