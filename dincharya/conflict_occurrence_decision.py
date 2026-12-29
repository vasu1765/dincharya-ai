"""Receipt-bound journaled approve/skip of one withheld occurrence (experimental unified).

One decision per preview receipt. The receipt binds the exact candidate, partner set, conflict-set digest, owner chat,
bot, origin message, authority epoch and rule revision. Replay of a committed decision reads the stored outcome and never
re-enters the mutating path. A stale or expired outcome is a refusal that carries the fresh-review path.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import re
from uuid import UUID, uuid4

from dincharya.journal_operations import _idle

DIGEST_VERSION = 1
APPLIED = {"accept_override": "approved", "skip": "skipped"}
FRESH_REVIEW = ("stale", "expired")
_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
_HEX = re.compile(r"[0-9a-f]{64}\Z")


class OccurrenceRefused(Exception):
    """Nothing was written. `fresh_review` says whether a new offer may be reserved for the same review."""

    def __init__(self, reason, *, fresh_review=False, status=None):
        super().__init__(reason)
        self.reason, self.fresh_review, self.status = reason, fresh_review, status


@dataclass(frozen=True)
class PreviewReceipt:
    offer_id: str
    review_id: str
    epoch: str
    rule_id: str
    rule_revision: int
    conflict_start: datetime
    chat: int
    bot: int
    origin: int
    candidate_digest: str
    pair_set_digest: str
    digest: str

    def __post_init__(self):
        for name in ("offer_id", "review_id", "epoch", "rule_id"):
            value = getattr(self, name)
            if type(value) is not str or str(UUID(value)) != value:
                raise ValueError(f"Invalid {name}")
        for name in ("rule_revision", "chat", "bot", "origin"):
            value = getattr(self, name)
            if type(value) is not int or value <= 0:
                raise ValueError(f"Invalid {name}")
        for name in ("candidate_digest", "pair_set_digest", "digest"):
            if type(getattr(self, name)) is not str or not _HEX.fullmatch(getattr(self, name)):
                raise ValueError(f"Invalid {name}")
        if type(self.conflict_start) is not datetime or self.conflict_start.tzinfo is None:
            raise ValueError("Invalid conflict_start")


def _micros(moment):
    return (moment.astimezone(timezone.utc) - _EPOCH) // timedelta(microseconds=1)


def receipt_sha256(receipt):
    """Mirror of beta.occurrence_receipt (e0035_03): same fields, same order, ':'-joined."""
    text = ":".join(str(part) for part in (
        "occurrence-v1", receipt.offer_id, receipt.review_id, receipt.epoch, receipt.rule_id, receipt.rule_revision,
        _micros(receipt.conflict_start), receipt.chat, receipt.bot, receipt.origin, receipt.candidate_digest,
        receipt.pair_set_digest, receipt.digest))
    return sha256(text.encode("utf-8")).hexdigest()


def occurrence_intent(receipt, decision, request_id):
    """(object, evidence) accepted by authority_journal for event `occurrence_review`."""
    if decision not in APPLIED:
        raise ValueError("Unsupported occurrence decision")
    if type(request_id) is not int or not 0 < request_id <= 2**63 - 1:
        raise ValueError("Invalid request identity")
    return ({"review_id": receipt.review_id, "rule_id": receipt.rule_id, "rule_revision": receipt.rule_revision,
             "decision": decision, "offer_id": receipt.offer_id, "digest_sha256": receipt.digest,
             "digest_version": DIGEST_VERSION},
            {"request_id": request_id, "receipt_sha256": receipt_sha256(receipt)})


@dataclass(frozen=True)
class Outcome:
    status: str
    review: str
    offer: str
    applied: int
    reason: str | None = None
    replayed: bool = False


SQL_OFFER_LOOKUP = "SELECT * FROM beta.occurrence_offer_lookup(%s,%s,%s,%s)"


@dataclass(frozen=True)
class OfferRecord:
    """Durable, owner-bound view of one stored offer from beta.occurrence_offer_lookup.

    Column order of the SQL result: offer, review, epoch, rule, rule_revision, conflict_start, chat, bot, origin,
    candidate_digest, pair_set_digest, digest, pair_count, state, live. `live` is computed by the database clock
    (state='offered' AND expires>clock_timestamp()); the gateway never compares against its own clock.
    """
    offer: str
    review: str
    epoch: str
    rule: str
    rule_revision: int
    conflict_start: datetime
    chat: int
    bot: int
    origin: int | None
    candidate_digest: str
    pair_set_digest: str
    digest: str
    pair_count: int
    state: str
    live: bool

    def receipt(self):
        """The exact PreviewReceipt, or None while the send has not been acknowledged (no origin yet)."""
        if self.origin is None:
            return None
        return PreviewReceipt(self.offer, self.review, self.epoch, self.rule, self.rule_revision, self.conflict_start,
                              self.chat, self.bot, self.origin, self.candidate_digest, self.pair_set_digest, self.digest)


class OccurrenceGateway:
    """Gateway-side use of the dedicated occurrence journal event. Owner and bot are fixed at construction."""

    def __init__(self, operations, gateway, owner, bot):
        if type(owner) is not int or type(bot) is not int or owner <= 0 or bot <= 0:
            raise ValueError("Owner and bot identity required")
        self.operations, self.gateway, self.owner, self.bot = operations, gateway, owner, bot

    def reserve(self, review_id):
        """Reserve a preview receipt BEFORE any send. Returns the stored row or None when no live conflict remains."""
        _idle(self.gateway)
        return self.gateway.execute("SELECT * FROM beta.reserve_occurrence_offer(%s,%s,%s)",
                                    (self.owner, self.bot, review_id)).fetchone()

    def lookup(self, *, offer_id=None, review_id=None):
        """Read-only durable lookup of ONE stored offer (by offer id, or the open offer of a review) or None.

        Fails closed: a row that is not exactly this owner's and bot's, or has an invalid shape, is treated as absent.
        """
        if (offer_id is None) == (review_id is None):
            raise ValueError("exactly one of offer_id or review_id")
        _idle(self.gateway)
        row = self.gateway.execute(SQL_OFFER_LOOKUP, (self.owner, self.bot, offer_id, review_id)).fetchone()
        if row is None:
            return None
        try:
            offer, review, epoch, rule = (str(x) for x in row[:4])
            record = OfferRecord(offer, review, epoch, rule, row[4], row[5], row[6], row[7], row[8], row[9], row[10],
                                 row[11], row[12], row[13], row[14])
            for value in (offer, review, epoch, rule):
                UUID(value)
            PreviewReceipt(offer, review, epoch, rule, record.rule_revision, record.conflict_start, record.chat,
                           record.bot, record.origin or 1, record.candidate_digest, record.pair_set_digest, record.digest)
        except (ValueError, TypeError, IndexError):
            return None
        if (record.chat, record.bot) != (self.owner, self.bot) or type(record.live) is not bool:
            return None
        if record.origin is not None and (type(record.origin) is not int or record.origin <= 0):
            return None
        return record

    def notice_origin(self, review_id):
        """Read the acknowledged, current-epoch message for this review."""
        _idle(self.gateway)
        row = self.gateway.execute("SELECT beta.occurrence_notice_origin(%s,%s,%s)",
                                   (self.owner, self.bot, review_id)).fetchone()
        return row[0] if row else None

    def dismissal_origins(self, review_id):
        """Read-only: every acknowledged message of this owner that is a valid dismissal origin for the review."""
        _idle(self.gateway)
        rows = self.gateway.execute("SELECT * FROM beta.occurrence_dismissal_origins(%s,%s,%s)",
                                    (self.owner, self.bot, review_id)).fetchall()
        return {row[0] for row in rows if type(row[0]) is int and row[0] > 0}

    def reserve_dismissal_prompt(self):
        """Reserve a fresh dismissal prompt for the oldest still-held, no-longer-decidable review of this owner, or None.

        Row: (review_id, ticket, title, conflict_start, candidate_count, reason)."""
        _idle(self.gateway)
        row = self.gateway.execute("SELECT * FROM beta.reserve_occurrence_dismissal_prompt(%s,%s)",
                                   (self.owner, self.bot)).fetchone()
        if row is None:
            return None
        review, ticket = str(row[0]), str(row[1])
        UUID(review), UUID(ticket)
        return (review, ticket) + tuple(row[2:6])

    def reserve_held_question(self):
        """Reserve a new message for the longest waiting question that can be answered, or None.

        Row: (review_id, ticket, title, conflict_start, candidate_count, more)."""
        _idle(self.gateway)
        if self.gateway.execute("SELECT to_regprocedure('beta.reserve_held_question(bigint,bigint)') IS NOT NULL").fetchone() != (True,):
            return None
        return self.gateway.execute("SELECT * FROM beta.reserve_held_question(%s,%s)", (self.owner, self.bot)).fetchone()

    def finish_dismissal_prompt(self, ticket, message):
        _idle(self.gateway)
        if type(message) is not int or message <= 0:
            return False
        return self.gateway.execute("SELECT beta.finish_occurrence_dismissal_prompt(%s,%s,%s,%s)",
                                    (self.owner, self.bot, ticket, message)).fetchone() == (True,)

    def acknowledge(self, offer_id, origin):
        _idle(self.gateway)
        if type(origin) is not int or origin <= 0:
            return False
        return self.gateway.execute("SELECT beta.finish_occurrence_offer(%s,%s,%s,%s)",
                                    (self.owner, self.bot, offer_id, origin)).fetchone() == (True,)

    def fresh_review(self, review_id):
        """The refusal path of a stale or expired decision: a NEW offer over the live conflict set, or None.

        It reserves a new receipt (new offer identity, new digest); the caller must send it and obtain a new
        origin and request identity. Nothing from the refused offer is reused.
        """
        return self.reserve(review_id)

    def _check_context(self, receipt, origin):
        if (receipt.chat, receipt.bot) != (self.owner, self.bot) or receipt.origin != origin:
            raise OccurrenceRefused("receipt owner, bot or origin differs")

    def decide(self, receipt, origin, decision, request_id):
        """Apply one terminal decision. Raises OccurrenceRefused with no write when the receipt is not exact."""
        if decision not in APPLIED:
            raise OccurrenceRefused("unsupported decision")
        self._check_context(receipt, origin)
        wanted_object, wanted_evidence = occurrence_intent(receipt, decision, request_id)
        args = (self.owner, self.bot, receipt.offer_id, origin, decision, request_id)
        # Replay first and read-only: a committed decision returns its stored outcome and nothing else runs. The stored
        # outcome is returned only for the exact receipt the owner was shown: the supplied receipt digest must equal the
        # digest of the stored, acknowledged offer.
        row = self._replay(args)
        if row is not None:
            stored = self.lookup(offer_id=receipt.offer_id)
            stored_receipt = stored.receipt() if stored is not None else None
            if stored_receipt is None or receipt_sha256(stored_receipt) != receipt_sha256(receipt):
                raise OccurrenceRefused("database receipt differs")
            return row
        binding = self._binding(args)
        if binding is None:
            raise OccurrenceRefused("offer is not open", fresh_review=True)
        if binding["object"] != wanted_object or binding["evidence"] != wanted_evidence:
            raise OccurrenceRefused("database receipt differs", fresh_review=True)
        result = self.operations.execute("occurrence_review", wanted_object, wanted_evidence, args,
                                         operation_id=str(uuid4()))
        outcome = Outcome(*result[:5])
        self._refuse_if_stale(outcome)
        return outcome

    @staticmethod
    def _refuse_if_stale(outcome):
        if outcome.status in FRESH_REVIEW:
            raise OccurrenceRefused(outcome.reason or outcome.status, fresh_review=True, status=outcome.status)

    def _replay(self, args):
        _idle(self.gateway)
        row = self.gateway.execute("SELECT * FROM beta.journal_replay_occurrence(%s,%s,%s,%s,%s,%s)", args).fetchone()
        if row is None:
            return None
        outcome = Outcome(*row[:5], replayed=True)
        self._refuse_if_stale(outcome)
        return outcome

    def _binding(self, args):
        _idle(self.gateway)
        try:
            row = self.gateway.execute("SELECT beta.journal_occurrence_binding(%s,%s,%s,%s,%s,%s)", args).fetchone()
        except Exception as exc:
            if getattr(exc, "sqlstate", None) != "P0002":
                raise
            return None
        return row[0] if row else None

    def status(self, review_id):
        """Read-only review state for the inspect action: (state, offer, pair_count) or None. Writes nothing."""
        _idle(self.gateway)
        return self.gateway.execute("SELECT * FROM beta.occurrence_review_status(%s,%s,%s)",
                                    (self.owner, self.bot, review_id)).fetchone()

    def supersede_skip(self, review_id):
        """Explicit owner supersession of a skip; without it a skipped occurrence is never projected again."""
        _idle(self.gateway)
        return self.gateway.execute("SELECT beta.supersede_occurrence_skip(%s,%s,%s)",
                                    (self.owner, self.bot, review_id)).fetchone() == (True,)

    def scope(self, offer_id):
        """Read-only scope of one offer: (path, [every start the decision covers]) or None. Writes nothing."""
        _idle(self.gateway)
        rows = self.gateway.execute("SELECT * FROM beta.occurrence_offer_scope(%s,%s,%s)",
                                    (self.owner, self.bot, offer_id)).fetchall()
        if not rows or len({row[0] for row in rows}) != 1:
            return None
        return rows[0][0], [row[1] for row in rows]

    def dismiss(self, review_id, origin, request_id):
        """Owner-bound, journaled dismissal of an obsolete held paired review. Raises OccurrenceRefused with no
        dismissal written when the database refuses (still decidable, not paired, already terminal)."""
        if type(origin) is not int or origin <= 0:
            raise OccurrenceRefused("origin required")
        if type(request_id) is not int or not 0 < request_id <= 2**63 - 1:
            raise OccurrenceRefused("invalid request identity")
        _idle(self.gateway)
        try:
            row = self.gateway.execute("SELECT beta.journal_occurrence_dismissal_binding(%s,%s,%s,%s,%s)",
                                       (self.owner, self.bot, review_id, origin, request_id)).fetchone()
        except Exception as exc:
            if getattr(exc, "sqlstate", None) in ("P0002", "42501"):
                raise OccurrenceRefused("review unavailable") from None
            raise
        binding = row[0] if row else None
        if (not isinstance(binding, dict) or binding.get("object", {}).get("review_id") != str(review_id)
                or binding["object"].get("decision") != "dismiss"
                or binding.get("evidence", {}).get("request_id") != request_id):
            raise OccurrenceRefused("database dismissal binding differs")
        result = self.operations.execute("occurrence_dismissal", binding["object"], binding["evidence"],
                                         (self.owner, self.bot, review_id, origin, request_id),
                                         operation_id=str(uuid4()))
        status, review, reason = result[:3]
        if status != "dismissed":
            raise OccurrenceRefused(reason or status, status=status)
        return status, str(review), reason

    def recover_dismissal(self, operation_id):
        """Recover an orphaned dismissal intent of this owner (never dismisses)."""
        return self.operations.recover_occurrence_dismissal(operation_id, self.owner, self.bot)

    def recover(self, operation_id, *, resume=None):
        """Recover an orphaned intent of this owner through the journal layer (never discards the intent)."""
        return self.operations.recover_occurrence_review(operation_id, self.owner, self.bot, resume=resume)
