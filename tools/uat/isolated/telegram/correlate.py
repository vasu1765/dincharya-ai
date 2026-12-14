"""Pure serial cross-API correlator for Level 2 (no I/O, no clocks of its own).

The test user's Telegram message box and the bot's Bot API/database view are different ID domains of one private chat.
Equal numbers are never assumed. Three links are proven here, each exactly or not at all:

1. USER SEND -> BOT UPDATE. The user-side sent message (id, exact text, date) maps to exactly ONE bot-side update
   (sender = the pinned user, chat = the pinned chat, exact text, date inside the skew-bounded send window, update id
   inside the cursor interval and consecutive with the previous claim). No second user update may fall in the quiet
   window (uniqueness), and no unexplained update may sit inside the claimed interval.
2. RECEIPT -> OBSERVED MESSAGE. Every journal receipt's bot-side message id maps to exactly ONE user-observed bot message
   (text digest equal, date under the skew bound, observed after the update), one-to-one in both directions. Equal ids
   are a fact to record, not a proof; a differing id domain is carried as an explicit mapping.
3. CALLBACK TOKEN -> OFFER -> MESSAGE. The pressed callback token resolves to exactly one proposal or conflict offer, whose
   bot-side message maps (link 2) to the very user-side message the press targeted, and that message carried the token.

Verdicts: PASS, FAIL (the facts contradict the claim) or INCONCLUSIVE (a link is missing or ambiguous). Anything that is
not provably unique is never PASS. Dates are compared under the declared skew bound only.
"""
from dataclasses import dataclass, field
import hashlib
import re

PASS, FAIL, INCONCLUSIVE = "PASS", "FAIL", "INCONCLUSIVE"
UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
VERB_TOKEN = re.compile(rf"(confirm|cancel)/({UUID})")
RULE_TOKEN = re.compile(rf"rule/({UUID})")
OFFER_TOKEN = re.compile(r"(approve|cancel|inspect|page)\|([A-Za-z0-9_-]{1,40})\|([1-9][0-9]{0,3})")


@dataclass(frozen=True)
class Verdict:
    state: str
    reason: str = ""
    detail: dict = field(default_factory=dict)

    @property
    def passed(self):
        return self.state == PASS


def _ok(**detail):
    return Verdict(PASS, "", detail)


def _bad(reason, state=FAIL, **detail):
    return Verdict(state, reason, detail)


def text_sha256(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _finite(x):
    return type(x) in (int, float) and x == x and abs(x) != float("inf")


# --- link 1: user send -> bot update ----------------------------------------------------------------------------------
def map_send_to_update(sent, updates, *, user_id, chat_id, cursor_before, cursor_after, previous_update, skew_s,
                       window_s, quiet_complete):
    """sent: {"id", "text", "date"} (user-side). updates: update facts of the bot side (`l2r_protocol.update_fact`).
    The processed interval is [cursor_before, cursor_after). `previous_update` is the last claimed id or None."""
    if not all(_finite(x) for x in (sent.get("date"), skew_s, window_s)) or not isinstance(sent.get("text"), str):
        return _bad("sent fact malformed")
    if not quiet_complete:
        return _bad("the quiet window is incomplete, so uniqueness cannot be proven", INCONCLUSIVE)
    inside = [u for u in updates if cursor_before <= u["update_id"] < cursor_after]
    mine = [u for u in inside if u["from_id"] == user_id]
    if any(u["from_id"] != user_id or u["chat_id"] != chat_id for u in inside):
        return _bad("an update of another sender or chat lies inside the processed interval")
    messages = [u for u in mine if u["kind"] == "message"]
    if any(u["kind"] != "message" for u in mine):
        return _bad("a callback update lies inside a message turn's interval")
    same = [u for u in messages if u["text"] == sent["text"]]
    if not same:
        return _bad("no bot-side update carries the exact text sent", INCONCLUSIVE)
    if len(same) > 1:
        return _bad("more than one bot-side update carries the exact text (ambiguous)", INCONCLUSIVE)
    update = same[0]
    if len(messages) != 1:
        return _bad("an unexplained user update shares the quiet window")
    if not (sent["date"] - skew_s <= update["date"] <= sent["date"] + window_s + skew_s):
        return _bad("the update date lies outside the send window under the skew bound")
    if previous_update is not None and update["update_id"] != previous_update + 1:
        return _bad("the update id does not continue the consecutive sequence")
    if cursor_after != update["update_id"] + 1:
        return _bad("the cursor does not show exactly this update as processed")
    return _ok(update=update["update_id"], bot_message=update["message_id"])


def map_press_to_update(data, updates, *, user_id, chat_id, cursor_before, cursor_after, previous_update, update):
    """The press maps to exactly ONE bot-side callback update carrying exactly this token, from the pinned user and chat,
    inside the processed interval, consecutive with the previous claim, and equal to the update the database names."""
    inside = [u for u in updates if cursor_before <= u["update_id"] < cursor_after]
    if any(u["from_id"] != user_id or u["chat_id"] != chat_id for u in inside):
        return _bad("an update of another sender or chat lies inside the processed interval")
    same = [u for u in inside if u["kind"] == "callback" and u["data"] == data]
    if not same:
        return _bad("no bot-side callback update carries the pressed token", INCONCLUSIVE)
    if len(same) > 1 or len(inside) != 1:
        return _bad("the processed interval is not exactly one callback update (ambiguous)", INCONCLUSIVE)
    if (same[0]["update_id"] != update or cursor_after != update + 1
            or (previous_update is not None and update != previous_update + 1)):
        return _bad("the callback update is not the database's update or breaks the consecutive sequence")
    return _ok(update=update, bot_message=same[0]["message_id"])


# --- link 2: receipt -> observed ---------------------------------------------------------------------------------------
def map_receipts_to_observed(sent_facts, observed, receipt_ids, *, skew_s, after=None, chat_id=None):
    """sent_facts: bot-side send facts ({message_id, text_sha256, date, ...}); observed: user-side bot rows
    ({id, text, date}); receipt_ids: the message ids the journal binds to the turn. Returns detail["mapping"]
    {receipt id -> observed id}; every receipt maps to exactly one observed message and vice versa."""
    receipt_ids = set(receipt_ids)
    by_id = {}
    for fact in sent_facts:
        by_id.setdefault(fact["message_id"], []).append(fact)
    mapping, used = {}, {}
    for rid in sorted(receipt_ids):
        facts = by_id.get(rid, [])
        if len(facts) != 1:
            return _bad(f"receipt message {rid} has {len(facts)} bot-side send facts", INCONCLUSIVE if not facts else FAIL)
        fact = facts[0]
        if chat_id is not None and fact.get("chat_id") != chat_id:
            return _bad("receipt fact names a different chat")
        candidates = [o for o in observed if text_sha256(o["text"]) == fact["text_sha256"]
                      and abs(o["date"] - fact["date"]) <= skew_s and (after is None or o["date"] + skew_s >= after)]
        if len(candidates) == 0:
            return _bad(f"receipt message {rid} matches no user-observed message", INCONCLUSIVE)
        if len(candidates) > 1:
            return _bad(f"receipt message {rid} matches more than one user-observed message (ambiguous)", INCONCLUSIVE)
        target = candidates[0]["id"]
        if target in used:
            return _bad("two receipts map to one observed message")
        mapping[rid], used[target] = target, rid
    extra = {o["id"] for o in observed} - set(used)
    if extra:
        return _bad("the user observed a bot message no receipt accounts for", observed=sorted(extra))
    return _ok(mapping=mapping, ids_equal=all(k == v for k, v in mapping.items()))


# --- link 3: callback token -> offer -> message ----------------------------------------------------------------------
def token_subject(data):
    """('proposal', uuid) | ('rule', uuid) | ('offer', offer-id) for an exact token shape, else None."""
    if not isinstance(data, str):
        return None
    for pattern, kind in ((VERB_TOKEN, "proposal"), (RULE_TOKEN, "rule"), (OFFER_TOKEN, "offer")):
        m = pattern.fullmatch(data)
        if m:
            return kind, m.group(2 if kind != "rule" else 1)
    return None


def map_token_to_message(data, pressed_row, observed_rows, snapshot, mapping):
    """data: the pressed callback token; pressed_row: the user-side row pressed ({id, buttons}); observed_rows: every
    user-side bot row of the run; snapshot: the oracle snapshot; mapping: receipt id -> observed id (link 2)."""
    subject = token_subject(data)
    if subject is None:
        return _bad("the callback token has no exact known shape")
    carriers = [r for r in observed_rows if any(b[1] == data for b in r["buttons"])]
    if len(carriers) != 1:
        return _bad(f"the token appears on {len(carriers)} observed messages", INCONCLUSIVE if len(carriers) > 1 else FAIL)
    if carriers[0]["id"] != pressed_row["id"]:
        return _bad("the token was pressed on a message other than the one that carried it")
    kind, ident = subject
    if kind == "proposal":
        calls = [c for c in snapshot["ui_call"] if c["proposal"] == ident and c["method"] == "sendMessage"]
        if len(calls) != 1:
            return _bad("the token's proposal has no single sendMessage receipt", INCONCLUSIVE)
        receipts = {calls[0]["message"]}
        owner = ident
    elif kind == "offer":
        offers = [o for o in snapshot["offer"] if str(o["id"]) == ident]
        if len(offers) != 1:
            return _bad("the token names no single conflict offer", INCONCLUSIVE)
        pages = []
        for delivery in snapshot["offer_delivery"]:
            if str(delivery["offer"]) == ident and isinstance(delivery.get("state"), dict):
                pages = list((delivery["state"].get("page_message_ids") or {}).values()
                             if isinstance(delivery["state"].get("page_message_ids"), dict)
                             else delivery["state"].get("page_message_ids") or [])
        call = [c for c in snapshot["ui_call"] if c["id"] == offers[0]["preview_call"]]
        receipts = {p for p in pages if type(p) is int} | ({call[0]["message"]} if call else set())
        owner = offers[0]["proposal"]
    else:                                    # a rule-list control: its message is a rules page of this run, no offer
        return _ok(subject=subject, observed=pressed_row["id"], receipt=None)
    targets = {mapping[r] for r in receipts if r in mapping}
    if pressed_row["id"] not in targets:
        return _bad("the offer or proposal of the token is not the bot-side message that was pressed")
    return _ok(subject=subject, owner=owner, observed=pressed_row["id"], receipt=sorted(r for r in receipts if mapping.get(r) == pressed_row["id"]))


# --- late reply -------------------------------------------------------------------------------------------------------
def correlate_late_reply(late_rows, original_update, receipt_ids, mapping_verdict):
    """The closing fetch's late message is the settled receipt of the ORIGINAL update: exactly one late row, mapped
    one-to-one to exactly the receipt ids of that update (link 2 passed)."""
    if len(late_rows) != 1:
        return _bad(f"{len(late_rows)} late messages (exactly one required)", INCONCLUSIVE if not late_rows else FAIL)
    if not mapping_verdict.passed:
        return mapping_verdict
    if original_update is None or set(mapping_verdict.detail["mapping"].values()) != {late_rows[0]["id"]}:
        return _bad("the late message is not the receipt of the original update")
    return _ok(update=original_update, late=late_rows[0]["id"])
