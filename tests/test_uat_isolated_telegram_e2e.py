"""M2-L1-L2-COMPLETION-01 package D: offline tests for the dedicated Telegram Level 2 automation.

Every Telegram, Bot API, Docker and database interaction is a fake. No network, credential, session or personal file is
touched: credential tests use temporary directories and OBVIOUSLY FAKE token-shaped strings. A fake run has
fake-transport provenance and can never produce a Level 2 PASS.
"""
import contextlib
import copy
from datetime import datetime, timedelta
from types import SimpleNamespace
import io
import json
import logging
import os
from pathlib import Path
import pickle
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from uuid import uuid4
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.uat.isolated import __main__ as cli  # noqa: E402
from tools.uat.isolated import environment  # noqa: E402
from tools.uat.isolated import target as tgt  # noqa: E402
from tools.uat.isolated.telegram import (botapi, boundary, credentials, e2e, live, logic, receipts,  # noqa: E402
                                         userclient)

IST = ZoneInfo("Asia/Kolkata")
BOT, USER, PERSONAL_BOT, PERSONAL_USER = 7_000_000_001, 6_000_000_001, 5_000_000_001, 4_000_000_001
FAKE_TOKEN = f"{BOT}:FAKE_TOKEN_FOR_OFFLINE_TESTS_ONLY_xxxxxx"   # obviously fake; never a real credential
FAKE_HASH = "0123456789abcdef0123456789abcdef"                  # obviously fake api_hash shape
DENY = {"bot_ids": frozenset({PERSONAL_BOT}), "user_ids": frozenset({PERSONAL_USER})}
PINS = credentials.Pins(credentials.BOT_USERNAME, BOT, USER)
NOW = 1_800_000_100
AUTH = credentials.RunAuthority("d" * 64, "c" * 40, NOW - 100, NOW + 3500)
BOT_API_IP = "149.154.167.220"
TMPFS_INFO = "22 1 0:5 / / rw - ext4 /dev/sda rw\n30 22 0:9 / /tmp rw,nosuid - tmpfs tmpfs rw\n"
REAL_NOW = int(__import__("time").time())


def tmpdir(test, mode=0o700):
    d = Path(tempfile.mkdtemp())
    os.chmod(d, mode)
    test.addCleanup(shutil.rmtree, d, True)
    return d


def fake_session_bytes(dc=2, address="149.154.167.51", port=443, key=b"\x00" * 256):
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE sessions (dc_id integer primary key, server_address text, port integer, auth_key blob, "
               "takeout_id integer)")
    db.execute("INSERT INTO sessions VALUES (?,?,?,?,NULL)", (dc, address, port, key))
    db.commit()
    raw = db.serialize()
    db.close()
    return raw


def provision(home, *, token=FAKE_TOKEN + "\n", mtproto=None, session=None, deny=True):
    base = home / credentials.CREDENTIAL_DIR
    base.mkdir(parents=True, mode=0o700)
    os.chmod(base, 0o700)
    paths = credentials.expected_paths(home)
    contents = (("token", token), ("mtproto", mtproto or json.dumps({"api_id": 12345, "api_hash": FAKE_HASH})),
                ("session", fake_session_bytes() if session is None else session))
    for key, content in contents:
        if content is False:
            continue
        paths[key].write_bytes(content if isinstance(content, bytes) else content.encode())
        os.chmod(paths[key], 0o600)
    if deny:
        paths["deny"].parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        os.chmod(paths["deny"].parent, 0o700)
        paths["deny"].write_text(json.dumps({"user_ids": [PERSONAL_USER], "bot_ids": [PERSONAL_BOT]}))
        os.chmod(paths["deny"], 0o600)
    return paths


def grant_file(home, digest, run="main", now=NOW, **over):
    paths = credentials.expected_paths(home)
    paths["grants"].mkdir(parents=True, mode=0o700, exist_ok=True)
    os.chmod(paths["grants"], 0o700)
    paths["consumed"].mkdir(mode=0o700, exist_ok=True)
    os.chmod(paths["consumed"], 0o700)
    grant = {"approval_digest": digest, "run": run, "not_after": now + 600, "token_rotated_at": now - 3600,
             "consumer_custody": "exclusive-after-rotation", "drain_start": False, "issued_by": "owner"} | over
    path = paths["grants"] / f"{digest}.grant"
    path.write_text(json.dumps(grant))
    os.chmod(path, 0o600)
    return path


# --- credentials, redaction, boundary ---------------------------------------------------------------------------------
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
        for text in (url, f"POST {url} failed", f"token {FAKE_TOKEN}", f"hash {FAKE_HASH}"):
            out = credentials.redact(text)
            self.assertNotIn("FAKE_TOKEN", out)
            self.assertNotIn(FAKE_HASH, out)
        err = credentials.safe_error(ConnectionError(f"cannot connect to {url}\nsecond line {FAKE_TOKEN}"))
        self.assertTrue(err.startswith("ConnectionError: ") and "FAKE_TOKEN" not in err and "second" not in err)
        self.assertEqual(credentials.fixed_error("getMe", ConnectionError(url)), "getMe: transport-error ConnectionError")

    def test_redacting_handler_covers_child_loggers_and_never_prints_tracebacks(self):
        stream = io.StringIO()
        names = ("telethon", "httpx")
        saved = {n: (logging.getLogger(n).handlers[:], logging.getLogger(n).propagate, logging.getLogger(n).level)
                 for n in names}

        def restore():
            for n, (handlers, propagate, level) in saved.items():
                logger = logging.getLogger(n)
                logger.handlers[:] = handlers
                logger.propagate, logger.level = propagate, level
        self.addCleanup(restore)
        credentials.install_log_redaction(credentials.Secret(FAKE_HASH), names=names, stream=stream)
        child = logging.getLogger("telethon.network.mtprotosender.offline")
        try:
            raise ConnectionError(f"https://api.telegram.org/bot{FAKE_TOKEN}/getUpdates")
        except ConnectionError:
            child.exception("request %s failed %s", f"/bot{FAKE_TOKEN}/getUpdates", FAKE_HASH)
        logging.getLogger("httpx").warning("POST https://api.telegram.org/bot%s/getMe", FAKE_TOKEN)
        text = stream.getvalue()
        self.assertNotIn("FAKE_TOKEN", text)
        self.assertNotIn(FAKE_HASH, text)
        self.assertNotIn("Traceback", text)
        self.assertIn("exception=ConnectionError", text)
        self.assertEqual(len(text.strip().splitlines()), 2)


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
                                           opener=lambda *a, **k: opened.append(a) or os.open(*a, **k))
            self.assertEqual(opened, [])  # refused before any open

    def test_open_time_checks_fail_closed(self):
        cases = {
            "mode": lambda p: os.chmod(p["token"], 0o640),
            "dir-mode": lambda p: os.chmod(p["dir"], 0o750),
            "symlink": lambda p: (p["token"].rename(p["dir"] / "real"), p["token"].symlink_to(p["dir"] / "real")),
            "dir-symlink": lambda p: (p["dir"].rename(p["dir"].parent / "real-dir"),
                                      p["dir"].symlink_to(p["dir"].parent / "real-dir")),
            "hardlink": lambda p: os.link(p["token"], p["dir"] / "second"),
            "size": lambda p: p["token"].write_text("1:x"),
            "missing": lambda p: p["token"].unlink(),
            "fifo": lambda p: (p["token"].unlink(), os.mkfifo(p["token"], 0o600)),
        }
        for name, damage in cases.items():
            home = tmpdir(self)
            damage(provision(home))
            with self.subTest(name), self.assertRaises(credentials.CredentialRefused):
                credentials.read_bot_token(AUTH, PINS, DENY, home=home, repo=ROOT, now=NOW)

    def test_open_time_check_catches_a_swap_after_the_stat(self):
        home = tmpdir(self)
        paths = provision(home)
        credentials.check_private_file(paths["token"], expected=paths["token"], repo=ROOT, size=credentials.TOKEN_SIZE)
        os.chmod(paths["token"], 0o644)  # changed between the provisioning stat and the open: still refused
        with self.assertRaises(credentials.CredentialRefused):
            credentials.read_bot_token(AUTH, PINS, DENY, home=home, repo=ROOT, now=NOW)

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

    def test_deny_pins_use_the_open_time_boundary(self):
        home = tmpdir(self)
        paths = provision(home)
        self.assertEqual(credentials.load_deny(home, repo=ROOT)["user_ids"], frozenset({PERSONAL_USER}))
        for name, damage in {"symlink": lambda: (paths["deny"].rename(paths["deny"].parent / "r"),
                                                 paths["deny"].symlink_to(paths["deny"].parent / "r")),
                             "mode": lambda: os.chmod(paths["deny"], 0o644),
                             "empty": lambda: paths["deny"].write_text(json.dumps({"user_ids": [], "bot_ids": [1]}) + " " * 20),
                             "keys": lambda: paths["deny"].write_text(json.dumps({"user_ids": [1], "bot_ids": [1], "x": 1}))}.items():
            home = tmpdir(self)
            paths = provision(home)
            damage()
            with self.subTest(name), self.assertRaises(credentials.CredentialRefused):
                credentials.load_deny(home, repo=ROOT)

    def test_mtproto_and_session_are_read_once_into_memory(self):
        home = tmpdir(self)
        provision(home)
        creds = credentials.read_mtproto(AUTH, home=home, repo=ROOT, now=NOW)
        self.assertEqual(creds.api_id, 12345)
        self.assertNotIn(FAKE_HASH, repr(creds))
        session = credentials.read_session(AUTH, home=home, repo=ROOT, now=NOW)
        self.assertEqual((session.dc_id, session.server_address, session.port), (2, "149.154.167.51", 443))
        self.assertNotIn("\\x00", repr(session))
        for bad in (fake_session_bytes(port=80), fake_session_bytes(address="10.0.0.1x"), b"not sqlite" * 500,
                    fake_session_bytes(key=b"short")):
            home = tmpdir(self)
            provision(home, session=bad)
            with self.assertRaises(credentials.CredentialRefused):
                credentials.read_session(AUTH, home=home, repo=ROOT, now=NOW)

    def test_grant_is_consumed_atomically_once_and_never_restored(self):
        home = tmpdir(self)
        digest = "e" * 64
        grant_file(home, digest)
        out = credentials.consume_grant(home, digest, "main", NOW, repo=ROOT)
        self.assertEqual(out["consumer_custody"], "exclusive-after-rotation")
        paths = credentials.expected_paths(home)
        self.assertFalse((paths["grants"] / f"{digest}.grant").exists())
        self.assertTrue((paths["consumed"] / digest).exists())
        grant_file(home, digest)  # an owner re-issue of the same digest after an uncertain attempt is still refused
        with self.assertRaises(credentials.CredentialRefused):
            credentials.consume_grant(home, digest, "main", NOW, repo=ROOT)
        for over in (dict(run="fault-presend"), dict(not_after=NOW - 1), dict(token_rotated_at=NOW - 8 * 86400),
                     dict(consumer_custody="unknown"), dict(issued_by="agent"), dict(drain_start="yes")):
            home = tmpdir(self)
            grant_file(home, digest, **over)
            with self.subTest(over=over), self.assertRaises(credentials.CredentialRefused):
                credentials.consume_grant(home, digest, "main", NOW, repo=ROOT)
            self.assertTrue((credentials.expected_paths(home)["grants"] / f"{digest}.grant").exists())


class NetworkBoundary(unittest.TestCase):
    def doc(self, dests, policy="drop", extra=()):
        rule = lambda expr: {"rule": {"family": "inet", "table": "l2", "chain": "out", "expr": expr}}  # noqa: E731
        items = [{"metainfo": {"version": "1.0.9"}}, {"table": {"family": "inet", "name": "l2"}},
                 {"chain": {"family": "inet", "table": "l2", "name": "out", "type": "filter", "hook": "output",
                            "prio": 0, "policy": policy}},
                 rule([{"match": {"op": "==", "left": {"meta": {"key": "oifname"}}, "right": "lo"}}, {"accept": None}]),
                 rule([{"match": {"op": "in", "left": {"ct": {"key": "state"}}, "right": ["established", "related"]}},
                       {"accept": None}])]
        items += [rule([{"match": {"op": "==", "left": {"payload": {"protocol": "ip", "field": "daddr"}}, "right": ip}},
                        {"match": {"op": "==", "left": {"payload": {"protocol": "tcp", "field": "dport"}}, "right": 443}},
                        {"accept": None}]) for ip in dests]
        return {"nftables": items + list(extra)}

    def test_default_deny_readback_is_verified_exactly(self):
        dcs = set(e2e.MTPROTO_DCS.values())
        self.assertEqual(boundary.verify_ruleset(self.doc(dcs), dcs), sorted(dcs))
        raw = json.dumps({"role": "client", "netns_inode": 4026531992, "ruleset": self.doc(dcs)})
        self.assertEqual(boundary.verify_readback(raw, "client", dcs, 4026531992)["role"], "client")
        bad_rule = {"rule": {"family": "inet", "table": "l2", "chain": "out", "expr": [{"accept": None}]}}
        v6 = {"rule": {"family": "inet", "table": "l2", "chain": "out", "expr": [
            {"match": {"op": "==", "left": {"payload": {"protocol": "ip6", "field": "daddr"}}, "right": "::1"}},
            {"accept": None}]}}
        for name, doc, allowed in (("policy-accept", self.doc(dcs, "accept"), dcs), ("missing", self.doc(list(dcs)[:2]), dcs),
                                   ("extra-dest", self.doc(dcs | {"1.1.1.1"}), dcs), ("accept-all", self.doc(dcs, extra=[bad_rule]), dcs),
                                   ("ipv6", self.doc(dcs, extra=[v6]), dcs),
                                   ("second-table", self.doc(dcs, extra=[{"table": {"family": "ip", "name": "x"}}]), dcs)):
            with self.subTest(name), self.assertRaises(boundary.BoundaryRefused):
                boundary.verify_ruleset(doc, allowed)
        with self.assertRaises(boundary.BoundaryRefused):
            boundary.verify_readback(raw, "client", dcs, 4026531993)  # another namespace
        with self.assertRaises(boundary.BoundaryRefused):
            boundary.verify_readback(raw, "app", dcs, 4026531992)

    def test_destinations_must_be_public_telegram_ipv4(self):
        self.assertEqual(boundary.approved_ipv4(BOT_API_IP, e2e.TELEGRAM_CIDRS), BOT_API_IP)
        for bad in ("10.0.0.1", "8.8.8.8", "::1", "api.telegram.org", None, "149.154.167.220/32"):
            with self.assertRaises(boundary.BoundaryRefused):
                boundary.approved_ipv4(bad, e2e.TELEGRAM_CIDRS)

    def test_rendered_ruleset_matches_the_verifier_shape(self):
        text = e2e.nft_ruleset([BOT_API_IP])
        self.assertIn("policy drop;", text)
        self.assertIn(f"ip daddr {BOT_API_IP} tcp dport 443 accept", text)
        self.assertNotIn("ip6", text)

    def test_telethon_adapter_refuses_unapproved_data_centre(self):
        self.assertNotIn("telethon", sys.modules)
        session = credentials.SessionMaterial(2, "1.2.3.4", 443, credentials.Secret(b"\x01" * 256))
        mt = credentials.MTProtoCredentials(1, credentials.Secret(FAKE_HASH))
        with self.assertRaises(userclient.DriverRefused):
            userclient.TelethonUserClient(session, mt, credentials.BOT_USERNAME, e2e.MTPROTO_DCS)
        with self.assertRaises(userclient.DriverRefused):
            userclient.TelethonUserClient(Path("/x.session"), mt, credentials.BOT_USERNAME, e2e.MTPROTO_DCS)
        ok = credentials.SessionMaterial(2, e2e.MTPROTO_DCS[2], 443, credentials.Secret(b"\x01" * 256))
        userclient.TelethonUserClient(ok, mt, credentials.BOT_USERNAME, e2e.MTPROTO_DCS)
        self.assertNotIn("telethon", sys.modules)  # lazy: never imported offline


# --- Bot API -------------------------------------------------------------------------------------------------------
class FakeBotApi:
    def __init__(self, me=None, hook=None, updates=(), status=200, boom=None):
        self.me = me or {"id": BOT, "is_bot": True, "username": credentials.BOT_USERNAME, "first_name": "Fake"}
        self.hook = {"url": "", "pending_update_count": 0} if hook is None else hook
        self.updates, self.status, self.boom, self.calls = list(updates), status, boom, []

    def __call__(self, url, body, timeout):
        method = url.rsplit("/", 1)[1]
        self.calls.append((method, body, timeout))
        if self.boom:
            raise self.boom(f"connection to {url} failed")
        if self.status != 200:
            return self.status, {"ok": False, "description": f"Conflict at {url}"}
        if method == "getUpdates":
            result = self.updates.pop(0) if self.updates else []
        else:
            result = {"getMe": self.me, "getWebhookInfo": self.hook}[method]
        return 200, {"ok": True, "result": result}


GRANT = {"consumer_custody": "exclusive-after-rotation", "drain_start": False}


def start_update(uid, user=USER, text="/start"):
    return {"update_id": uid, "message": {"message_id": 1, "text": text, "from": {"id": user, "is_bot": False},
                                          "chat": {"id": user, "type": "private"}, "date": NOW}}


class BotSide(unittest.TestCase):
    def api(self, poster):
        return botapi.BotApi(poster, credentials.BotCredential(BOT, credentials.Secret(FAKE_TOKEN)))

    def test_preflight_requires_long_poll_probes_and_exact_identity(self):
        poster = FakeBotApi()
        report = botapi.preflight_report(self.api(poster), USER)
        out = botapi.evaluate_preflight(report, PINS, DENY, GRANT)
        self.assertEqual((out["consumer"], out["probes"]), ("resolved", 3))
        probes = [c for c in poster.calls if c[0] == "getUpdates"]
        self.assertEqual([c[1] for c in probes], [{"limit": 1, "timeout": 25}] * 3)
        self.assertTrue(all(c[2] >= 25 for c in probes))
        self.assertNotIn("FAKE_TOKEN", json.dumps([report, out]))

    def test_preflight_refusals_and_unresolved_consumers(self):
        variants = (dict(me={"id": BOT + 1, "is_bot": True, "username": credentials.BOT_USERNAME}),
                    dict(me={"id": BOT, "is_bot": True, "username": "Dincharya_Acceptance_Test_Bot"}),
                    dict(me={"id": BOT, "is_bot": False, "username": credentials.BOT_USERNAME}),
                    dict(hook={"url": "https://example.invalid/hook", "pending_update_count": 0}),
                    dict(hook={"url": "", "pending_update_count": 1}),
                    dict(updates=[[], [{"update_id": 5}]]))
        for kw in variants:
            report = botapi.preflight_report(self.api(FakeBotApi(**kw)), USER)
            with self.subTest(kw=kw), self.assertRaises(botapi.BotApiRefused):
                botapi.evaluate_preflight(report, PINS, DENY, GRANT)
        for status in (409, 502):  # a 409 or transport error during probes is UNRESOLVED, never "none"
            report = {"me": {"id": BOT, "is_bot": True, "username": credentials.BOT_USERNAME}, "drained": 0,
                      "webhook": {"url_empty": True, "pending": 0},
                      "probes": botapi.preflight_report(self.api(FakeBotApi()), USER)["probes"][:2] +
                      [botapi._probe(self.api(FakeBotApi(status=status)))]}
            with self.subTest(status=status), self.assertRaises(botapi.BotApiRefused):
                botapi.evaluate_preflight(report, PINS, DENY, GRANT)
        good = botapi.preflight_report(self.api(FakeBotApi()), USER)
        with self.assertRaises(botapi.BotApiRefused):
            botapi.evaluate_preflight(good, PINS, DENY, {"consumer_custody": "unattested", "drain_start": False})

    def test_start_drain_consumes_only_the_test_users_start(self):
        api = self.api(FakeBotApi(updates=[[start_update(41)], []]))
        self.assertEqual(botapi.drain_start(api, USER), 1)
        for updates in ([[start_update(41, text="hello")]], [[start_update(41, user=PERSONAL_USER)]],
                        [[start_update(41)], [start_update(42)]], [[{"update_id": 3, "callback_query": {}}]]):
            with self.subTest(updates=updates), self.assertRaises(botapi.BotApiRefused):
                botapi.drain_start(self.api(FakeBotApi(updates=updates)), USER)
        report = botapi.preflight_report(self.api(FakeBotApi(updates=[[start_update(41)], []])), USER, drain=True)
        with self.assertRaises(botapi.BotApiRefused):  # a drain without the owner's grant is refused
            botapi.evaluate_preflight(report, PINS, DENY, GRANT)
        self.assertEqual(botapi.evaluate_preflight(report, PINS, DENY, GRANT | {"drain_start": True})["drained"], 1)

    def test_transport_errors_are_fixed_codes_and_methods_allowlisted(self):
        with self.assertRaises(botapi.BotApiUnavailable) as caught:
            self.api(FakeBotApi(boom=ConnectionError)).call("getMe")
        self.assertEqual(str(caught.exception), "getMe: transport-error ConnectionError")
        with self.assertRaises(botapi.BotApiUnavailable) as caught:
            self.api(FakeBotApi(status=500)).call("getMe")
        self.assertEqual(str(caught.exception), "getMe: http-500")
        for method in ("sendMessage", "deleteWebhook", "deleteMessage", "logOut"):
            with self.assertRaises(botapi.BotApiRefused):
                self.api(FakeBotApi()).call(method)

    def test_postflight_reports_resolved_or_unresolved(self):
        self.assertEqual(botapi.evaluate_postflight(botapi.postflight_report(self.api(FakeBotApi())), PINS)["status"],
                         "resolved")
        for kw in (dict(updates=[[{"update_id": 9}]]), dict(hook={"url": "", "pending_update_count": 3}), dict(status=409)):
            with self.subTest(kw=kw):
                try:
                    report = botapi.postflight_report(self.api(FakeBotApi(**kw)))
                except botapi.BotApiRefused:
                    continue
                self.assertEqual(botapi.evaluate_postflight(report, PINS)["status"], "unresolved")

    def test_approval_file_binds_the_granted_pins(self):
        raw = botapi.approval_bytes(PINS, "c" * 40, "host", NOW, NOW + 60)
        self.assertTrue(botapi.verify_approval(raw, PINS, "c" * 40, "host", NOW, NOW + 60))
        for change in (dict(owner=PERSONAL_USER), dict(bot=PERSONAL_BOT), dict(commands=["/x"]), dict(profile="bounded"),
                       dict(end=NOW + 61)):
            bad = json.dumps(json.loads(raw) | change).encode()
            with self.subTest(change=change), self.assertRaises(botapi.BotApiRefused):
                botapi.verify_approval(bad, PINS, "c" * 40, "host", NOW, NOW + 60)
        allow = botapi.RecipientAllowlist(USER)
        for chat in (PERSONAL_USER, BOT, -USER, str(USER), True):
            with self.assertRaises(botapi.BotApiRefused):
                allow.check(chat)


# --- correlation ---------------------------------------------------------------------------------------------------
class SerialCorrelation(unittest.TestCase):
    def row(self, mid, date=NOW + 1.0, **kw):
        return {"chat_id": BOT, "from_id": BOT, "is_bot": True, "message_id": mid, "date": date, "reply_to": None, **kw}

    def test_unthreaded_serial_attribution_is_exact_and_receipt_bound(self):
        c = logic.SerialCorrelator(chat_id=BOT, bot_id=BOT)
        c.open(1, "n" * 16, "message", 10, NOW, "read")
        for bad in (self.row(9), self.row(11, from_id=PERSONAL_BOT), self.row(11, chat_id=1), self.row(11, is_bot=False),
                    self.row(11, date=float("nan")), self.row(11, date=True), self.row(11, date=NOW - 60),
                    self.row(11, date=NOW + 3), self.row(11, reply_to=7)):
            self.assertIsNone(c.observe(bad, NOW + 2))  # NOW + 3 > now: no future skew is accepted
        self.assertIsNone(c.observe(self.row(11), NOW + 999))  # outside the reply window
        c.unresolved.clear()
        self.assertIs(c.observe(self.row(11), NOW + 2).number, 1)
        self.assertIsNone(c.observe(self.row(11), NOW + 2))  # id reuse
        c.unresolved.clear()
        self.assertEqual(c.close(1, {12}), "uncertain")  # observed id is not the durable receipt id
        with self.assertRaises(RuntimeError):
            c.open(2, "n" * 16, "message", 20, NOW, "read")  # nonce reuse
        c.open(2, "m" * 16, "message", 20, NOW, "read")
        c.observe(self.row(21), NOW + 1)
        self.assertEqual(c.close(2, {21}), "closed")
        self.assertIsNone(c.observe(self.row(22), NOW + 3))  # late reply after close never resolves anything
        with self.assertRaises(RuntimeError):
            c.open(4, "p" * 16, "message", 40, NOW, "read", window_s=600)  # long windows only for await turns

    def test_finite_timestamps(self):
        for bad in (None, "1800000000", True, float("inf"), float("nan"), 1, 5e9):
            self.assertIsNone(logic.finite_timestamp(bad))
        self.assertEqual(logic.finite_timestamp(NOW), float(NOW))


# --- fake world: Telegram account + application + synthetic database ---------------------------------------------------
class Clock:
    def __init__(self):
        self.wall, self.mono = float(NOW), 1000.0

    def sleep(self, seconds):
        self.wall += seconds
        self.mono += seconds


def parse_request(text, clock):
    title = re.match(r"Schedule (.+?) (?:every|on|tomorrow)", text).group(1)
    clock_m = re.search(r"at ([0-9]{1,2})(?::([0-9]{2}))?\s*(AM|PM)?", text)
    hour, minute = int(clock_m.group(1)), int(clock_m.group(2) or 0)
    if clock_m.group(3):
        hour = hour % 12 + (12 if clock_m.group(3) == "PM" else 0)
    today = datetime.fromtimestamp(clock.wall, IST).date()
    day = re.search(r"on (\d{4}-\d{2}-\d{2})", text)
    starts = (datetime.fromisoformat(day.group(1)).date() if day
              else today + timedelta(days=1) if "tomorrow" in text else today)
    frequency = "daily" if "every day" in text else "once"
    offsets = [0] if "at start" in text else []
    return title, f"{hour:02d}:{minute:02d}", starts, frequency, offsets


class FakeWorld(userclient.UserClientAdapter):
    """Fake Telegram account + fake application + fake synthetic database. Never Level 2 evidence."""

    def __init__(self, clock, *, me=USER, bot=BOT, username=credentials.BOT_USERNAME):
        self.clock, self.me_id, self.bot_id, self.username = clock, me, bot, username
        self.next_id, self.rows, self.origin, self.queue = 100, {}, {}, []
        self.db = {t: [] for t in receipts.TABLES}
        self.db["authority"] = [{"recipient": USER, "bot": BOT, "enabled": True}]
        self.cursor = self.next_update = 500
        self.sent, self.clicks, self.tokens, self.preview_msg = [], [], {}, {}
        self.paused = self.killed = self.delivery_down = self.worker_off = False
        self.fail_send, self.platform_refuse, self.refuse_removed = False, True, False
        self.id_offset, self.extra_on, self.reuse_preview, self.skew_minutes = 0, None, False, 0
        self.seq = {"occurrence": 0, "slot": 0}

    # adapter --------------------------------------------------------------------------------------------------------
    def connect(self, timeout): pass
    def disconnect(self): self.disconnected = True
    def me(self, timeout): return userclient.Account(self.me_id, False, "tester")
    def resolve_bot(self, username, timeout): return userclient.Account(self.bot_id, True, self.username)

    def _new(self, **kw):
        self.next_id += 1
        row = userclient.Row(self.next_id, chat_id=self.bot_id, date=self.clock.wall, **kw)
        self.rows[row.id] = row
        self.origin[row.id] = row.buttons
        return row

    def _bot(self, text, buttons=()):
        return self._new(out=False, sender_id=self.bot_id, text=text, buttons=tuple(buttons)).id + self.id_offset

    def _ui(self, **kw):
        self.db["ui_call"].append({"id": str(uuid4()), "proposal": None, "reply_update": None, "method": "sendMessage",
                                   "state": "received", "chat": USER, "message": None} | kw)

    def _proposal(self, pid):
        return next(p for p in self.db["proposal"] if p["id"] == pid)

    def send_text(self, text, timeout):
        if self.fail_send:
            raise TimeoutError("network")
        row = self._new(out=True, sender_id=self.me_id, text=text)
        self.sent.append(text)
        update = self.next_update
        self.next_update += 1
        self.queue.append((self.clock.wall + 0.5, lambda: self._handle_text(text, update)))
        return row.id, row.date

    def _handle_text(self, text, update):
        if text == "/help":
            self._ui(reply_update=update, message=self._bot("Schedule in IST. Send one request."))
        elif text == "/rules":
            rules = [p for p in self.db["proposal"] if p["state"] == "active"]
            if not rules:
                self._ui(reply_update=update, message=self._bot("No active rules on this page."))
            else:
                lines, buttons = ["Active rules · page 1/1 · IST"], []
                for n, p in enumerate(rules, 1):
                    lines.append(f"{n}. {p['title']} · {p['frequency'].title()} at {p['at_time'][:5]} · Duration unspecified")
                    for action in ("modify", "cancel", "pause"):
                        token = f"rule/{uuid4()}"
                        self.tokens[token] = (action, p["id"])
                        buttons.append((f"{action.title()} {n}", token))
                self._ui(reply_update=update, message=self._bot("\n".join(lines), buttons))
        elif text.startswith("Schedule"):
            title, at, starts, frequency, offsets = parse_request(text, self.clock)
            pid = self.db["proposal"][-1]["id"] if self.reuse_preview and self.db["proposal"] else str(uuid4())
            if not (self.reuse_preview and self.db["proposal"]):
                self.db["proposal"].append({"id": pid, "request_id": update, "title": title, "state": "pending",
                                            "frequency": frequency, "starts": starts.isoformat(), "at_time": f"{at}:00",
                                            "offsets": offsets, "revision": 1})
            shown = (datetime.fromisoformat(f"{starts}T{at}") + timedelta(minutes=self.skew_minutes))
            mid = self._bot(f"Preview · {title}\n{shown:%Y-%m-%d} at {shown:%H:%M} IST\nConfirm to save.",
                            (("Confirm", f"confirm/{pid}"), ("Cancel", f"cancel/{pid}")))
            self.preview_msg[pid] = mid
            self._ui(proposal=pid, message=mid)
            if self.extra_on and self.extra_on in title:
                self._bot("Unrelated notice")
        self.cursor = update + 1

    def click(self, message_id, data, timeout):
        self.clicks.append((message_id, data))
        row = self.rows[message_id]
        allowed = row.buttons if self.refuse_removed else self.origin[message_id]
        if data not in [d for _, d in allowed] and self.platform_refuse:
            raise userclient.PlatformRefused("DATA_INVALID")  # emulates Telegram refusing data not on that message
        update = self.next_update
        self.next_update += 1
        self.cursor = update + 1
        if data.startswith("rule/"):
            _, target = self.tokens[data]
            source = self._proposal(target)
            pid = str(uuid4())
            self.db["proposal"].append(source | {"id": pid, "request_id": update, "state": "pending"})
            self.db["ui_change"].append({"proposal": pid, "target": target, "action": "cancel", "outcome": None})

            def preview():
                mid = self._bot(f"Cancel future schedule · {source['title']}\n{source['starts']} at {source['at_time'][:5]} IST",
                                (("Confirm", f"confirm/{pid}"), ("Cancel", f"cancel/{pid}")))
                self.preview_msg[pid] = mid
                self._ui(proposal=pid, message=mid)
            self.queue.append((self.clock.wall + 0.5, preview))
            return None
        verb, pid = data.split("/")
        if self.preview_msg.get(pid) != message_id + self.id_offset:
            return "This control does not belong to this message."
        p = self._proposal(pid)
        if p["state"] != "pending":
            if not any(c["proposal"] == pid and c["method"] == "answerCallbackQuery" for c in self.db["ui_call"]):
                self._ui(proposal=pid, method="answerCallbackQuery", chat=None, message=None)
            return {"active": "Already confirmed. To change it, request a new review.", "cancelled": "Already cancelled.",
                    "expired": "This preview expired. Request a fresh one."}[p["state"]]
        change = next((c for c in self.db["ui_change"] if c["proposal"] == pid), None)
        if change and verb == "confirm":
            p["state"], change["outcome"] = "cancelled", "removed"
            self._proposal(change["target"])["state"] = "cancelled"
            for o in self.db["occurrence"]:
                if o["rule"] == change["target"]:
                    o["enabled"] = False
            label = "Future schedule cancelled"
        else:
            p["state"] = "active" if verb == "confirm" else "cancelled"
            label = "Confirmed" if verb == "confirm" else "Cancelled"
        if p["state"] == "active":
            self.seq["occurrence"] += 1
            starts = datetime.fromisoformat(f"{p['starts']}T{p['at_time']}").replace(tzinfo=IST)
            self.db["occurrence"].append({"id": self.seq["occurrence"], "rule": pid, "starts": starts.isoformat(),
                                          "enabled": True})
            for minutes in p["offsets"]:
                self.seq["slot"] += 1
                self.db["slot"].append({"id": self.seq["slot"], "occurrence": self.seq["occurrence"], "minutes": minutes,
                                        "due": starts.timestamp() - 60 * minutes, "state": "pending", "attempts": 0,
                                        "chat": None, "message": None})
        self.rows[message_id] = userclient.Row(row.id, False, row.sender_id, row.chat_id, row.date,
                                               f"{label} · {p['title']}\n", (), self.clock.wall)
        self._ui(proposal=pid, method="editMessageText", message=message_id + self.id_offset)
        return None

    def _worker(self):
        if self.worker_off:
            return
        occurrences = {o["id"]: o for o in self.db["occurrence"]}
        for slot in self.db["slot"]:
            if slot["state"] == "sending":
                rule = self._proposal(occurrences[slot["occurrence"]]["rule"])
                due = datetime.fromtimestamp(slot["due"], IST)
                mid = self._bot(f"{rule['title']} · {due:%d %b %Y, %I:%M %p} IST")
                slot.update(state="sent", chat=USER, message=mid)
                self.db["attempt"].append({"token": str(uuid4()), "slot_id": slot["id"], "outcome": "sent", "chat": USER,
                                           "message": mid})
            elif slot["state"] == "pending" and slot["due"] <= self.clock.wall:
                slot["attempts"] += 1
                if self.delivery_down:
                    slot["due"] = self.clock.wall + 60  # retry later; never sent while egress is down
                    self.db["attempt"].append({"token": str(uuid4()), "slot_id": slot["id"], "outcome": "pending",
                                               "chat": None, "message": None})
                else:
                    slot["state"] = "sending"

    def _deliver(self):
        if self.paused or self.killed:
            return
        for item in [q for q in self.queue if q[0] <= self.clock.wall]:
            self.queue.remove(item)
            item[1]()
        self._worker()

    def fetch(self, min_id, limit, timeout):
        self._deliver()
        return sorted((r for r in self.rows.values() if r.id > min_id), key=lambda r: -r.id)[:limit]

    def fetch_ids(self, ids, timeout):
        self._deliver()
        return [self.rows.get(i) for i in ids]

    def snapshot(self):
        self._deliver()
        return copy.deepcopy(self.db) | {"cursor": self.cursor}


class FakeOracle:
    def __init__(self, world):
        self.world = world

    def snapshot(self):
        return self.world.snapshot()


class FakeStack:
    def __init__(self):
        self.calls = []

    def provision(self): self.calls.append("provision")
    def arm(self): self.calls.append("arm")

    def stop(self):
        self.calls.append("stop")
        return {"application": "exited", "postflight": "resolved", "secrets": "removed"}

    def teardown(self):
        self.calls.append("teardown")
        return {"containers_removed": 3, "networks_removed": 2, "status": "clean"}


class FakeFaults:
    def __init__(self, world, verified=True, kill_late=False):
        self.world, self.applied, self.verified, self.kill_late = world, [], verified, kill_late

    def apply(self, kind, case_id, context):
        self.applied.append((kind, case_id))
        w = self.world
        if kind == "pause-application":
            w.paused = self.verified
        elif kind == "disconnect-egress":
            w.delivery_down = True
        else:
            for _ in range(2000):
                slots = receipts.rule_slots(w.snapshot(), context["rule"])
                if any(s["state"] == ("sent" if self.kill_late else "sending") for s in slots):
                    break
                w.clock.sleep(1)
            w.killed = True
            return {"verified": not self.kill_late}
        return {"verified": self.verified}

    def release(self, kind):
        self.world.paused = False
        self.world.queue = [(self.world.clock.wall, fn) for _, fn in self.world.queue]
        return {"verified": True}


def make_driver(world, clock, root, **kw):
    return userclient.Driver(world, PINS, DENY, stop_file=root / "STOP", run_deadline=clock.mono + 7000,
                             retrieval=logic.RetrievalPlan(max_rows=12, max_polls=20, deadline_s=120, poll_interval_s=2),
                             await_plan=userclient.AwaitPlan(max_polls=60, deadline_s=1000, poll_interval_s=15),
                             clock=lambda: clock.wall, monotonic=lambda: clock.mono, sleep=clock.sleep, **kw)


class DriverRules(unittest.TestCase):
    def setUp(self):
        self.clock, self.root = Clock(), tmpdir(self)
        self.world = FakeWorld(self.clock)
        self.driver = make_driver(self.world, self.clock, self.root)

    def limits(self, **kw):
        return userclient.CaseLimits(**{"messages": 2, "callbacks": 2, "replies_per_turn": 2, "turn_timeout_s": 30, **kw})

    def preview(self, d):
        turn = d.send("Schedule tea L2abcdef tomorrow at 4 PM; none", "preview")
        d.collect(turn)
        row = d.attributed[turn.replies[0]["message_id"]][1]
        self.assertEqual(d.close(turn, {row.id}, set()), "closed")
        return row, logic.exact_pair([b for _, b in row.buttons])

    def test_open_refuses_wrong_identities(self):
        for kw in (dict(me=USER + 1), dict(me=PERSONAL_USER), dict(bot=BOT + 1), dict(username="other_bot")):
            d = make_driver(FakeWorld(self.clock, **kw), self.clock, self.root)
            with self.subTest(kw=kw), self.assertRaises(userclient.DriverRefused):
                d.open()
        with self.assertRaises(credentials.CredentialRefused):
            userclient.Driver(self.world, PINS, {}, stop_file=self.root / "S", run_deadline=1,
                              retrieval=logic.RetrievalPlan(1, 1, 1, 1), await_plan=userclient.AwaitPlan(1, 10, 5))

    def test_send_collect_close_budget_and_no_retry(self):
        d = self.driver
        d.open()
        d.begin_case("C", self.limits(messages=1))
        turn = d.send("/help", "read")
        d.collect(turn)
        self.assertEqual(d.close(turn, {turn.replies[0]["message_id"]}, set()), "closed")
        with self.assertRaises(userclient.DriverRefused):
            d.send("/help", "read")  # case budget
        d.begin_case("D", self.limits())
        self.world.fail_send = True
        with self.assertRaises(userclient.UncertainOutcome):
            d.send("/help", "read")
        self.assertEqual(self.world.sent, ["/help"])  # the failed send was never retried

    def test_reconcile_before_each_action_stops_on_unattributed_messages(self):
        d = self.driver
        d.open()
        d.begin_case("C", self.limits())
        turn = d.send("/help", "read")
        d.collect(turn)
        d.close(turn, {turn.replies[0]["message_id"]}, set())
        self.world._bot("a reply that arrived just before the next send")
        with self.assertRaises(userclient.DriverRefused):
            d.send("/help", "read")
        self.assertEqual(self.world.sent, ["/help"])  # nothing sent after the unattributed message

    def test_actual_chat_and_sender_are_checked(self):
        d = self.driver
        d.open()
        d.begin_case("C", self.limits())
        turn = d.send("/help", "read")
        self.world.queue.clear()
        self.world.next_id += 1
        self.world.rows[self.world.next_id] = userclient.Row(self.world.next_id, False, BOT, 1234, self.clock.wall, "x")
        with self.assertRaises(userclient.DriverRefused):
            d.collect(turn)

    def test_click_rules(self):
        d = self.driver
        d.open()
        d.begin_case("C", self.limits(messages=2, callbacks=4))
        row, pid = self.preview(d)
        with self.assertRaises(userclient.DriverRefused):
            d.click(row, f"confirm/{uuid4()}", "receipt-confirmed")  # not a control of that message
        with self.assertRaises(userclient.DriverRefused):
            d.click(row, f"confirm/{pid}", "x", mode="duplicate")  # duplicate without an earlier press
        with self.assertRaises(userclient.DriverRefused):
            d.click(row, f"confirm/{pid}", "x", mode="undeclared")
        turn = d.click(row, f"confirm/{pid}", "receipt-confirmed")
        d.collect(turn, watch=(row.id,))
        self.assertEqual(d.close(turn, set(), {row.id}), "closed")
        with self.assertRaises(userclient.DriverRefused):
            d.click(row, f"confirm/{pid}", "x")  # a second identical press is never an implicit retry
        turn = d.click(row, f"confirm/{pid}", "answer-only", mode="duplicate")
        self.assertTrue(d.records[turn.number].answer.startswith("Already confirmed"))

    def test_one_cumulative_budget_hard_deadline_and_full_quiet_period(self):
        d = self.driver
        d.open()
        d.begin_case("C", self.limits(turn_timeout_s=10))
        self.world.paused = True
        turn = d.send("/help", "read")
        d.collect(turn)
        polls = d.records[turn.number].polls
        d.collect(turn)  # a repeated collect continues the same budget: no new polls after the deadline
        self.assertEqual(d.records[turn.number].polls, polls)
        self.assertEqual(turn.state, "uncertain")
        # a reply whose quiet period cannot complete before the deadline leaves the turn uncertain
        clock, root = Clock(), tmpdir(self)
        world = FakeWorld(clock)
        d = make_driver(world, clock, root)
        d.open()
        d.begin_case("C", self.limits(turn_timeout_s=5))
        turn = d.send("/help", "read")
        world.queue = [(clock.wall + 3, world.queue[0][1])]
        d.collect(turn)
        self.assertEqual(turn.state, "uncertain")
        self.assertIn("quiet", turn.reason)

    def test_fetch_returning_after_the_deadline_is_discarded(self):
        d = self.driver
        d.open()
        d.begin_case("C", self.limits(turn_timeout_s=10))
        turn = d.send("/help", "read")
        original = self.world.fetch

        def slow_fetch(min_id, limit, timeout):
            self.clock.sleep(11)  # the RPC returns only after the hard deadline
            return original(min_id, limit, timeout=timeout)
        self.world.fetch = slow_fetch
        d.collect(turn)
        self.assertEqual((turn.replies, turn.state), ([], "uncertain"))

    def test_future_dates_and_invalid_edit_dates_stop(self):
        for name, row in (("future", dict(date=NOW + 500)), ("edit-before", dict(edit_date=NOW - 900)),
                          ("edit-future", dict(edit_date=NOW + 900))):
            clock, root = Clock(), tmpdir(self)
            world = FakeWorld(clock)
            d = make_driver(world, clock, root)
            d.open()
            d.begin_case("C", self.limits())
            turn = d.send("/help", "read")
            world.queue.clear()
            world.next_id += 1
            world.rows[world.next_id] = userclient.Row(world.next_id, False, BOT, BOT, row.get("date", clock.wall), "x",
                                                       edit_date=row.get("edit_date"))
            with self.subTest(name), self.assertRaises(userclient.DriverRefused):
                d.collect(turn)

    def test_evidence_recheck_detects_later_edits(self):
        d = self.driver
        d.open()
        d.begin_case("C", self.limits())
        row, _ = self.preview(d)
        self.assertTrue(d.verify_evidence({row.id}))
        self.world.rows[row.id] = userclient.Row(row.id, False, BOT, BOT, row.date, "changed", (), self.clock.wall)
        with self.assertRaises(userclient.DriverRefused):
            d.verify_evidence({row.id})

    def test_evidence_recheck_is_chunked_and_covers_every_id(self):
        d = self.driver
        d.open()
        ids = [self.world._bot(f"m{i}") for i in range(30)]
        for i in ids:
            d.ledger.observe(i, self.world.rows[i].text, None)
        calls = []
        original = self.world.fetch_ids
        self.world.fetch_ids = lambda chunk, timeout: calls.append(list(chunk)) or original(chunk, timeout)
        self.assertTrue(d.verify_evidence(ids))
        self.assertEqual(sorted(i for c in calls for i in c), sorted(ids))
        self.assertTrue(all(len(c) <= 12 for c in calls))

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

    def test_stop_file_and_deadline(self):
        d = self.driver
        d.open()
        d.begin_case("C", self.limits())
        (self.root / "STOP").touch()
        with self.assertRaises(userclient.DriverRefused):
            d.send("/help", "read")
        (self.root / "STOP").unlink()
        d.run_deadline = self.clock.mono
        with self.assertRaises(userclient.DriverRefused):
            d.guard()

    def test_deleted_watched_message_invalidates_evidence(self):
        d = self.driver
        d.open()
        d.begin_case("C", self.limits())
        row, pid = self.preview(d)
        turn = d.click(row, f"cancel/{pid}", "receipt-cancelled")
        del self.world.rows[row.id]
        with self.assertRaises(userclient.DriverRefused):
            d.collect(turn, watch=(row.id,))


# --- receipts oracle -------------------------------------------------------------------------------------------------
def empty_snapshot(cursor=500):
    snap = {t: [] for t in receipts.TABLES} | {"cursor": cursor}
    snap["authority"] = [{"recipient": USER, "bot": BOT, "enabled": True}]
    return snap


class ReceiptBinding(unittest.TestCase):
    def ui(self, **kw):
        return {"id": str(uuid4()), "proposal": None, "reply_update": None, "method": "sendMessage", "state": "received",
                "chat": USER, "message": 11} | kw

    def test_snapshot_sql_uses_the_rule_key_and_is_read_only(self):
        self.assertTrue(receipts.SNAPSHOT_SQL.startswith("SELECT json_build_object("))
        self.assertIn("beta.lunar_generic_rule r JOIN beta.proposal p ON p.id=r.rule", receipts.SNAPSHOT_SQL)
        self.assertNotIn("r.proposal", receipts.SNAPSHOT_SQL)
        for word in ("INSERT", "UPDATE", "DELETE", "ALTER", "DROP", "TRUNCATE"):
            self.assertNotRegex(receipts.SNAPSHOT_SQL, rf"\b{word}\b")
        with self.assertRaises(receipts.BindingFailed):
            receipts.parse_snapshot({"cursor": 1})

    def test_message_turn_binds_exactly_one_update_and_its_receipts(self):
        mark = empty_snapshot()
        now = empty_snapshot(501)
        now["ui_call"] = [self.ui(reply_update=500)]
        self.assertEqual(receipts.bind_message(mark, now, USER).sent_ids, {11})
        bad = {
            "two-updates": lambda s: s["ui_call"].append(self.ui(reply_update=501, message=12)),
            "cursor": lambda s: s.update(cursor=502),
            "reserved": lambda s: s["ui_call"][0].update(state="reserved"),
            "other-chat": lambda s: s["ui_call"][0].update(chat=PERSONAL_USER),
            "authority": lambda s: s["authority"][0].update(enabled=False),
            "unrelated-proposal": lambda s: s["proposal"].append({"id": "x", "request_id": 7, "title": "t", "state": "active",
                                                                   "frequency": "once", "starts": "", "at_time": "",
                                                                   "offsets": [], "revision": 1}),
        }
        for name, damage in bad.items():
            n = copy.deepcopy(now)
            damage(n)
            with self.subTest(name), self.assertRaises(receipts.BindingFailed):
                receipts.bind_message(mark, n, USER)
        prior = copy.deepcopy(now)
        later = copy.deepcopy(now)
        later["ui_call"][0]["message"] = 99
        with self.assertRaises(receipts.BindingFailed):  # an existing receipt may never change
            receipts.bind_quiet(prior, later, USER)

    def test_callback_turns_and_platform_refusals(self):
        pid = str(uuid4())
        mark = empty_snapshot()
        mark["proposal"] = [{"id": pid, "request_id": 499, "title": "t", "state": "pending", "frequency": "once",
                             "starts": "2027-01-01", "at_time": "07:00:00", "offsets": [], "revision": 1}]
        now = copy.deepcopy(mark) | {"cursor": 501}
        now["proposal"][0]["state"] = "active"
        now["ui_call"] = [self.ui(proposal=pid, method="editMessageText", message=11)]
        r = receipts.bind_callback(mark, now, USER, ("proposal", pid, set()))
        self.assertEqual((r.edit_ids, r.sent_ids), ({11}, set()))
        with self.assertRaises(receipts.BindingFailed):
            receipts.bind_callback(mark, now, USER, ("proposal", str(uuid4()), set()))
        with self.assertRaises(receipts.BindingFailed):
            receipts.bind_callback(mark, now, USER, ("platform-refused",))
        self.assertEqual(receipts.bind_callback(mark, copy.deepcopy(mark), USER, ("platform-refused",)).sent_ids, set())

    def test_delivery_is_bound_to_slot_attempt_and_journal(self):
        rule = str(uuid4())
        mark = empty_snapshot()
        mark["occurrence"] = [{"id": 1, "rule": rule, "starts": "x", "enabled": True}]
        mark["slot"] = [{"id": 1, "occurrence": 1, "minutes": 0, "due": NOW, "state": "pending", "attempts": 0,
                         "chat": None, "message": None}]
        now = copy.deepcopy(mark)
        now["slot"][0].update(state="sent", attempts=1, chat=USER, message=77)
        now["attempt"] = [{"token": "t", "slot_id": 1, "outcome": "sent", "chat": USER, "message": 77}]
        receipt, slot, path = receipts.bind_delivery(mark, now, USER, rule)
        self.assertEqual((receipt.sent_ids, path), ({77}, "slot-and-attempt"))
        now["delivery_reservation"] = [{"operation": "o", "rule": rule, "starts": "x", "minutes": 0, "attempt": 1}]
        now["delivery_outcome"] = [{"operation": "o", "outcome": "sent", "chat": USER, "message": 78}]
        with self.assertRaises(receipts.BindingFailed):
            receipts.bind_delivery(mark, now, USER, rule)
        now["delivery_outcome"][0]["message"] = 77
        self.assertEqual(receipts.bind_delivery(mark, now, USER, rule)[2], "journal")
        now["attempt"][0]["message"] = 5
        with self.assertRaises(receipts.BindingFailed):
            receipts.bind_delivery(mark, now, USER, rule)

    def test_fault_outcomes_distinguish_inconclusive(self):
        rule = str(uuid4())
        snap = empty_snapshot()
        snap["occurrence"] = [{"id": 1, "rule": rule, "starts": "x", "enabled": True}]
        snap["slot"] = [{"id": 1, "occurrence": 1, "minutes": 0, "due": NOW, "state": "pending", "attempts": 0,
                         "chat": None, "message": None}]
        with self.assertRaises(receipts.Inconclusive):
            receipts.fault_presend_outcome(snap, rule)  # the worker never attempted
        snap["slot"][0]["attempts"] = 1
        self.assertEqual(receipts.fault_presend_outcome(snap, rule)["attempted_slots"], 1)
        snap["slot"][0].update(state="sent", message=5)
        with self.assertRaises(receipts.BindingFailed):
            receipts.fault_presend_outcome(snap, rule)
        with self.assertRaises(receipts.Inconclusive):
            receipts.fault_unknown_outcome(snap, rule)  # settled before the kill
        snap["slot"][0].update(state="sending", message=None)
        self.assertEqual(receipts.fault_unknown_outcome(snap, rule), {"slot_state": "sending"})


# --- classification (real dispatcher renderers replayed) -------------------------------------------------------------
class DispatcherReplay(unittest.TestCase):
    manifest = json.loads((ROOT / e2e.MANIFEST).read_text())

    def fake_self(self, rows, sent):
        conn = SimpleNamespace(execute=lambda sql, args=(): SimpleNamespace(
            fetchall=lambda: rows, fetchone=lambda: ("ticket",)))
        return SimpleNamespace(conn=conn, owner=USER, bot=BOT, conflict_router=object(),
                               emit=lambda ticket, method, body: sent.append(body) or 41,
                               reply=lambda request, text: sent.append({"text": text}) or "reply")

    def buttons(self, body):
        return tuple((b["text"], b["callback_data"]) for row in body["reply_markup"]["inline_keyboard"] for b in row)

    def test_real_rule_page_and_paused_page_classify_structurally(self):
        from dincharya import daily_live

        now = datetime(2026, 12, 13, 9, 0, tzinfo=IST)
        rule = (str(uuid4()), 1, "call L2abcdef", "daily", now.date(), now.time(), [15, 0], now + timedelta(days=1), None, 1)
        lunar = (str(uuid4()), 1, "Vrat L2abcdef", "lunar shukla ekadashi", now.date(), now.time(), [], None, 60, 2)
        sent = []
        daily_live.LiveReview.rule_page(self.fake_self([rule, lunar], sent), 77, 1, now)
        body = sent[-1]
        self.assertEqual(e2e.classify(body["text"], self.buttons(body), self.manifest), "rules-page")
        labels = [label for label, _ in self.buttons(body)]
        self.assertEqual(labels, ["Modify 1", "Cancel 1", "Pause 1", "Cancel 2", "Pause 2"])  # no Modify for lunar
        sent = []
        daily_live.LiveReview.paused_rule_page(self.fake_self([(rule[0], 1, rule[2])], sent), 78, 1, now)
        body = sent[-1]
        self.assertEqual(e2e.classify(body["text"], self.buttons(body), self.manifest), "paused-page")
        sent = []
        daily_live.LiveReview.rule_page(self.fake_self([], sent), 79, 1, now)
        self.assertEqual(e2e.classify(sent[-1]["text"], (), self.manifest), "rules-read")

    def test_real_conflict_disclosure_page_classifies_structurally(self):
        from dincharya.conflict_disclosure_receipt import ConflictEntry, render_pages
        from dincharya.conflict_gateway_routing import make_callback

        start = datetime(2026, 12, 14, 17, 15, tzinfo=IST)
        entry = ConflictEntry(start, start + timedelta(minutes=30), str(uuid4()), 1, start - timedelta(minutes=15),
                              start + timedelta(minutes=15), (), (), "standup L2abcdef")
        (text,) = render_pages([entry])
        offer = str(uuid4())
        last = (("Approve conflict override", make_callback("approve", offer, 1)),
                ("Details", make_callback("inspect", offer, 1)), ("Keep schedules", make_callback("cancel", offer, 1)))
        self.assertEqual(e2e.classify(text, last, self.manifest), "conflict-preview")
        for bad in (last[1:] + (("Approve conflict override", make_callback("approve", str(uuid4()), 1)),),
                    (("Details", make_callback("approve", offer, 1)),) + last[1:],
                    last + (("Extra", "rule/" + str(uuid4())),)):
            self.assertEqual(e2e.classify(text, bad, self.manifest), "malformed-controls")
        self.assertEqual(e2e.classify("Preview", (("Confirm", f"confirm/{offer}"), ("Cancel", f"cancel/{offer}")),
                                      self.manifest), "preview")

    def test_receipt_classes_match_application_literals(self):
        source = (ROOT / "dincharya/daily_review.py").read_text()
        for literal in ("Confirmed", "Cancelled", "Paused", "Replacement confirmed", "Future schedule cancelled",
                        "Preview expired", "Already confirmed. To change it, request a new review.", "Already cancelled."):
            self.assertIn(f'"{literal}"', source)


# --- manifest, plan, gate, CLI ---------------------------------------------------------------------------------------
VALUES = dict(candidate="a" * 40, bot_id=BOT, user_id=USER, window_start=NOW - 10, window_end=NOW + 3000, run="main",
              bot_api_ipv4=BOT_API_IP, drain_start=False)


class ManifestAndPlan(unittest.TestCase):
    def test_manifest_maps_every_case_and_covers_every_category(self):
        m, digest = e2e.load_manifest()
        self.assertRegex(digest, r"\A[0-9a-f]{64}\Z")
        known = e2e.l1_case_ids()
        self.assertTrue(all(set(c["l1"]) <= known for c in m["cases"]))
        self.assertTrue(e2e.REQUIRED_CATEGORIES <= {c["category"] for c in m["cases"]})
        for c in m["cases"]:
            for s in c["steps"]:
                if s.get("expect") in ("preview", "conflict-preview"):
                    self.assertIn("at", s, c["id"])  # every preview is date/time checked
        conflict = next(c for c in m["cases"] if c["id"] == "L2-CONFLICT-OVERRIDE")
        self.assertEqual([s.get("control") for s in conflict["steps"] if s["action"] == "click"], ["confirm", "conflict-approve"])
        self.assertNotIn("conflict-preview", m["receipt_classes"])  # structural, never a text regex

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
            "fault-without-rule": lambda m: by_id(m, "L2-FAULT-PRESEND")["fault"].pop("rule"),
            "preview-without-time": lambda m: by_id(m, "L2-EXPIRY")["steps"][0].pop("at"),
            "offline-with-steps": lambda m: by_id(m, "L2-FOREIGN-ACTOR")["steps"].append({"action": "send", "text": "/help", "expect": "read"}),
            "terminal-not-last": lambda m: m["runs"]["fault-presend"].reverse(),
            "over-budget": lambda m: by_id(m, "L2-BIND")["limits"].update(messages=0),
            "no-cursor": lambda m: by_id(m, "L2-BIND")["db"].pop("cursor"),
            "bot": lambda m: m.update(bot_username="dincharya_personal_bot"),
            "unreviewed-fault": lambda m: by_id(m, "L2-FAULT-PRESEND")["fault"].update(kind="drop-database"),
            "mandatory-run": lambda m: m["runs"].pop("fault-unknown") and None,
        }
        for name, change in changes.items():
            with self.subTest(name), self.assertRaises((e2e.PlanRefused, ValueError, KeyError)):
                e2e.load_manifest(raw=mutate(change))

    def test_plan_is_built_once_from_the_given_bytes(self):
        raw = (ROOT / e2e.MANIFEST).read_bytes()
        plan, manifest = e2e.build_plan(ROOT, raw)
        self.assertEqual(plan["manifest"]["sha256"], e2e.sha256(raw))
        altered = json.dumps(json.loads(raw) | {"assignment": "changed"}).encode()
        plan2, manifest2 = e2e.build_plan(ROOT, altered)
        self.assertEqual(manifest2["assignment"], "changed")
        self.assertNotEqual(e2e.template_digest(plan), e2e.template_digest(plan2))

    def test_plan_template_digest_bindings_and_gate(self):
        plan, _ = e2e.build_plan()
        self.assertEqual(e2e.template_digest(plan), e2e.template_digest(e2e.build_plan()[0]))
        self.assertEqual(plan["migration_count"], 56)
        text = json.dumps(plan)
        self.assertIsNone(re.search(r"[0-9]{5,}:[A-Za-z0-9_-]{30,}", text))
        self.assertNotIn(str(Path.home()), text)
        self.assertNotIn("--env-file", text)  # the PostgreSQL secret is a tmpfs file, never container env
        self.assertIn("POSTGRES_PASSWORD_FILE=/run/pg/password", text)
        self.assertEqual(plan["network_boundary"]["principals"]["client"]["destinations"], sorted(e2e.MTPROTO_DCS.values()))
        self.assertRegex(plan["lunar_fixture"]["fixture_index_sha256"] or "", r"\A[0-9a-f]{64}\Z")
        digest = e2e.approval_digest(plan, **VALUES)
        for key, other in (("candidate", "b" * 40), ("bot_id", BOT + 1), ("user_id", USER + 1), ("window_end", NOW + 3001),
                           ("run", "fault-presend"), ("bot_api_ipv4", "149.154.167.221"), ("drain_start", True)):
            self.assertNotEqual(digest, e2e.approval_digest(plan, **{**VALUES, key: other}))
        for bad in (dict(run="offline"), dict(user_id=BOT), dict(window_end=NOW + 99999), dict(candidate="abc"),
                    dict(bot_api_ipv4="10.0.0.1")):
            with self.assertRaises(e2e.PlanRefused):
                e2e.approval_digest(plan, **{**VALUES, **bad})
        good = {e2e.ALLOW_ENV: e2e.ALLOW_VALUE, e2e.GATE_ENV: digest}
        fault = {**VALUES, "run": "fault-presend"}
        fault_env = {**good, e2e.GATE_ENV: e2e.approval_digest(plan, **fault)}
        self.assertIsNone(e2e.gate(fault_env, plan, NOW, **fault))
        self.assertIn("lunar fixture clock", e2e.gate(good, plan, NOW, **VALUES))  # NOW is outside the fixture clock
        for env, now in (({}, NOW), ({e2e.ALLOW_ENV: e2e.ALLOW_VALUE}, NOW), ({**good, e2e.GATE_ENV: "0" * 64}, NOW),
                         (good, NOW + 5000)):
            self.assertIsNotNone(e2e.gate(env, plan, now, **VALUES))

    def test_docker_format_strings_render_and_template_placeholders_refuse(self):
        self.assertEqual(live.render(["docker", "info", "--format", "{{.ID}}"], {}), ["docker", "info", "--format", "{{.ID}}"])
        self.assertEqual(live.render(["x", "{DRAIN_START}"], {"drain_start": True}), ["x", "--drain-start"])
        self.assertEqual(live.render(["x", "{DRAIN_START}"], {"drain_start": False}), ["x"])
        for arg in ("{ROOT}/x", "{APP_CID}", "{NONCE}"):
            with self.assertRaises(live.Refused):
                live.render([arg], {})

    def test_cli_plan_and_fail_closed_execution(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cli.main(["plan", "--plan-mode", "telegram-e2e"]), 0)
        shown = json.loads(out.getvalue())
        self.assertRegex(shown["template_digest"], r"\A[0-9a-f]{64}\Z")
        self.assertNotIn("approval_digest", shown)  # no digest without a verified candidate export
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(cli.main(["telegram-e2e"]), 2)


class LauncherAndHost(unittest.TestCase):
    def test_launcher_requires_clean_candidate_checkout_and_tmpfs_root(self):
        home, root = tmpdir(self), tmpdir(self)
        (root / "client-boundary.json").write_text("{}")
        values = VALUES | {"candidate": "a" * 40}
        calls = []

        def runner(head="a" * 40, status=b""):
            def run(argv, *, timeout, stdin=None):
                calls.append(argv)
                return 0, (head.encode() + b"\n" if "rev-parse" in argv else status)
            return run
        for name, kw, info in (("dirty", dict(status=b" M x\n"), TMPFS_INFO), ("head", dict(head="b" * 40), TMPFS_INFO),
                               ("not-tmpfs", {}, "22 1 0:5 / / rw - ext4 /dev/sda rw\n")):
            execs = []
            with self.subTest(name), contextlib.redirect_stderr(io.StringIO()):
                code = cli.telegram_run(values, ROOT, env={"UAT_TELEGRAM_ROOT": str(root)}, home=home, runner=runner(**kw),
                                        execve=lambda *a: execs.append(a), mountinfo=info)
            self.assertEqual((code, execs), (environment.EXIT_REFUSED, []))
        self.assertFalse((root / "source").exists())

    def test_launcher_exports_the_candidate_and_execs_the_isolated_host(self):
        rc, head = environment.SubprocessRunner()(["git", "-C", str(ROOT), "rev-parse", "HEAD"], timeout=30)
        candidate = head.decode().strip()
        home, root = tmpdir(self), tmpdir(self)
        (root / "client-boundary.json").write_text("{}")
        run = lambda argv, *, timeout, stdin=None: (0, candidate.encode() if "rev-parse" in argv else b"")  # noqa: E731
        execs = []
        env = {"UAT_TELEGRAM_ROOT": str(root), e2e.ALLOW_ENV: e2e.ALLOW_VALUE, e2e.GATE_ENV: "f" * 64, "PYTHONPATH": "/evil"}
        code = cli.telegram_run(VALUES | {"candidate": candidate}, ROOT, env=env, home=home, runner=run,
                                execve=lambda exe, argv, child_env: execs.append((argv, child_env)), mountinfo=TMPFS_INFO)
        self.assertEqual(code, environment.EXIT_REFUSED)
        (argv, child_env), = execs
        self.assertEqual(argv[1:4], ["-I", "-B", str(root / "source/tools/uat/isolated/telegram/host.py")])
        self.assertTrue((root / "source/tools/uat/isolated/telegram/e2e.py").exists())
        self.assertNotIn("PYTHONPATH", child_env)
        self.assertEqual(child_env[e2e.GATE_ENV], "f" * 64)

    def test_host_refuses_to_run_outside_the_isolated_export(self):
        done = subprocess.run([sys.executable, "-B", str(ROOT / "tools/uat/isolated/telegram/host.py"), "--root", "/tmp/none",
                               "--candidate", "a" * 40, "--run", "main", "--bot-id", str(BOT), "--test-user-id", str(USER),
                               "--window-start", "1", "--window-end", "2", "--bot-api-ipv4", BOT_API_IP],
                              capture_output=True, timeout=60, env={"PATH": "/usr/bin:/bin"})
        self.assertEqual(done.returncode, 64)
        self.assertIn(b"verified export", done.stderr)


class LivePathFence(unittest.TestCase):
    def plan(self):
        return e2e.build_plan()[0]

    def test_run_live_refuses_without_gate_and_blocks_before_the_grant(self):
        plan, manifest = e2e.build_plan()
        values = VALUES | {"run": "fault-presend", "window_start": REAL_NOW - 10, "window_end": REAL_NOW + 3000}
        home = tmpdir(self)
        with unittest.mock.patch.object(credentials, "consume_grant") as consume, \
                unittest.mock.patch.object(credentials, "read_mtproto") as mt:
            code, out = live.run_live(plan, manifest, values, {}, home=home, repo=ROOT, root=home, runner=None)
            self.assertEqual(code, environment.EXIT_REFUSED)
            env = {e2e.ALLOW_ENV: e2e.ALLOW_VALUE, e2e.GATE_ENV: e2e.approval_digest(plan, **values)}
            with self.assertRaises(e2e.Blocked) as caught:
                live.run_live(plan, manifest, values, env, home=home, repo=ROOT, root=home, runner=None)
            consume.assert_not_called()
            mt.assert_not_called()
        for step in ("synthetic-authority", "custody", "start-relay", "lunar-fixture"):
            self.assertIn(step, str(caught.exception))

    def test_root_must_be_owner_only_tmpfs_with_exact_contents(self):
        home, root = tmpdir(self), tmpdir(self)
        (root / "client-boundary.json").write_text("{}")
        self.assertEqual(live.check_root(root, home, expected={"client-boundary.json"}, mountinfo=TMPFS_INFO), root)
        with self.assertRaises(live.Refused):
            live.check_root(root, home, expected={"client-boundary.json"}, mountinfo="22 1 0:5 / / rw - ext4 x rw\n")
        (root / "extra").write_text("x")
        with self.assertRaises(live.Refused):
            live.check_root(root, home, expected={"client-boundary.json"}, mountinfo=TMPFS_INFO)
        loose = tmpdir(self, 0o755)
        with self.assertRaises(live.Refused):
            live.check_root(loose, home, expected=set(), mountinfo=TMPFS_INFO)
        self.assertTrue(live.on_tmpfs("/tmp/a/b", TMPFS_INFO))
        self.assertFalse(live.on_tmpfs("/tmpx/a", TMPFS_INFO))


class RecordingRunner:
    def __init__(self, nonce):
        self.calls, self.nonce = [], nonce

    def __call__(self, argv, *, timeout, stdin=None):
        self.calls.append((list(argv), stdin))
        text = " ".join(argv)
        if argv[:2] == ["docker", "info"]:
            return 0, environment.DAEMON_ID + "\n"
        if argv[:3] == ["docker", "image", "inspect"]:
            return 0, argv[-1] + "\n"
        if argv[:3] in (["docker", "network", "create"], ["docker", "run", "-d"]):
            return 0, "%064x\n" % len(self.calls)
        if "inspect" in argv and "--format" in argv and "Labels" in text:
            return 0, self.nonce + "\n"
        if "SELECT 1" in argv:
            return 0, "1\n"
        if any("current_database()" in a for a in argv):
            return 0, f"{tgt.DB_NAME}|7|/var/run/postgresql|true|0|false|170005\n"
        if any("to_regprocedure" in a for a in argv):
            return 0, '{"conflict_router" : true, "gregorian" : true}\n'
        return 0, ""


class RealPortsWithRecordedCommands(unittest.TestCase):
    def stack(self, root, runner, **kw):
        mapping = {"{NONCE}": "a" * 24, "{ROOT}": str(root), "{UID}": "1000", "{GID}": "1000", "{HOST}": "h",
                   "{CANDIDATE}": "c" * 40, "{BOT_ID}": str(BOT), "{TEST_USER_ID}": str(USER), "{BOT_API_IPV4}": BOT_API_IP}
        return live.DockerStack(e2e.build_plan()[0], runner, root, repo=ROOT, authority=AUTH, pins=PINS, deny=DENY,
                                grant=GRANT, mapping=mapping, home=Path("/nonexistent-home"),
                                sleep=lambda _: None, **kw)

    def test_provision_records_the_exact_rendered_sequence_until_the_fence(self):
        root = tmpdir(self)
        runner = RecordingRunner("a" * 24)
        stack = self.stack(root, runner)
        with self.assertRaises(e2e.Blocked) as caught:
            stack.provision()
        self.assertIn("lunar-fixture", str(caught.exception))
        argvs = [c[0] for c in runner.calls]
        self.assertEqual(argvs[0], ["docker", "info", "--format", "{{.ID}}"])
        self.assertEqual([a[:3] for a in argvs[1:3]], [["docker", "image", "inspect"]] * 2)
        self.assertEqual([a[1] for a in argvs[3:5]], ["container", "network"])  # empty label inventory first
        self.assertEqual(argvs[5][:4], ["docker", "network", "create", "--internal"])
        pg = argvs[7]
        self.assertEqual(pg[:3], ["docker", "run", "-d"])
        self.assertIn("POSTGRES_PASSWORD_FILE=/run/pg/password", pg)
        self.assertIn(f"{root}/pg:/run/pg:ro", pg)
        self.assertFalse(any("POSTGRES_PASSWORD=" in a for a in pg))
        migrations = [c for c in runner.calls if c[0][-2:] == ["-f", "-"]]
        self.assertEqual(len(migrations), 56)
        self.assertTrue(all(isinstance(c[1], bytes) and c[1] for c in migrations))
        self.assertFalse((root / "pg" / "password").exists())  # removed once the cluster was ready
        self.assertEqual(stack.created, {"containers": ["%064x" % 8], "networks": ["%064x" % 6, "%064x" % 7]})
        for _, _, argv in stack.rendered():
            self.assertFalse(any(e2e.PLACEHOLDER.search(a.replace("{{", "").replace("}}", ""))
                                 and not re.search(r"\{(APP_CID|APP_PID|DRAIN_START)\}", a) for a in argv), argv)

    def test_stop_unlinks_secrets_even_when_the_container_stop_fails(self):
        root = tmpdir(self)
        (root / "session").mkdir(mode=0o700)
        for name in ("bot.key", "personal_gateway.key"):
            (root / "session" / name).write_text("x")
        failing = lambda argv, *, timeout, stdin=None: (1, "")  # noqa: E731
        stack = self.stack(root, failing)
        stack.ids.update(app="b" * 64)
        with self.assertRaises(live.Refused):
            stack.stop()
        self.assertFalse((root / "session" / "bot.key").exists())
        self.assertFalse((root / "session" / "personal_gateway.key").exists())
        stack2 = self.stack(root, RecordingRunner("a" * 24))
        self.assertEqual(stack2.stop()["secrets"], "removed")

    def test_teardown_removes_only_recorded_ids_with_this_runs_label(self):
        root = tmpdir(self)
        runner = RecordingRunner("a" * 24)
        stack = self.stack(root, runner)
        stack.created = {"containers": ["c1"], "networks": ["n1"]}
        out = stack.teardown()
        self.assertEqual(out, {"containers_removed": 1, "networks_removed": 1, "status": "clean"})
        removes = [c[0] for c in runner.calls if c[0][:2] == ["docker", "rm"] or c[0][:3] == ["docker", "network", "rm"]]
        self.assertEqual(removes, [["docker", "rm", "-fv", "c1"], ["docker", "network", "rm", "n1"]])
        other = RecordingRunner("b" * 24)  # the daemon reports another run's label: nothing is removed
        stack = self.stack(root, other)
        stack.created = {"containers": ["c1"], "networks": []}
        self.assertEqual(stack.teardown()["status"], "label-mismatch")
        self.assertFalse(any(c[0][:2] == ["docker", "rm"] for c in other.calls))

    def test_token_injection_is_owner_only_silent_and_never_overwrites(self):
        home, root = tmpdir(self), tmpdir(self)
        provision(home)
        (root / "session").mkdir(mode=0o700)
        stack = self.stack(root, RecordingRunner("a" * 24))
        stack.home, stack.clock = home, lambda: NOW
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            stack.inject_token()
        key = root / "session" / "bot.key"
        self.assertEqual(oct(key.stat().st_mode & 0o777), "0o600")
        self.assertEqual(out.getvalue() + err.getvalue(), "")
        with self.assertRaises(FileExistsError):
            stack.inject_token()


# --- executor -------------------------------------------------------------------------------------------------------
def mini_manifest():
    base = json.loads((ROOT / e2e.MANIFEST).read_text())
    lim = lambda m, c, r=2: {"messages": m, "callbacks": c, "replies_per_turn": r, "turn_timeout_s": 30}  # noqa: E731
    cases = [
        {"id": "M-BIND", "category": "identity", "evidence": "live-telegram", "l1": ["CIV-BIND"], "limits": lim(1, 0, 1),
         "steps": [{"action": "send", "text": "/help", "expect": "read"}], "db": {"ui_send_received": 1, "cursor": 1}},
        {"id": "M-APPROVE", "category": "civil-scheduling", "evidence": "live-telegram", "l1": ["CIV-DAILY"], "limits": lim(1, 1),
         "steps": [{"action": "send", "text": "Schedule a call {tag} every day at 6:30 AM; none", "expect": "preview",
                    "capture": "p", "at": "06:30"},
                   {"action": "click", "target": "p", "control": "confirm", "expect": "receipt-confirmed"}],
         "db": {"proposals_active": 1, "cursor": 2},
         "rule": {"title_contains": "call {tag}", "state": "active", "at_time": "06:30:00"}},
        {"id": "M-DUP", "category": "duplicate-callback", "evidence": "live-telegram", "l1": ["CIV-CALLBACKS"], "limits": lim(1, 2),
         "steps": [{"action": "send", "text": "Schedule a stretch {tag} tomorrow at 7 PM; none", "expect": "preview",
                    "capture": "d", "at": "19:00", "date": "tomorrow"},
                   {"action": "click", "target": "d", "control": "confirm", "expect": "receipt-confirmed"},
                   {"action": "click", "target": "d", "control": "confirm", "mode": "duplicate", "expect": "answer-only",
                    "answer": "already-confirmed"}],
         "db": {"proposals_active": 1, "occurrences_enabled": 1, "cursor": 3}},
        {"id": "M-STALE", "category": "stale-callback", "evidence": "live-telegram", "l1": ["CIV-STALE-APPROVAL"], "limits": lim(1, 2),
         "steps": [{"action": "send", "text": "Schedule a read {tag} tomorrow at 8 PM; none", "expect": "preview",
                    "capture": "s", "at": "20:00", "date": "tomorrow"},
                   {"action": "click", "target": "s", "control": "cancel", "expect": "receipt-cancelled"},
                   {"action": "click", "target": "s", "control": "confirm", "mode": "stale", "expect": "answer-only",
                    "answer": "already-cancelled"}],
         "db": {"proposals_cancelled": 1, "proposals_active": 0, "cursor": 3}},
        {"id": "M-WRONG", "category": "wrong-origin-callback", "evidence": "live-telegram", "l1": ["CIV-CALLBACKS"], "limits": lim(2, 3),
         "steps": [{"action": "send", "text": "Schedule tea {tag} tomorrow at 4 PM; none", "expect": "preview", "capture": "a",
                    "at": "16:00", "date": "tomorrow"},
                   {"action": "send", "text": "Schedule chai {tag} tomorrow at 4:30 PM; none", "expect": "preview",
                    "capture": "b", "at": "16:30", "date": "tomorrow"},
                   {"action": "click", "target": "b", "control": "confirm", "from": "a", "mode": "wrong-origin",
                    "expect": "refused-or-no-effect"},
                   {"action": "click", "target": "a", "control": "cancel", "expect": "receipt-cancelled"},
                   {"action": "click", "target": "b", "control": "cancel", "expect": "receipt-cancelled"}],
         "db": {"proposals_active": 0, "proposals_cancelled": 2, "cursor": 5}},
        {"id": "M-RULES", "category": "modification-cancellation", "evidence": "live-telegram", "l1": ["CIV-MODIFY-CANCEL"],
         "requires": ["M-APPROVE"], "limits": lim(1, 2),
         "steps": [{"action": "send", "text": "/rules", "expect": "rules-page", "capture": "rules"},
                   {"action": "click", "target": "rules", "control": "label:^Cancel [1-9][0-9]*$", "match": "call {tag}",
                    "expect": "preview", "capture": "c", "at": "06:30"},
                   {"action": "click", "target": "c", "control": "confirm", "expect": "receipt-removed"}],
         "db": {"cursor": 3}, "rule": {"title_contains": "call {tag}", "state": "cancelled"}},
        {"id": "M-REMINDER", "category": "reminder-delivery", "evidence": "live-telegram", "l1": ["CIV-WORKER"], "limits": lim(1, 1),
         "steps": [{"action": "send", "text": "Schedule L2 bell {tag} on {due_date} at {due_time}; at start",
                    "expect": "preview", "capture": "r", "at": "due", "date": "due"},
                   {"action": "click", "target": "r", "control": "confirm", "expect": "receipt-confirmed"},
                   {"action": "await", "expect": "reminder", "timeout_s": 600, "contains": "L2 bell {tag}"},
                   {"action": "wait", "seconds": 120}],
         "db": {"slots_sent": 1, "cursor": 2}, "delivery": {"capture": "r"}},
        {"id": "M-LATE", "category": "late-reply", "evidence": "reviewed-fault-injection", "l1": ["CIV-CALLBACKS"],
         "fault": {"kind": "pause-application", "after": "send"}, "limits": lim(1, 0, 1),
         "steps": [{"action": "send", "text": "/help", "expect": "late"}], "db": {"ui_send_received": 1, "cursor": 1}},
        {"id": "M-PRESEND", "category": "transport-failure", "evidence": "reviewed-fault-injection", "l1": ["CIV-WORKER"],
         "terminal": True, "fault": {"kind": "disconnect-egress", "rule": "g"}, "limits": lim(1, 1),
         "steps": [{"action": "send", "text": "Schedule L2 gong {tag} on {due_date} at {due_time}; at start",
                    "expect": "preview", "capture": "g", "at": "due", "date": "due"},
                   {"action": "click", "target": "g", "control": "confirm", "expect": "receipt-confirmed"},
                   {"action": "fault"}, {"action": "wait", "seconds": 420}],
         "db": {"slots_sent": 0, "cursor": 2}},
        {"id": "M-UNKNOWN", "category": "unknown-outcome", "evidence": "reviewed-fault-injection", "l1": ["CIV-WORKER"],
         "terminal": True, "fault": {"kind": "kill-application", "rule": "k"}, "limits": lim(1, 1),
         "steps": [{"action": "send", "text": "Schedule L2 drum {tag} on {due_date} at {due_time}; at start",
                    "expect": "preview", "capture": "k", "at": "due", "date": "due"},
                   {"action": "click", "target": "k", "control": "confirm", "expect": "receipt-confirmed"},
                   {"action": "fault"}, {"action": "wait", "seconds": 180, "deliveries": "0-or-1"}],
         "db": {"slots_sent": 0, "cursor": 2}},
    ]
    return {"runs": {"main": [c["id"] for c in cases[:8]], "fault-presend": ["M-BIND", "M-PRESEND"],
                     "fault-unknown": ["M-BIND", "M-UNKNOWN"]},
            "receipt_classes": base["receipt_classes"], "callback_answers": base["callback_answers"], "cases": cases}


MINI = mini_manifest()


class ExecutorWithFakes(unittest.TestCase):
    def run_mini(self, run="main", manifest=MINI, *, mutate=None, faults=None):
        clock = Clock()
        world = FakeWorld(clock)
        world.platform_refuse = False
        if mutate:
            mutate(world)
        driver = make_driver(world, clock, tmpdir(self))
        stack = FakeStack()
        ports = e2e.Ports(stack, driver, FakeOracle(world), (faults or FakeFaults)(world))
        ex = e2e.Executor(manifest, ports, PINS, tag="L2abcdef", clock=lambda: clock.wall, monotonic=lambda: clock.mono,
                          sleep=clock.sleep)
        return ex.run(run), world, stack, ports

    def states(self, summary):
        return {r["id"]: r["state"] for r in summary["results"]}

    def test_full_fake_journeys_bind_every_turn_and_are_never_level2(self):
        summaries = []
        for run in ("main", "fault-presend", "fault-unknown"):
            summary, world, stack, ports = self.run_mini(run)
            self.assertEqual(self.states(summary), dict.fromkeys(MINI["runs"][run], "FAKE-PASS"), summary["results"])
            self.assertEqual((summary["provenance"], summary["domain_equality"]), ("fake-transport", "proven"))
            self.assertEqual(stack.calls, ["provision", "arm", "stop", "teardown"])
            self.assertNotIn("level2_pass", summary)
            self.assertNotIn("FAKE_TOKEN", json.dumps(summary, default=str))
            summaries.append(summary)
        main = summaries[0]
        late = next(r for r in main["results"] if r["id"] == "M-LATE")
        self.assertEqual(late["late_reply"], 1)
        reminder = next(r for r in main["results"] if r["id"] == "M-REMINDER")
        self.assertEqual(reminder["steps"][2]["slot"], "bound")
        presend = next(r for r in summaries[1]["results"] if r["id"] == "M-PRESEND")
        self.assertEqual(presend["fault"]["kind"], "disconnect-egress")
        self.assertGreaterEqual(presend["fault"]["attempted_slots"], 1)
        unknown = next(r for r in summaries[2]["results"] if r["id"] == "M-UNKNOWN")
        self.assertEqual((unknown["fault"]["slot_state"], unknown["fault"]["observed_deliveries"]), ("sending", 0))
        verdict = e2e.level2_verdict(summaries, MINI)
        self.assertEqual((verdict["level2"], verdict["not_live"]), ("NOT-PASSED", ["fault-presend", "fault-unknown", "main"]))

    def test_provenance_requires_exact_runtime_types_and_the_runtime_token(self):
        adapter = object.__new__(userclient.TelethonUserClient)
        driver = object.__new__(userclient.Driver)
        driver.adapter = adapter
        parts = (object.__new__(live.DockerStack), driver, object.__new__(live.PsqlOracle), object.__new__(live.DockerFaults))
        self.assertEqual(e2e.provenance(e2e.Ports(*parts, token=live.RUNTIME_TOKEN)), "live")
        self.assertEqual(e2e.provenance(e2e.Ports(*parts, token=object())), "fake-transport")
        sub = type("Sub", (live.DockerStack,), {})
        self.assertEqual(e2e.provenance(e2e.Ports(object.__new__(sub), *parts[1:], token=live.RUNTIME_TOKEN)),
                         "fake-transport")

    def test_level2_verdict_is_aggregate_only(self):
        def summary(run, states, provenance="live", verdict="COMPLETE"):
            return {"run": run, "provenance": provenance, "run_verdict": verdict,
                    "results": [{"id": c, "category": c, "state": s} for c, s in states.items()]}
        required = sorted(e2e.REQUIRED_CATEGORIES - e2e.OFFLINE_ONLY_CATEGORIES)
        main = summary("main", {c: "PASS" for c in required})
        good = [main, summary("fault-presend", {}), summary("fault-unknown", {})]
        self.assertEqual(e2e.level2_verdict(good, MINI)["level2"], "PASS")
        self.assertEqual(e2e.level2_verdict(good[:2], MINI)["missing_runs"], ["fault-unknown"])
        platform = summary("main", {c: ("PLATFORM-NEGATIVE" if c == "wrong-origin-callback" else "PASS") for c in required})
        out = e2e.level2_verdict([platform] + good[1:], MINI)
        self.assertEqual((out["level2"], out["platform_only"]), ("NOT-PASSED", ["wrong-origin-callback"]))
        out = e2e.level2_verdict([main, summary("fault-presend", {}, verdict="INCOMPLETE"), good[2]], MINI)
        self.assertEqual(out["incomplete_runs"], ["fault-presend"])
        with self.assertRaises(e2e.PlanRefused):
            e2e.level2_verdict(good + [main], MINI)

    def test_platform_refusals_are_platform_negative_not_pass(self):
        summary, *_ = self.run_mini(mutate=lambda w: setattr(w, "platform_refuse", True))
        states = self.states(summary)
        self.assertEqual(states["M-WRONG"], "FAKE-PLATFORM-NEGATIVE")
        self.assertEqual(states["M-DUP"], "FAKE-PASS")
        summary, *_ = self.run_mini(mutate=lambda w: (setattr(w, "platform_refuse", True), setattr(w, "refuse_removed", True)))
        self.assertEqual(self.states(summary)["M-STALE"], "FAKE-PLATFORM-NEGATIVE")

    def test_unequal_message_id_domains_stop_the_run_inconclusive(self):
        summary, *_ = self.run_mini(mutate=lambda w: setattr(w, "id_offset", 1000))
        states = self.states(summary)
        self.assertEqual(states["M-BIND"], "FAKE-INCONCLUSIVE")
        self.assertEqual(summary["domain_equality"], "unproven")
        self.assertTrue(all(s == "NOT RUN" for c, s in states.items() if c != "M-BIND"))

    def test_extra_unjournaled_message_after_proof_fails(self):
        summary, *_ = self.run_mini(mutate=lambda w: setattr(w, "extra_on", "call"))
        states = self.states(summary)
        self.assertEqual((states["M-BIND"], states["M-APPROVE"]), ("FAKE-PASS", "FAKE-FAIL"))
        self.assertTrue(all(states[c] == "NOT RUN" for c in MINI["runs"]["main"][2:]))

    def test_reused_preview_and_wrong_datetime_fail(self):
        summary, *_ = self.run_mini(mutate=lambda w: setattr(w, "reuse_preview", True))
        self.assertEqual(self.states(summary)["M-DUP"], "FAKE-FAIL")
        summary, *_ = self.run_mini(mutate=lambda w: setattr(w, "skew_minutes", 60))
        self.assertEqual(self.states(summary)["M-APPROVE"], "FAKE-FAIL")

    def test_db_mismatch_fails_and_stops_the_run(self):
        manifest = copy.deepcopy(MINI)
        manifest["cases"][1]["db"]["proposals_active"] = 2
        summary, *_ = self.run_mini(manifest=manifest)
        states = [r["state"] for r in summary["results"]]
        self.assertEqual(states[:2], ["FAKE-PASS", "FAKE-FAIL"])
        self.assertTrue(all(s == "NOT RUN" for s in states[2:]))
        self.assertEqual(summary["run_verdict"], "INCOMPLETE")

    def test_faults_that_do_not_take_effect_are_inconclusive(self):
        summary, *_ = self.run_mini(faults=lambda w: FakeFaults(w, verified=False))
        self.assertEqual(self.states(summary)["M-LATE"], "FAKE-INCONCLUSIVE-FAULT")
        summary, *_ = self.run_mini("fault-presend", mutate=lambda w: setattr(w, "worker_off", True))
        self.assertEqual(self.states(summary)["M-PRESEND"], "FAKE-INCONCLUSIVE-FAULT")
        summary, *_ = self.run_mini("fault-unknown", faults=lambda w: FakeFaults(w, kill_late=True))
        self.assertEqual(self.states(summary)["M-UNKNOWN"], "FAKE-INCONCLUSIVE-FAULT")

    def test_offline_negative_case_is_labelled_and_never_counted(self):
        manifest = copy.deepcopy(MINI)
        manifest["cases"].append({"id": "M-FOREIGN", "category": "foreign-actor", "evidence": "offline-negative-evidence",
                                  "l1": ["CIV-CALLBACKS"], "limits": {"messages": 0, "callbacks": 0, "replies_per_turn": 1,
                                                                      "turn_timeout_s": 1},
                                  "steps": [], "db": {}, "offline_tests": ["x"]})
        manifest["runs"]["main"] = ["M-BIND", "M-FOREIGN"]
        summary, *_ = self.run_mini(manifest=manifest)
        self.assertEqual([r["state"] for r in summary["results"]], ["FAKE-PASS", "OFFLINE-NEGATIVE"])

    def test_cleanup_reports_counts_never_titles(self):
        summary, *_ = self.run_mini()
        text = json.dumps(summary["cleanup"])
        self.assertNotIn("L2abcdef", text)
        self.assertEqual(set(summary["cleanup"]["rules"]), {"owned", "foreign"})


if __name__ == "__main__":
    unittest.main()
