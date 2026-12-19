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
    def __init__(self, adapter, *, bot_username=None, wall=time.time, monotonic=time.monotonic, teardown=None,
                 probe=None):
        self.adapter, self.bot_username, self.teardown = adapter, bot_username, teardown
        self.probe = probe
        self.wall, self.monotonic = wall, monotonic
        self.spent = set()

    def handle_envelope(self, raw):
        """Compatibility entry for legacy offline envelope tests."""
        call = raw.get("call") if isinstance(raw, dict) and type(raw.get("call")) is int else 0
        try:
            req = proto.validate_request(raw)
        except proto.ProtocolError:
            return proto.response_error(call, "schema")
        if req["role"] != "client" or call in self.spent:
            return proto.response_error(call, "refused")
        self.spent.add(call)
        result = self.handle(req["command"], req["args"], timeout=req["timeout_s"])
        if "error" in result:
            return proto.response_error(call, "uncertain" if result["error"] == "timeout" else result["error"])
        return proto.response_ok(call, result)

    def handle(self, command, args, *, timeout=HARD_RPC_CAP_S):
        validator = proto.ChannelValidator()
        try:
            validator.validate_request("client", command, args)
            result = getattr(self, "_" + command)(args, min(timeout, HARD_RPC_CAP_S))
            return validator.validate_result("client", command, result)
        except proto.ProtocolError:
            return {"error": "schema"}
        except (PlatformRefused, DriverRefused):
            return {"error": "refused"}
        except TimeoutError:
            return {"error": "timeout"}
        except Exception:
            return {"error": "uncertain"}

    def _identity(self, args, timeout):
        end = self.monotonic() + timeout

        def remaining():
            left = end - self.monotonic()
            if left <= 0:
                raise TimeoutError
            return left

        self.adapter.connect(remaining())
        user = self.adapter.me(remaining())
        bot = self.adapter.resolve_bot(self.bot_username, remaining())
        if user.is_bot or not bot.is_bot or bot.username != self.bot_username:
            raise DriverRefused("dedicated roles differ")
        return {"user_id": user.id, "bot_id": bot.id, "bot_username": bot.username}

    def _teardown(self, args, timeout):
        """G-1: the injected witness disconnects the client and reports credential-free removal evidence."""
        if self.teardown is None:
            raise DriverRefused("no teardown witness")
        return self.teardown()

    def _probe(self, args, timeout):
        """Credential-free boot and guest-link denial facts from the injected guest probe (never from the adapter)."""
        if self.probe is None:
            raise DriverRefused("no guest probe")
        return self.probe()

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
