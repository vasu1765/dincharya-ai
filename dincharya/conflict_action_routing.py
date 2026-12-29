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
from time import monotonic
from zoneinfo import ZoneInfo

from dincharya import conflict_disclosure_receipt as disclosure
from dincharya import telegram_ui as ui
from dincharya.conflict_occurrence_decision import OccurrenceRefused, PreviewReceipt
from dincharya.conflict_review_notice import question_text
from dincharya.conflict_rule_transition import TransitionRefused

MAX_CALLBACK_BYTES = 64
CODES = {"ova": "approve", "ovs": "skip", "ovi": "inspect", "rtp": "pause", "rtr": "resume", "ovr": "review",
         "ovd": "dismiss"}
_RE = re.compile(r"(ova|ovs|ovi|rtp|rtr|ovr|ovd)\|([0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12})\Z")
_DECISION = {"approve": "accept_override", "skip": "skip"}
SQL_OFFER_DISCLOSURE = "SELECT * FROM beta.occurrence_offer_disclosure(%s,%s,%s)"
MAX_SCOPE_STARTS = 60
_IST = ZoneInfo("Asia/Kolkata")


_DISMISS_REASON = {"no_conflict": "the conflict has cleared",
                   "candidate_unavailable": "at least one of its dates is no longer available, for example because it has passed"}


def dismissal_prompt_text(title, start, count, reason):
    """What Dismiss does, disclosed before it can be chosen."""
    n = f"{count} date{'s' if count != 1 else ''}"
    start = start.astimezone(_IST)
    return (f"On hold: {title}\n"
            f"The conflict question from {ui.day(start)}, {ui.clock(start)} (IST), {n}, can no longer be answered: "
            f"{_DISMISS_REASON.get(reason, 'it is out of date')}.\n"
            "Dismiss only closes the question. It does not approve, skip or schedule any date. Later dates are checked "
            "again, and I ask again if one still overlaps.")


def scope_text(path, starts):
    """The complete scope of one decision: every start it covers and what Approve and Skip do to ALL of them."""
    n = len(starts)
    noun = "1 date" if n == 1 else f"{n} dates"
    lines = [f"This decision covers {noun}:"]
    lines += [f"• {ui.day(start)}, {ui.clock(start)} (IST)" for start in (s.astimezone(_IST) for s in starts)]
    every = "it" if n == 1 else f"all {n}"
    lines.append(f"Approve schedules {every} despite the overlap.")
    if path in ("generic", "paired"):
        lines.append(f"Skip leaves {every} out for good: {'it' if n == 1 else 'they'} will never be scheduled.")
    else:
        lines.append(f"Skip leaves {every} out. {'It does' if n == 1 else 'They do'} not come back by {'itself' if n == 1 else 'themselves'}.")
    return "\n".join(lines)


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


def is_action_data(data):
    """True when `data` is exactly one of this router's callback payloads (used by the application dispatcher)."""
    try:
        parse_action_data(data)
    except BadAction:
        return False
    return True


class ActionRouter:
    """Owner, bot and origin are fixed at construction; every route re-checks them against the update.

    `durable=True` additionally consults the database (OccurrenceGateway.lookup, needs the proposed read-only
    beta.occurrence_offer_lookup) so that, after a restart, (a) an already acknowledged open offer is never sent again,
    (b) an unacknowledged one is treated as an uncertain send and is not repeated, and (c) a callback for an offer
    presented before the restart is verified against the stored receipt instead of in-memory state. Without it the
    behaviour is the original in-memory one.
    `require_inspection=True` refuses Approve until the complete disclosure of that offer was delivered (Skip is never
    gated). The delivered mark is in memory only: after a restart the owner is simply asked to inspect again.
    """

    def __init__(self, *, owner, bot, occurrence, transitions, transport, gateway, durable=False,
                 require_inspection=False):
        if not _positive(owner) or not _positive(bot):
            raise ValueError("Owner and bot identity required")
        self.owner, self.bot = owner, bot
        self.occurrence, self.transitions, self.transport, self.gateway = occurrence, transitions, transport, gateway
        self.durable, self.require_inspection = bool(durable), bool(require_inspection)
        self._offers, self._transitions, self._attempted = {}, {}, set()
        self._pairs, self._inspected, self._notices = {}, set(), {}
        self._dismissal_prompts = {}                  # review id -> acknowledged prompt messages of this process

    def register_notice(self, review_id, origin):
        """Remember the acknowledged notice message of a review so its Review button is origin-bound."""
        if _positive(origin):
            self._notices[str(review_id)] = origin

    # ---- presenting (reserve before send)
    def present_offer(self, review_id):
        """Reserve the receipt, send once, acknowledge the origin, then register it. Returns the receipt or None.

        Duplicate-safe: an offer already registered, already acknowledged in the database (durable mode) or whose
        earlier send was uncertain is never sent again.
        """
        prior = None
        if self.durable:
            try:
                prior = self.occurrence.lookup(review_id=review_id)
            except Exception:
                return None                          # cannot prove nothing was sent: fail closed
        row = self.occurrence.reserve(review_id)
        if row is None:
            return None
        offer, pairs, digest, _, candidate, pair_set, rule, revision, epoch, start = row[:10]
        offer, rule, epoch = str(offer), str(rule), str(epoch)      # drivers return uuid.UUID
        if offer in self._offers:
            return self._offers[offer]               # already presented in this process
        if prior is not None and prior.live and prior.offer == offer:
            self._attempted.add(offer)               # the same open offer was reserved by an earlier incarnation
            receipt = prior.receipt()
            if receipt is None:
                return None                          # reserved but never acknowledged: uncertain, not repeated
            self._offers[offer], self._pairs[offer] = receipt, prior.pair_count
            return receipt
        if offer in self._attempted:
            return None                              # an uncertain earlier send is never repeated
        try:
            scope = self.occurrence.scope(offer)
        except Exception:
            return None                              # the complete scope cannot be shown: nothing is sent
        if scope is None or not scope[1] or len(scope[1]) > MAX_SCOPE_STARTS:
            return None
        self._attempted.add(offer)
        text = (f"Scheduling conflict: {pairs} overlap{'' if pairs == 1 else 's'} to decide\n"
                + scope_text(*scope))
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
        self._offers[offer], self._pairs[offer] = receipt, pairs
        return receipt

    def present_held_review(self):
        """Owner-requested recovery entry (B2.1): reserve a fresh dismissal prompt for a still-held review that can no longer
        be decided, send it with one Dismiss button, then acknowledge the message so it becomes a valid dismissal origin.
        Without one, ask the longest waiting open question again, with a Review button.
        Independent of the original notice, its acknowledgement and the withheld conflict row. Returns the review id or None.
        """
        self.held_unsent = False
        row = self.occurrence.reserve_dismissal_prompt()
        if row is not None:
            review, ticket, title, start, count, reason = row
            text, button = dismissal_prompt_text(title, start, count, reason), ("Dismiss", make_action_data("dismiss", review))
        else:
            row = self.occurrence.reserve_held_question()
            if row is None:
                return None
            review, ticket, title, start, count, more = row
            review, button = str(review), ("Review", make_action_data("review", str(review)))
            text = question_text(title, start, count) + (
                f"\n{more} more {'question is' if more == 1 else 'questions are'} waiting. Answer this one, then send /held again." if more else "")
        try:
            sent = self.transport.send(self.owner, text, [button])
        except Exception:
            sent = None                              # uncertain: the prompt stays unacknowledged; the owner may ask again
        origin = sent.get("message_id") if isinstance(sent, dict) else None
        if not _positive(origin) or not self.occurrence.finish_dismissal_prompt(ticket, origin):
            self.held_unsent = True
            return None
        self._dismissal_prompts.setdefault(review, set()).add(origin)
        return review

    def dismissal_message(self, review):
        """The newest delivered dismissal prompt of a review."""
        return max(self._dismissal_prompts.get(review, ()), default=None)

    def present_transition(self, rule_id, action, token, *, expected_revision=None, about=("", "")):
        """Preview, send once with a single button, remember (preview, origin) under the caller's token. `about` holds the
        title and what tells the schedule from others with that title."""
        preview = self.transitions.preview(rule_id, action)
        if expected_revision is not None and preview.revision != expected_revision:
            return None
        title, details = about
        text = f"{action.capitalize()} {title or 'this schedule'}? Its dates and reminders " + (
            "stop until you resume it." if action == "pause" else "start again.") + (f"\n{details}" if details else "")
        try:
            sent = self.transport.send(self.owner, text,
                                       [(action.capitalize(), make_action_data(action, token))])
        except Exception:
            return None
        origin = sent.get("message_id") if isinstance(sent, dict) else None
        if not _positive(origin):
            return None
        self._transitions[token] = (preview, origin, monotonic() + 900)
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
        if action == "review":
            return self._review(item, origin)
        if action == "dismiss":
            return self._dismiss(item, origin, request)
        return self._transition(action, item, origin, request)

    def dispatch(self, update):
        """route(), then deliver any inspection pages to the owner. The offer counts as inspected only when EVERY page
        of the complete disclosure was sent; an uncertain page send leaves it uninspected."""
        result = self.route(update)
        if not (result.ok and result.action == "inspect" and result.texts):
            return result
        for page in result.texts:
            try:
                sent = self.transport.send(self.owner, page, None)
            except Exception:
                return ActionResult(False, "inspect", "disclosure delivery uncertain", texts=result.texts)
            if not (isinstance(sent, dict) and _positive(sent.get("message_id"))):
                return ActionResult(False, "inspect", "disclosure delivery uncertain", texts=result.texts)
        self._inspected.add(parse_action_data(update["data"])[1])
        return result

    def _receipt_for(self, offer, origin):
        """(receipt, state). In-memory first; in durable mode the stored, owner-bound receipt after a restart.

        A stored offer is accepted only when its recorded origin equals the callback's origin; the decision call then
        re-verifies everything (replay of a committed decision, or the exact binding) in the database.
        """
        if not self.durable:
            return self._offers.get(offer), "offered"
        try:
            record = self.occurrence.lookup(offer_id=offer)
        except Exception:
            return None, None
        if record is None or record.offer != offer or record.origin != origin:
            return None, None
        receipt = record.receipt()
        if receipt is None:
            return None, None
        self._offers[offer], self._pairs[offer] = receipt, record.pair_count
        return receipt, record.state

    def _review(self, review, origin):
        """Notice-to-review entry: present (or recover) the offer of this review. Owner binding is enforced by the
        database; a notice this process sent is also origin-bound."""
        expected = self._notices.get(review)
        if expected is None and self.durable:
            try:
                expected = self.occurrence.notice_origin(review)
            except Exception:
                return ActionResult(False, "review", "notice unavailable")
        if (self.durable or expected is not None) and origin != expected and origin not in self._dismissal_prompts.get(review, ()):
            try:                                     # after a restart: a message that /held sent
                known = self.durable and origin in self.occurrence.dismissal_origins(review)
            except Exception:
                return ActionResult(False, "review", "origin unavailable")
            if not known:
                return ActionResult(False, "review", "mismatch: origin")
        try:
            receipt = self.present_offer(review)
        except Exception:
            return ActionResult(False, "review", "review unavailable")
        if receipt is None:
            return ActionResult(False, "review", "no confirmed offer")
        return ActionResult(True, "review", state="offered")

    def _dismiss(self, review, origin, request):
        """Owner-bound dismissal of an obsolete held paired review from its notice, an offer or a dismissal prompt. The
        database decides eligibility (only while the review can no longer be decided, under the writer lock) and
        re-checks the origin."""
        allowed = set(self._dismissal_prompts.get(review, ()))
        if review in self._notices:
            allowed.add(self._notices[review])
        if self.durable:
            try:
                allowed |= self.occurrence.dismissal_origins(review)
            except Exception:
                return ActionResult(False, "dismiss", "origin unavailable")
        if (self.durable or allowed) and origin not in allowed:
            return ActionResult(False, "dismiss", "mismatch: origin")
        try:
            status, _, _ = self.occurrence.dismiss(review, origin, request)
        except OccurrenceRefused as refused:
            return ActionResult(False, "dismiss", refused.reason)
        return ActionResult(True, "dismiss", state=status)

    def _decide(self, action, offer, origin, request):
        receipt, state = self._receipt_for(offer, origin)
        if receipt is None:
            return ActionResult(False, action, "unknown offer")
        if origin != receipt.origin:
            return ActionResult(False, action, "mismatch: origin")
        if (action == "approve" and self.require_inspection and offer not in self._inspected
                and state in (None, "offered")):
            return ActionResult(False, action, "inspection required")
        try:
            outcome = self.occurrence.decide(receipt, origin, _DECISION[action], request)
        except OccurrenceRefused as refused:
            return ActionResult(False, action, refused.reason, fresh_review=refused.fresh_review)
        return ActionResult(True, action, state=outcome.status)

    def _inspect(self, item, origin):
        receipt, _ = self._receipt_for(item, origin)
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
        expected = self._pairs.get(item)
        if expected is not None and len(entries) != expected:
            return ActionResult(False, "inspect", "incomplete disclosure")   # never page a partial conflict set
        try:
            scope = self.occurrence.scope(item)
        except Exception:
            scope = None
        if scope is None or not scope[1] or len(scope[1]) > MAX_SCOPE_STARTS:
            return ActionResult(False, "inspect", "incomplete scope")         # never page a partial batch
        return ActionResult(True, "inspect", texts=(scope_text(*scope),) + tuple(disclosure.render_pages(entries)))

    def _transition(self, action, token, origin, request):
        registered = self._transitions.get(token)
        if registered is None or registered[0].action != action:
            return ActionResult(False, action, "unknown transition")
        preview, expected_origin, expires = registered
        if expires <= monotonic() or origin != expected_origin:
            return ActionResult(False, action, "mismatch: origin")
        try:
            state = self.transitions.apply(preview, request)
        except TransitionRefused as refused:
            return ActionResult(False, action, refused.reason, fresh_review=refused.fresh_review)
        return ActionResult(True, action, state=state)
