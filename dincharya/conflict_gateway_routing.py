"""Callback routing for the conflict-disclosure gateway (experimental Stage 1).

Callback data (<= 64 bytes, Telegram limit):  `<action>|<offer_id>|<page>`  with action in
approve | cancel | inspect | page. Nothing secret is carried; the offer row decides everything.

`route_callback` parses and checks the update context BEFORE any repository access, so malformed data or a
callback from a different owner, bot or origin is refused with no side effect. Handlers raise nothing: every
outcome is a `Routed` result (ok, action, texts, reason).
"""
import re
from dataclasses import dataclass, field

from dincharya import conflict_disclosure_receipt as cd

ACTIONS = ("approve", "cancel", "inspect", "page")
_RE = re.compile(r"^(approve|cancel|inspect|page)\|([A-Za-z0-9_-]{1,40})\|([1-9][0-9]{0,3})$")
MAX_CALLBACK_BYTES = 64


class BadCallback(ValueError):
    pass


@dataclass(frozen=True)
class Routed:
    ok: bool
    action: str = ""
    texts: tuple = field(default_factory=tuple)
    reason: str = ""
    intent: object = None


def make_callback(action, offer_id, page):
    data = f"{action}|{offer_id}|{page}"
    parse_callback(data)
    return data


def parse_callback(data):
    if not isinstance(data, str) or len(data.encode()) > MAX_CALLBACK_BYTES:
        raise BadCallback("bad callback data")
    m = _RE.fullmatch(data)
    if not m:
        raise BadCallback("bad callback data")
    return m.group(1), m.group(2), int(m.group(3))


def route_callback(gateway, update, *, owner_id, bot_id, origin, now):
    """update: dict(data, from_id, bot_id, origin, message_id, update_id). Returns Routed."""
    try:
        if not isinstance(update, dict):
            raise BadCallback("bad update")
        action, offer_id, page = parse_callback(update.get("data"))
        for k, v in (("from_id", owner_id), ("bot_id", bot_id), ("origin", origin)):
            if update.get(k) != v or type(update.get(k)) is not type(v):
                return Routed(False, action, reason=f"mismatch: {k}")
        mid = update.get("message_id")
        ctx = dict(owner_id=owner_id, bot_id=bot_id, origin=origin)
        if action == "approve":
            rid = update.get("update_id")
            if type(rid) is not int:
                return Routed(False, action, reason="missing update id")
            o = gateway.repo.get_offer(offer_id)
            if o is None:
                return Routed(False, action, reason="unknown offer")
            if page != o.page_count:
                return Routed(False, action, reason="approve is bound to the final page")
            intent = gateway.handle_approval(gateway.token_for(offer_id), callback_message_id=mid, spans=o.spans,
                                             request_id=rid, now=now, **ctx)
            return Routed(True, action, intent=intent)
        if action == "cancel":
            gateway.cancel_offer(offer_id, message_id=mid, now=now, **ctx)
            return Routed(True, action)
        if action == "inspect":
            return Routed(True, action, tuple(gateway.inspect_page(offer_id, page, message_id=mid, now=now, **ctx)))
        return Routed(True, action, (gateway.page_text(offer_id, page, message_id=mid, now=now, **ctx),))
    except BadCallback as x:
        return Routed(False, "", reason=str(x))
    except (cd.ApprovalRefused, cd.IncompleteRetrieval, cd.NotRenderable) as x:
        return Routed(False, update.get("data", "").split("|")[0] if isinstance(update.get("data"), str) else "",
                      reason=str(x))
