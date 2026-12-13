"""M2-L1-L2-COMPLETION-01 package D: offline tests for the dedicated Telegram Level 2 automation.

Every Telegram, Bot API, Docker and database interaction is a fake. No network, credential, session or personal file is
touched: credential tests use temporary directories and OBVIOUSLY FAKE token-shaped strings. A fake run is labelled
fake-transport and never yields a Level 2 pass.
"""
import contextlib
import copy
from datetime import datetime
import io
import json
import logging
import os
from pathlib import Path
import pickle
import re
import shutil
import sys
import tempfile
import unittest
from uuid import uuid4
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.uat.isolated import __main__ as cli  # noqa: E402
from tools.uat.isolated import environment  # noqa: E402
from tools.uat.isolated import target as tgt  # noqa: E402
from tools.uat.isolated.telegram import botapi, credentials, e2e, live, logic, userclient  # noqa: E402

IST = ZoneInfo("Asia/Kolkata")
BOT, USER, PERSONAL_BOT, PERSONAL_USER = 7_000_000_001, 6_000_000_001, 5_000_000_001, 4_000_000_001
FAKE_TOKEN = f"{BOT}:FAKE_TOKEN_FOR_OFFLINE_TESTS_ONLY_xxxxxx"   # obviously fake; never a real credential
FAKE_HASH = "0123456789abcdef0123456789abcdef"                  # obviously fake api_hash shape
DENY = {"bot_ids": frozenset({PERSONAL_BOT}), "user_ids": frozenset({PERSONAL_USER})}
PINS = credentials.Pins(credentials.BOT_USERNAME, BOT, USER)
NOW = 1_800_000_100
AUTH = credentials.RunAuthority("d" * 64, "c" * 40, NOW - 100, NOW + 3500)


def tmpdir(test):
    d = Path(tempfile.mkdtemp())
    test.addCleanup(shutil.rmtree, d, True)
    return d


def provision(home, *, token=FAKE_TOKEN + "\n", mtproto=None, session=b"fake-sqlite", deny=True):
    base = home / credentials.CREDENTIAL_DIR
    base.mkdir(parents=True, mode=0o700)
    os.chmod(base, 0o700)
    paths = credentials.expected_paths(home)
    for key, content in (("token", token), ("mtproto", mtproto or json.dumps({"api_id": 12345, "api_hash": FAKE_HASH})),
                         ("session", session)):
        if content is None:
            continue
        paths[key].write_bytes(content if isinstance(content, bytes) else content.encode())
        os.chmod(paths[key], 0o600)
    if deny:
        paths["deny"].parent.mkdir(parents=True, mode=0o700)
        paths["deny"].write_text(json.dumps({"user_ids": [PERSONAL_USER], "bot_ids": [PERSONAL_BOT]}))
        os.chmod(paths["deny"], 0o600)
    return paths


class SecretAndRedaction(unittest.TestCase):
    def test_secret_never_rendered_serialized_or_copied(self):
        s = credentials.Secret(FAKE_TOKEN)
        for text in (repr(s), str(s), f"{s}", f"{s!r}", repr([s]), repr(credentials.BotCredential(BOT, s))):
            self.assertNotIn("FAKE_TOKEN", text)
        for action in (lambda: pickle.dumps(s), lambda: copy.copy(s), lambda: copy.deepcopy(s)):
            with self.assertRaises(TypeError):
                action()
        with self.assertRaises(AttributeError):
            s._value = "x"
        self.assertEqual(s.reveal(), FAKE_TOKEN)

    def test_redaction_of_bot_api_urls_tokens_hashes_and_exceptions(self):
        url = f"https://api.telegram.org/bot{FAKE_TOKEN}/getMe"
        for text in (url, f"POST {url} failed", f"token={FAKE_TOKEN}", f"hash {FAKE_HASH}"):
            out = credentials.redact(text)
            self.assertNotIn("FAKE_TOKEN", out)
            self.assertNotIn(FAKE_HASH, out)
        self.assertEqual(credentials.redact(url), "https://api.telegram.org/bot<redacted>/getMe")
        err = credentials.safe_error(ConnectionError(f"cannot connect to {url}\nsecond line {FAKE_TOKEN}"))
        self.assertTrue(err.startswith("ConnectionError: ") and "FAKE_TOKEN" not in err and "second" not in err)
        self.assertNotIn("abcdefgh12345", credentials.redact("x abcdefgh12345 y", "abcdefgh12345"))

    def test_logging_filter_redacts_before_handlers(self):
        stream = io.StringIO()
        logger = logging.getLogger("telethon.offline-test")
        handler = logging.StreamHandler(stream)
        logger.addHandler(handler)
        logger.addFilter(credentials.RedactingFilter())
        self.addCleanup(logger.removeHandler, handler)
        logger.warning("request %s", f"https://api.telegram.org/bot{FAKE_TOKEN}/getUpdates")
        self.assertNotIn("FAKE_TOKEN", stream.getvalue())
        self.assertIn("<redacted>", stream.getvalue())


class CredentialBoundary(unittest.TestCase):
    def test_token_is_read_only_inside_the_approved_window(self):
        home = tmpdir(self)
        provision(home)
        token = credentials.read_bot_token(AUTH, PINS, DENY, home=home, repo=ROOT, now=NOW)
        self.assertEqual((token.bot_id, token.value.reveal()), (BOT, FAKE_TOKEN))
        for bad in (credentials.RunAuthority("d" * 64, "c" * 40, NOW + 10, NOW + 100),
                    credentials.RunAuthority("x", "c" * 40, NOW - 1, NOW + 100),
                    credentials.RunAuthority("d" * 64, "c" * 40, NOW - 1, NOW + 9000)):
            opened = []
            with self.subTest(bad=bad), self.assertRaises(credentials.CredentialRefused):
                credentials.read_bot_token(bad, PINS, DENY, home=home, repo=ROOT, now=NOW,
                                           opener=lambda *a: opened.append(a) or os.open(*a))
            self.assertEqual(opened, [])  # refused before any open

    def test_file_checks_are_stat_only_and_fail_closed(self):
        cases = {
            "mode": lambda p: os.chmod(p["token"], 0o640),
            "dir-mode": lambda p: os.chmod(p["dir"], 0o750),
            "symlink": lambda p: (p["token"].rename(p["dir"] / "real"), p["token"].symlink_to(p["dir"] / "real")),
            "hardlink": lambda p: os.link(p["token"], p["dir"] / "second"),
            "size": lambda p: p["token"].write_text("1:x"),
            "missing": lambda p: p["token"].unlink(),
        }
        for name, damage in cases.items():
            home = tmpdir(self)
            paths = provision(home)
            damage(paths)
            opened = []
            with self.subTest(name), self.assertRaises(credentials.CredentialRefused):
                credentials.read_bot_token(AUTH, PINS, DENY, home=home, repo=ROOT, now=NOW,
                                           opener=lambda *a: opened.append(a) or os.open(*a))
            self.assertEqual(opened, [])
        home = tmpdir(self)
        paths = provision(home)
        with self.assertRaises(credentials.CredentialRefused):  # any other path is refused
            credentials.check_private_file(home / "elsewhere", expected=paths["token"], repo=ROOT, size=(1, 99))
        with self.assertRaises(credentials.CredentialRefused):  # inside the repository is refused
            credentials.check_private_file(ROOT / "bot.token", expected=ROOT / "bot.token", repo=ROOT, size=(1, 99))

    def test_token_content_and_numeric_identity(self):
        for token in ("not-a-token\n", f"{BOT + 1}:FAKE_TOKEN_FOR_OFFLINE_TESTS_ONLY_xxxxxx\n",
                      f"{BOT}:FAKE TOKEN WITH SPACES FOR OFFLINE ONLY xxxxx\n"):
            home = tmpdir(self)
            provision(home, token=token)
            with self.subTest(token=token[:12]), self.assertRaises(credentials.CredentialRefused) as caught:
                credentials.read_bot_token(AUTH, PINS, DENY, home=home, repo=ROOT, now=NOW)
            self.assertNotIn("FAKE", str(caught.exception))

    def test_pins_refuse_personal_and_fixture_identities(self):
        for pins in (credentials.Pins("dincharya_personal_bot", BOT, USER), credentials.Pins(PINS.bot_username, PERSONAL_BOT, USER),
                     credentials.Pins(PINS.bot_username, BOT, PERSONAL_USER), credentials.Pins(PINS.bot_username, BOT, BOT),
                     credentials.Pins(PINS.bot_username, 93002, USER), credentials.Pins(PINS.bot_username, BOT, 900_000_000_101)):
            with self.subTest(pins=pins), self.assertRaises(credentials.CredentialRefused):
                pins.validate(DENY)
        with self.assertRaises(credentials.CredentialRefused):
            PINS.validate({})
        self.assertTrue(PINS.validate(DENY))

    def test_mtproto_session_and_deny_files(self):
        home = tmpdir(self)
        provision(home)
        creds = credentials.read_mtproto(AUTH, home=home, repo=ROOT, now=NOW)
        self.assertEqual(creds.api_id, 12345)
        self.assertNotIn(FAKE_HASH, repr(creds))
        self.assertEqual(credentials.check_session_file(home, ROOT).name, credentials.SESSION_NAME)
        self.assertEqual(credentials.load_deny(home)["user_ids"], frozenset({PERSONAL_USER}))
        bad = tmpdir(self)
        provision(bad, mtproto=json.dumps({"api_id": "1", "api_hash": FAKE_HASH}), session=None)
        with self.assertRaises(credentials.CredentialRefused):
            credentials.read_mtproto(AUTH, home=bad, repo=ROOT, now=NOW)
        with self.assertRaises(credentials.CredentialRefused):
            credentials.check_session_file(bad, ROOT)


class FakeBotApi:
    def __init__(self, me=None, hook=None, updates=(), status=200, boom=None):
        self.me = me or {"id": BOT, "is_bot": True, "username": credentials.BOT_USERNAME, "first_name": "Fake"}
        self.hook = {"url": "", "pending_update_count": 0} if hook is None else hook
        self.updates, self.status, self.boom, self.urls = list(updates), status, boom, []

    def __call__(self, url, body, timeout):
        self.urls.append(url)
        if self.boom:
            raise self.boom(f"connection to {url} failed")
        method = url.rsplit("/", 1)[1]
        if self.status != 200:
            return self.status, {"ok": False, "description": f"Conflict at {url}"}
        if method == "getUpdates":
            result = self.updates.pop(0) if self.updates else []
        else:
            result = {"getMe": self.me, "getWebhookInfo": self.hook}[method]
        return 200, {"ok": True, "result": result}


class BotSide(unittest.TestCase):
    def api(self, poster):
        return botapi.BotApi(poster, credentials.BotCredential(BOT, credentials.Secret(FAKE_TOKEN)))

    def test_preflight_pins_identity_webhook_and_consumers(self):
        poster = FakeBotApi()
        out = botapi.preflight(self.api(poster), PINS, DENY, sleep=lambda _: None)
        self.assertEqual(out["methods"], ["getMe", "getWebhookInfo", "getUpdates", "getUpdates", "getUpdates"])
        self.assertTrue(all(u.startswith("https://api.telegram.org/bot") for u in poster.urls))
        self.assertNotIn("FAKE_TOKEN", json.dumps(out))

    def test_preflight_refusals(self):
        variants = (dict(me={"id": BOT + 1, "is_bot": True, "username": credentials.BOT_USERNAME}),
                    dict(me={"id": BOT, "is_bot": True, "username": "Dincharya_Acceptance_Test_Bot"}),
                    dict(me={"id": BOT, "is_bot": False, "username": credentials.BOT_USERNAME}),
                    dict(hook={"url": "https://example.invalid/hook", "pending_update_count": 0}),
                    dict(hook={"url": "", "pending_update_count": 2}),
                    dict(updates=[[], [{"update_id": 5}]]),
                    dict(status=409))
        for kw in variants:
            with self.subTest(kw=kw), self.assertRaises(botapi.BotApiRefused):
                botapi.preflight(self.api(FakeBotApi(**kw)), PINS, DENY, sleep=lambda _: None)

    def test_transport_errors_are_redacted_and_methods_allowlisted(self):
        with self.assertRaises(botapi.BotApiUnavailable) as caught:
            self.api(FakeBotApi(boom=ConnectionError)).call("getMe")
        self.assertNotIn("FAKE_TOKEN", str(caught.exception))
        self.assertIn("<redacted>", str(caught.exception))
        with self.assertRaises(botapi.BotApiUnavailable) as caught:
            self.api(FakeBotApi(status=500)).call("getMe")
        self.assertNotIn("FAKE_TOKEN", str(caught.exception))
        for method in ("sendMessage", "deleteWebhook", "deleteMessage", "logOut"):
            with self.assertRaises(botapi.BotApiRefused):
                self.api(FakeBotApi()).call(method)

    def test_postflight_and_recipient_allowlist(self):
        self.assertEqual(botapi.postflight(self.api(FakeBotApi()), PINS, DENY)["webhook"], "none")
        allow = botapi.RecipientAllowlist(USER)
        self.assertTrue(allow.check(USER))
        for chat in (PERSONAL_USER, BOT, -USER, str(USER), True):
            with self.assertRaises(botapi.BotApiRefused):
                allow.check(chat)


class SerialCorrelation(unittest.TestCase):
    def row(self, mid, date=NOW + 1.0, **kw):
        return {"chat_id": BOT, "from_id": BOT, "is_bot": True, "message_id": mid, "date": date, "reply_to": None, **kw}

    def test_unthreaded_serial_attribution_is_exact(self):
        c = logic.SerialCorrelator(chat_id=BOT, bot_id=BOT)
        c.open(1, "n" * 16, "message", 10, NOW, "read")
        for bad in (self.row(9), self.row(11, from_id=PERSONAL_BOT), self.row(11, chat_id=1), self.row(11, is_bot=False),
                    self.row(11, date=float("nan")), self.row(11, date=True), self.row(11, date=NOW - 60),
                    self.row(11, date=NOW + 99), self.row(11, reply_to=7)):
            self.assertIsNone(c.observe(bad, NOW + 2))
        self.assertIsNone(c.observe(self.row(11), NOW + 999))  # outside the reply window
        self.assertEqual(len(c.unresolved), 10)
        c.unresolved.clear()
        self.assertIs(c.observe(self.row(11), NOW + 2).number, 1)
        self.assertIsNone(c.observe(self.row(11), NOW + 2))  # id reuse
        self.assertEqual(c.close(1, 1), "uncertain")  # any unresolved message poisons closure
        c.unresolved.clear()
        with self.assertRaises(RuntimeError):
            c.open(2, "n" * 16, "message", 20, NOW, "read")  # nonce reuse
        with self.assertRaises(RuntimeError):
            c.open(2, "m" * 16, "message", 11, NOW, "read")  # not newer than observed
        c.open(2, "m" * 16, "message", 20, NOW, "read")
        with self.assertRaises(RuntimeError):
            c.open(3, "o" * 16, "message", 30, NOW, "read")  # one open turn
        c.observe(self.row(21), NOW + 1)
        self.assertEqual(c.close(2, 2), "uncertain")  # observed 1, journal says 2
        c.open(3, "q" * 16, "message", 30, NOW, "read")
        c.observe(self.row(31), NOW + 1)
        self.assertEqual(c.close(3, 1), "closed")
        self.assertIsNone(c.observe(self.row(32), NOW + 3))  # late reply after close never resolves anything
        with self.assertRaises(RuntimeError):
            c.open(4, "p" * 16, "message", 40, NOW, "read", window_s=600)  # long windows only for await turns

    def test_finite_timestamps(self):
        for bad in (None, "1800000000", True, float("inf"), float("nan"), 1, 5e9):
            self.assertIsNone(logic.finite_timestamp(bad))
        self.assertEqual(logic.finite_timestamp(NOW), float(NOW))


class Clock:
    def __init__(self):
        self.wall, self.mono = float(NOW), 1000.0

    def sleep(self, seconds):
        self.wall += seconds
        self.mono += seconds


class FakeWorld(userclient.UserClientAdapter):
    """Fake Telegram account + fake application + fake oracle. live is False, so nothing here is Level 2 evidence."""
    live = False

    def __init__(self, clock, *, me=USER, bot=BOT, username=credentials.BOT_USERNAME):
        self.clock, self.me_id, self.bot_id, self.username = clock, me, bot, username
        self.next_id, self.rows, self.queue, self.paused, self.origin = 100, {}, [], False, {}
        self.proposals, self.reminders = {}, []
        self.counts = dict.fromkeys(e2e.COUNT_KEYS, 0)
        self.sent, self.clicks, self.fail_send, self.extra = [], [], False, []
        self.platform_refuse, self.refuse_removed = True, False

    # adapter
    def connect(self): pass
    def disconnect(self): self.disconnected = True
    def me(self): return userclient.Account(self.me_id, False, "tester")
    def resolve_bot(self, username): return userclient.Account(self.bot_id, True, self.username)

    def _new(self, **kw):
        self.next_id += 1
        row = userclient.Row(self.next_id, chat_id=self.bot_id, date=self.clock.wall, **kw)
        self.rows[row.id] = row
        self.origin[row.id] = row.buttons
        return row

    def _reply(self, text, buttons=(), *, delay=0.5):
        self.queue.append((self.clock.wall + delay, text, buttons))

    def _deliver(self):
        if self.paused:
            return
        due = [q for q in self.queue if q[0] <= self.clock.wall]
        for item in due:
            self.queue.remove(item)
            self._new(out=False, sender_id=self.bot_id, text=item[1], buttons=item[2])
            self.counts["ui_send_received"] += 1
        for item in [r for r in self.reminders if r[0] <= self.clock.wall]:
            self.reminders.remove(item)
            self._new(out=False, sender_id=self.bot_id, text=item[1])
            self.counts["slots_sent"] += 1

    def send_text(self, text):
        if self.fail_send:
            raise TimeoutError("network")
        row = self._new(out=True, sender_id=self.me_id, text=text)
        self.sent.append(text)
        self.counts["cursor"] += 1
        if text == "/help":
            self._reply("Schedule in IST. Send one request.")
        elif text.startswith("Schedule"):
            pid = str(uuid4())
            title = re.match(r"Schedule (.+?) (?:every|on|tomorrow)", text).group(1)
            due = re.search(r"on (\d{4}-\d{2}-\d{2}) at (\d{2}:\d{2})", text)
            self.proposals[pid] = {"title": title, "state": "pending", "due": due and due.groups()}
            self.counts["proposals_total"] += 1
            self.counts["proposals_pending"] += 1
            self._reply(f"Preview · {title}\nConfirm to save.", (("Confirm", f"confirm/{pid}"), ("Cancel", f"cancel/{pid}")))
        for extra in self.extra:
            self._reply(extra)
        return row.id, row.date

    def click(self, message_id, data):
        self.clicks.append((message_id, data))
        row = self.rows[message_id]
        allowed = row.buttons if self.refuse_removed else self.origin[message_id]
        if data not in [d for _, d in allowed] and self.platform_refuse:
            raise userclient.PlatformRefused("DATA_INVALID")  # emulates Telegram refusing data not on that message
        self.counts["cursor"] += 1
        verb, pid = data.split("/")
        p = self.proposals[pid]
        self.counts["ui_answer_received"] += 1
        if p["state"] != "pending":
            return {"active": "Already confirmed. To change it, request a new review.", "cancelled": "Already cancelled."}[p["state"]]
        p["state"] = "active" if verb == "confirm" else "cancelled"
        self.counts["proposals_pending"] -= 1
        self.counts["proposals_" + p["state"]] += 1
        if p["state"] == "active":
            self.counts["occurrences_enabled"] += 1
            if p["due"]:
                due = datetime.fromisoformat(f"{p['due'][0]}T{p['due'][1]}").replace(tzinfo=IST)
                self.reminders.append((due.timestamp(), f"{p['title']} · {due:%d %b %Y, %I:%M %p} IST"))
        label = "Confirmed" if verb == "confirm" else "Cancelled"
        self.rows[message_id] = userclient.Row(row.id, False, row.sender_id, row.chat_id, row.date,
                                               f"{label} · {p['title']}\n", (), self.clock.wall)
        self.counts["ui_edit_received"] += 1
        return None

    def fetch(self, min_id, limit):
        self._deliver()
        return sorted((r for r in self.rows.values() if r.id > min_id), key=lambda r: -r.id)[:limit]

    def fetch_ids(self, ids):
        self._deliver()
        return [self.rows.get(i) for i in ids]

    # oracle port
    def oracle_counts(self):
        self._deliver()
        return dict(self.counts)


class FakeOracle:
    live = False

    def __init__(self, world, tag=""):
        self.world, self.tag = world, tag

    def counts(self):
        return self.world.oracle_counts()

    def tagged_rule(self, fragment):
        for p in self.world.proposals.values():
            if fragment in p["title"]:
                return {"title": p["title"], "state": p["state"]}
        return None

    def owned_active(self):
        return [p["title"] for p in self.world.proposals.values() if p["state"] == "active"]

    def sent_to(self, user_id):
        return self.world.counts["slots_sent"] if user_id == USER else 0


class FakeStack:
    live = False

    def __init__(self):
        self.calls = []

    def provision(self): self.calls.append("provision")
    def arm(self): self.calls.append("arm")
    def stop(self): self.calls.append("stop")
    def teardown(self): self.calls.append("teardown")


class FakeFaults:
    live = False

    def __init__(self, world):
        self.world, self.applied = world, []

    def apply(self, kind, case_id):
        self.applied.append((kind, case_id))
        self.world.paused = True

    def release(self, kind):
        self.world.paused = False
        self.world.queue = [(self.world.clock.wall, t, b) for _, t, b in self.world.queue]


def make_driver(world, clock, root, **kw):
    return userclient.Driver(world, PINS, DENY, stop_file=root / "STOP", run_deadline=clock.mono + 7000,
                             retrieval=logic.RetrievalPlan(max_rows=12, max_polls=20, deadline_s=120, poll_interval_s=2),
                             clock=lambda: clock.wall, monotonic=lambda: clock.mono, sleep=clock.sleep, **kw)


class DriverRules(unittest.TestCase):
    def setUp(self):
        self.clock, self.root = Clock(), tmpdir(self)
        self.world = FakeWorld(self.clock)
        self.driver = make_driver(self.world, self.clock, self.root)

    def limits(self, **kw):
        return userclient.CaseLimits(**{"messages": 2, "callbacks": 2, "replies_per_turn": 2, "turn_timeout_s": 30, **kw})

    def test_open_refuses_wrong_identities(self):
        for kw in (dict(me=USER + 1), dict(me=PERSONAL_USER), dict(bot=BOT + 1), dict(username="other_bot")):
            d = make_driver(FakeWorld(self.clock, **kw), self.clock, self.root)
            with self.subTest(kw=kw), self.assertRaises(userclient.DriverRefused):
                d.open()
        with self.assertRaises(credentials.CredentialRefused):
            userclient.Driver(self.world, PINS, {}, stop_file=self.root / "S", run_deadline=1,
                              retrieval=logic.RetrievalPlan(1, 1, 1, 1))

    def test_send_collect_close_budget_and_no_retry(self):
        d = self.driver
        d.open()
        d.begin_case("C", self.limits(messages=1))
        turn = d.send("/help", "read")
        d.collect(turn)
        self.assertEqual(d.close(turn, 1, 0), "closed")
        with self.assertRaises(userclient.DriverRefused):
            d.send("/help", "read")  # case budget
        d.begin_case("D", self.limits())
        self.world.fail_send = True
        with self.assertRaises(userclient.UncertainOutcome):
            d.send("/help", "read")
        self.assertEqual(self.world.sent, ["/help"])  # the failed send was never retried

    def test_click_rules(self):
        d = self.driver
        d.open()
        d.begin_case("C", self.limits(messages=2, callbacks=4))
        turn = d.send("Schedule tea L2abcdef tomorrow at 4 PM; none", "preview")
        d.collect(turn)
        d.close(turn, 1, 0)
        preview = d.attributed[turn.replies[0]["message_id"]][1]
        pid = logic.exact_pair([b for _, b in preview.buttons])
        with self.assertRaises(userclient.DriverRefused):
            d.click(preview, f"confirm/{uuid4()}", "receipt-confirmed")  # not a control of that message
        with self.assertRaises(userclient.DriverRefused):
            d.click(preview, f"confirm/{pid}", "x", mode="duplicate")  # duplicate without an earlier press
        with self.assertRaises(userclient.DriverRefused):
            d.click(preview, f"confirm/{pid}", "x", mode="undeclared")
        turn = d.click(preview, f"confirm/{pid}", "receipt-confirmed")
        d.collect(turn, watch=(preview.id,))
        self.assertEqual(d.close(turn, 0, 1), "closed")
        with self.assertRaises(userclient.DriverRefused):
            d.click(preview, f"confirm/{pid}", "x")  # a second identical press is never an implicit retry
        turn = d.click(preview, f"confirm/{pid}", "answer-only", mode="duplicate")
        self.assertTrue(d.records[turn.number].answer.startswith("Already confirmed"))

    def test_foreign_activity_unknown_sender_media_overflow_stop(self):
        def prepared():
            clock = Clock()
            world = FakeWorld(clock)
            d = make_driver(world, clock, tmpdir(self))
            d.open()
            d.begin_case("C", self.limits())
            return world, d, d.send("/help", "read")
        damages = {
            "foreign-out": lambda w: w._new(out=True, sender_id=USER, text="typed by a human"),
            "sender": lambda w: w._new(out=False, sender_id=PERSONAL_BOT, text="x"),
            "media": lambda w: w._new(out=False, sender_id=BOT, text="x", media=True),
            "overflow": lambda w: [w._new(out=False, sender_id=BOT, text=str(i)) for i in range(13)],
        }
        for name, damage in damages.items():
            world, d, turn = prepared()
            damage(world)
            with self.subTest(name), self.assertRaises(userclient.DriverRefused):
                d.collect(turn)

    def test_stop_file_deadline_and_timeout(self):
        d = self.driver
        d.open()
        d.begin_case("C", self.limits())
        (self.root / "STOP").touch()
        with self.assertRaises(userclient.DriverRefused):
            d.send("/help", "read")
        (self.root / "STOP").unlink()
        self.world.paused = True
        turn = d.send("/help", "read")
        d.collect(turn)
        self.assertEqual(turn.state, "uncertain")  # deterministic timeout, nothing guessed
        d.run_deadline = self.clock.mono
        with self.assertRaises(userclient.DriverRefused):
            d.guard()

    def test_deleted_watched_message_invalidates_evidence(self):
        d = self.driver
        d.open()
        d.begin_case("C", self.limits())
        turn = d.send("Schedule tea L2abcdef tomorrow at 4 PM; none", "preview")
        d.collect(turn)
        d.close(turn, 1, 0)
        preview = d.attributed[turn.replies[0]["message_id"]][1]
        pid = logic.exact_pair([b for _, b in preview.buttons])
        turn = d.click(preview, f"cancel/{pid}", "receipt-cancelled")
        del self.world.rows[preview.id]
        with self.assertRaises(userclient.DriverRefused):
            d.collect(turn, watch=(preview.id,))


class ManifestAndPlan(unittest.TestCase):
    def test_manifest_maps_every_case_and_covers_every_category(self):
        m, digest = e2e.load_manifest()
        self.assertRegex(digest, r"\A[0-9a-f]{64}\Z")
        known = e2e.l1_case_ids()
        self.assertTrue(all(set(c["l1"]) <= known for c in m["cases"]))
        self.assertTrue(e2e.REQUIRED_CATEGORIES <= {c["category"] for c in m["cases"]})
        foreign = [c for c in m["cases"] if c["category"] == "foreign-actor"]
        self.assertEqual([c["evidence"] for c in foreign], ["offline-negative-evidence"])
        faults = {c["id"] for c in m["cases"] if c["evidence"] == "reviewed-fault-injection"}
        self.assertEqual(faults, {"L2-FAULT-LATE-REPLY", "L2-FAULT-PRESEND", "L2-FAULT-UNKNOWN-OUTCOME"})
        for c in m["cases"]:
            if c["evidence"] == "live-telegram":
                self.assertIn("cursor", c["db"], c["id"])  # independent DB effects asserted for every live case

    def test_receipt_classes_match_application_literals(self):
        source = (ROOT / "dincharya/daily_review.py").read_text()
        for literal in ("Confirmed", "Cancelled", "Paused", "Replacement confirmed", "Future schedule cancelled",
                        "Preview expired", "Already confirmed. To change it, request a new review.", "Already cancelled."):
            self.assertIn(f'"{literal}"', source)

    def test_manifest_refusals(self):
        raw = json.loads((ROOT / e2e.MANIFEST).read_text())

        def mutate(change):
            m = copy.deepcopy(raw)
            change(m)
            return json.dumps(m).encode()
        by_id = lambda m, cid: next(c for c in m["cases"] if c["id"] == cid)  # noqa: E731
        changes = {
            "unknown-l1": lambda m: by_id(m, "L2-BIND")["l1"].append("CIV-NOPE"),
            "fault-unlabelled": lambda m: by_id(m, "L2-FAULT-PRESEND").update(evidence="live-telegram"),
            "offline-with-steps": lambda m: by_id(m, "L2-FOREIGN-ACTOR")["steps"].append({"action": "send", "text": "/help", "expect": "read"}),
            "terminal-not-last": lambda m: m["runs"]["fault-presend"].reverse(),
            "requires-order": lambda m: m["runs"]["main"].remove("L2-CIVIL-DAILY-APPROVE") or m["runs"]["main"].append("L2-CIVIL-DAILY-APPROVE"),
            "over-budget": lambda m: by_id(m, "L2-BIND")["limits"].update(messages=0),
            "no-cursor": lambda m: by_id(m, "L2-BIND")["db"].pop("cursor"),
            "bot": lambda m: m.update(bot_username="dincharya_personal_bot"),
            "unreviewed-fault": lambda m: by_id(m, "L2-FAULT-PRESEND")["fault"].update(kind="drop-database"),
            "missing-category": lambda m: m.update(cases=[c for c in m["cases"] if c["category"] != "expiry"],
                                                   runs={k: [i for i in v if i != "L2-EXPIRY"] for k, v in m["runs"].items()}),
        }
        for name, change in changes.items():
            with self.subTest(name), self.assertRaises((e2e.PlanRefused, ValueError)):
                e2e.load_manifest(raw=mutate(change))

    def test_plan_template_digest_bindings_and_gate(self):
        plan = e2e.build_plan()
        self.assertEqual(e2e.template_digest(plan), e2e.template_digest(e2e.build_plan()))
        self.assertEqual(plan["migration_count"], 56)
        text = json.dumps(plan)
        self.assertIsNone(re.search(r"[0-9]{5,}:[A-Za-z0-9_-]{30,}", text))
        self.assertNotIn(str(Path.home()), text)  # credential paths are $HOME-relative, never resolved
        self.assertEqual(plan["identities"]["recipient_allowlist"], ["{TEST_USER_ID}"])
        self.assertEqual(plan["network_allowlist"]["bot_api"]["host"], "api.telegram.org")
        values = dict(candidate="a" * 40, bot_id=BOT, user_id=USER, window_start=NOW - 10, window_end=NOW + 3000, run="main")
        digest = e2e.approval_digest(plan, **values)
        for key, other in (("candidate", "b" * 40), ("bot_id", BOT + 1), ("user_id", USER + 1), ("window_end", NOW + 3001),
                           ("run", "fault-presend")):
            self.assertNotEqual(digest, e2e.approval_digest(plan, **{**values, key: other}))
        for bad in (dict(run="offline"), dict(user_id=BOT), dict(window_end=NOW + 99999), dict(candidate="abc")):
            with self.assertRaises(e2e.PlanRefused):
                e2e.approval_digest(plan, **{**values, **bad})
        good = {e2e.ALLOW_ENV: e2e.ALLOW_VALUE, e2e.GATE_ENV: digest}
        self.assertIsNone(e2e.gate(good, plan, NOW, **values))
        for env, now in (({}, NOW), ({e2e.ALLOW_ENV: e2e.ALLOW_VALUE}, NOW), ({**good, e2e.GATE_ENV: "0" * 64}, NOW),
                         (good, NOW + 5000)):
            self.assertIsNotNone(e2e.gate(env, plan, now, **values))

    def test_cli_plan_and_fail_closed_execution(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cli.main(["plan", "--plan-mode", "telegram-e2e"]), 0)
        self.assertRegex(json.loads(out.getvalue())["template_digest"], r"\A[0-9a-f]{64}\Z")
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(cli.main(["telegram-e2e"]), 2)
        args = ["telegram-e2e", "--candidate", "a" * 40, "--run", "main", "--bot-id", str(BOT), "--test-user-id", str(USER),
                "--window-start", str(NOW), "--window-end", str(NOW + 60)]
        env = {k: v for k, v in os.environ.items() if not k.startswith("UAT_TELEGRAM")}
        with unittest.mock.patch.dict(os.environ, env, clear=True), contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(cli.main(args), environment.EXIT_REFUSED)
        self.assertIn(e2e.ALLOW_ENV, err.getvalue())


MINI = {
    "runs": {"main": ["M-BIND", "M-APPROVE", "M-DUP", "M-STALE", "M-WRONG", "M-REMINDER", "M-LATE"]},
    "receipt_classes": json.loads((ROOT / e2e.MANIFEST).read_text())["receipt_classes"],
    "callback_answers": json.loads((ROOT / e2e.MANIFEST).read_text())["callback_answers"],
    "cases": [
        {"id": "M-BIND", "evidence": "live-telegram", "l1": ["CIV-BIND"],
         "limits": {"messages": 1, "callbacks": 0, "replies_per_turn": 1, "turn_timeout_s": 30},
         "steps": [{"action": "send", "text": "/help", "expect": "read"}], "db": {"ui_send_received": 1, "cursor": 1}},
        {"id": "M-APPROVE", "evidence": "live-telegram", "l1": ["CIV-DAILY"],
         "limits": {"messages": 1, "callbacks": 1, "replies_per_turn": 2, "turn_timeout_s": 30},
         "steps": [{"action": "send", "text": "Schedule a call {tag} every day at 6:30 AM; none", "expect": "preview", "capture": "p"},
                   {"action": "click", "target": "p", "control": "confirm", "expect": "receipt-confirmed"}],
         "db": {"proposals_active": 1, "cursor": 2}, "rule": {"title_contains": "call {tag}", "state": "active"}},
        {"id": "M-DUP", "evidence": "live-telegram", "l1": ["CIV-CALLBACKS"],
         "limits": {"messages": 1, "callbacks": 2, "replies_per_turn": 2, "turn_timeout_s": 30},
         "steps": [{"action": "send", "text": "Schedule a stretch {tag} tomorrow at 7 PM; none", "expect": "preview", "capture": "d"},
                   {"action": "click", "target": "d", "control": "confirm", "expect": "receipt-confirmed"},
                   {"action": "click", "target": "d", "control": "confirm", "mode": "duplicate", "expect": "answer-only",
                    "answer": "already-confirmed"}],
         "db": {"proposals_active": 1, "occurrences_enabled": 1, "cursor": 3}},
        {"id": "M-STALE", "evidence": "live-telegram", "l1": ["CIV-STALE-APPROVAL"],
         "limits": {"messages": 1, "callbacks": 2, "replies_per_turn": 2, "turn_timeout_s": 30},
         "steps": [{"action": "send", "text": "Schedule a read {tag} tomorrow at 8 PM; none", "expect": "preview", "capture": "s"},
                   {"action": "click", "target": "s", "control": "cancel", "expect": "receipt-cancelled"},
                   {"action": "click", "target": "s", "control": "confirm", "mode": "stale", "expect": "answer-only",
                    "answer": "already-cancelled"}],
         "db": {"proposals_cancelled": 1, "proposals_active": 0, "cursor": 3}},
        {"id": "M-WRONG", "evidence": "live-telegram", "l1": ["CIV-CALLBACKS"],
         "limits": {"messages": 2, "callbacks": 3, "replies_per_turn": 2, "turn_timeout_s": 30},
         "steps": [{"action": "send", "text": "Schedule tea {tag} tomorrow at 4 PM; none", "expect": "preview", "capture": "a"},
                   {"action": "send", "text": "Schedule chai {tag} tomorrow at 4:30 PM; none", "expect": "preview", "capture": "b"},
                   {"action": "click", "target": "b", "control": "confirm", "from": "a", "mode": "wrong-origin",
                    "expect": "refused-or-no-effect"},
                   {"action": "click", "target": "a", "control": "cancel", "expect": "receipt-cancelled"},
                   {"action": "click", "target": "b", "control": "cancel", "expect": "receipt-cancelled"}],
         "db": {"proposals_active": 0, "proposals_cancelled": 2, "cursor": 5}},
        {"id": "M-REMINDER", "evidence": "live-telegram", "l1": ["CIV-WORKER"],
         "limits": {"messages": 1, "callbacks": 1, "replies_per_turn": 2, "turn_timeout_s": 30},
         "steps": [{"action": "send", "text": "Schedule L2 bell {tag} on {due_date} at {due_time}; at start", "expect": "preview", "capture": "r"},
                   {"action": "click", "target": "r", "control": "confirm", "expect": "receipt-confirmed"},
                   {"action": "await", "expect": "reminder", "timeout_s": 600, "contains": "L2 bell {tag}"},
                   {"action": "wait", "seconds": 120}],
         "db": {"slots_sent": 1, "cursor": 2}, "delivery": {"slots_sent_to_test_user": 1}},
        {"id": "M-LATE", "evidence": "reviewed-fault-injection", "l1": ["CIV-CALLBACKS"],
         "fault": {"kind": "pause-application", "after": "send", "seconds": 50},
         "limits": {"messages": 1, "callbacks": 0, "replies_per_turn": 1, "turn_timeout_s": 30},
         "steps": [{"action": "send", "text": "/help", "expect": "late"}], "db": {"ui_send_received": 1, "cursor": 1}},
    ],
}


class ExecutorWithFakes(unittest.TestCase):
    def run_mini(self, manifest=MINI, *, ports_live=False, mutate=None):
        clock = Clock()
        world = FakeWorld(clock)
        if mutate:
            mutate(world)
        driver = make_driver(world, clock, tmpdir(self))
        stack = FakeStack()
        ports = e2e.Ports(stack, driver, FakeOracle(world), FakeFaults(world), live=ports_live)
        ex = e2e.Executor(manifest, ports, PINS, tag="L2abcdef", clock=lambda: clock.wall, monotonic=lambda: clock.mono,
                          sleep=clock.sleep)
        return ex.run("main"), world, stack, ports

    def test_full_fake_journey_is_never_a_level2_pass(self):
        summary, world, stack, ports = self.run_mini()
        states = {r["id"]: r["state"] for r in summary["results"]}
        self.assertEqual(states, dict.fromkeys(MINI["runs"]["main"], "FAKE-PASS"), summary["results"])
        self.assertFalse(summary["level2_pass"])
        self.assertEqual(summary["evidence"], "fake-transport (not Level 2 evidence)")
        self.assertEqual(stack.calls, ["provision", "arm", "stop", "teardown"])
        self.assertEqual(ports.faults.applied, [("pause-application", "M-LATE")])
        late = next(r for r in summary["results"] if r["id"] == "M-LATE")
        self.assertEqual((late["late_reply"], late["steps"][0]["turn_state"]), (1, "uncertain"))
        self.assertTrue(all("L2abcdef" in t for t in world.sent if t.startswith("Schedule")))  # unique run tag
        self.assertEqual(len(world.clicks), 9)  # bounded, declared presses only
        levels = [s.get("answer_level") for r in summary["results"] for s in r.get("steps", []) if s.get("expect") == "answer-only"]
        self.assertEqual(levels, ["application", "application"])
        self.assertNotIn("FAKE_TOKEN", json.dumps(summary, default=str))

    def test_live_flag_alone_cannot_create_level2_evidence(self):
        summary, *_ = self.run_mini(ports_live=True)
        self.assertFalse(summary["level2_pass"])
        self.assertTrue(all(r["evidence"] == "fake-transport" for r in summary["results"] if "evidence" in r))
        self.assertEqual(len([r for r in summary["results"] if "evidence" in r]), len(MINI["runs"]["main"]))

    def test_platform_refusal_of_removed_controls_is_recorded_not_guessed(self):
        summary, world, *_ = self.run_mini(mutate=lambda w: setattr(w, "refuse_removed", True))
        states = {r["id"]: r["state"] for r in summary["results"]}
        self.assertEqual(states, dict.fromkeys(MINI["runs"]["main"], "FAKE-PASS"), summary["results"])
        levels = [s.get("answer_level") for r in summary["results"] for s in r.get("steps", []) if s.get("expect") == "answer-only"]
        self.assertEqual(levels, ["platform-refused", "platform-refused"])

    def test_db_mismatch_fails_and_stops_the_run(self):
        manifest = copy.deepcopy(MINI)
        manifest["cases"][1]["db"]["proposals_active"] = 2
        summary, *_ = self.run_mini(manifest)
        states = [r["state"] for r in summary["results"]]
        self.assertEqual(states[:2], ["FAKE-PASS", "FAIL"])
        self.assertTrue(all(s == "NOT RUN" for s in states[2:]))
        self.assertFalse(summary["level2_pass"])

    def test_unknown_extra_bot_message_stops_instead_of_guessing(self):
        summary, *_ = self.run_mini(mutate=lambda w: setattr(w, "extra", ["Unrelated notice"]))
        first = summary["results"][0]
        self.assertIn(first["state"], ("STOPPED", "FAIL"))
        self.assertTrue(all(r["state"] == "NOT RUN" for r in summary["results"][1:]))

    def test_offline_negative_case_is_labelled_and_never_counted(self):
        manifest = copy.deepcopy(MINI)
        manifest["cases"].append({"id": "M-FOREIGN", "evidence": "offline-negative-evidence", "l1": ["CIV-CALLBACKS"],
                                  "limits": {"messages": 0, "callbacks": 0, "replies_per_turn": 1, "turn_timeout_s": 1},
                                  "steps": [], "db": {}, "offline_tests": ["x"]})
        manifest["runs"]["main"] = ["M-BIND", "M-FOREIGN"]
        summary, *_ = self.run_mini(manifest)
        self.assertEqual([r["state"] for r in summary["results"]], ["FAKE-PASS", "OFFLINE-NEGATIVE"])
        self.assertFalse(summary["level2_pass"])


class RealPortsFailClosed(unittest.TestCase):
    def test_stack_blocks_named_steps_and_oracle_is_read_only(self):
        plan = e2e.build_plan()
        calls = []

        def runner(argv, *, timeout, stdin=None):
            calls.append(argv)
            return {"info": environment.DAEMON_ID}.get(argv[1], "")
        mapping = {"{NONCE}": "a" * 24, "{ROOT}": "/x", "{UID}": "1", "{GID}": "1", "{HOST}": "h", "{CANDIDATE}": "c" * 40}
        stack = live.DockerStack(plan, runner, Path("/x"), home=Path("/h"), repo=ROOT, authority=AUTH, pins=PINS,
                                 deny=DENY, poster=FakeBotApi(), mapping=mapping)
        with self.assertRaises(e2e.Blocked) as caught:
            stack._steps("arm")
        self.assertIn("package A", str(caught.exception))
        self.assertEqual(calls, [])  # blocked before any side effect
        oracle = live.PsqlOracle(runner, stack, USER)
        stack.ids["pg"] = "f" * 64
        with self.assertRaises(tgt.TargetRefused):
            oracle._query("DELETE FROM beta.proposal")
        with self.assertRaises(tgt.TargetRefused):
            oracle._query(e2e.ORACLE_SQL["tagged_rule"], fragment="x'; DROP TABLE beta.proposal; --")
        self.assertTrue(all(q.lstrip().startswith("SELECT") for q in e2e.ORACLE_SQL.values()))

    def test_token_injection_is_owner_only_and_silent(self):
        home, root = tmpdir(self), tmpdir(self)
        provision(home)
        (root / "session").mkdir(mode=0o700)
        mapping = {"{NONCE}": "a" * 24, "{ROOT}": str(root), "{UID}": "1", "{GID}": "1", "{HOST}": "h", "{CANDIDATE}": "c" * 40}
        authority = credentials.RunAuthority("d" * 64, "c" * 40, int(__import__("time").time()) - 5,
                                             int(__import__("time").time()) + 600)
        stack = live.DockerStack(e2e.build_plan(), lambda *a, **k: "", root, home=home, repo=ROOT, authority=authority,
                                 pins=PINS, deny=DENY, poster=FakeBotApi(), mapping=mapping)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            stack.inject_token()
        key = root / "session" / "bot.key"
        self.assertEqual(oct(key.stat().st_mode & 0o777), "0o600")
        self.assertEqual(out.getvalue() + err.getvalue(), "")
        with self.assertRaises(FileExistsError):  # never overwritten
            stack.inject_token()

    def test_telethon_adapter_is_lazy_and_refuses_unprovisioned_session(self):
        self.assertNotIn("telethon", sys.modules)
        home = tmpdir(self)
        with self.assertRaises(credentials.CredentialRefused):
            userclient.TelethonUserClient(home / "x.session", None, credentials.BOT_USERNAME, home=home, repo=ROOT)


import unittest.mock  # noqa: E402

if __name__ == "__main__":
    unittest.main()
