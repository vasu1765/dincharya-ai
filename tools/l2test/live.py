"""Live mode (owner-run, never run by an agent): the same real worker and cases against the real Bot API.

A dedicated test bot (token in <credentials>/bot.key) and a dedicated test Telegram account driven by Telethon
(<credentials>/telethon.json: api_id, api_hash, string_session). Needs `pip install telethon`. The worker connects to
api.telegram.org with ordinary certificate verification (the venv's certifi bundle). Dispatch is shared with the
local run (scripts/l2test.py run_cases): the same prechecks, per-case environments (the reviewed lunar fixture for
L2-LUNAR-SCHEDULE) and exit accounting, cleanup failures included. 18 of the 24 cases run live; LIVE_SKIP lists
the 6 local-only ones."""
import asyncio
import concurrent.futures
import json
from pathlib import Path
import threading
import time

from . import stage as stg
from .cases import CASES, ISOLATED

# Local-only: they need the local endpoint (a second sender, injected kills and lost answers, delayed answers, a
# closed listener), or the owner checks the same requests on the installed release (PAN-15).
# Every other case runs live: exactly 18 of the 24.
LIVE_SKIP = ("L2-FOREIGN-ACTOR", "L2-FAULT-KILL-AFTER-SEND", "L2-FAULT-UNKNOWN-OUTCOME", "L2-SLOW-DUPLICATES",
             "L2-DISCONNECT-RESTORE", "L2-LUNAR-PAN15")


def selection(only=None):
    """The live case list, in suite order. A requested local-only or unknown id is an error, never silently dropped."""
    names = [name for name, _ in CASES]
    bad = sorted(set(only or ()) - set(names))
    local = sorted(set(only or ()) & set(LIVE_SKIP))
    if bad or local:
        raise SystemExit("not available live: " + ", ".join(bad + local))
    return [c for c in CASES if c[0] not in LIVE_SKIP and (not only or c[0] in only)]


def read_private(path):
    path = Path(path)
    if path.stat().st_mode & 0o077:
        raise SystemExit(f"{path}: must be mode 0600")
    return path.read_text().strip()


class SessionNotAuthorized(RuntimeError):
    """Raised inside the loop (SystemExit there would stop the loop thread instead of resolving the call)."""


class LiveApi:
    """Same surface as BotApi, backed by a Telethon user session that talks to the real bot.

    Telethon (1.x) has no usable `loop=` argument: a client binds to whichever event loop is *running in the calling
    thread*, and several of its methods (`start`, `disconnect`, `connect` on some paths) are plain functions that run
    synchronously on that thread's loop when no loop is running there. Every Telethon call is therefore *created and
    awaited inside* the harness's single background loop (`run`), never constructed on the caller's thread; that
    includes constructing the client itself, registering handlers and disconnecting."""

    CALL_TIMEOUT = 60
    quiet = 3.0   # settle(): live updates (edits after a callback answer) arrive with real network latency
    same_message_ids = False   # the user's message ids are not the bot's (each private-chat side has its own box)

    def __init__(self, creds, token, bot_username):
        from telethon import TelegramClient, events
        from telethon.sessions import StringSession
        self.token, self.base = token, None
        self.cond = threading.Condition()
        self.log, self.messages, self.on_kill, self._probed = [], {}, None, 0.0
        self.client, self._closed, self._pending = None, False, set()
        self.loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self.loop.run_forever, name="l2test-telethon", daemon=True)
        self._thread.start()
        try:
            async def connect():
                client = TelegramClient(StringSession(creds["string_session"]), int(creds["api_id"]), creds["api_hash"])
                self.client = client
                await client.connect()
                # Never client.start(): it prompts for a phone number and code on stdin. The owner authenticated this
                # session once with scripts/l2-live-setup.py; an unauthorized session is an owner action, not a retry.
                if not await client.is_user_authorized():
                    raise SessionNotAuthorized()
                me = await client.get_me()
                bot = await client.get_entity(bot_username)

                async def on_new(event):
                    await self._on_message(event, edited=False)

                async def on_edit(event):
                    await self._on_message(event, edited=True)

                client.add_event_handler(on_new, events.NewMessage(chats=bot))
                client.add_event_handler(on_edit, events.MessageEdited(chats=bot))
                return me, bot

            try:
                self.me, self.bot = self.run(connect)
            except SessionNotAuthorized:
                raise SystemExit("the dedicated Telethon session is not authorized: rerun scripts/l2-live-setup.py") from None
        except BaseException:
            self.close()
            raise

    async def _on_message(self, event, edited):
        if event.sender_id != self.bot.id:
            return
        markup = [[{"text": b.text, "callback_data": (b.data or b"").decode()} for b in row]
                  for row in (event.message.buttons or [])]
        body = {"text": event.message.message}
        if markup:
            body["reply_markup"] = {"inline_keyboard": markup}
        self.record("editMessageText" if edited else "sendMessage", body, event.message.id)

    def run(self, factory, timeout=None):
        """Run `factory()` (a zero-argument callable returning an awaitable) inside the background loop and return its
        result. The awaitable is created on the loop thread, so Telethon sees the running loop."""
        if self._closed or not self._thread.is_alive():
            raise RuntimeError("the Telethon loop is closed")

        async def runner():
            return await factory()
        future = asyncio.run_coroutine_threadsafe(runner(), self.loop)
        try:
            return future.result(timeout or self.CALL_TIMEOUT)
        except BaseException:
            future.cancel()
            raise

    def worker_ready(self, since):
        """The worker is observed answering: a probe message is sent (at most every 10 s) and ready means a bot message
        recorded after `since`. Nothing the harness did before the worker started can satisfy this."""
        with self.cond:
            if any(e["t"] >= since for e in self.log):
                return True
        if time.time() - self._probed >= 10:
            self._probed = time.time()
            self.user_send("/help")
        return False

    def record(self, method, body, message_id):
        with self.cond:
            self.log.append(dict(seq=len(self.log), t=time.time(), method=method, body=body, outcome="ok",
                                 result={"message_id": message_id} if message_id is not None else True))
            if message_id is not None:
                self.messages[message_id] = body
            self.cond.notify_all()

    def user_send(self, text, user=None):
        self.run(lambda: self.client.send_message(self.bot, text))

    PRESS_WAIT = 2.5   # an immediate answer or platform refusal arrives within this; the rest finishes in the loop

    def user_press(self, message_id, data, user=None):
        """Press an inline button as the test user.

        Telegram itself refuses a press on a control the bot has already removed (MESSAGE_ID_INVALID / DATA_INVALID):
        such a press never reaches the bot. That is recorded as `callbackRefused` only when the bot's latest recorded
        version of the message really no longer carries this control; any other refusal is raised. The bot's
        answerCallbackQuery is recorded when Telegram returns it; the worker acknowledges a first press by editing the
        message and does not answer it, so Telegram's own callback timeout completes in the background
        (`callbackTimeout`) instead of blocking the case."""
        from telethon import errors, functions

        async def press():
            request = functions.messages.GetBotCallbackAnswerRequest(peer=self.bot, msg_id=message_id, data=data.encode())
            try:
                answer = await self.client(request)
            except (errors.MessageIdInvalidError, errors.DataInvalidError) as exc:
                with self.cond:
                    current = self.messages.get(message_id)
                if current is None:
                    raise
                controls = (current.get("reply_markup") or {}).get("inline_keyboard", [])
                if any(b.get("callback_data") == data for row in controls for b in row):
                    raise
                self.record("callbackRefused", {"text": "", "callback_data": data, "reason": type(exc).__name__}, None)
                return None
            except errors.BotResponseTimeoutError:
                self.record("callbackTimeout", {"text": "", "callback_data": data}, None)
                return None
            self.record("answerCallbackQuery", {"text": answer.message or "", "show_alert": bool(answer.alert),
                                                "callback_data": data}, None)
            return answer

        if self._closed:
            raise RuntimeError("the Telethon loop is closed")
        future = asyncio.run_coroutine_threadsafe(press(), self.loop)
        done, pending = concurrent.futures.wait([future], timeout=self.PRESS_WAIT)
        if done:
            future.result()
        else:
            self._pending.update(pending)

    def finish_presses(self):
        """Observe delayed RPC failures before the case can pass. Only the driver owns _pending."""
        if not self._pending:
            return
        done, pending = concurrent.futures.wait(self._pending, timeout=self.CALL_TIMEOUT)
        self._pending.clear()
        for future in pending:
            future.cancel()
        for future in done:
            future.result()
        if pending:
            raise TimeoutError("Telegram callback request did not finish")

    def add_fault(self, *a, **k):
        raise NotImplementedError("fault injection needs the local endpoint")

    def close(self):
        """Disconnect inside the loop (Telethon's disconnect() is synchronous on a thread with no running loop), then
        stop and close the loop. Idempotent; a failed disconnect still stops the loop and is re-raised."""
        if self._closed:
            return
        error = None
        try:
            for future in list(self._pending):   # presses still waiting for Telegram's callback timeout
                future.cancel()
            if self.client is not None and self._thread.is_alive():
                self.run(lambda: self.client.disconnect(), timeout=30)
        except BaseException as exc:
            error = exc
        finally:
            self._closed = True
            if self._thread.is_alive():
                self.loop.call_soon_threadsafe(self.loop.stop)
                self._thread.join(10)
            if not self._thread.is_alive() and not self.loop.is_closed():
                self.loop.close()
        if error is not None:
            raise error

    mark = lambda self: len(self.log)

    def since(self, mark, methods=("sendMessage", "editMessageText", "answerCallbackQuery")):
        with self.cond:
            return [e for e in self.log[mark:] if e["method"] in methods]

    def wait_for(self, mark, predicate, timeout):
        deadline = time.monotonic() + timeout
        with self.cond:
            while True:
                for e in self.log[mark:]:
                    if predicate(e):
                        return e
                if time.monotonic() >= deadline:
                    return None
                self.cond.wait(0.5)

    def sent_texts(self, mark=0):
        return [e["body"]["text"] for e in self.since(mark, ("sendMessage",))]


def prepare(args, api_class=None):
    """Read the owner's dedicated test credentials and return the Env/api options for scripts/l2test.py's dispatcher,
    which applies the same fixture prechecks, per-case environment options (the reviewed lunar fixture for
    L2-LUNAR-SCHEDULE), grouping and cleanup accounting as the local run. Each environment gets its own session."""
    api_class = api_class or LiveApi
    if api_class is LiveApi:
        try:
            import telethon  # noqa: F401
        except ImportError:
            raise SystemExit("live mode needs telethon: pip install telethon")
    if not args.credentials:
        raise SystemExit("--credentials DIR is required (bot.key and telethon.json, mode 0600)")
    import certifi
    token = read_private(args.credentials / "bot.key")
    creds = json.loads(read_private(args.credentials / "telethon.json"))
    bot_username = creds["bot_username"]
    stg.BOT, stg.BOT_USERNAME = int(token.split(":")[0]), bot_username
    probe = api_class(creds, token, bot_username)
    try:
        stg.OWNER = probe.me.id
    finally:
        probe.close()
    return dict(live=dict(token=token, ca=certifi.where()), api_factory=lambda: api_class(creds, token, bot_username))
