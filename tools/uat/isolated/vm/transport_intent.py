"""Production source of the case-specific transport identity (TC03-A3, finding T-07a). Test infrastructure only.

The unknown-outcome fault may hold a send only if it is THE armed reminder. The identity is `{"chat_id", "text_sha256"}`:

* `chat_id`  the synthetic test-user chat of the owner record (`identities.test_user_id`, sent by the host with the arm request and
             cross-checked against the snapshot's conversation rows for the rule; the app guest config holds no such id);
* `text`     the exact text the reviewed worker (`dincharya.daily_live`, through `RuntimeCustody.worker`) sends for the
             occurrence. The product has no stand-alone formatter: the text is composed inline inside the worker's
             `transport` closure. It is therefore obtained by RUNNING that closure, unmodified and read-only, against
             in-memory stand-ins for its journal, store and receipt ports and capturing its `sendMessage` body (a
             `BaseException` aborts the run at that point; nothing is sent, journaled or stored). No product text format is
             duplicated here.

`establish` runs at arm time, BEFORE fault injection, from the pinned read-only SQL snapshot of the rule's proposal,
occurrence and slot, and refuses (fail closed) unless every field is present and exact. The first reservation seen later
must carry the same rule, occurrence instant and offset; its operation and `intent_sha256` are then pinned and the identity
is returned only for that reservation. Anything else returns None and nothing is ever held.
"""
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

from ..telegram import receipts
from ..telegram.l2r_protocol import GuestOutcome

MANIFEST = Path(__file__).resolve().parent.parent / "telegram-e2e-manifest.json"
CASE_ID = "L2-FAULT-UNKNOWN-OUTCOME"
TITLE_PREFIX = "L2 "


class _Captured(BaseException):
    """Raised by the capture transport; a BaseException so the product's `except Exception` cannot absorb it."""

    def __init__(self, body):
        self.body = body


class _Cursor:
    def __init__(self, row):
        self.row = row

    def fetchone(self):
        return self.row


class _Connection:
    autocommit = True
    info = SimpleNamespace(transaction_status=0)

    def __init__(self, answers):
        self.answers = answers

    def execute(self, statement, args=()):
        for marker, row in self.answers.items():
            if marker in statement:
                return _Cursor(row)
        raise AssertionError("the product worker path issued an unexpected statement")


def product_reminder_body(*, chat_id, bot_id, title, starts_utc, minutes, rule, epoch=None):
    """The exact `sendMessage` body the product worker path builds for this occurrence (read-only; nothing is sent)."""
    from dincharya.journal_runtime import RuntimeCustody

    epoch = epoch or str(uuid4())
    lease = str(uuid4())
    record = {key: None for key in ("version", "stream_id", "recovery_generation", "sequence", "previous_digest",
                                    "operation_id", "authority_epoch", "writer_role", "event", "phase", "object",
                                    "evidence", "auth_tag")}

    class Journal:
        head = {"authority_epoch": epoch}

        def require_authority_tip(self):
            return None

        def begin(self, *args, **kwargs):
            return dict(record)

    worker = _Connection({"journal_test_claim": (epoch, rule, starts_utc, minutes, lease, 1),
                          "journal_reminder_body": (chat_id, title)})
    attestor = _Connection({"journal_test_reserve": (True,)})

    def capture(method, body):
        raise _Captured({"method": method, **body})

    class Receipts:                                    # never reached: the capture aborts the run at the send
        def record(self, *args):
            raise GuestOutcome("refused")

        def authenticate(self, *args):
            return False

    custody = RuntimeCustody(journal=Journal(), tip=None, attestor=attestor, operator=None, receipts=Receipts())
    run = custody.worker(worker, capture, chat_id, bot_id)
    try:
        run()
    except _Captured as seen:
        return seen.body
    raise GuestOutcome("refused")                      # the worker path did not reach its send: nothing is derivable


def case_marker(manifest=MANIFEST, case=CASE_ID):
    """The manifest case's rule key (`drum`) and the title marker its first step schedules (`L2 drum`)."""
    try:
        cases = json.loads(Path(manifest).read_text(encoding="utf-8"))["cases"]
        entry = next(c for c in cases if c["id"] == case)
        key = entry["fault"]["rule"]
        text = entry["steps"][0]["text"]
    except (OSError, ValueError, KeyError, StopIteration, TypeError):
        raise GuestOutcome("refused") from None
    marker = f"{TITLE_PREFIX}{key}"
    if entry["fault"].get("kind") != "kill-application" or marker not in text:
        raise GuestOutcome("refused")
    return marker


def _instant_utc(text):
    try:
        moment = datetime.fromtimestamp(receipts._instant(text), timezone.utc)
    except receipts.BindingFailed:
        raise GuestOutcome("refused") from None
    if moment.microsecond:
        raise GuestOutcome("refused")
    return moment


class ProductionTransportIntent:
    """`SnapshotReservations(intent=...)` source: `needs_snapshot` makes the reservation lookup pass its snapshot."""

    needs_snapshot = True

    def __init__(self, *, bot_id, marker=None):
        if type(bot_id) is not int or not 0 < bot_id < 2**52:
            raise GuestOutcome("refused")
        self.bot_id, self.marker = bot_id, marker
        self.established = {}                         # rule -> bound identity

    @classmethod
    def from_config(cls, config):
        return cls(bot_id=getattr(config, "bot_id", None))

    def establish(self, rule, snapshot, chat=None, case=CASE_ID):
        """Derive and bind the exact intended notification of `rule`'s single pending slot; refuse when it is not exact.
        `chat` is the owner record's synthetic test-user id, supplied by the host with the arm request (the app guest
        configuration deliberately holds no test-user identity). It must be a private chat distinct from the bot and
        equal to the chat of every conversation row the pinned snapshot holds for this rule's proposal."""
        if type(chat) is not int or not 0 < chat < 2**52 or chat == self.bot_id:
            raise GuestOutcome("refused")
        seen = {c["chat"] for c in snapshot["ui_call"] if c["proposal"] == rule and c["chat"] is not None}
        if seen != {chat}:
            raise GuestOutcome("refused")
        marker = self.marker or case_marker(case=case)
        proposals = [p for p in snapshot["proposal"] if p["id"] == rule]
        slots = receipts.rule_slots(snapshot, rule)
        if len(proposals) != 1 or len(slots) != 1:
            raise GuestOutcome("refused")
        proposal, slot = proposals[0], slots[0]
        occurrence = next((o for o in snapshot["occurrence"] if str(o["id"]) == str(slot["occurrence"])), None)
        title = proposal.get("title")
        if (occurrence is None or occurrence["rule"] != rule or occurrence.get("enabled") is not True
                or slot["state"] != "pending" or slot["attempts"] != 0 or type(slot["minutes"]) is not int
                or type(title) is not str or not title or marker not in title
                or proposal.get("state") != "active"):
            raise GuestOutcome("refused")
        starts = _instant_utc(occurrence["starts"])
        body = product_reminder_body(chat_id=chat, bot_id=self.bot_id, title=title, starts_utc=starts,
                                     minutes=slot["minutes"], rule=rule)
        text = body.get("text")
        if (body.get("method") != "sendMessage" or body.get("chat_id") != chat or type(text) is not str
                or not text or set(body) != {"method", "chat_id", "text"}):
            raise GuestOutcome("refused")
        self.established[rule] = {"case": case, "slot": slot["id"], "minutes": slot["minutes"],
                                  "starts": starts.timestamp(), "chat_id": chat,
                                  "text_sha256": sha256(text.encode("utf-8")).hexdigest(), "pinned": None}
        return {"chat_id": chat, "text_sha256": self.established[rule]["text_sha256"]}

    def __call__(self, rule, row, snapshot=None):
        """The identity for THIS reservation, or None (never hold). The first reservation matching the established
        occurrence pins its operation and intent digest; any other reservation of the rule is not the armed one."""
        bound = self.established.get(rule)
        if bound is None or type(row) is not dict:
            return None
        try:
            same = (row["rule"] == rule and row["minutes"] == bound["minutes"]
                    and receipts._instant(row["starts"]) == bound["starts"])
            operation, digest = row["operation"], row["intent_sha256"]
        except (KeyError, receipts.BindingFailed):
            return None
        if not same or type(operation) is not str or type(digest) is not str or not digest:
            return None
        if bound["pinned"] is None:
            bound["pinned"] = (operation, digest)
        if bound["pinned"] != (operation, digest):
            return None
        return {"chat_id": bound["chat_id"], "text_sha256": bound["text_sha256"]}
