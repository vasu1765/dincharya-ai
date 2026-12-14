"""Thin client-guest agent for Level 2: executes `send`, `press`, `fetch` and `clock`, returns raw facts, nothing else.

This runs inside the client VM, which holds the dedicated test-user MTProto session and nothing else. It contains NO
oracle logic: it never classifies, correlates, compares or decides; the host orchestrator does all of that from the raw
facts returned here. It never retries (an uncertain send or press is reported once, as `uncertain`), bounds every
network operation by the request's own `timeout_s` and a hard cap, and never logs or returns credential material: errors are fixed
codes (`l2r_protocol.ERROR_CODES`), never exception text.

The transport adapter (`userclient.TelethonUserClient`, constructed from the boundary-read session in the guest) is
injected; it is the already-reviewed Telethon wrapper (MemorySession, approved data-centre endpoint, no login). It is
NOT executed offline.
"""
import time

from . import l2r_protocol as proto
from .userclient import DriverRefused, PlatformRefused, Row, UncertainOutcome

HARD_RPC_CAP_S = 20.0


def row_to_fact(row):
    """A `userclient.Row` as the typed wire fact (buttons as [label, data-or-null] pairs)."""
    if row is None:
        return None
    return {"id": row.id, "out": bool(row.out), "sender_id": row.sender_id, "chat_id": row.chat_id, "date": row.date,
            "text": row.text, "buttons": [[label, data] for label, data in row.buttons], "edit_date": row.edit_date,
            "reply_to": row.reply_to, "media": bool(row.media)}


def fact_to_row(fact):
    """Host-side inverse used by the thin driver adapter: only a validated fact becomes a Row."""
    if fact is None:
        return None
    proto.row_fact(fact)
    return Row(fact["id"], fact["out"], fact["sender_id"], fact["chat_id"], fact["date"], fact["text"],
               tuple((label, data) for label, data in fact["buttons"]), fact["edit_date"], fact["reply_to"], fact["media"])


class ClientAgent:
    def __init__(self, adapter, *, wall=time.time, monotonic=time.monotonic):
        self.adapter, self.wall, self.monotonic = adapter, wall, monotonic
        self.spent = set()          # calls already executed: a repeated call id is refused (no replay, no retry)

    def handle(self, raw):
        """One request object in, one response envelope out. Never raises into the channel."""
        call = raw.get("call") if isinstance(raw, dict) and type(raw.get("call")) is int else 0
        try:
            req = proto.validate_request(raw)
            if req["role"] != "client":
                return proto.response_error(call, "refused")
            if req["call"] in self.spent:
                return proto.response_error(call, "refused")
            self.spent.add(req["call"])
            timeout = min(req["timeout_s"], HARD_RPC_CAP_S)
            result = getattr(self, "_" + req["command"])(req["args"], timeout)
            return proto.response_ok(req["call"], proto.validate_result("client", req["command"], result))
        except proto.ProtocolError:
            return proto.response_error(call, "schema")
        except PlatformRefused:       # only press may raise it; handled inside _press, so reaching here is a refusal
            return proto.response_error(call, "refused")
        except (UncertainOutcome, TimeoutError):
            return proto.response_error(call, "uncertain")
        except DriverRefused:
            return proto.response_error(call, "refused")
        except Exception:             # any other adapter failure: outcome unknown, never forwarded as text
            return proto.response_error(call, "uncertain")

    def _clock(self, args, timeout):
        return {"wall": float(self.wall()), "mono": float(self.monotonic())}

    def _send(self, args, timeout):
        message_id, date = self.adapter.send_text(args["text"], timeout)
        return {"message_id": message_id, "date": float(date)}

    def _press(self, args, timeout):
        try:
            answer = self.adapter.click(args["message_id"], args["data"], timeout)
        except PlatformRefused:
            return {"answer": None, "platform_refused": True}
        return {"answer": answer if isinstance(answer, str) else None, "platform_refused": False}

    def _fetch(self, args, timeout):
        if "ids" in args:
            rows = self.adapter.fetch_ids(args["ids"], timeout)
        else:
            rows = self.adapter.fetch(args["min_id"], args["limit"], timeout)
        return {"rows": [row_to_fact(r) for r in rows]}
