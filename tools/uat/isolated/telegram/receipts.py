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

Rows unrelated to the turn (proposals, ui_call rows, slots) must be unchanged. Column and table names are taken from
database/personal and the pinned experimental migrations; execution against PostgreSQL is NOT verified offline.
"""
from dataclasses import dataclass, field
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
    _agg("journal_operation", [("operation", "operation"), ("outcome", "outcome")], "beta.journal_operation", "operation"),
    _agg("delivery_reservation", [("operation", "operation"), ("rule", "rule"), ("starts", "starts::text"),
                                  ("minutes", "minutes"), ("attempt", "attempt")],
         "beta.journal_delivery_reservation", "operation"),
    _agg("delivery_outcome", [("operation", "operation"), ("outcome", "outcome"), ("chat", "chat"),
                              ("message", "message")], "beta.journal_delivery_outcome", "operation"),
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


def _new_and_changed(mark, now, table):
    before, after = index(mark, table), index(now, table)
    fail(set(before) - set(after), f"{table} rows disappeared")
    new = [after[k] for k in after if k not in before]
    changed = [(before[k], after[k]) for k in after if k in before and before[k] != after[k]]
    return new, changed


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


def check_unrelated(mark, now, related, *, allow_delivery=False, allow_projection=False):
    """Every proposal outside `related` is unchanged; no slot is delivered unless this is the awaited delivery."""
    new_p, changed_p = _new_and_changed(mark, now, "proposal")
    fail([a for b, a in changed_p if a["id"] not in related], "an unrelated proposal changed")
    occurrences = index(now, "occurrence")
    new_o, changed_o = _new_and_changed(mark, now, "occurrence")
    owners = related | {p["id"] for p in new_p}
    fail([o for o in new_o if o["rule"] not in owners and not allow_projection], "an unrelated occurrence appeared")
    fail([a for _, a in changed_o if a["rule"] not in owners], "an unrelated occurrence changed")
    new_s, changed_s = _new_and_changed(mark, now, "slot")
    for _, after in changed_s:
        rule = occurrences.get(str(after["occurrence"]), {}).get("rule")
        fail(after["state"] == "sent" and not allow_delivery, "a slot was sent outside a delivery turn")
        fail(rule not in owners, "an unrelated slot changed")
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
    for offer in new_offers:
        fail(offer["proposal"] not in new_ids or offer["preview_call"] not in calls, "conflict offer not bound to this update")
        sent |= _page_ids(deliveries.get(str(offer["id"]), {}).get("state"))
    related = set(new_ids) | {c["target"] for c in now["ui_change"] if c["proposal"] in new_ids}
    check_unrelated(mark, now, related)
    return Receipt(update, sent, set(), 0, new_p, new_offers, related)


def bind_callback(mark, now, user_id, pressed):
    """pressed: ("proposal", uuid, related) | ("rule-title", fragment) | ("offer", id) | ("platform-refused",)."""
    if pressed[0] == "platform-refused":
        fail({t: mark[t] for t in TABLES} != {t: now[t] for t in TABLES} or mark["cursor"] != now["cursor"],
             "a press Telegram refused still changed the database or the cursor")
        return Receipt()
    new_ui = _common(mark, now, user_id)
    fail(now["cursor"] != mark["cursor"] + 1, "a callback turn did not process exactly one update")
    update = mark["cursor"]
    new_p, _ = _new_and_changed(mark, now, "proposal")
    fail(any(p["request_id"] != update for p in new_p), "a new proposal belongs to another update")
    new_ids = {p["id"] for p in new_p}
    proposals = index(now, "proposal")
    if pressed[0] == "proposal":
        _, proposal, related = pressed
        fail(new_p, "a confirm/cancel press created a proposal")
        fail(any(r["proposal"] != proposal or r["method"] == "sendMessage" for r in new_ui),
             "a callback receipt is not bound to the pressed proposal")
        related = {proposal} | set(related)
    elif pressed[0] == "rule-title":
        targets = [p["id"] for p in mark["proposal"] if pressed[1] in p["title"] and p["state"] in ("active", "paused")]
        fail(len(targets) != 1, "the pressed rule control does not identify exactly one owned rule")
        fail(len(new_p) != 1 or any(r["proposal"] not in new_ids for r in new_ui if r["proposal"] is not None),
             "a rule-list press must create exactly one bound proposal")
        changes = [c for c in now["ui_change"] if c["proposal"] in new_ids]
        fail(any(c["target"] != targets[0] for c in changes), "the change proposal targets another rule")
        related = new_ids | {targets[0]}
    else:  # offer
        offers = index(now, "offer")
        offer = offers.get(str(pressed[1]))
        fail(offer is None or index(mark, "offer").get(str(pressed[1]), {}).get("state") != "offered",
             "the pressed conflict offer was not open")
        fail(new_p, "a conflict press created a proposal")
        fail(any(r["proposal"] not in (None, offer["proposal"]) for r in new_ui), "receipt not bound to the offer")
        related = {offer["proposal"]} | {c["target"] for c in now["ui_change"] if c["proposal"] == offer["proposal"]}
    fail(any(r["reply_update"] not in (None, update) for r in new_ui), "a reply receipt names another update")
    for pid in related:
        fail(pid not in proposals, "a related proposal is missing")
    check_unrelated(mark, now, related)
    sent = {r["message"] for r in new_ui if r["method"] == "sendMessage"}
    edits = {r["message"] for r in new_ui if r["method"] == "editMessageText"}
    answers = sum(r["method"] == "answerCallbackQuery" for r in new_ui)
    return Receipt(update, sent, edits, answers, new_p, [], related)


def bind_quiet(mark, now, user_id, related=frozenset(), *, allow_projection=True):
    """No update processed; only the case's own captured rules (e.g. a lazily expiring preview, or the slot a fault
    acts on) may change, and no slot may become sent."""
    _common(mark, now, user_id)
    new_ui, _ = _new_and_changed(mark, now, "ui_call")
    new_p, _ = _new_and_changed(mark, now, "proposal")
    fail(new_ui or new_p or now["cursor"] != mark["cursor"], "an update was processed during a quiet observation")
    check_unrelated(mark, now, set(related), allow_projection=allow_projection)
    return Receipt(related=set(related))


def delivered_slot(mark, now, rule_id, user_id):
    """The single slot of `rule_id` that became sent during the turn, with its attempt and journal receipts."""
    occurrences = {o["id"] for o in now["occurrence"] if o["rule"] == rule_id}
    before = index(mark, "slot")
    sent = [s for s in now["slot"] if s["occurrence"] in occurrences and s["state"] == "sent"
            and before.get(str(s["id"]), {}).get("state") != "sent"]
    fail(len(sent) != 1, "not exactly one slot of the confirmed rule became sent")
    slot = sent[0]
    fail(slot["chat"] != user_id or type(slot["message"]) is not int, "the sent slot names another chat or no message")
    attempts = [a for a in now["attempt"] if a["slot_id"] == slot["id"] and a["outcome"] == "sent"]
    fail(len(attempts) != 1 or attempts[0]["chat"] != user_id or attempts[0]["message"] != slot["message"],
         "the delivery attempt receipt does not match the sent slot")
    reservations = {r["operation"] for r in now["delivery_reservation"] if r["rule"] == rule_id}
    outcomes = [o for o in now["delivery_outcome"] if o["operation"] in reservations and o["outcome"] == "sent"]
    fail(len(outcomes) > 1 or any(o["chat"] != user_id or o["message"] != slot["message"] for o in outcomes),
         "the journal delivery outcome contradicts the sent slot")
    return slot, ("journal" if outcomes else "slot-and-attempt")


def bind_delivery(mark, now, user_id, rule_id):
    new_ui, _ = _new_and_changed(mark, now, "ui_call")
    new_p, _ = _new_and_changed(mark, now, "proposal")
    fail(new_ui or new_p or now["cursor"] != mark["cursor"], "an update was processed while awaiting a delivery")
    slot, path = delivered_slot(mark, now, rule_id, user_id)
    check_unrelated(mark, now, {rule_id}, allow_delivery=True, allow_projection=True)
    return Receipt(None, {slot["message"]}, set(), 0, [], [], {rule_id}), slot, path


def rule_slots(snap, rule_id):
    occurrences = {o["id"] for o in snap["occurrence"] if o["rule"] == rule_id}
    return [s for s in snap["slot"] if s["occurrence"] in occurrences]


def fault_presend_outcome(snap, rule_id):
    """Pre-send failure proven: the worker attempted (attempts >= 1) yet nothing is sent and no message exists; the
    slot is quarantined (retry pending, uncertain or dead) and no journal outcome says 'sent'."""
    slots = rule_slots(snap, rule_id)
    if not slots or all(s["attempts"] == 0 for s in slots):
        raise Inconclusive("the worker never attempted delivery while egress was disconnected")
    fail(any(s["state"] == "sent" or s["message"] is not None for s in slots), "a slot was delivered despite the fault")
    fail(any(s["state"] not in ("pending", "uncertain", "dead") for s in slots if s["attempts"]),
         "an attempted slot is not quarantined")
    reservations = {r["operation"] for r in snap["delivery_reservation"] if r["rule"] == rule_id}
    fail(any(o["outcome"] == "sent" for o in snap["delivery_outcome"] if o["operation"] in reservations),
         "a journal outcome claims a delivery")
    return {"attempted_slots": sum(s["attempts"] > 0 for s in slots),
            "states": sorted({s["state"] for s in slots if s["attempts"]})}


def fault_unknown_outcome(snap, rule_id):
    """Unknown outcome proven: the slot leased at kill time is still 'sending' or 'uncertain' (never 'sent')."""
    slots = rule_slots(snap, rule_id)
    if any(s["state"] == "sent" for s in slots):
        raise Inconclusive("the slot settled 'sent' before the kill took effect")
    leased = [s for s in slots if s["state"] in ("sending", "uncertain")]
    if len(leased) != 1:
        raise Inconclusive("no single slot was leased at kill time")
    return {"slot_state": leased[0]["state"]}
