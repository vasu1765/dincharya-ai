"""Synthetic transport and exact-peer read-only MTProto transport."""
import asyncio
from dataclasses import dataclass
import time
import re

from .model import READ, Refused


@dataclass(frozen=True)
class Button:
    label: str
    data: str
    kind: str = "callback"


@dataclass(frozen=True)
class Message:
    id: int
    text: str
    buttons: tuple = ()
    reply_to: int | None = None
    edited: bool = False
    reminder: bool = False
    rule_id: str | None = None
    run_id: str | None = None


class MockTelegram:
    live = False

    def __init__(self, target, script=(), *, authorized=True):
        self.target, self.script, self.authorized = target, iter(script), authorized
        self.sent = []

    async def connect(self, target):
        if not self.authorized or target != self.target:
            raise Refused("Authentication or target pin failed")

    async def send(self, text):
        self.sent.append(("send", text))
        return len(self.sent)

    async def click(self, message, button):
        self.sent.append(("click", message.id, button.data))
        return len(self.sent)

    async def receive(self, anchor, timeout, check):
        check()
        batch = next(self.script, ())
        if isinstance(batch, Exception):
            raise batch
        return tuple(item for item in batch if not item.reminder and item.reply_to in (None, anchor))

    async def disconnect(self):
        pass


class RestrictedTelegram:
    """No callback, history export, dialogue enumeration or general peer API."""

    live = True

    def __init__(self, client, resolve, input_peer, user_type, flood_error):
        self._client, self._resolve, self._input_peer = client, resolve, input_peer
        self._user_type, self._flood_error = user_type, flood_error
        self._peer = None
        self._sent = set()
        self._last = None

    async def _call(self, action):
        try:
            return await action
        except self._flood_error as exc:
            raise Refused(f"Telegram flood wait ({exc.seconds}s); run stopped") from None

    async def connect(self, target):
        await self._call(self._client.connect())
        account = await self._call(self._client.get_me())
        if account is None or account.id != target.owner_id or account.bot:
            raise Refused("Authenticated owner identity differs")
        result = await self._call(self._client(self._resolve(target.username)))
        users = [user for user in result.users if user.id == target.bot_id]
        if (len(users) != 1 or not isinstance(users[0], self._user_type)
                or not users[0].bot or not users[0].access_hash
                or (users[0].username or "").casefold() != target.username.casefold()
                or getattr(result.peer, "user_id", None) != target.bot_id):
            raise Refused("Telegram bot identity differs")
        self._peer = self._input_peer(target.bot_id, users[0].access_hash)
        self._bot_id = target.bot_id

    async def send(self, text):
        if text not in READ:
            raise Refused("Live send outside the read-only transport allowlist")
        return await self._send_pinned(text)

    async def _send_pinned(self, text):
        if self._peer is None:
            raise Refused("Telegram target is unverified")
        posted = await self._call(self._client.send_message(self._peer, text, parse_mode=None, link_preview=False))
        if type(posted.id) is not int or posted.id <= 0:
            raise Refused("Telegram did not return a message identity")
        self._sent.add(posted.id)
        self._last = posted.id
        return posted.id

    async def check_idle(self):
        if self._last is None:
            return
        rows = await self._call(self._client.get_messages(self._peer, limit=13, min_id=self._last))
        if len(rows) >= 13 or any(row.id > self._last and row.out and row.id not in self._sent for row in rows):
            raise Refused("Owner activity or a busy target conversation; run stopped")

    async def receive(self, anchor, timeout, check):
        if self._peer is None or anchor not in self._sent:
            raise Refused("Receive requires a tracked outbound message")
        end = time.monotonic() + timeout
        changed = time.monotonic()
        found = {}
        while time.monotonic() < end:
            check()
            # Query only the pinned peer, strictly above this turn's outgoing ID.
            rows = await self._call(self._client.get_messages(self._peer, limit=13, min_id=anchor))
            if len(rows) >= 13:
                raise Refused("Target conversation exceeded the bounded response window")
            for row in rows:
                if row.id <= anchor:
                    continue
                if row.out:
                    if row.id not in self._sent:
                        raise Refused("Owner is using the target conversation; run stopped")
                    continue
                if row.sender_id != self._bot_id:
                    raise Refused("Unexpected sender in the target conversation")
                if row.reply_to_msg_id not in (None, anchor):
                    continue
                text = row.raw_text or ""
                if (text.casefold().startswith(("reminder:", "reminder ·", "⏰", "🔔"))
                        or re.fullmatch(r"[^\n]+ · \d{2} [A-Z][a-z]{2} \d{4}, \d{2}:\d{2} (?:AM|PM) IST", text)):
                    continue
                # No button data or arbitrary labels leave the live adapter.
                buttons = self.buttons(row)
                if getattr(row, "media", None):
                    raise Refused("Unexpected media in a test response")
                item = Message(row.id, text, buttons, row.reply_to_msg_id, bool(row.edit_date))
                if found.get(row.id) != item:
                    found[row.id], changed = item, time.monotonic()
            if found and time.monotonic() - changed >= 4:
                return tuple(found[key] for key in sorted(found))
            await asyncio.sleep(min(2, max(0, end - time.monotonic())))
        return tuple(found[key] for key in sorted(found))

    def buttons(self, row):
        return (Button("Controls present", "", "live"),) if row.reply_markup else ()

    async def disconnect(self):
        await self._client.disconnect()


async def request_login_code(client, phone, check_stop):
    from telethon.errors import PhoneMigrateError

    original_dc = client.session.dc_id
    try:
        return await client.send_code_request(phone)
    except PhoneMigrateError as error:
        # With zero request retries, Telethon switches the unauthenticated
        # session to the requested DC and then raises the original RPC error.
        if (original_dc == error.new_dc or client.session.dc_id != error.new_dc
                or not client.is_connected()):
            raise
        check_stop()
        return await client.send_code_request(phone)


def telethon_client(state, *, adapter=RestrictedTelegram, **options):
    from telethon import TelegramClient, errors, functions, types
    from telethon.sessions import StringSession

    client = TelegramClient(StringSession(state.get("session")), state["api_id"], state["api_hash"],
                            receive_updates=False, request_retries=0, connection_retries=0,
                            auto_reconnect=False, flood_sleep_threshold=0, raise_last_call_error=True,
                            device_model="Dincharya UAT")
    return adapter(client, functions.contacts.ResolveUsernameRequest, types.InputPeerUser,
                   types.User, errors.FloodWaitError, **options)
