"""Live mode (owner-run, never run by an agent): the same real worker and cases against the real Bot API.

A dedicated test bot (token in <credentials>/bot.key) and a dedicated test Telegram account driven by Telethon
(<credentials>/telethon.json: api_id, api_hash, string_session). Needs `pip install telethon`. The worker connects to
api.telegram.org with ordinary certificate verification (the venv's certifi bundle). Dispatch is shared with the
local run (scripts/l2test.py run_cases): the same prechecks, per-case environments (the reviewed lunar fixture for
L2-LUNAR-SCHEDULE) and exit accounting, cleanup failures included. 18 of the 23 cases run live; LIVE_SKIP lists
the 5 local-only ones."""
import asyncio
import json
from pathlib import Path
import threading
import time

from . import stage as stg
from .cases import CASES, ISOLATED

# Local-only: they need the local endpoint (a second sender, injected kills and lost answers, delayed answers, a
# closed listener). Every other case runs live: exactly 18 of the 23.
LIVE_SKIP = ("L2-FOREIGN-ACTOR", "L2-FAULT-KILL-AFTER-SEND", "L2-FAULT-UNKNOWN-OUTCOME", "L2-SLOW-DUPLICATES",
             "L2-DISCONNECT-RESTORE")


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


class LiveApi:
    """Same surface as BotApi, backed by a Telethon user session that talks to the real bot."""

    def __init__(self, creds, token, bot_username):
        from telethon import TelegramClient, events
        from telethon.sessions import StringSession
        self.token, self.base = token, None
        self.cond = threading.Condition()
        self.log, self.messages, self.on_kill, self._probed = [], {}, None, 0.0
        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self.loop.run_forever, daemon=True).start()
        self.client = TelegramClient(StringSession(creds["string_session"]), creds["api_id"], creds["api_hash"], loop=self.loop)
        self.call(self.client.start())
        self.me = self.call(self.client.get_me())
        self.bot = self.call(self.client.get_entity(bot_username))

        async def on_message(event, edited=False):
            if event.sender_id != self.bot.id:
                return
            markup = [[{"text": b.text, "callback_data": (b.data or b"").decode()} for b in row]
                      for row in (event.message.buttons or [])]
            body = {"text": event.message.message}
            if markup:
                body["reply_markup"] = {"inline_keyboard": markup}
            self.record("editMessageText" if edited else "sendMessage", body, event.message.id)

        self.client.add_event_handler(on_message, events.NewMessage(chats=self.bot))
        self.client.add_event_handler(lambda e: on_message(e, True), events.MessageEdited(chats=self.bot))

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

    def call(self, coro):
        return asyncio.run_coroutine_threadsafe(coro, self.loop).result(60)

    def record(self, method, body, message_id):
        with self.cond:
            self.log.append(dict(seq=len(self.log), t=time.time(), method=method, body=body, outcome="ok",
                                 result={"message_id": message_id}))
            self.messages[message_id] = body
            self.cond.notify_all()

    def user_send(self, text, user=None):
        self.call(self.client.send_message(self.bot, text))

    def user_press(self, message_id, data, user=None):
        from telethon import functions
        self.call(self.client(functions.messages.GetBotCallbackAnswerRequest(
            peer=self.bot, msg_id=message_id, data=data.encode())))

    def add_fault(self, *a, **k):
        raise NotImplementedError("fault injection needs the local endpoint")

    def close(self):
        self.call(self.client.disconnect())
        self.loop.call_soon_threadsafe(self.loop.stop)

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
