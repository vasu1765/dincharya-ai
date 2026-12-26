"""Pure live-test logic (no I/O): per-turn correlation, reply classes, exact data, callback binding, ledger, bounds."""
from dataclasses import dataclass, field
import re
from uuid import UUID

from tools.uat.comprehension import offline

REPLY_CLASSES = tuple(name for name, _ in offline.CLASS_PATTERNS) + ("preview", "unclassified")


def exact_pair(buttons):
    """Exactly one Confirm and one Cancel callback bound to the SAME proposal uuid; returns that uuid or None."""
    if not isinstance(buttons, (list, tuple)) or len(buttons) != 2 or not all(isinstance(b, str) and b.count("/") == 1 for b in buttons):
        return None
    parsed = {}
    for data in buttons:
        verb, raw = data.split("/")
        try:
            ok = str(UUID(raw)) == raw
        except ValueError:
            ok = False
        if not ok or verb in parsed:
            return None
        parsed[verb] = raw
    return parsed["confirm"] if set(parsed) == {"confirm", "cancel"} and parsed["confirm"] == parsed["cancel"] else None


def classify_text(text, buttons=()):
    """Expected reply class of a bot message. Controls make it a preview only as an exact fresh Confirm/Cancel pair;
    any other control set is 'malformed-controls'; unmatched text is 'unclassified'. Neither ever resolves a turn."""
    if buttons:
        return "preview" if exact_pair(buttons) else "malformed-controls"
    for name, pattern in offline.CLASS_PATTERNS:
        if re.search(pattern, text or "", re.I | re.M):
            return name
    return "unclassified"


@dataclass
class Turn:
    number: int
    sent_message_id: int
    sent_at: float
    expect: str
    state: str = "awaiting"        # awaiting | resolved | uncertain | closed
    reply_id: int = None
    observed_class: str = None
    matches_expected: bool = None
    expect_date: str = None
    expect_time: str = None
    proposal: str = None
    edited: bool = False
    deleted: bool = False


@dataclass
class Correlator:
    """Fresh per-turn correlation: a reply resolves only the single open turn it provably belongs to.

    Requirements: pinned bot and chat, threaded to this turn's outgoing id, newer message id AND timestamp, within the
    window, a recognised reply class, and an id never used before. An outgoing id resolves at most one turn."""
    chat_id: int
    bot_id: int
    reply_window_s: float = 30.0
    turns: dict = field(default_factory=dict)
    unresolved: list = field(default_factory=list)
    used_sent_ids: set = field(default_factory=set)
    used_reply_ids: set = field(default_factory=set)

    def send(self, number, message_id, now, expect, expect_date=None, expect_time=None):
        if any(t.state == "awaiting" for t in self.turns.values()):
            raise RuntimeError("previous turn still awaiting: fresh correlation requires one open turn")
        if message_id in self.used_sent_ids or number in self.turns:
            raise RuntimeError("outgoing message id or turn number already used")
        self.used_sent_ids.add(message_id)
        self.turns[number] = Turn(number, message_id, now, expect, expect_date=expect_date, expect_time=expect_time)
        return self.turns[number]

    def receive(self, update, now):
        """Return the resolved Turn or None (recorded as unresolved; never guessed)."""
        mid, stamp = update.get("message_id"), update.get("date")
        ok = (update.get("chat_id") == self.chat_id and update.get("from_id") == self.bot_id
              and update.get("is_bot") is True and type(mid) is int and isinstance(stamp, (int, float)))
        open_turns = [t for t in self.turns.values() if t.state == "awaiting"]
        turn = open_turns[0] if len(open_turns) == 1 else None
        observed = classify_text(update.get("text", ""), update.get("buttons") or ()) if ok else "unclassified"
        if (not ok or turn is None or update.get("reply_to") != turn.sent_message_id or mid <= turn.sent_message_id
                or stamp < turn.sent_at or stamp > now or not 0 <= now - turn.sent_at <= self.reply_window_s
                or mid in self.used_reply_ids or observed in ("unclassified", "malformed-controls")):
            self.unresolved.append(update)
            return None
        self.used_reply_ids.add(mid)
        turn.state, turn.reply_id, turn.observed_class = "resolved", mid, observed
        turn.matches_expected = observed == turn.expect or (turn.expect in ("preview", "replacement") and observed == "preview")
        if observed == "preview":
            turn.proposal = exact_pair(update.get("buttons"))
            if turn.expect_date and turn.expect_time:  # the preview must state the turn's own exact date and time
                turn.matches_expected = turn.matches_expected and check_exact_datetime(
                    update.get("text", ""), turn.expect_date, turn.expect_time)
        return turn


def callback_matches(callback_data, verb, proposal_uuid):
    """Exact `verb/<uuid>` binding to the proposal under test; no prefix/substring/case-folded match."""
    if not isinstance(callback_data, str) or callback_data.count("/") != 1:
        return False
    got_verb, raw = callback_data.split("/")
    try:
        parsed = UUID(raw)
    except ValueError:
        return False
    return got_verb == verb and str(parsed) == raw and str(parsed) == str(UUID(str(proposal_uuid)))


TIME_TOKEN = re.compile(r"(?<![0-9:])([0-9]{1,2}):([0-9]{2})(?!:[0-9])(?:\s*([AaPp])\.?[Mm]\.?)?(?![0-9])")


def minutes(hour, minute, period):
    """Minutes since midnight; 12-hour readings convert exactly (09:00 PM is 21:00, never 09:00)."""
    if period:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if period.lower() == "p" else 0)
    return hour * 60 + minute if hour < 24 and minute < 60 else None


def check_exact_datetime(text, date_iso, time_24h):
    """The preview must state the expected date and clock time exactly (ISO or 'D Month YYYY'; 24h or exact 12h)."""
    from datetime import date, time
    d, t = date.fromisoformat(date_iso), time.fromisoformat(time_24h)
    dates = {d.isoformat(), f"{d.day:02d} {d.strftime('%B')} {d.year}", f"{d.day} {d.strftime('%B')} {d.year}",
             f"{d.day:02d} {d.strftime('%b')} {d.year}", f"{d.day} {d.strftime('%b')} {d.year}"}
    date_ok = any(re.search(rf"(?<![0-9A-Za-z]){re.escape(x)}(?![0-9A-Za-z])", text) for x in dates)
    want = t.hour * 60 + t.minute
    times = [minutes(int(h), int(m), p) for h, m, p in TIME_TOKEN.findall(text)]
    return date_ok and want in times


@dataclass
class Ledger:
    """Tracks every observed bot message version; edits and deletions invalidate dependent verdicts."""
    versions: dict = field(default_factory=dict)
    deleted: set = field(default_factory=set)

    def observe(self, message_id, text, edit_date=None):
        seen = self.versions.setdefault(message_id, [])
        if not seen:
            seen.append((text, edit_date))
            return "new"
        if seen[-1] == (text, edit_date):
            return "unchanged"
        seen.append((text, edit_date))
        return "edited"

    def reconcile(self, requested_ids, returned_ids):
        """Every requested id must come back; a short answer marks the missing ones deleted (no silent zip truncation)."""
        missing = set(requested_ids) - set(returned_ids)
        self.deleted |= missing
        return sorted(missing)

    def verdict_valid(self, message_id):
        return message_id not in self.deleted and len(self.versions.get(message_id, [(None, None)])) == 1


@dataclass(frozen=True)
class RetrievalPlan:
    """Declared before any fetch: bounded history, polls and deadline."""
    max_rows: int
    max_polls: int
    deadline_s: float
    poll_interval_s: float

    def __post_init__(self):
        if not (1 <= self.max_rows <= 200 and 1 <= self.max_polls <= 20 and 0 < self.deadline_s <= 120
                and 0 < self.poll_interval_s <= self.deadline_s):
            raise ValueError("unbounded or invalid retrieval plan")

    def request_limit(self):
        return self.max_rows + 1  # one extra row proves overflow without fetching all history

    def check(self, rows_returned, polls, elapsed):
        if rows_returned > self.max_rows:
            return "refuse-overflow"
        if polls > self.max_polls or elapsed > self.deadline_s:
            return "refuse-deadline"
        return "ok"


@dataclass
class SendPolicy:
    """No uncertain retry: a send whose outcome is unknown is never repeated."""
    attempts: dict = field(default_factory=dict)

    def may_send(self, turn_number, previous_outcome=None):
        if turn_number in self.attempts:
            return False  # a turn is sent at most once; unknown or failed outcomes are reported, not retried
        self.attempts[turn_number] = previous_outcome or "sent"
        return True


def abort_decision(open_context_turn, current_turn, owned_proof):
    """Never abort unrelated context automatically: only the current turn's own proven pending state, else halt."""
    if open_context_turn is None:
        return "none"
    if open_context_turn == current_turn and owned_proof:
        return "abort-own-context"
    return "halt-and-report"


# --- Level 2 (telegram-e2e) additions -------------------------------------------------------------------------------
# The application replies with plain sendMessage (no reply_to_message_id). Correlation is therefore SERIAL and
# RECEIPT-BOUND: one open turn, every bot message strictly newer than the turn's own outgoing id, from the actual pinned
# chat and sender, dated no later than its observation, and the turn closes only when the SET of observed message ids
# equals the set of message ids in the application's durable receipts (beta.ui_call.message / slot.message) that the
# independent oracle binds to this turn's exact request. That equality presupposes that the bot-side and user-side
# message-id domains of this private chat coincide; the executor proves it at runtime on the first turn and stops the
# run INCONCLUSIVE otherwise (no count-based fallback).

TIMESTAMP_FLOOR, TIMESTAMP_CEILING = 1_500_000_000, 4_102_444_800  # 2017-07-14 .. 2100-01-01 (UTC seconds)


def finite_timestamp(value):
    """Real int/float (never bool/str/NaN/inf) inside a sane absolute window; returns float or None."""
    import math

    if type(value) not in (int, float) or not math.isfinite(value):
        return None
    return float(value) if TIMESTAMP_FLOOR <= value <= TIMESTAMP_CEILING else None


@dataclass
class SerialTurn:
    number: int
    nonce: str
    kind: str                 # message | callback | await
    sent_message_id: int      # anchor id in the TEST USER's message box (callback/await: highest id seen at start)
    sent_at: float
    expect: str
    state: str = "awaiting"   # awaiting | closed | uncertain
    replies: list = field(default_factory=list)
    reason: str = None
    window_s: float = None    # per-turn reply window (await turns: the declared delivery timeout)


@dataclass
class SerialCorrelator:
    """Exact serial correlation for unthreaded bot replies; never guesses, never reuses ids or nonces."""
    chat_id: int
    bot_id: int
    reply_window_s: float = 30.0
    clock_skew_s: float = 5.0
    turns: dict = field(default_factory=dict)
    unresolved: list = field(default_factory=list)
    used_ids: set = field(default_factory=set)
    nonces: set = field(default_factory=set)
    high_water: int = 0       # highest message id ever attributed or sent

    def open(self, number, nonce, kind, anchor_id, sent_at, expect, window_s=None):
        if any(t.state == "awaiting" for t in self.turns.values()):
            raise RuntimeError("previous turn still awaiting: serial correlation requires one open turn")
        if number in self.turns or nonce in self.nonces or not isinstance(nonce, str) or len(nonce) < 16:
            raise RuntimeError("turn number or nonce reused")
        if finite_timestamp(sent_at) is None or type(anchor_id) is not int or anchor_id < 0:
            raise RuntimeError("turn anchor or timestamp invalid")
        if kind == "message" and (anchor_id <= self.high_water or anchor_id in self.used_ids):
            raise RuntimeError("outgoing id is not strictly newer than every observed id")
        if window_s is not None and (kind != "await" or type(window_s) not in (int, float) or not 0 < window_s <= 1000):
            raise RuntimeError("a longer reply window is only declared for await turns (max 1000 s)")
        self.nonces.add(nonce)
        if kind == "message":
            self.used_ids.add(anchor_id)
        self.high_water = max(self.high_water, anchor_id)
        self.turns[number] = SerialTurn(number, nonce, kind, anchor_id, float(sent_at), expect, window_s=window_s)
        return self.turns[number]

    def observe(self, row, now, *, elapsed=None, grace=0.0):
        """row: dict(chat_id, from_id, is_bot, message_id, date, reply_to, text, buttons). Returns the turn or None.

        `elapsed`: host-MONOTONIC seconds since the turn opened, supplied by the driver. When given, the window is judged
        on that one clock plus the message's own Telegram date: the date must lie inside the window under the declared
        skew bound, and the observation may come up to `grace` seconds after the window (the closing fetch), so an
        in-window message first seen by the closing fetch is never rejected as late. Without `elapsed` the legacy
        wall-clock rule applies."""
        mid, stamp = row.get("message_id"), finite_timestamp(row.get("date"))
        open_turns = [t for t in self.turns.values() if t.state == "awaiting"]
        turn = open_turns[0] if len(open_turns) == 1 else None
        ok = (row.get("chat_id") == self.chat_id and row.get("from_id") == self.bot_id and row.get("is_bot") is True
              and type(mid) is int and stamp is not None and finite_timestamp(now) is not None)
        window = (turn.window_s or self.reply_window_s) if turn is not None else 0
        if elapsed is None:
            timely = ok and turn is not None and 0 <= now - turn.sent_at <= window
        else:
            timely = (ok and turn is not None and type(elapsed) in (int, float) and 0 <= elapsed <= window + grace
                      and stamp <= turn.sent_at + window + self.clock_skew_s)
        if (not ok or turn is None or mid <= turn.sent_message_id or mid <= self.high_water or mid in self.used_ids
                or row.get("reply_to") not in (None, turn.sent_message_id)
                or stamp + self.clock_skew_s < turn.sent_at or stamp > now or not timely):
            self.unresolved.append(row)
            return None
        self.used_ids.add(mid)
        self.high_water = mid
        turn.replies.append(row)
        return turn

    def close(self, number, receipt_ids):
        """Close only when the observed reply ids are EXACTLY the receipt message ids bound to this turn's request."""
        turn = self.turns[number]
        if turn.state != "awaiting":
            raise RuntimeError("turn is not open")
        observed = {r["message_id"] for r in turn.replies}
        if (not isinstance(receipt_ids, (set, frozenset)) or any(type(i) is not int for i in receipt_ids)
                or observed != set(receipt_ids) or self.unresolved):
            turn.state, turn.reason = "uncertain", "observed replies differ from the bound durable receipts or unknown messages"
        else:
            turn.state = "closed"
        return turn.state

    def mark_uncertain(self, number, reason):
        turn = self.turns[number]
        turn.state, turn.reason = "uncertain", reason
        return turn
