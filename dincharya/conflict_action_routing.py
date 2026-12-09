"""Gateway action routing for occurrence review, pause/resume and inspect (experimental unified).

Callback data is `<code>|<uuid>` (40 bytes, Telegram limit 64). Nothing secret is carried; the database and the gateway's
registered receipts decide everything. `ActionRouter.route` parses and checks the update context (owner, bot, origin, update id)
BEFORE any collaborator is touched, so unknown or malformed data and a foreign owner, bot or origin have no side effects.

Presenting an offer follows reserve-before-send: the preview receipt is reserved in the database, sent through the (simulated)
transport, and only then acknowledged with the received message id. An uncertain send never acknowledges and is not resent.
No live Telegram traffic: the transport is any object with send(owner, text, buttons) -> {"message_id": int}.
"""
from dataclasses import dataclass, field
import re

from dincharya import conflict_disclosure_receipt as disclosure
from dincharya.conflict_occurrence_decision import OccurrenceRefused, PreviewReceipt
from dincharya.conflict_rule_transition import TransitionRefused

MAX_CALLBACK_BYTES = 64
CODES = {"ova": "approve", "ovs": "skip", "ovi": "inspect", "rtp": "pause", "rtr": "resume"}
_RE = re.compile(r"(ova|ovs|ovi|rtp|rtr)\|([0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12})\Z")
_DECISION = {"approve": "accept_override", "skip": "skip"}
SQL_OFFER_DISCLOSURE = "SELECT * FROM beta.occurrence_offer_disclosure(%s,%s,%s)"


class BadAction(ValueError):
    pass


@dataclass(frozen=True)
class ActionResult:
    ok: bool
    action: str = ""
    reason: str = ""
    state: str | None = None
    texts: tuple = field(default_factory=tuple)
    fresh_review: bool = False


def make_action_data(action, item_id):
    code = next((key for key, value in CODES.items() if value == action), None)
    if code is None:
        raise BadAction("unknown action")
    data = f"{code}|{item_id}"
    parse_action_data(data)
    return data


def parse_action_data(data):
    if type(data) is not str or len(data.encode("utf-8", "replace")) > MAX_CALLBACK_BYTES:
        raise BadAction("bad callback data")
    match = _RE.fullmatch(data)
    if match is None:
        raise BadAction("bad callback data")
    return CODES[match.group(1)], match.group(2)


def _positive(value):
    return type(value) is int and value > 0


class ActionRouter:
    """Owner, bot and origin are fixed at construction; every route re-checks them against the update."""

    def __init__(self, *, owner, bot, occurrence, transitions, transport, gateway):
        if not _positive(owner) or not _positive(bot):
            raise ValueError("Owner and bot identity required")
        self.owner, self.bot = owner, bot
        self.occurrence, self.transitions, self.transport, self.gateway = occurrence, transitions, transport, gateway
        self._offers, self._transitions, self._attempted = {}, {}, set()

    # ---- presenting (reserve before send)
    def present_offer(self, review_id):
        """Reserve the receipt, send once, acknowledge the origin, then register it. Returns the receipt or None."""
        row = self.occurrence.reserve(review_id)
        if row is None:
            return None
        offer, pairs, digest, _, candidate, pair_set, rule, revision, epoch, start = row[:10]
        offer, rule, epoch = str(offer), str(rule), str(epoch)      # drivers return uuid.UUID
        if offer in self._attempted:
            return None                              # an uncertain earlier send is never repeated
        self._attempted.add(offer)
        text = f"Scheduling conflict: {pairs} overlapping activit{'y' if pairs == 1 else 'ies'} withheld"
        try:
            sent = self.transport.send(self.owner, text, [("Approve", make_action_data("approve", offer)),
                                                           ("Skip", make_action_data("skip", offer)),
                                                           ("Details", make_action_data("inspect", offer))])
        except Exception:
            return None                              # uncertain: reservation stays, nothing acknowledged
        origin = sent.get("message_id") if isinstance(sent, dict) else None
        if not _positive(origin) or not self.occurrence.acknowledge(offer, origin):
            return None
        receipt = PreviewReceipt(offer, review_id, epoch, rule, revision, start, self.owner, self.bot, origin,
                                 candidate, pair_set, digest)
        self._offers[offer] = receipt
        return receipt

    def present_transition(self, rule_id, action, token):
        """Preview, send once with a single button, remember (preview, origin) under the caller's token."""
        preview = self.transitions.preview(rule_id, action)
        try:
            sent = self.transport.send(self.owner, f"Confirm {action} of this schedule",
                                       [(action.capitalize(), make_action_data(action, token))])
        except Exception:
            return None
        origin = sent.get("message_id") if isinstance(sent, dict) else None
        if not _positive(origin):
            return None
        self._transitions[token] = (preview, origin)
        return preview

    # ---- routing
    def route(self, update):
        try:
            if type(update) is not dict:
                raise BadAction("bad update")
            action, item = parse_action_data(update.get("data"))
        except BadAction as error:
            return ActionResult(False, "", str(error))
        for key, expected in (("from_id", self.owner), ("bot_id", self.bot)):
            if type(update.get(key)) is not int or update.get(key) != expected:
                return ActionResult(False, action, f"mismatch: {key}")
        origin, request = update.get("origin"), update.get("update_id")
        if not _positive(origin):
            return ActionResult(False, action, "mismatch: origin")
        if not _positive(request) or request > 2**63 - 1:
            return ActionResult(False, action, "missing update id")
        if action in _DECISION:
            return self._decide(action, item, origin, request)
        if action == "inspect":
            return self._inspect(item, origin)
        return self._transition(action, item, origin, request)

    def _decide(self, action, offer, origin, request):
        receipt = self._offers.get(offer)
        if receipt is None:
            return ActionResult(False, action, "unknown offer")
        if origin != receipt.origin:
            return ActionResult(False, action, "mismatch: origin")
        try:
            outcome = self.occurrence.decide(receipt, origin, _DECISION[action], request)
        except OccurrenceRefused as refused:
            return ActionResult(False, action, refused.reason, fresh_review=refused.fresh_review)
        return ActionResult(True, action, state=outcome.status)

    def _inspect(self, item, origin):
        receipt = self._offers.get(item)
        if receipt is None:
            status = self.occurrence.status(item)             # read-only; the item may be a review identity
            if status is None:
                return ActionResult(False, "inspect", "unknown item")
            return ActionResult(True, "inspect", state=status[0])
        if origin != receipt.origin:
            return ActionResult(False, "inspect", "mismatch: origin")
        rows = self.gateway.execute(SQL_OFFER_DISCLOSURE, (self.owner, self.bot, item)).fetchall()
        entries = [disclosure.ConflictEntry(proposed_start=r[0], proposed_end=r[1], existing_id=r[2],
                                            existing_revision=r[3], existing_title=r[4], existing_start=r[5],
                                            existing_end=r[6], existing_offsets=tuple(r[7]),
                                            proposed_offsets=tuple(r[8])) for r in rows]
        if not entries:
            return ActionResult(False, "inspect", "no disclosure")
        return ActionResult(True, "inspect", texts=tuple(disclosure.render_pages(entries)))

    def _transition(self, action, token, origin, request):
        registered = self._transitions.get(token)
        if registered is None or registered[0].action != action:
            return ActionResult(False, action, "unknown transition")
        preview, expected_origin = registered
        if origin != expected_origin:
            return ActionResult(False, action, "mismatch: origin")
        try:
            state = self.transitions.apply(preview, request)
        except TransitionRefused as refused:
            return ActionResult(False, action, refused.reason, fresh_review=refused.fresh_review)
        return ActionResult(True, action, state=state)
