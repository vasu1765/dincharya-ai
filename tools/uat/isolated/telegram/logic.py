"""Pure live-test logic (no I/O): per-turn correlation, reply classes, exact data, callback binding, ledger, bounds."""
from dataclasses import dataclass, field
import re
from uuid import UUID

from tools.uat.comprehension import offline

REPLY_CLASSES = tuple(name for name, _ in offline.CLASS_PATTERNS) + ("preview", "unclassified")


def classify_text(text, has_confirm_button=False):
    """Expected reply class of a bot message; anything unmatched is 'unclassified' and never resolves a turn."""
    if has_confirm_button:
        return "preview"
    import re as _re
    for name, pattern in offline.CLASS_PATTERNS:
        if _re.search(pattern, text or "", _re.I | _re.M):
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
    edited: bool = False
    deleted: bool = False


@dataclass
class Correlator:
    """Fresh per-turn correlation: a reply resolves only the single open turn it provably belongs to."""
    chat_id: int
    bot_id: int
    reply_window_s: float = 30.0
    turns: dict = field(default_factory=dict)
    unresolved: list = field(default_factory=list)

    def send(self, number, message_id, now, expect):
        if any(t.state == "awaiting" for t in self.turns.values()):
            raise RuntimeError("previous turn still awaiting: fresh correlation requires one open turn")
        self.turns[number] = Turn(number, message_id, now, expect)
        return self.turns[number]

    def receive(self, update, now):
        """Return the resolved Turn or None (recorded as unresolved; never guessed)."""
        mid = update.get("message_id")
        ok = (update.get("chat_id") == self.chat_id and update.get("from_id") == self.bot_id
              and update.get("is_bot") is True and type(mid) is int)
        open_turns = [t for t in self.turns.values() if t.state == "awaiting"]
        turn = open_turns[0] if len(open_turns) == 1 else None
        if (not ok or turn is None or update.get("reply_to") != turn.sent_message_id or mid <= turn.sent_message_id
                or not 0 <= now - turn.sent_at <= self.reply_window_s):
            self.unresolved.append(update)
            return None
        turn.state, turn.reply_id = "resolved", mid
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


def check_exact_datetime(text, date_iso, time_24h):
    """The preview must state the expected date and clock time exactly (ISO or 'D Month YYYY'; 24h or 12h)."""
    from datetime import date, time
    d, t = date.fromisoformat(date_iso), time.fromisoformat(time_24h)
    dates = {d.isoformat(), f"{d.day:02d} {d.strftime('%B')} {d.year}", f"{d.day} {d.strftime('%B')} {d.year}",
             f"{d.day:02d} {d.strftime('%b')} {d.year}"}
    hour12 = t.hour % 12 or 12
    times = {t.strftime("%H:%M"), f"{hour12}:{t.minute:02d} {'AM' if t.hour < 12 else 'PM'}",
             f"{hour12:02d}:{t.minute:02d} {'AM' if t.hour < 12 else 'PM'}"}
    return any(x in text for x in dates) and any(re.search(rf"(?<![0-9:]){re.escape(x)}(?![0-9])", text) for x in times)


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
