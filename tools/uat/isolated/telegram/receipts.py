"""Independent row-level oracle and per-turn receipt binding for Level 2 (pure; no I/O).

The oracle reads one JSON snapshot of the disposable synthetic database with raw read-only SQL (never the
application's helpers). Every turn is bound by comparing the snapshot taken immediately before the action with the one
taken after the turn's quiet period:

* message turn  -> exactly ONE processed update U (the new `ui_call.reply_update` and/or `proposal.request_id`),
                   `cursor_after == U + 1`, every new `ui_call` row `received` for the pinned recipient; the bot
                   messages the user observed must be EXACTLY the receipt message ids (`ui_call.message` of new
                   sendMessage rows plus, for a conflict disclosure, its page ids);
* callback turn -> exactly one processed update (`cursor_after == cursor_before + 1`); every new `ui_call` row bound
                   to the pressed proposal (or, for a rule-list control, to a new proposal created by that update; for
                   a conflict control, to the pressed offer); observed edits == new editMessageText receipt ids;
                   a press Telegram itself refused changes nothing at all (cursor included);
* quiet/await   -> no new ui_call/proposal rows and no processed update; an awaited reminder is the single slot of
                   the captured rule that became `sent` to the recipient with `slot.message` == the observed id, a
                   matching `beta.attempt` row and, where the journal path recorded it, a matching delivery outcome.

Every claimed update is entered in an `UpdateLedger` (exact ids, never cursor subtraction): ids are unique, the first
claim may be any id at or above the starting cursor (Telegram may jump), every later claim is exactly the previous one
plus one, and `cursor_after == claim + 1`. Rows unrelated to the turn must be unchanged: a new or changed proposal,
occurrence, slot, attempt, journal reservation/outcome, lunar rule, offer, offer delivery or change record outside the
turn's owned rules fails, so does a new `sent` slot or `sent` attempt outside a declared delivery. Column and table names are taken from
database/personal and the pinned experimental migrations; execution against PostgreSQL is NOT verified offline.
"""
from dataclasses import dataclass, field
from hashlib import sha256
import json

TABLES = ("ui_call", "proposal", "ui_change", "occurrence", "slot", "attempt", "journal_operation",
          "delivery_reservation", "delivery_outcome", "lunar_rule", "offer", "offer_delivery", "authority")
KEYS = {"ui_call": "id", "proposal": "id", "ui_change": "proposal", "occurrence": "id", "slot": "id", "attempt": "token",
        "journal_operation": "operation", "delivery_reservation": "operation", "delivery_outcome": "operation",
        "lunar_rule": "rule", "offer": "id", "offer_delivery": "offer", "authority": "recipient"}


def _agg(name, columns, source, order):
    cols = ",".join(f"'{alias}',{expr}" for alias, expr in columns)
    return f"'{name}',(SELECT coalesce(json_agg(json_build_object({cols}) ORDER BY {order}),'[]'::json) FROM {source})"


SNAPSHOT_SQL = "SELECT json_build_object(" + ",".join([
    _agg("ui_call", [("id", "id"), ("proposal", "proposal"), ("reply_update", "reply_update"), ("method", "method"),
                     ("state", "state"), ("chat", "chat"), ("message", "message")], "beta.ui_call", "reserved_at,id"),
    _agg("proposal", [("id", "id"), ("request_id", "request_id"), ("title", "title"), ("state", "state"),
                      ("frequency", "frequency"), ("starts", "starts::text"), ("at_time", "at_time::text"),
                      ("offsets", "offsets"), ("revision", "revision")], "beta.proposal", "request_id"),
    _agg("ui_change", [("proposal", "proposal"), ("target", "target"), ("action", "action"), ("outcome", "outcome")],
         "beta.ui_change", "proposal"),
    _agg("occurrence", [("id", "id"), ("rule", "rule"), ("starts", "starts::text"), ("enabled", "enabled")],
         "beta.occurrence", "id"),
    _agg("slot", [("id", "id"), ("occurrence", "occurrence"), ("minutes", "minutes"), ("due", "extract(epoch FROM due)"),
                  ("state", "state"), ("attempts", "attempts"), ("chat", "chat"), ("message", "message")],
         "beta.slot", "id"),
    _agg("attempt", [("token", "token"), ("slot_id", "slot_id"), ("outcome", "outcome"), ("chat", "chat"),
                     ("message", "message")], "beta.attempt", "at,token"),
    # every journal operation is joined to its attested intent: the event kind and the decided subject (proposal or
    # preference change id) are what the per-turn oracle checks (migrations 0019/0020 write one per approval).
    _agg("journal_operation", [("operation", "operation"), ("outcome", "m.outcome"), ("event", "i.event"),
                               ("subject", "coalesce(i.binding_text::jsonb->'object'->>'proposal_id',"
                                           "i.binding_text::jsonb->'object'->>'change_id',"
                                           "i.binding_text::jsonb->'object'->>'offer_id')"),
                               ("decision", "i.binding_text::jsonb->'object'->>'decision'"),
                               ("request", "i.binding_text::jsonb->'evidence'->>'request_id'"),
                               ("revision", "i.binding_text::jsonb->'object'->>'revision'"),
                               ("receipt_sha256", "i.binding_text::jsonb->'evidence'->>'receipt_sha256'"),
                               ("intent_sha256", "i.intent_sha256")],
         "beta.journal_operation m JOIN beta.journal_intent i USING(operation)", "operation"),
    _agg("delivery_reservation", [("operation", "operation"), ("rule", "rule"), ("starts", "starts::text"),
                                  ("minutes", "minutes"), ("attempt", "attempt"), ("lease", "lease"), ("intent_sha256", "intent_sha256")],
         "beta.journal_delivery_reservation", "operation"),
    _agg("delivery_outcome", [("operation", "operation"), ("outcome", "outcome"), ("chat", "chat"),
                              ("message", "message"), ("receipt_sha256", "receipt_sha256")], "beta.journal_delivery_outcome", "operation"),
    _agg("lunar_rule", [("rule", "r.rule"), ("state", "p.state")],
         "beta.lunar_generic_rule r JOIN beta.proposal p ON p.id=r.rule", "r.rule"),
    _agg("offer", [("id", "id"), ("proposal", "proposal"), ("preview_call", "preview_call"), ("state", "state")],
         "beta.override_offer", "created,id"),
    _agg("offer_delivery", [("offer", "offer"), ("state", "state")], "beta.override_disclosure_delivery", "offer"),
    _agg("authority", [("recipient", "recipient"), ("bot", "bot"), ("enabled", "enabled")], "beta.authority", "recipient"),
    "'cursor',(SELECT coalesce(max(cursor_id),0) FROM beta.live_release)",
]) + ")"

ROUTE_SQL = ("SELECT json_build_object('conflict_router',"
             "to_regprocedure('beta.occurrence_offer_lookup(bigint,bigint,uuid,uuid)') IS NOT NULL "
             "AND to_regprocedure('beta.occurrence_notice_origin(bigint,bigint,uuid)') IS NOT NULL "
             "AND to_regprocedure('beta.ui_paused_conflict_rules(bigint,bigint,integer)') IS NOT NULL "
             "AND to_regprocedure('beta.series_override_revision(bigint,bigint,uuid)') IS NOT NULL "
             "AND to_regprocedure('beta.initial_lunar_plan(beta.proposal)') IS NOT NULL,"
             "'gregorian',to_regclass('beta.gregorian_occurrence_edit') IS NOT NULL)")

COUNT_KEYS = ("proposals_total", "proposals_pending", "proposals_active", "proposals_paused", "proposals_cancelled",
              "proposals_expired", "lunar_rules_active", "occurrences_enabled", "slots_total", "slots_sent",
              "slots_sending", "slots_uncertain", "ui_send_received", "ui_edit_received", "ui_answer_received",
              "ui_unsettled", "journal_operations", "cursor")


class BindingFailed(Exception):
    """The database receipts contradict the observed conversation: the case FAILS."""


class Inconclusive(Exception):
    """The run cannot prove what it needs (e.g. message-id domain equality, fault effect): reported INCONCLUSIVE."""


def fail(condition, message):
    if condition:
        raise BindingFailed(message)


def parse_snapshot(raw):
    snap = json.loads(raw) if isinstance(raw, (str, bytes)) else raw
    fail(not isinstance(snap, dict) or set(snap) != set(TABLES) | {"cursor"}, "oracle snapshot shape differs")
    fail(type(snap["cursor"]) is not int, "oracle cursor is not an integer")
    for table in TABLES:
        fail(not isinstance(snap[table], list) or not all(isinstance(r, dict) for r in snap[table]),
             f"oracle table {table} malformed")
        keys = [r.get(KEYS[table]) for r in snap[table]]
        fail(len(set(map(str, keys))) != len(keys), f"oracle table {table} repeats a key")
    return snap


def index(snap, table):
    return {str(r[KEYS[table]]): r for r in snap[table]}


def counts(snap):
    p, s, u = snap["proposal"], snap["slot"], snap["ui_call"]
    by = lambda rows, key, value: sum(r.get(key) == value for r in rows)
    received = lambda method: sum(r["method"] == method and r["state"] == "received" for r in u)
    return {"proposals_total": len(p), "proposals_pending": by(p, "state", "pending"),
            "proposals_active": by(p, "state", "active"), "proposals_paused": by(p, "state", "paused"),
            "proposals_cancelled": by(p, "state", "cancelled"), "proposals_expired": by(p, "state", "expired"),
            "lunar_rules_active": by(snap["lunar_rule"], "state", "active"),
            "occurrences_enabled": by(snap["occurrence"], "enabled", True), "slots_total": len(s),
            "slots_sent": by(s, "state", "sent"), "slots_sending": by(s, "state", "sending"),
            "slots_uncertain": by(s, "state", "uncertain"), "ui_send_received": received("sendMessage"),
            "ui_edit_received": received("editMessageText"), "ui_answer_received": received("answerCallbackQuery"),
            "ui_unsettled": sum(r["state"] in ("reserved", "uncertain") for r in u),
            "journal_operations": len(snap["journal_operation"]), "cursor": snap["cursor"]}


@dataclass
class Receipt:
    update: int = None                       # the processed Telegram update id, when the database names it
    sent_ids: set = field(default_factory=set)
    edit_ids: set = field(default_factory=set)
    answers: int = 0
    new_proposals: list = field(default_factory=list)
    new_offers: list = field(default_factory=list)
    related: set = field(default_factory=set)  # proposal ids this turn may legitimately change
    calls: list = field(default_factory=list)  # the new ui_call rows of this turn (exact proposal-to-message binding)
    pages: dict = field(default_factory=dict)  # offer id -> disclosure page message ids of THAT offer's own delivery


class UpdateLedger:
    """Exact processed-update ledger of one run. A claim is (update id, cursor before, cursor after, turn)."""

    def __init__(self, start_cursor):
        fail(type(start_cursor) is not int, "ledger start cursor malformed")
        self.start, self.claims, self.entries = start_cursor, [], []

    @property
    def last(self):
        return self.claims[-1] if self.claims else None

    def claim(self, update, cursor_before, cursor_after, turn=None):
        fail(type(update) is not int or update <= 0, "claimed update id malformed")
        fail(update in self.claims, "a processed update was claimed twice")
        fail(cursor_after != update + 1, "the cursor does not show exactly the claimed update as processed")
        fail(update < cursor_before or update < self.start, "the claimed update lies below the starting cursor")
        if self.claims:
            fail(update != self.claims[-1] + 1, "processed updates are not consecutive: an update was skipped or unclaimed")
        self.claims.append(update)
        self.entries.append({"update": update, "turn": turn})
        return update


def _new_and_changed(mark, now, table):
    before, after = index(mark, table), index(now, table)
    fail(set(before) - set(after), f"{table} rows disappeared")
    new = [after[k] for k in after if k not in before]
    changed = [(before[k], after[k]) for k in after if k in before and before[k] != after[k]]
    return new, changed


def _instant(text):
    """Absolute instant of a timestamp text (timezone required); anything else fails closed."""
    from datetime import datetime

    try:
        moment = datetime.fromisoformat(str(text).replace(" ", "T", 1))
    except ValueError:
        raise BindingFailed("timestamp is not parseable") from None
    fail(moment.tzinfo is None, "timestamp has no zone")
    return moment.timestamp()


def _page_ids(delivery_state):
    """Integer message ids recorded for disclosure pages (`page_message_ids` mapping or list), if any."""
    pages = delivery_state.get("page_message_ids") if isinstance(delivery_state, dict) else None
    values = pages.values() if isinstance(pages, dict) else (pages or ())
    return {v for v in values if type(v) is int and v > 0}


def _common(mark, now, user_id):
    new_ui, changed_ui = _new_and_changed(mark, now, "ui_call")
    fail(changed_ui, "a pre-existing ui_call receipt changed during this turn")
    for row in new_ui:
        fail(row["state"] != "received", "a ui_call of this turn is not settled 'received' (reserved or uncertain)")
        fail(row["method"] != "answerCallbackQuery" and (row["chat"] != user_id or type(row["message"]) is not int),
             "a ui_call receipt names another chat or no message")
    fail(index(now, "authority") != index(mark, "authority"), "authority changed during the run")
    return new_ui


# Journal operations a TURN may legitimately create (database/personal/0019 and 0020): the attested consumption of ONE
# approval (confirm or cancel of a pending preview), of one preference change, or of one conflict-offer review. Grant,
# publication and withdrawal operations belong to the owner's setup, never to a conversation turn.
JOURNAL_TURN_EVENTS = ("approval_consumption", "preference_change")
JOURNAL_OFFER_EVENTS = JOURNAL_TURN_EVENTS + ("occurrence_review",)
NO_JOURNAL = {"required": {}, "allowed": frozenset(), "events": JOURNAL_TURN_EVENTS}


def check_journal(mark, now, expected):
    """Exact operation set of one turn. `expected["required"]` maps each decided subject (a proposal id) to its decision
    ('accept'/'reject' or None for unconstrained) and every one of them must have exactly ONE new operation; subjects in
    `expected["allowed"]` may have at most one; anything else, any other event kind, an operation without its attested
    intent columns, a changed operation, or a missing outcome fails. A quiet, message, delivery or replayed press expects
    NO journal operation at all."""
    new, changed = _new_and_changed(mark, now, "journal_operation")
    fail(changed, "a journal operation changed (operations are immutable)")
    required, allowed = dict(expected["required"]), set(expected["allowed"]) | set(expected["required"])
    seen = {}
    for op in new:
        fail(op.get("event") not in expected["events"], "an unexpected journal operation kind appeared in this turn")
        subject = op.get("subject")
        fail(not isinstance(subject, str) or not subject, "a journal operation names no decided subject")
        fail(subject not in allowed, "a journal operation is bound to a subject outside this turn")
        fail(subject in seen, "more than one journal operation for the same decision")
        fail(not isinstance(op.get("outcome"), str) or not op["outcome"], "a journal operation records no outcome")
        want = required.get(subject)
        fail(want is not None and op.get("decision") != want, "the journal operation records another decision")
        seen[subject] = op
    fail(set(required) - set(seen), "the decision of this turn has no journal operation")


def check_unrelated(mark, now, related, *, allow_delivery=False, allow_projection=False, journal=NO_JOURNAL):
    """Every proposal outside `related` is unchanged; every INSERTED and every CHANGED row of every other table must
    belong to the turn's owned rules; nothing is delivered unless this is the awaited delivery."""
    new_p, changed_p = _new_and_changed(mark, now, "proposal")
    fail([a for b, a in changed_p if a["id"] not in related], "an unrelated proposal changed")
    owners = set(related) | {p["id"] for p in new_p}
    new_o, changed_o = _new_and_changed(mark, now, "occurrence")
    fail([o for o in new_o if o["rule"] not in owners and not allow_projection], "an unrelated occurrence appeared")
    fail([a for _, a in changed_o if a["rule"] not in owners], "an unrelated occurrence changed")
    occurrences = index(now, "occurrence")
    owned_occ = {str(o["id"]) for o in now["occurrence"] if o["rule"] in owners}
    new_s, changed_s = _new_and_changed(mark, now, "slot")
    for slot in new_s:
        fail(str(slot["occurrence"]) not in owned_occ, "an unrelated slot appeared")
        fail(slot["state"] == "sent" and not allow_delivery, "a new slot was already sent outside a delivery turn")
    for _, after in changed_s:
        rule = occurrences.get(str(after["occurrence"]), {}).get("rule")
        fail(after["state"] == "sent" and not allow_delivery, "a slot was sent outside a delivery turn")
        fail(rule not in owners, "an unrelated slot changed")
    owned_slots = {s["id"] for s in now["slot"] if str(s["occurrence"]) in owned_occ}
    new_a, changed_a = _new_and_changed(mark, now, "attempt")
    for row in new_a + [a for _, a in changed_a]:
        fail(row["slot_id"] not in owned_slots, "an unrelated delivery attempt appeared or changed")
        fail(row["outcome"] == "sent" and not allow_delivery, "a sent attempt appeared outside a delivery turn")
    reservations = {r["operation"] for r in now["delivery_reservation"] if r["rule"] in owners}
    new_r, changed_r = _new_and_changed(mark, now, "delivery_reservation")
    fail([r for r in new_r + [a for _, a in changed_r] if r["rule"] not in owners], "an unrelated journal reservation")
    new_d, changed_d = _new_and_changed(mark, now, "delivery_outcome")
    for row in new_d + [a for _, a in changed_d]:
        fail(row["operation"] not in reservations, "an unrelated journal delivery outcome")
        fail(row["outcome"] == "sent" and not allow_delivery, "a sent journal outcome appeared outside a delivery turn")
    check_journal(mark, now, journal)
    new_l, changed_l = _new_and_changed(mark, now, "lunar_rule")
    fail([r for r in new_l + [a for _, a in changed_l] if r["rule"] not in owners], "an unrelated lunar rule")
    new_c, changed_c = _new_and_changed(mark, now, "ui_change")
    fail([c for c in new_c + [a for _, a in changed_c] if c["proposal"] not in owners], "an unrelated change record")
    new_f, changed_f = _new_and_changed(mark, now, "offer")
    fail([o for o in new_f + [a for _, a in changed_f] if o["proposal"] not in owners], "an unrelated override offer")
    offers = {str(o["id"]) for o in now["offer"] if o["proposal"] in owners}
    new_g, changed_g = _new_and_changed(mark, now, "offer_delivery")
    fail([o for o in new_g + [a for _, a in changed_g] if str(o["offer"]) not in offers], "an unrelated disclosure delivery")
    return True


def bind_message(mark, now, user_id):
    new_ui = _common(mark, now, user_id)
    fail(any(r["method"] != "sendMessage" for r in new_ui), "a message turn produced an edit or callback answer")
    new_p, _ = _new_and_changed(mark, now, "proposal")
    updates = {r["reply_update"] for r in new_ui if r["reply_update"] is not None} | {p["request_id"] for p in new_p}
    fail(len(updates) != 1, "the turn is not bound to exactly one processed update")
    update = next(iter(updates))
    fail(type(update) is not int or update < mark["cursor"] or now["cursor"] != update + 1,
         "cursor does not show exactly this update as processed")
    new_ids = {p["id"] for p in new_p}
    fail(any(r["proposal"] is not None and r["proposal"] not in new_ids for r in new_ui),
         "a preview receipt names a proposal not created by this update")
    fail(any(p["request_id"] != update for p in new_p), "a new proposal belongs to another update")
    calls = {r["id"]: r for r in new_ui}
    new_offers, _ = _new_and_changed(mark, now, "offer")
    deliveries = index(now, "offer_delivery")
    sent = {r["message"] for r in new_ui}
    offer_pages = {}
    for offer in new_offers:
        fail(offer["proposal"] not in new_ids or offer["preview_call"] not in calls, "conflict offer not bound to this update")
        offer_pages[str(offer["id"])] = _page_ids(deliveries.get(str(offer["id"]), {}).get("state"))
        sent |= offer_pages[str(offer["id"])]
    related = set(new_ids) | {c["target"] for c in now["ui_change"] if c["proposal"] in new_ids}
    check_unrelated(mark, now, related)
    return Receipt(update, sent, set(), 0, new_p, new_offers, related, list(new_ui), offer_pages)


def check_callback_marker(mark, now, user_id, pressed, origin):
    """Recompute the intent receipt digest independently for a settled decision."""
    kind = pressed[0]
    if kind not in {"proposal", "offer"}:
        return
    old = index(mark, "proposal")
    current = index(now, "proposal")
    if kind == "offer":
        offer = index(now, "offer")[str(pressed[1])]
        proposal = str(offer["proposal"])
        preview_id = offer["preview_call"]
        decision = "accept"
        fail(offer["state"] not in ("consumed", "expired", "stale"), "override lacks its SQL decision")
        expected = offer["state"] if offer["state"] != "consumed" else None
    else:
        proposal, decision = str(pressed[1]), pressed[3]
        if decision == "none" or old.get(proposal, {}).get("state") != "pending":
            return
        preview_id, expected = None, None
    before = old[proposal]
    change = index(now, "ui_change").get(proposal, {})
    expected = expected or change.get("outcome") or current[proposal]["state"]
    calls = [c for c in mark["ui_call"] if c["proposal"] == proposal and c["method"] == "sendMessage"
             and c["state"] == "received" and c["chat"] == user_id and c["message"] == origin
             and (preview_id is None or c["id"] == preview_id)]
    fail(len(calls) != 1, "approval lacks the exact received preview")
    call = calls[0]
    receipt = ["preview-v1", call["id"], user_id, origin]
    revision = before["revision"]
    if kind == "offer":
        receipt = ["override-v2", call["id"], user_id, origin, offer["id"], offer["digest"]]
        revision = offer["revision"]
    receipt_sha256 = sha256(":".join(map(str, receipt)).encode()).hexdigest()
    rows, _ = _new_and_changed(mark, now, "journal_operation")
    fail(len(rows) != 1, "approval lacks exactly one journal decision marker")
    marker = rows[0]
    fields = {"event": "approval_consumption", "subject": proposal, "decision": decision,
              "outcome": expected, "request": str(before["request_id"]), "revision": str(revision),
              "receipt_sha256": receipt_sha256}
    fail(any(marker.get(key) != value for key, value in fields.items()), "approval marker differs from its SQL and receipt")
    if kind == "offer":
        fail(offer["operation"] != marker["operation"], "override decision names another journal operation")


def bind_callback(mark, now, user_id, pressed):
    """pressed: ("proposal", uuid, related) | ("rule-title", fragment) | ("offer", id) | ("platform-refused",)."""
    if pressed[0] == "platform-refused":
        fail({t: mark[t] for t in TABLES} != {t: now[t] for t in TABLES} or mark["cursor"] != now["cursor"],
             "a press Telegram refused still changed the database or the cursor")
        return Receipt()
    new_ui = _common(mark, now, user_id)
    update = now["cursor"] - 1
    fail(update < mark["cursor"] or now["cursor"] == mark["cursor"], "a callback turn did not process an update")
    new_p, _ = _new_and_changed(mark, now, "proposal")
    fail(any(p["request_id"] != update for p in new_p), "a new proposal belongs to another update")
    new_ids = {p["id"] for p in new_p}
    proposals = index(now, "proposal")
    journal = NO_JOURNAL
    if pressed[0] == "proposal":
        _, proposal, related, *decision = pressed
        fail(len(decision) > 1 or (decision and decision[0] not in ("accept", "reject", "none", None)),
             "pressed decision malformed")
        # a press on a still-pending preview consumes its approval: EXACTLY one attested operation of that decision; a
        # repeated or stale press on a decided preview consumes nothing and writes none.
        pending = (index(mark, "proposal").get(str(proposal), {}).get("state") == "pending"
                   and not (decision and decision[0] == "none"))      # a declared wrong-origin press consumes nothing
        journal = {"required": {str(proposal): (decision[0] if decision else None)} if pending else {},
                   "allowed": frozenset(), "events": JOURNAL_TURN_EVENTS}
        fail(new_p, "a confirm/cancel press created a proposal")
        fail(any(r["proposal"] != proposal or r["method"] == "sendMessage" for r in new_ui),
             "a callback receipt is not bound to the pressed proposal")
        related = {proposal} | set(related)
    elif pressed[0] == "rule-title":
        targets = [p["id"] for p in mark["proposal"] if pressed[1].casefold() in p["title"].casefold()
                   and p["state"] in ("active", "paused")]
        fail(len(targets) != 1, "the pressed rule control does not identify exactly one owned rule")
        fail(len(new_p) != 1 or any(r["proposal"] not in new_ids for r in new_ui if r["proposal"] is not None),
             "a rule-list press must create exactly one bound proposal")
        changes = [c for c in now["ui_change"] if c["proposal"] in new_ids]
        fail(any(c["target"] != targets[0] for c in changes), "the change proposal targets another rule")
        related = new_ids | {targets[0]}
    elif pressed[0] == "rule-modify":
        targets = [p["id"] for p in mark["proposal"] if pressed[1].casefold() in p["title"].casefold()
                   and p["state"] == "active"]
        fail(len(targets) != 1, "the pressed modify control does not identify exactly one owned active rule")
        fail(new_p, "a modify press created a proposal (the replacement is a separate, later message)")
        fail(len(new_ui) != 1 or new_ui[0]["method"] != "sendMessage" or new_ui[0]["proposal"] is not None
             or new_ui[0]["reply_update"] != update, "a modify press must settle exactly one plain prompt reply")
        related = {targets[0]}
    else:  # offer
        offers = index(now, "offer")
        offer = offers.get(str(pressed[1]))
        fail(offer is None or index(mark, "offer").get(str(pressed[1]), {}).get("state") != "offered",
             "the pressed conflict offer was not open")
        fail(new_p, "a conflict press created a proposal")
        fail(any(r["proposal"] not in (None, offer["proposal"]) for r in new_ui), "receipt not bound to the offer")
        related = {offer["proposal"]} | {c["target"] for c in now["ui_change"] if c["proposal"] == offer["proposal"]}
        journal = {"required": {}, "allowed": frozenset({str(offer["proposal"]), str(offer["id"])}),
                   "events": JOURNAL_OFFER_EVENTS}
    fail(any(r["reply_update"] not in (None, update) for r in new_ui), "a reply receipt names another update")
    for pid in related:
        fail(pid not in proposals, "a related proposal is missing")
    check_unrelated(mark, now, related, journal=journal)
    sent = {r["message"] for r in new_ui if r["method"] == "sendMessage"}
    edits = {r["message"] for r in new_ui if r["method"] == "editMessageText"}
    answers = sum(r["method"] == "answerCallbackQuery" for r in new_ui)
    return Receipt(update, sent, edits, answers, new_p, [], related, list(new_ui))


def bind_quiet(mark, now, user_id, related=frozenset(), *, allow_projection=True):
    """No update processed; only the case's own captured rules (e.g. a lazily expiring preview, or the slot a fault
    acts on) may change, and no slot may become sent."""
    _common(mark, now, user_id)
    new_ui, _ = _new_and_changed(mark, now, "ui_call")
    new_p, _ = _new_and_changed(mark, now, "proposal")
    fail(new_ui or new_p or now["cursor"] != mark["cursor"], "an update was processed during a quiet observation")
    check_unrelated(mark, now, set(related), allow_projection=allow_projection)
    return Receipt(related=set(related))


def delivered_slot(mark, now, rule_id, user_id, *, journal=True):
    """The single slot of `rule_id` that became sent during the turn, joined to its exact occurrence, offset and attempt:
    one sent `beta.attempt` row of that slot naming the same chat and message, and, where the journal path recorded the
    delivery, exactly one reservation for (rule, the occurrence's start instant, the slot's offset, attempt number ==
    slot.attempts) whose single sent outcome names the same chat and message."""
    occurrences = {str(o["id"]): o for o in now["occurrence"] if o["rule"] == rule_id}
    before = index(mark, "slot")
    sent = [s for s in now["slot"] if str(s["occurrence"]) in occurrences and s["state"] == "sent"
            and before.get(str(s["id"]), {}).get("state") != "sent"]
    fail(len(sent) != 1, "not exactly one slot of the confirmed rule became sent")
    slot = sent[0]
    occurrence = occurrences[str(slot["occurrence"])]
    fail(slot["chat"] != user_id or type(slot["message"]) is not int, "the sent slot names another chat or no message")
    fail(type(slot["attempts"]) is not int or slot["attempts"] < 1, "the sent slot records no delivery attempt")
    fail(slot["attempts"] <= before.get(str(slot["id"]), {}).get("attempts", 0),
         "the slot shows no attempt transition during this observation (a stale delivery)")
    known_tokens = {a["token"] for a in mark["attempt"]}
    attempts = [a for a in now["attempt"] if a["slot_id"] == slot["id"] and a["outcome"] == "sent"
                and a["token"] not in known_tokens]
    fail(len(attempts) != 1 or attempts[0]["chat"] != user_id or attempts[0]["message"] != slot["message"],
         "no FRESH delivery attempt receipt matches the sent slot")
    fail(any(a["outcome"] == "sent" and a["token"] in known_tokens for a in now["attempt"] if a["slot_id"] == slot["id"]),
         "an older sent attempt of this slot already existed")
    mine = [r for r in now["delivery_reservation"] if r["rule"] == rule_id]
    path = "slot-and-attempt"
    if journal:
        known_ops = {r["operation"] for r in mark["delivery_reservation"]}
        exact = [r for r in mine if _instant(r["starts"]) == _instant(occurrence["starts"])
                 and r["minutes"] == slot["minutes"] and r["attempt"] == slot["attempts"]
                 and r["operation"] not in known_ops]
        fail(len(exact) != 1, "no single NEW journal reservation matches this occurrence, offset and attempt")
        outcomes = [o for o in now["delivery_outcome"] if o["operation"] == exact[0]["operation"]]
        fail(len(outcomes) != 1 or outcomes[0]["outcome"] != "sent" or outcomes[0]["chat"] != user_id
             or outcomes[0]["message"] != slot["message"], "the journal outcome of that exact attempt contradicts the slot")
        other = [o for o in now["delivery_outcome"] if o["operation"] in {r["operation"] for r in mine}
                 and o["operation"] != exact[0]["operation"] and o["outcome"] == "sent"]
        fail(other, "another journal delivery of this rule is recorded as sent")
        path = "journal"
    return slot, path


def bind_delivery(mark, now, user_id, rule_id, *, journal=True):
    new_ui, _ = _new_and_changed(mark, now, "ui_call")
    new_p, _ = _new_and_changed(mark, now, "proposal")
    fail(new_ui or new_p or now["cursor"] != mark["cursor"], "an update was processed while awaiting a delivery")
    slot, path = delivered_slot(mark, now, rule_id, user_id, journal=journal)
    check_unrelated(mark, now, {rule_id}, allow_delivery=True, allow_projection=True)
    return Receipt(None, {slot["message"]}, set(), 0, [], [], {rule_id}), slot, path


def rule_slots(snap, rule_id):
    occurrences = {o["id"] for o in snap["occurrence"] if o["rule"] == rule_id}
    return [s for s in snap["slot"] if s["occurrence"] in occurrences]


def lease_of(snap, rule_id, expect_state=None):
    """The exact delivery lease a fault binds to: the single slot of the rule, its attempt counter, its attempt rows and,
    where the journal path exists, the reservation of the CURRENT attempt (the operation the fault acts on)."""
    slots = rule_slots(snap, rule_id)
    if len(slots) != 1:
        raise Inconclusive("the captured rule does not have exactly one slot to inject a fault into")
    slot = slots[0]
    if expect_state is not None and slot["state"] != expect_state:
        raise Inconclusive(f"the slot is not {expect_state} at injection")
    occurrence = next(o for o in snap["occurrence"] if str(o["id"]) == str(slot["occurrence"]))
    ops = [r["operation"] for r in snap["delivery_reservation"]
           if r["rule"] == rule_id and r["minutes"] == slot["minutes"] and r["attempt"] == slot["attempts"]
           and _instant(r["starts"]) == _instant(occurrence["starts"])]
    return {"slot": slot["id"], "attempts": slot["attempts"], "state": slot["state"],
            "attempt_rows": sum(a["slot_id"] == slot["id"] for a in snap["attempt"]),
            "attempt_tokens": sorted(a["token"] for a in snap["attempt"] if a["slot_id"] == slot["id"]),
            "operations": sorted(ops), "reservations": len([r for r in snap["delivery_reservation"] if r["rule"] == rule_id]),
            "reservation_ops": sorted(r["operation"] for r in snap["delivery_reservation"] if r["rule"] == rule_id)}


def _lease_slot(snap, rule_id, lease):
    slots = [s for s in rule_slots(snap, rule_id) if s["id"] == lease["slot"]]
    fail(len(slots) != 1, "the leased slot is missing")
    return slots[0]


def fault_presend_outcome(snap, rule_id, lease, known_ops=()):
    """Pre-send failure proven for the EXACT leased slot AND a reserved attempt. After the injection the worker reserved
    a NEW delivery attempt of that slot (a reservation of the rule that neither the lease nor the pre-fault mark knew,
    numbered above the leased attempt) and attempted it while egress was disconnected: no attempt row of the slot
    carries a chat, message or `sent` outcome after the lease, the slot never became sent, and no reservation of the rule
    has a `sent` outcome. If no fresh reservation exists the fault never reached a reserved attempt: INCONCLUSIVE. This
    is evidence of quarantine only: nothing here claims the slot is retryable (OD-25)."""
    slot = _lease_slot(snap, rule_id, lease)
    if slot["attempts"] <= lease["attempts"]:
        raise Inconclusive("the worker never attempted delivery after the injection while egress was disconnected")
    fail(slot["state"] == "sent" or slot["message"] is not None, "the leased slot was delivered despite the fault")
    fail(slot["state"] not in ("pending", "sending", "uncertain", "dead"), "the attempted slot is not quarantined")
    rows = [a for a in snap["attempt"] if a["slot_id"] == slot["id"]]
    known = set(lease.get("attempt_tokens", ()))
    fresh = [a for a in rows if a["token"] not in known]      # by identity, never by a row count
    if not fresh:
        raise Inconclusive("no attempt row was recorded after the injection")
    fail(any(a["outcome"] == "sent" or a["chat"] is not None or a["message"] is not None for a in fresh),
         "an attempt after the injection carries a delivery")
    prior = set(lease.get("reservation_ops", ())) | set(lease.get("operations", ())) | set(known_ops)
    mine = [r for r in snap["delivery_reservation"] if r["rule"] == rule_id]
    occurrence = index(snap, "occurrence")[str(slot["occurrence"])]
    reserved = [r for r in mine if r["operation"] not in prior and type(r["attempt"]) is int
                and r["attempt"] == slot["attempts"] and r["attempt"] > lease["attempts"]
                and r["minutes"] == slot["minutes"] and _instant(r["starts"]) == _instant(occurrence["starts"])
                and ("lease" not in r or r["lease"] in {a["token"] for a in fresh})]
    if not reserved:
        raise Inconclusive("no delivery attempt of the leased slot was reserved after the injection (the fault did not "
                           "reach a reserved attempt)")
    outcomes = {o["operation"]: o for o in snap["delivery_outcome"]}
    fail(any(outcomes.get(r["operation"], {}).get("outcome") == "sent" for r in mine), "a journal outcome claims a delivery")
    fail(any(outcomes.get(r["operation"], {}).get("message") is not None for r in reserved),
         "a reserved attempt after the injection carries a message")
    return {"slot": slot["id"], "attempted_slots": 1, "attempts_after": slot["attempts"] - lease["attempts"],
            "states": [slot["state"]], "reserved_attempts": len(reserved),
            "reserved_operations": sorted(r["operation"] for r in reserved), "no_delivery": True}


def fault_unknown_outcome(snap, rule_id, lease):
    """Unknown outcome proven for the EXACT leased slot and operation: the slot is still `sending` or `uncertain`
    (never `sent`), no further attempt began after the kill, and the leased operation has no `sent` outcome. Whether
    Telegram delivered (zero or one message) is recorded by the user client from the verified kill onward."""
    slot = _lease_slot(snap, rule_id, lease)
    if slot["state"] == "sent":
        raise Inconclusive("the slot settled 'sent' before the kill took effect")
    fail(slot["state"] not in ("sending", "uncertain"), "the leased slot is not in an unknown-outcome state")
    fail(slot["attempts"] != lease["attempts"], "a new attempt began after the kill (resend)")
    fail(any(a["outcome"] == "sent" for a in snap["attempt"] if a["slot_id"] == slot["id"]),
         "a sent attempt exists for the leased slot")
    fail(any(o["outcome"] == "sent" for o in snap["delivery_outcome"] if o["operation"] in set(lease["operations"])),
         "the leased operation has a sent outcome")
    return {"slot": slot["id"], "slot_state": slot["state"], "operations": list(lease["operations"])}


def quarantine_fingerprint(snap, rule_id, lease):
    """What a quarantined slot looks like at the instant recovery is proven; any later change is a resend."""
    slot = _lease_slot(snap, rule_id, lease)
    return {"slot": slot["id"], "attempts": slot["attempts"],
            "tokens": sorted(a["token"] for a in snap["attempt"] if a["slot_id"] == slot["id"]),
            "reservations": sorted(r["operation"] for r in snap["delivery_reservation"] if r["rule"] == rule_id)}


def _quarantined(snap, rule_id, lease):
    slot = _lease_slot(snap, rule_id, lease)
    if slot["state"] != "uncertain":
        raise Inconclusive("the leased slot has not reached its uncertain terminal state after recovery")
    fail(slot["message"] is not None or slot["state"] == "sent", "the quarantined slot was delivered")
    mine = {r["operation"] for r in snap["delivery_reservation"] if r["rule"] == rule_id}
    fail(any(a["outcome"] == "sent" for a in snap["attempt"] if a["slot_id"] == slot["id"])
         or any(o["outcome"] == "sent" for o in snap["delivery_outcome"] if o["operation"] in mine),
         "a sent delivery receipt exists for the quarantined slot")
    return slot


def recovered_terminal(snap, rule_id, lease, observed_deliveries):
    """Terminal state after recovery for an unknown outcome: the leased slot is `uncertain` (never resent, never sent),
    the attempt counter is unchanged, and at most one delivery was ever observed by the user."""
    slot = _quarantined(snap, rule_id, lease)
    fail(slot["attempts"] != lease["attempts"], "the slot was attempted again or delivered")
    fail(observed_deliveries not in (0, 1), "more than one delivery was observed")
    return {"terminal": "uncertain", "observed_deliveries": observed_deliveries}


def recovered_presend(snap, rule_id, lease):
    """After the grant-bound recovery a pre-send slot stays conservatively quarantined as `uncertain` (OD-25): it is
    never delivered and never claimed retryable. Any other terminal state is INCONCLUSIVE (not proven), never a pass."""
    _quarantined(snap, rule_id, lease)
    return {"terminal": "uncertain", "retryable": False}


def no_resend_through_window(snap, rule_id, lease, fingerprint):
    """Closing proof of the post-recovery window: the slot is still `uncertain`, with the very attempts and reservations
    seen when recovery was proven, and nothing was sent."""
    _quarantined(snap, rule_id, lease)
    fail(quarantine_fingerprint(snap, rule_id, lease) != fingerprint,
         "an attempt or reservation of the quarantined slot appeared after recovery (resend)")
    return {"no_resend": True, "window_closed_uncertain": True}
