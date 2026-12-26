"""LiveApi against the real Telethon client class (no network).

The original live failure was `TypeError: A coroutine object is required` from `self.call(self.client.start())`:
Telethon 1.x binds to the loop running in the *calling* thread and its `start()`/`disconnect()` run synchronously
when that thread has no running loop. These tests use the real `TelegramClient`, `StringSession`, event registration
and `disconnect()`; only the network-facing coroutines (connect, authorization, get_me/get_entity, send, raw request)
are replaced, and each replacement records the thread and running loop it actually ran on."""
import asyncio
import importlib.util
import sys
import threading
import unittest
from types import SimpleNamespace
from unittest import mock

from tools.l2test import live

# Other suites assert that telethon is never imported in their process; import it only while these tests run and
# remove every telethon module again afterwards.
HAVE_TELETHON = importlib.util.find_spec("telethon") is not None
_BEFORE = set()


def setUpModule():
    global telethon, TelegramClient, errors
    _BEFORE.update(sys.modules)
    if HAVE_TELETHON:
        import telethon
        from telethon import TelegramClient, errors


def tearDownModule():
    for name in [n for n in sys.modules if n not in _BEFORE and (n == "telethon" or n.startswith("telethon."))]:
        del sys.modules[name]

CREDS = {"api_id": "12345", "api_hash": "0" * 32, "string_session": "", "bot_username": "synthetic_test_bot"}


@unittest.skipUnless(HAVE_TELETHON, "telethon not installed")
class RealTelethonSemantics(unittest.TestCase):
    def test_reproduces_the_original_failure_on_the_callers_thread(self):
        """Without a running loop on the calling thread Telethon runs disconnect() synchronously and returns None,
        which is exactly what made run_coroutine_threadsafe raise in the old adapter."""
        loop = asyncio.new_event_loop()
        thread = threading.Thread(target=loop.run_forever, daemon=True)
        thread.start()
        try:
            client = TelegramClient(telethon.sessions.StringSession(""), 12345, "0" * 32)
            result = client.disconnect()
            self.assertFalse(asyncio.iscoroutine(result))
            with self.assertRaisesRegex(TypeError, "A coroutine object is required"):
                asyncio.run_coroutine_threadsafe(result, loop)
        finally:
            loop.call_soon_threadsafe(loop.stop)
            thread.join(5)
            loop.close()


@unittest.skipUnless(HAVE_TELETHON, "telethon not installed")
class LiveApiOnTheBackgroundLoop(unittest.TestCase):
    def setUp(self):
        self.seen = []
        self.authorized = True
        self.callback = None
        test = self

        def where(name):
            test.seen.append((name, threading.current_thread().name, asyncio.get_running_loop()))

        async def connect(client):
            where("connect")

        async def is_user_authorized(client):
            where("is_user_authorized")
            return test.authorized

        async def get_me(client, input_peer=False):
            where("get_me")
            return SimpleNamespace(id=900000000101)

        async def get_entity(client, entity):
            where("get_entity")
            return SimpleNamespace(id=900000000102, username=entity)

        async def send_message(client, entity, message, **kw):
            where("send_message")
            test.sent = (entity.id, message)

        async def call(client, sender, request, ordered=False, flood_sleep_threshold=None):
            where("request")
            if test.callback is not None:
                result = test.callback(request)
                return (await result) if asyncio.iscoroutine(result) else result
            raise AssertionError("unexpected raw request %r" % type(request).__name__)

        patches = [mock.patch.object(TelegramClient, name, fn) for name, fn in (
            ("connect", connect), ("is_user_authorized", is_user_authorized), ("get_me", get_me),
            ("get_entity", get_entity), ("send_message", send_message), ("_call", call))]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def open(self):
        api = live.LiveApi(CREDS, "123456:synthetic", CREDS["bot_username"])
        self.addCleanup(api.close)
        return api

    def assert_on_loop(self, api, names):
        for name, thread, loop in self.seen:
            if name in names:
                self.assertEqual(thread, "l2test-telethon", name)
                self.assertIs(loop, api.loop, name)

    def test_startup_runs_every_telethon_call_on_the_background_loop(self):
        api = self.open()
        self.assertEqual((api.me.id, api.bot.id), (900000000101, 900000000102))
        self.assertEqual([n for n, _, _ in self.seen], ["connect", "is_user_authorized", "get_me", "get_entity"])
        self.assert_on_loop(api, {"connect", "is_user_authorized", "get_me", "get_entity"})
        self.assertEqual(len(api.client.list_event_handlers()), 2)

    def test_send_and_press_run_on_the_loop_and_record_the_answer(self):
        api = self.open()
        api.user_send("/help")
        self.assertEqual(self.sent, (900000000102, "/help"))
        self.callback = lambda request: SimpleNamespace(message="Saved", alert=False)
        mark = api.mark()
        api.user_press(41, "confirm/abc")
        (entry,) = api.since(mark)
        self.assertEqual((entry["method"], entry["body"]["text"], entry["body"]["callback_data"]),
                         ("answerCallbackQuery", "Saved", "confirm/abc"))
        self.assert_on_loop(api, {"send_message", "request"})

    def test_an_unanswered_callback_is_recorded_not_raised(self):
        api = self.open()

        def timeout(request):
            raise errors.BotResponseTimeoutError(request)
        self.callback = timeout
        mark = api.mark()
        api.user_press(41, "confirm/abc")
        self.assertEqual(api.since(mark), [])
        self.assertEqual(api.log[-1]["method"], "callbackTimeout")

    def test_a_press_on_a_removed_control_is_a_recorded_platform_refusal(self):
        api = self.open()
        api.record("sendMessage", {"text": "preview", "reply_markup": {"inline_keyboard": [
            [{"text": "Confirm", "callback_data": "confirm/abc"}]]}}, 41)
        api.record("editMessageText", {"text": "Confirmed"}, 41)          # the bot removed the controls

        def refused(request):
            raise errors.MessageIdInvalidError(request)
        self.callback = refused
        api.user_press(41, "confirm/abc")
        self.assertEqual((api.log[-1]["method"], api.log[-1]["body"]["reason"]),
                         ("callbackRefused", "MessageIdInvalidError"))

    def test_a_refusal_while_the_control_is_still_shown_is_raised(self):
        api = self.open()
        api.record("sendMessage", {"text": "preview", "reply_markup": {"inline_keyboard": [
            [{"text": "Confirm", "callback_data": "confirm/abc"}]]}}, 41)

        def refused(request):
            raise errors.MessageIdInvalidError(request)
        self.callback = refused
        with self.assertRaises(errors.MessageIdInvalidError):
            api.user_press(41, "confirm/abc")
        with self.assertRaises(errors.MessageIdInvalidError):
            api.user_press(99, "confirm/unknown")                         # a message never seen from the bot

    def test_an_unanswered_press_completes_in_the_background(self):
        api = self.open()
        release = asyncio.Event()

        async def slow(request):
            await asyncio.wait_for(release.wait(), 5)
            raise errors.BotResponseTimeoutError(request)
        self.callback = slow
        api.PRESS_WAIT = 0.05
        api.user_press(41, "confirm/abc")              # returns without waiting for Telegram's callback timeout
        self.assertNotIn("callbackTimeout", [e["method"] for e in api.log])
        api.loop.call_soon_threadsafe(release.set)
        self.assertIsNotNone(api.wait_for(0, lambda e: e["method"] == "callbackTimeout", 5))

    def test_late_refusal_checks_the_controls_before_the_case_passes(self):
        api = self.open()
        api.PRESS_WAIT = 0
        for visible in (True, False):
            release = asyncio.Event()

            async def slow_refusal(request):
                await asyncio.wait_for(release.wait(), 5)
                raise errors.DataInvalidError(request)

            self.callback = slow_refusal
            api.record("sendMessage", {"reply_markup": {"inline_keyboard": [
                [{"callback_data": "confirm/abc"}]]}}, 41)
            if not visible:
                api.record("editMessageText", {"text": "Confirmed"}, 41)
            api.user_press(41, "confirm/abc")
            api.loop.call_soon_threadsafe(release.set)
            if visible:
                with self.assertRaises(errors.DataInvalidError):
                    api.finish_presses()
            else:
                api.finish_presses()
                self.assertEqual(api.log[-1]["method"], "callbackRefused")
            self.assertFalse(api._pending)

    def test_close_cancels_a_press_still_waiting(self):
        api = self.open()
        self.callback = lambda request: asyncio.sleep(30)
        api.PRESS_WAIT = 0.05
        api.user_press(41, "confirm/abc")
        api.close()
        self.assertFalse(api._thread.is_alive())

    def test_bot_messages_and_edits_from_the_real_handlers_are_recorded(self):
        api = self.open()
        new, edit = [cb for cb, _ in api.client.list_event_handlers()]
        button = SimpleNamespace(text="Confirm", data=b"confirm/abc")

        def event(text, buttons=None, sender=900000000102, mid=7):
            return SimpleNamespace(sender_id=sender, message=SimpleNamespace(message=text, buttons=buttons, id=mid))
        api.run(lambda: new(event("preview", [[button]])))
        api.run(lambda: edit(event("Saved")))
        api.run(lambda: new(event("not the bot", sender=5)))
        sent, edited = api.since(0)
        self.assertEqual(sent["method"], "sendMessage")
        self.assertEqual(sent["body"]["reply_markup"]["inline_keyboard"][0][0]["callback_data"], "confirm/abc")
        self.assertEqual(sent["result"]["message_id"], 7)
        self.assertEqual((edited["method"], edited["body"]["text"]), ("editMessageText", "Saved"))

    def test_close_disconnects_with_real_telethon_and_stops_the_loop(self):
        api = self.open()
        api.close()
        self.assertFalse(api._thread.is_alive())
        self.assertTrue(api.loop.is_closed())
        api.close()  # idempotent
        with self.assertRaises(RuntimeError):
            api.user_send("/help")

    def test_an_unauthorized_session_refuses_without_prompting_and_cleans_up(self):
        self.authorized = False
        threads = threading.active_count()
        with mock.patch("builtins.input", side_effect=AssertionError("must never prompt")):
            with self.assertRaisesRegex(SystemExit, "not authorized"):
                live.LiveApi(CREDS, "123456:synthetic", CREDS["bot_username"])
        self.assertLessEqual(threading.active_count(), threads)
        self.assertNotIn("get_me", [n for n, _, _ in self.seen])


if __name__ == "__main__":
    unittest.main()
