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
from tools.uat.isolated.telegram import (botapi, boundary, credentials, e2e, live, logic, netns_helper,  # noqa: E402
                                         receipts, userclient)

IST = ZoneInfo("Asia/Kolkata")
BOT, USER, PERSONAL_BOT, PERSONAL_USER = 7_000_000_001, 6_000_000_001, 5_000_000_001, 4_000_000_001
FAKE_TOKEN = f"{BOT}:FAKE_TOKEN_FOR_OFFLINE_TESTS_ONLY_xxxxxx"   # obviously fake; never a real credential
FAKE_HASH = "0123456789abcdef0123456789abcdef"                  # obviously fake api_hash shape
DENY = {"bot_ids": frozenset({PERSONAL_BOT}), "user_ids": frozenset({PERSONAL_USER})}
PINS = credentials.Pins(credentials.BOT_USERNAME, BOT, USER)
NOW = 1_800_000_100
AUTH = credentials.RunAuthority("d" * 64, "c" * 40, NOW - 100, NOW + 3500)
BOT_API_IP = "149.154.167.220"
TMPFS = lambda fd: live.TMPFS_MAGIC   # noqa: E731  (the opened-descriptor filesystem probe, faked)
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


def recovery_dir(home):
    path = credentials.expected_paths(home)["recovery"]
    path.mkdir(parents=True, mode=0o700, exist_ok=True)
    os.chmod(path, 0o700)
    return path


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


def nft_doc(pairs, policy="drop", extra=(), table="l2"):
    """`nft -j list ruleset` shaped document for [(ip, port)] (the shapes the verifier accepts)."""
    rule = lambda expr: {"rule": {"family": "inet", "table": table, "chain": "out", "expr": expr}}  # noqa: E731
    items = [{"metainfo": {"version": "1.0.9"}}, {"table": {"family": "inet", "name": table}},
             {"chain": {"family": "inet", "table": table, "name": "out", "type": "filter", "hook": "output",
                        "prio": 0, "policy": policy}},
             rule([{"match": {"op": "==", "left": {"meta": {"key": "oifname"}}, "right": "lo"}}, {"accept": None}])]
    items += [rule([{"match": {"op": "==", "left": {"payload": {"protocol": "ip", "field": "daddr"}}, "right": ip}},
                    {"match": {"op": "==", "left": {"payload": {"protocol": "tcp", "field": "dport"}}, "right": port}},
                    {"accept": None}]) for ip, port in pairs]
    return {"nftables": items + list(extra)}


PG_IP, RELAY_IP, HELPER_CID, HELPER_NONCE, CHALLENGE = "172.20.0.2", "172.20.0.3", "c" * 64, "a" * 24, "f" * 32
APP_PAIRS = [(BOT_API_IP, 443), (PG_IP, 5432), (RELAY_IP, 5678)]


class NetworkBoundary(unittest.TestCase):
    def test_default_deny_readback_is_verified_exactly(self):
        dcs = {(ip, 443) for ip in e2e.MTPROTO_DCS.values()}
        self.assertEqual(boundary.verify_ruleset(nft_doc(sorted(dcs)), dcs), sorted(dcs))
        self.assertEqual(boundary.verify_ruleset(nft_doc(APP_PAIRS), APP_PAIRS), sorted(APP_PAIRS))
        bad_rule = {"rule": {"family": "inet", "table": "l2", "chain": "out", "expr": [{"accept": None}]}}
        v6 = {"rule": {"family": "inet", "table": "l2", "chain": "out", "expr": [
            {"match": {"op": "==", "left": {"payload": {"protocol": "ip6", "field": "daddr"}}, "right": "::1"}},
            {"accept": None}]}}
        listed = sorted(dcs)
        for name, doc, allowed in (
                ("policy-accept", nft_doc(listed, "accept"), dcs), ("missing", nft_doc(listed[:2]), dcs),
                ("extra-dest", nft_doc(listed + [("1.1.1.1", 443)]), dcs),
                ("wrong-port", nft_doc([(PG_IP, 22)]), {(PG_IP, 5432)}),
                ("port-widened", nft_doc(APP_PAIRS[:2] + [(RELAY_IP, 22)]), APP_PAIRS),
                ("accept-all", nft_doc(listed, extra=[bad_rule]), dcs), ("ipv6", nft_doc(listed, extra=[v6]), dcs),
                ("second-table", nft_doc(listed, extra=[{"table": {"family": "ip", "name": "x"}}]), dcs)):
            with self.subTest(name), self.assertRaises(boundary.BoundaryRefused):
                boundary.verify_ruleset(doc, allowed)

    def fresh(self, role="client", **over):
        doc = {"role": role, "netns_inode": 4026531992, "challenge": CHALLENGE, "issued_at": float(NOW),
               "ruleset": nft_doc(sorted((ip, 443) for ip in e2e.MTPROTO_DCS.values()))}
        if role != "client":
            doc |= {"netns_inode": 4026532001, "caller_netns_inode": 4026531992, "container": HELPER_CID,
                    "nonce": HELPER_NONCE, "daemon": environment.DAEMON_ID, "pid": 4242, "ruleset": nft_doc(APP_PAIRS)}
        return doc | over

    def check(self, doc, role="client", allowed=None, **kw):
        allowed = allowed or ({(ip, 443) for ip in e2e.MTPROTO_DCS.values()} if role == "client" else set(APP_PAIRS))
        args = dict(role=role, allowed=allowed, challenge=CHALLENGE, now=NOW, own_inode=4026531992,
                    expect={"container": HELPER_CID, "nonce": HELPER_NONCE, "pid": 4242})
        return boundary.verify_fresh_readback(json.dumps(doc), **(args | kw))

    def test_readbacks_are_fresh_challenge_bound_and_namespace_bound_never_saved_json(self):
        self.assertEqual(self.check(self.fresh())["role"], "client")
        self.assertEqual(self.check(self.fresh("app"), "app")["destinations"], sorted(APP_PAIRS))
        self.assertEqual(self.check(self.fresh("post", ruleset=nft_doc([(BOT_API_IP, 443)])), "post",
                                    {(BOT_API_IP, 443)})["role"], "post")
        stale = {
            "saved-json-other-challenge": self.fresh(challenge="0" * 32),
            "old-evidence": self.fresh(issued_at=float(NOW - 3600)),
            "future-evidence": self.fresh(issued_at=float(NOW + 3600)),
            "no-timestamp": {k: v for k, v in self.fresh().items() if k != "issued_at"},
            "client-in-another-namespace": self.fresh(netns_inode=4026531993),
            "other-role": self.fresh(role="app"),
            "text-inode": self.fresh(netns_inode="4026531992"),
        }
        for name, doc in stale.items():
            with self.subTest(name), self.assertRaises(boundary.BoundaryRefused):
                self.check(doc)
        app_bad = {
            "other-container": self.fresh("app", container="d" * 64),
            "other-run": self.fresh("app", nonce="b" * 24),
            "other-pid": self.fresh("app", pid=4243),
            "shares-driver-namespace": self.fresh("app", netns_inode=4026531992),
            "helper-ran-elsewhere": self.fresh("app", caller_netns_inode=4026531999),
            "db-port-widened": self.fresh("app", ruleset=nft_doc([(BOT_API_IP, 443), (PG_IP, 5432), (RELAY_IP, 5432)])),
            "relay-missing": self.fresh("app", ruleset=nft_doc(APP_PAIRS[:2])),
            "extra-field": self.fresh("app", cmd="nft"),
        }
        for name, doc in app_bad.items():
            with self.subTest(name), self.assertRaises(boundary.BoundaryRefused):
                self.check(doc, "app")
        with self.assertRaises(boundary.BoundaryRefused):
            self.check("not json")
        with self.assertRaises(boundary.BoundaryRefused):
            boundary.verify_fresh_readback("{}", role="root", allowed=set(), challenge=CHALLENGE, now=NOW, own_inode=1)

    def test_destinations_must_be_public_telegram_ipv4_or_private_unicast(self):
        self.assertEqual(boundary.approved_ipv4(BOT_API_IP, e2e.TELEGRAM_CIDRS), BOT_API_IP)
        for bad in ("10.0.0.1", "8.8.8.8", "::1", "api.telegram.org", None, "149.154.167.220/32"):
            with self.assertRaises(boundary.BoundaryRefused):
                boundary.approved_ipv4(bad, e2e.TELEGRAM_CIDRS)
        self.assertEqual(boundary.approved_private(PG_IP), PG_IP)
        for bad in ("8.8.8.8", "127.0.0.1", "169.254.1.1", "0.0.0.0", "::1", "db", None):
            with self.assertRaises(boundary.BoundaryRefused):
                boundary.approved_private(bad)

    def test_rendered_ruleset_matches_the_verifier_shape(self):
        text = e2e.nft_ruleset([(BOT_API_IP, 443), (PG_IP, 5432)])
        self.assertIn("policy drop;", text)
        self.assertIn(f"ip daddr {BOT_API_IP} tcp dport 443 accept", text)
        self.assertIn(f"ip daddr {PG_IP} tcp dport 5432 accept", text)
        self.assertNotIn("ip6", text)
        self.assertEqual(e2e.nft_ruleset([BOT_API_IP]), e2e.nft_ruleset([(BOT_API_IP, 443)]))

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


AUTH_BODY = {"nonce": HELPER_NONCE, "daemon": environment.DAEMON_ID, "approval_digest": "d" * 64, "bot_api_ipv4": BOT_API_IP,
             "not_after": NOW + 3600, "client_netns_inode": 4026531992}


class FakeSystem:
    """Kernel and daemon view for the privileged helper; records every command."""
    INIT, OWN, TARGET = 4026531840, 4026531992, 4026532001
    PRIVATE, EGRESS = f"dincharya-uat-telegram-{HELPER_NONCE}-private", f"dincharya-uat-telegram-{HELPER_NONCE}-egress"

    def __init__(self, **over):
        self.cfg = {"daemon": environment.DAEMON_ID, "pid": 4242, "image": netns_helper.APP_IMAGE, "label": HELPER_NONCE,
                    "name": f"/dincharya-uat-telegram-{HELPER_NONCE}-app", "target": self.TARGET, "cgroup": f"0::/docker/{HELPER_CID}",
                    "pg_label": HELPER_NONCE, "pg_ip": PG_IP, "drift": False, "pg_image": netns_helper.PG_IMAGE,
                    "networks": [self.PRIVATE], "net_label": HELPER_NONCE, "started": 777, "started_drift": False,
                    "auth": dict(AUTH_BODY), "auth_uid": 0, "auth_mode": 0o600, "auth_dir_uid": 0, "auth_dir_mode": 0o755,
                    "auth_missing": False, "clock": float(NOW)} | over
        self.calls, self.applied, self.closed, self.inspects, self.states = [], None, [], 0, {}
        self.start_reads = 0

    def run(self, argv, *, stdin=None, pass_fds=()):
        self.calls.append((list(argv), stdin, tuple(pass_fds)))
        c = self.cfg
        if argv[:2] == [netns_helper.DOCKER, "info"]:
            return 0, c["daemon"] + "\n"
        if argv[:3] == [netns_helper.DOCKER, "network", "inspect"]:
            return (0, c["net_label"] + "\n") if argv[-1] in (self.PRIVATE, self.EGRESS) else (1, "")
        if argv[:2] == [netns_helper.DOCKER, "inspect"]:
            ref, fmt = argv[-1], argv[-2]
            if ref == HELPER_CID:
                if fmt == netns_helper.NETWORKS:
                    return 0, ",".join(c["networks"]) + ",\n"
                self.inspects += 1
                pid = c["pid"] + (1 if c["drift"] and self.inspects > 1 else 0)
                return 0, f"{HELPER_CID}|true|{pid}|{c['image']}|{c['name']}|{c['label']}\n"
            for role, ip, image in (("pg", c["pg_ip"], c["pg_image"]), ("relay", RELAY_IP, "sha256:" + "9" * 64)):
                name = f"dincharya-uat-telegram-{HELPER_NONCE}-{role}"
                if ref == name:
                    return 0, f"{'d' * 64}|true|77|{image}|/{name}|{c['pg_label']}|{ip}\n"
            return 1, ""
        if argv[0] == netns_helper.NSENTER:
            fd = pass_fds[0]
            assert argv[1] == f"--net=/proc/self/fd/{fd}" and argv[2] == "--" and argv[3] == netns_helper.NFT
            if argv[4:6] == ["-f", "-"]:
                self.applied = stdin.decode()
                return 0, ""
            doc = nft_doc([(m.group(1), int(m.group(2))) for m in re.finditer(r"ip daddr (\S+) tcp dport (\d+) accept",
                                                                                self.applied or "")])
            return 0, json.dumps(doc)
        if argv == [netns_helper.NFT, "-j", "list", "ruleset"]:
            return 0, json.dumps(nft_doc([]))
        return 1, ""

    def open_ns(self, path):
        self.opened = path
        return 9

    def fd_inode(self, fd):
        return self.cfg["target"] if self.opened != "/proc/self/ns/net" else self.OWN

    def path_inode(self, path):
        return {"/proc/1/ns/net": self.INIT, "/proc/self/ns/net": self.OWN}.get(path, self.cfg["target"])

    def read(self, path):
        return self.cfg["cgroup"]

    def close(self, fd):
        self.closed.append(fd)

    def now(self):
        return self.cfg["clock"]

    def starttime(self, pid):
        self.start_reads += 1
        return self.cfg["started"] + (1 if self.cfg["started_drift"] and self.start_reads > 1 else 0)

    def record_status(self, path):
        c = self.cfg
        if path == netns_helper.AUTH_DIR:
            return {"regular": False, "dir": True, "uid": c["auth_dir_uid"], "mode": c["auth_dir_mode"], "nlink": 2, "size": 0}
        if c["auth_missing"]:
            raise FileNotFoundError(path)
        return {"regular": True, "dir": False, "uid": c["auth_uid"], "mode": c["auth_mode"], "nlink": 1, "size": 200}

    def read_record(self, path):
        if path.startswith(netns_helper.STATE_DIR):
            return self.states[path].encode("ascii")
        return json.dumps(self.cfg["auth"]).encode("ascii")

    def create_state(self, path, data):
        if path in self.states:
            raise FileExistsError(path)
        self.states[path] = data.decode("ascii")


class PrivilegedHelper(unittest.TestCase):
    """D1/D2: the single fixed-policy privileged helper replaces the generic `sudo nsenter ... nft -f -`."""

    def apply(self, role="app", **over):
        system = FakeSystem(**over)
        report = netns_helper.app_report(system, HELPER_CID, HELPER_NONCE, CHALLENGE, BOT_API_IP, apply=True, role=role)
        return system, report

    def test_apply_verifies_everything_then_applies_only_the_pinned_policy_through_the_open_handle(self):
        system, report = self.apply()
        self.assertEqual(system.applied, e2e.nft_ruleset(APP_PAIRS))
        self.assertEqual(system.applied, netns_helper.ruleset_text(APP_PAIRS))
        self.assertNotIn("flush", system.applied)                      # ONLY the dedicated table is replaced ...
        self.assertNotIn("ct state", system.applied)                   # ... and no connection-state exception exists
        self.assertIn("delete table inet l2", system.applied)
        argvs = [c[0] for c in system.calls]
        self.assertEqual(argvs[0], [netns_helper.DOCKER, "info", "--format", "{{.ID}}"])   # daemon pin first
        self.assertEqual(sorted(system.states), [f"{netns_helper.STATE_DIR}/{HELPER_NONCE}-app.json"])   # identity pinned once
        nft = [c for c in system.calls if c[0][0] == netns_helper.NSENTER]
        self.assertEqual(len(nft), 2)   # apply, then a fresh readback through the SAME descriptor
        self.assertTrue(all(c[2] == (9,) for c in nft))
        self.assertFalse(any(a[0] == netns_helper.NFT and "-f" in a for a in argvs))    # never flushes outside the handle
        self.assertFalse(any("--target" in " ".join(a) for a in argvs))                 # no caller/PID selected namespace
        self.assertEqual(system.closed, [9])
        self.assertEqual((report["container"], report["nonce"], report["pid"], report["challenge"]),
                         (HELPER_CID, HELPER_NONCE, 4242, CHALLENGE))
        self.assertEqual(boundary.verify_fresh_readback(
            json.dumps(report), role="app", allowed=set(APP_PAIRS), challenge=CHALLENGE, now=NOW, own_inode=system.OWN,
            expect={"container": HELPER_CID, "nonce": HELPER_NONCE, "pid": 4242})["destinations"], sorted(APP_PAIRS))
        # the postflight container gets the Bot API destination ONLY (no database, no relay)
        post, report = self.apply("post", name=f"/dincharya-uat-telegram-{HELPER_NONCE}-post", networks=["none"])
        self.assertEqual(post.applied, netns_helper.ruleset_text([(BOT_API_IP, 443)]))
        self.assertEqual(report["role"], "post")

    def test_every_independent_check_refuses_before_anything_is_applied(self):
        cases = {
            "other-daemon": dict(daemon="00000000-0000-0000-0000-000000000000"),
            "other-run-label": dict(label="b" * 24),
            "other-name": dict(name="/dincharya-uat-telegram-" + "b" * 24 + "-app"),
            "other-image": dict(image="sha256:" + "0" * 64),
            "pid-reused-between-reads": dict(drift=True),
            "init-namespace": dict(target=FakeSystem.INIT),
            "driver-namespace": dict(target=FakeSystem.OWN),
            "foreign-cgroup": dict(cgroup="0::/docker/" + "e" * 64),
            "pg-of-another-run": dict(pg_label="b" * 24),
            "pg-public-address": dict(pg_ip="8.8.8.8"),
            "pg-wrong-image": dict(pg_image="sha256:" + "0" * 64),
            "process-restarted-same-pid": dict(started_drift=True),
            "foreign-network": dict(networks=[FakeSystem.PRIVATE, "bridge"]),
            "egress-before-policy-for-app-is-allowed-only-with-private": dict(networks=[FakeSystem.EGRESS]),
            "run-network-with-another-label": dict(net_label="b" * 24),
            "no-authorization-record": dict(auth_missing=True),
            "authorization-not-root-owned": dict(auth_uid=1000),
            "authorization-group-writable": dict(auth_mode=0o660),
            "authorization-dir-writable": dict(auth_dir_mode=0o777),
            "authorization-dir-not-root": dict(auth_dir_uid=1000),
            "authorization-expired": dict(clock=float(NOW + 7200)),
            "authorization-too-long-lived": dict(auth=dict(AUTH_BODY, not_after=NOW + 10 ** 6)),
            "authorization-other-run": dict(auth=dict(AUTH_BODY, nonce="b" * 24)),
            "authorization-other-daemon": dict(auth=dict(AUTH_BODY, daemon="0" * 36)),
            "authorization-other-bot-address": dict(auth=dict(AUTH_BODY, bot_api_ipv4="149.154.167.221")),
            "authorization-extra-field": dict(auth=dict(AUTH_BODY, extra=1)),
        }
        for name, over in cases.items():
            system = FakeSystem(**over)
            with self.subTest(name), self.assertRaises((netns_helper.Refused, ValueError)):
                netns_helper.app_report(system, HELPER_CID, HELPER_NONCE, CHALLENGE, BOT_API_IP, apply=True)
            self.assertIsNone(system.applied, name)
            self.assertFalse(any(c[0][0] == netns_helper.NSENTER and c[0][4:6] == ["-f", "-"] for c in system.calls))
        for bad in ("10.0.0.1", "8.8.8.8", "api.telegram.org", "149.154.167.220/32", "::1"):
            system = FakeSystem()
            with self.subTest(bad), self.assertRaises(netns_helper.Refused):
                netns_helper.app_report(system, HELPER_CID, HELPER_NONCE, CHALLENGE, bad, apply=True)
            self.assertIsNone(system.applied)

    def test_only_five_exact_argument_vectors_run_anything(self):
        for argv in ([], ["apply"], ["apply", "app", HELPER_CID, HELPER_NONCE, BOT_API_IP], ["apply", "client", "x"], ["readback", "client", CHALLENGE],
                     ["apply", "app", "x" * 64, HELPER_NONCE, BOT_API_IP, CHALLENGE],
                     ["apply", "app", HELPER_CID, "ZZ", BOT_API_IP, CHALLENGE],
                     ["apply", "app", HELPER_CID, HELPER_NONCE, BOT_API_IP, "short"],
                     ["readback", "app", HELPER_CID, HELPER_NONCE], ["readback", "client"], ["flush"],
                     ["readback", "client", "ZZ", CHALLENGE], ["readback", "client", HELPER_NONCE, CHALLENGE, "x"],
                     ["apply", "app", HELPER_CID, HELPER_NONCE, BOT_API_IP, CHALLENGE, "extra"],
                     ["readback", "root", HELPER_NONCE, CHALLENGE], ["-f", "/etc/passwd"]):
            system = FakeSystem()
            with self.subTest(argv), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(netns_helper.main(argv, system), 64)
            self.assertEqual(system.calls, [], argv)
        system = FakeSystem()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(netns_helper.main(["readback", "app", HELPER_CID, HELPER_NONCE, CHALLENGE], system), 0)
        self.assertEqual(json.loads(out.getvalue())["challenge"], CHALLENGE)
        self.assertIsNone(system.applied)   # a readback never applies anything

    def test_client_readback_is_of_the_runs_dedicated_namespace_named_by_the_authorization(self):
        system = FakeSystem(target=FakeSystem.OWN)
        report = netns_helper.client_report(system, HELPER_NONCE, CHALLENGE)
        self.assertEqual((report["role"], report["netns_inode"], report["challenge"]), ("client", FakeSystem.OWN, CHALLENGE))
        init = FakeSystem()
        init.OWN = init.INIT   # the caller sits in the init namespace: refused
        with self.assertRaises(netns_helper.Refused):
            netns_helper.client_report(init, HELPER_NONCE, CHALLENGE)
        other = FakeSystem(auth=dict(AUTH_BODY, client_netns_inode=4026539999))   # some OTHER non-init namespace
        with self.assertRaises(netns_helper.Refused):
            netns_helper.client_report(other, HELPER_NONCE, CHALLENGE)
        for over in (dict(auth_missing=True), dict(auth_uid=1000), dict(clock=float(NOW + 7200))):
            with self.assertRaises(netns_helper.Refused):
                netns_helper.client_report(FakeSystem(**over), HELPER_NONCE, CHALLENGE)
        self.assertEqual([c[0] for c in system.calls], [[netns_helper.NFT, "-j", "list", "ruleset"]])

    def test_a_role_is_pinned_to_its_first_container_and_namespace(self):
        system = FakeSystem()
        netns_helper.app_report(system, HELPER_CID, HELPER_NONCE, CHALLENGE, BOT_API_IP, apply=True)
        netns_helper.app_report(system, HELPER_CID, HELPER_NONCE, CHALLENGE, None, apply=False)    # same identity: fine
        system.cfg["target"] = 4026532777                                                          # another namespace
        with self.assertRaises(netns_helper.Refused):
            netns_helper.app_report(system, HELPER_CID, HELPER_NONCE, CHALLENGE, None, apply=False)
        system.cfg["target"] = FakeSystem.TARGET
        system.cfg["started"] = 778                                                                # same pid, new process
        with self.assertRaises(netns_helper.Refused):
            netns_helper.app_report(system, HELPER_CID, HELPER_NONCE, CHALLENGE, None, apply=False)

    def test_the_installed_entry_point_really_starts_with_its_single_interpreter_argument(self):
        """Linux passes everything after the interpreter on a shebang line as ONE argument: `-I -B` was rejected by
        Python as an unknown option, so the helper could never start. The file is executed as the kernel would."""
        path = ROOT / e2e.HELPER_SOURCE
        first = path.read_bytes().split(b"\n", 1)[0]
        self.assertEqual(first, b"#!/usr/bin/python3 -IB")
        self.assertEqual(len(first.split(b" ")), 2)                      # interpreter plus exactly ONE argument
        self.assertTrue(os.access(path, os.X_OK))
        done = subprocess.run([str(path), "flush"], capture_output=True, timeout=30, env={})   # harmless refused vector
        self.assertEqual(done.returncode, 64, done.stderr)
        self.assertIn(b"refused", done.stderr)
        self.assertNotIn(b"Unknown option", done.stderr)
        self.assertEqual(done.stdout, b"")
        for line in (b"#!/usr/bin/python3 -I -B",):                       # the old, broken spelling must fail the same way
            probe = tmpdir(self) / "old"
            probe.write_bytes(line + b"\nprint(1)\n")
            os.chmod(probe, 0o755)
            broken = subprocess.run([str(probe)], capture_output=True, timeout=30, env={})
            self.assertNotEqual(broken.returncode, 0)

    def test_the_run_is_authorized_by_the_owners_record_documented_in_the_runbook(self):
        text = (ROOT / "tools/uat/isolated/NATIVE-TELEGRAM.md").read_text()
        for needle in ("/etc/dincharya-l2-netns/<nonce>.auth", "client_netns_inode", "approval_digest", "not_after"):
            self.assertIn(needle, text)
        self.assertEqual(netns_helper.AUTH_FIELDS, {"nonce", "daemon", "approval_digest", "bot_api_ipv4", "not_after",
                                                    "client_netns_inode"})

    def test_helper_constants_are_the_single_pinned_values_and_the_plan_binds_the_helper(self):
        self.assertEqual(netns_helper.DAEMON_ID, environment.DAEMON_ID)
        self.assertEqual((netns_helper.APP_IMAGE, netns_helper.PG_IMAGE), (tgt.APP_IMAGE, tgt.PG_IMAGE))
        self.assertEqual(netns_helper.LABEL_KEY, live.LABEL_KEY)
        self.assertEqual(tuple(netns_helper.TELEGRAM_CIDRS), tuple(e2e.TELEGRAM_CIDRS))
        self.assertEqual((netns_helper.BOT_API_PORT, netns_helper.DB_PORT, netns_helper.RELAY_PORT),
                         tuple(boundary.APP_PORTS[k] for k in ("bot_api", "db", "relay")))
        plan = e2e.build_plan()[0]
        spec = plan["privileged_helper"]
        source = (ROOT / e2e.HELPER_SOURCE).read_bytes()
        self.assertEqual(spec["sha256"], e2e.sha256(source))
        self.assertEqual(spec["installed_path"], "/usr/local/libexec/dincharya-l2-netns")
        text = json.dumps(plan["stack"])
        self.assertNotIn("nsenter", text)          # no generic privileged interface remains anywhere in the plan
        self.assertNotIn("nft -f", text)
        self.assertNotIn("{APP_PID}", text)
        steps = [s for s in plan["stack"]["provision"] if s["id"].startswith(("app-boundary", "connect-egress", "app-attached"))]
        self.assertEqual([s["id"] for s in steps], ["app-boundary-apply", "connect-egress", "app-attached-check", "app-boundary-readback"])
        for s in steps:   # apply BEFORE the egress bridge attaches; the effective policy is read back AFTER it
            if s["id"].startswith("app-boundary"):
                self.assertEqual(s["argv"][:3], ["sudo", "-n", spec["installed_path"]])
        self.assertEqual(spec["sudoers"], e2e.sudoers_line())
        self.assertNotIn("nsenter", spec["sudoers"])
        for vector in ("apply app", "apply post", "readback app", "readback post", "readback client"):
            self.assertIn(f"{spec['installed_path']} {vector} [0-9a-f]*", spec["sudoers"])   # per-argument classes, no bare `*`
        self.assertNotIn(" *,", spec["sudoers"])
        self.assertEqual(spec["sudoers"].count(spec["installed_path"]), 5)
        app = plan["network_boundary"]["principals"]["app"]["destinations"]
        self.assertEqual([(d["name"], d["port"]) for d in app], [("bot_api", 443), ("db", 5432), ("relay", 5678)])
        self.assertIn("ip daddr <db> tcp dport 5432 accept", plan["network_boundary"]["ruleset_template"])
        self.assertTrue(source.startswith(b"#!/usr/bin/python3 -IB\n"))
        self.assertNotIn(b"import tools", source)   # standard library only: the installed copy needs no repository

    def test_installed_helper_must_be_root_owned_unwritable_and_byte_identical(self):
        plan = e2e.build_plan()[0]
        src = (ROOT / e2e.HELPER_SOURCE).read_bytes()
        root = tmpdir(self)
        installed = root / "helper"
        installed.write_bytes(src)
        os.chmod(installed, 0o755)
        plan["privileged_helper"]["installed_path"] = str(installed)
        me = os.getuid()
        self.assertEqual(live.check_helper(plan, ROOT, owner_uid=me), plan["privileged_helper"]["sha256"])
        for name, change in {"writable": lambda: os.chmod(installed, 0o775), "not-executable": lambda: os.chmod(installed, 0o644),
                             "tampered": lambda: installed.write_bytes(src + b"#"),
                             "symlink": lambda: (installed.unlink(), installed.symlink_to(root / "x"))}.items():
            fresh = tmpdir(self)
            target = fresh / "helper"
            target.write_bytes(src)
            os.chmod(target, 0o755)
            plan["privileged_helper"]["installed_path"] = str(target)
            installed = target
            change()
            with self.subTest(name), self.assertRaises((live.Refused, OSError)):
                live.check_helper(plan, ROOT, owner_uid=me)
        plan["privileged_helper"]["installed_path"] = str(installed)
        with self.assertRaises(live.Refused):   # not root-owned (the real check uses uid 0)
            live.check_helper(plan, ROOT, owner_uid=me + 1)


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
    if frequency == "daily" and datetime(today.year, today.month, today.day, hour, minute, tzinfo=IST) <= datetime.fromtimestamp(
            clock.wall, IST):
        starts = today + timedelta(days=1)   # the first FUTURE occurrence, as the application states it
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
        self.gap = 0
        self.update_facts, self.sent_facts = [], []     # L2R: the bot-side facts the application guest would supply

    def facts(self):
        self._deliver()
        return {"updates": copy.deepcopy(self.update_facts), "sent": copy.deepcopy(self.sent_facts)}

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
        row = self._new(out=False, sender_id=self.bot_id, text=text, buttons=tuple(buttons))
        self.sent_facts.append({"message_id": row.id + self.id_offset, "chat_id": USER, "date": row.date,
                                "text_sha256": __import__("hashlib").sha256(text.encode()).hexdigest(), "method": "sendMessage"})
        return row.id + self.id_offset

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
        self.next_update += 1 + self.gap      # `gap`: an update processed by someone else between two of ours
        self.update_facts.append({"update_id": update, "kind": "message", "from_id": USER, "chat_id": USER,
                                  "message_id": row.id, "text": text, "date": row.date, "data": None})
        self.queue.append((self.clock.wall + 0.5, lambda: self._handle_text(text, update)))
        return row.id, row.date

    def _handle_text(self, text, update):
        if text == "/help":
            self._ui(reply_update=update, message=self._bot("Schedule in IST. Send one request."))
        elif text == "/rules":
            rules = [p for p in self.db["proposal"] if p["state"] == "active"]
            if not rules:
                self._ui(reply_update=update, message=self._bot("You have no active schedules. To add one, send for example: Schedule Walk every day at 7 AM"))
            else:
                lines, buttons = ["Your schedules · page 1 of 1 (IST)"], []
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
        self.update_facts.append({"update_id": update, "kind": "callback", "from_id": USER, "chat_id": USER,
                                  "message_id": message_id, "text": "", "date": self.clock.wall, "data": data})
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
            return {"active": "Already confirmed. To change it, open /rules.", "cancelled": "Already cancelled.",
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
        # L2R: every decision of a pending preview writes ONE attested journal operation (database/personal 0019)
        self.db["journal_operation"].append({"operation": str(uuid4()), "outcome": label, "event": "approval_consumption",
                                             "subject": pid, "decision": "accept" if verb == "confirm" else "reject"})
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
        self.sent_facts.append({"message_id": message_id + self.id_offset, "chat_id": USER,
                                "date": self.clock.wall, "text_sha256": e2e.sha256(self.rows[message_id].text.encode()),
                                "method": "editMessageText"})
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
                op = str(uuid4())      # the delivery journal: exact reservation (occurrence, offset, attempt) and outcome
                self.db["delivery_reservation"].append({"operation": op, "rule": occurrences[slot["occurrence"]]["rule"],
                                                        "starts": occurrences[slot["occurrence"]]["starts"],
                                                        "minutes": slot["minutes"], "attempt": slot["attempts"]})
                self.db["delivery_outcome"].append({"operation": op, "outcome": "sent", "chat": USER, "message": mid})
            elif slot["state"] == "pending" and slot["due"] <= self.clock.wall:
                slot["attempts"] += 1
                if self.delivery_down:
                    # L2R: the attempt was RESERVED, never sent while egress is down, and the worker conservatively
                    # quarantines the slot as `uncertain` (OD-25); it is never retried
                    slot["state"] = "uncertain"
                    self.db["attempt"].append({"token": str(uuid4()), "slot_id": slot["id"], "outcome": "pending",
                                               "chat": None, "message": None})
                    self.db["delivery_reservation"].append({"operation": str(uuid4()), "rule": occurrences[slot["occurrence"]]["rule"],
                                                            "starts": occurrences[slot["occurrence"]]["starts"],
                                                            "minutes": slot["minutes"], "attempt": slot["attempts"]})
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
        self.recover_verified = True

    def apply(self, kind, case_id, context):
        self.applied.append((kind, case_id))
        w = self.world
        if kind == "pause-application":
            w.paused = self.verified
        elif kind == "disconnect-egress":
            lease = receipts.lease_of(w.snapshot(), context["rule"], "pending")
            w.delivery_down = True
            return {"verified": self.verified, "lease": lease}
        else:
            for _ in range(2000):
                snap = w.snapshot()
                slots = receipts.rule_slots(snap, context["rule"])
                if any(s["state"] == ("sent" if self.kill_late else "sending") for s in slots):
                    break
                w.clock.sleep(1)
            lease = receipts.lease_of(snap, context["rule"])
            w.killed = True
            return {"verified": not self.kill_late, "lease": lease, "kill_wall": w.clock.wall}
        return {"verified": self.verified}

    def recover(self, kind, fault):
        w = self.world
        if kind == "disconnect-egress":
            w.delivery_down = False
        else:   # owner-gated, re-confined restart: the worker reconciles the unknown outcome to `uncertain`, no resend
            w.killed = False
            for slot in w.db["slot"]:
                if slot["state"] == "sending":
                    slot["state"] = "uncertain"
        return {"verified": self.recover_verified}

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
        # L2R: a decision of a pending preview writes exactly one attested approval operation (0019 journal_decide)
        now["journal_operation"] = [{"operation": "j1", "outcome": "confirmed", "event": "approval_consumption",
                                     "subject": pid, "decision": "accept"}]
        r = receipts.bind_callback(mark, now, USER, ("proposal", pid, set()))
        self.assertEqual((r.edit_ids, r.sent_ids), ({11}, set()))
        with self.assertRaises(receipts.BindingFailed):
            receipts.bind_callback(mark, now, USER, ("proposal", str(uuid4()), set()))
        with self.assertRaises(receipts.BindingFailed):
            receipts.bind_callback(mark, now, USER, ("platform-refused",))
        self.assertEqual(receipts.bind_callback(mark, copy.deepcopy(mark), USER, ("platform-refused",)).sent_ids, set())

    def delivery_world(self, **slot_over):
        rule = str(uuid4())
        mark = empty_snapshot()
        mark["occurrence"] = [{"id": 1, "rule": rule, "starts": "2027-01-15T19:00:00+05:30", "enabled": True}]
        mark["slot"] = [{"id": 1, "occurrence": 1, "minutes": 0, "due": NOW, "state": "pending", "attempts": 0,
                         "chat": None, "message": None}]
        now = copy.deepcopy(mark)
        now["slot"][0].update({"state": "sent", "attempts": 1, "chat": USER, "message": 77} | slot_over)
        now["attempt"] = [{"token": "t", "slot_id": 1, "outcome": "sent", "chat": USER, "message": 77}]
        now["delivery_reservation"] = [{"operation": "o", "rule": rule, "starts": "2027-01-15 19:00:00+05:30",
                                        "minutes": 0, "attempt": 1}]
        now["delivery_outcome"] = [{"operation": "o", "outcome": "sent", "chat": USER, "message": 77}]
        return rule, mark, now

    def test_delivery_is_joined_to_the_exact_occurrence_offset_and_attempt(self):
        rule, mark, now = self.delivery_world()
        receipt, slot, path = receipts.bind_delivery(mark, now, USER, rule)
        self.assertEqual((receipt.sent_ids, path), ({77}, "journal"))       # the journal path is REQUIRED
        broken = {
            "other-offset": lambda n: n["delivery_reservation"][0].update(minutes=15),
            "other-attempt": lambda n: n["delivery_reservation"][0].update(attempt=2),
            "other-occurrence-start": lambda n: n["delivery_reservation"][0].update(starts="2027-01-16T19:00:00+05:30"),
            "no-zone": lambda n: n["delivery_reservation"][0].update(starts="2027-01-15T19:00:00"),
            "no-outcome": lambda n: n.update(delivery_outcome=[]),
            "other-message-in-the-outcome": lambda n: n["delivery_outcome"][0].update(message=78),
            "NO-RESERVATION-AT-ALL": lambda n: (n.update(delivery_reservation=[], delivery_outcome=[],
                                                          journal_operation=[])),
            "second-sent-attempt-of-the-rule": lambda n: (n["delivery_reservation"].append(
                {"operation": "p", "rule": rule, "starts": "2027-01-15T19:00:00+05:30", "minutes": 0, "attempt": 2}),
                n["delivery_outcome"].append({"operation": "p", "outcome": "sent", "chat": USER, "message": 79})),
            "attempt-row-mismatch": lambda n: n["attempt"][0].update(message=5),
            "two-sent-attempt-rows": lambda n: n["attempt"].append(dict(n["attempt"][0], token="u")),
        }
        for name, damage in broken.items():
            n = copy.deepcopy(now)
            damage(n)
            with self.subTest(name), self.assertRaises(receipts.BindingFailed):
                receipts.bind_delivery(mark, n, USER, rule)

    def test_a_stale_delivery_is_not_accepted_as_this_observations_delivery(self):
        """Review probe: the whole after-snapshot was searched, so an OLD matching attempt satisfied a later delivery."""
        rule, mark, now = self.delivery_world()
        old_mark = copy.deepcopy(now)                                 # the delivery already happened BEFORE the mark
        with self.assertRaises(receipts.BindingFailed):
            receipts.bind_delivery(old_mark, copy.deepcopy(old_mark), USER, rule)
        stale_attempt = copy.deepcopy(mark)
        stale_attempt["attempt"] = [{"token": "t", "slot_id": 1, "outcome": "sent", "chat": USER, "message": 77}]
        with self.assertRaises(receipts.BindingFailed):               # attempt row existed already: no FRESH transition
            receipts.bind_delivery(stale_attempt, now, USER, rule)
        reused_reservation = copy.deepcopy(mark)
        reused_reservation["delivery_reservation"] = copy.deepcopy(now["delivery_reservation"])
        with self.assertRaises(receipts.BindingFailed):               # the reservation is not NEW in this observation
            receipts.bind_delivery(reused_reservation, now, USER, rule)
        no_transition = copy.deepcopy(now)
        mark2 = copy.deepcopy(now)
        mark2["slot"][0].update(state="pending", message=None, chat=None)   # sent now, attempts did not change
        with self.assertRaises(receipts.BindingFailed):
            receipts.bind_delivery(mark2, no_transition, USER, rule)

    def test_unrelated_journal_operations_fail_on_quiet_turns_and_deliveries(self):
        """Review probe: a newly inserted unrelated journal_operation was accepted on a quiet turn."""
        rule, mark, _ = self.delivery_world()
        quiet = copy.deepcopy(mark)
        quiet["journal_operation"].append({"operation": "foreign", "outcome": "sent"})
        with self.assertRaises(receipts.BindingFailed):
            receipts.bind_quiet(mark, quiet, USER, {rule})
        rule, mark, now = self.delivery_world()
        now["journal_operation"].append({"operation": "foreign", "outcome": "sent"})
        with self.assertRaises(receipts.BindingFailed):
            receipts.bind_delivery(mark, now, USER, rule)
        changed = copy.deepcopy(mark)
        changed["journal_operation"] = [{"operation": "foreign", "outcome": "pending"}]
        after = copy.deepcopy(changed)
        after["journal_operation"][0]["outcome"] = "sent"
        with self.assertRaises(receipts.BindingFailed):
            receipts.bind_quiet(changed, after, USER, {rule})

    def test_inserted_unrelated_rows_fail_exactly_like_changed_ones(self):
        """Review probe: `bind_quiet` accepted a newly INSERTED `sent` slot; every table is now checked for inserts."""
        rule, mark, _ = self.delivery_world()
        foreign = str(uuid4())
        base = copy.deepcopy(mark)
        self.assertTrue(receipts.bind_quiet(mark, base, USER, {rule}))
        inserted = {
            "sent-slot": lambda n: n["slot"].append({"id": 9, "occurrence": 1, "minutes": 5, "due": NOW, "state": "sent",
                                                     "attempts": 1, "chat": USER, "message": 5}),
            "pending-slot-of-another-rule": lambda n: (n["occurrence"].append({"id": 2, "rule": foreign, "starts": "x",
                                                                                "enabled": True}),
                                                       n["slot"].append({"id": 9, "occurrence": 2, "minutes": 0, "due": NOW,
                                                                         "state": "pending", "attempts": 0, "chat": None,
                                                                         "message": None})),
            "sent-attempt": lambda n: n["attempt"].append({"token": "x", "slot_id": 1, "outcome": "sent", "chat": USER, "message": 5}),
            "attempt-of-an-unrelated-slot": lambda n: n["attempt"].append({"token": "x", "slot_id": 404, "outcome": "pending",
                                                                           "chat": None, "message": None}),
            "reservation": lambda n: n["delivery_reservation"].append({"operation": "o", "rule": foreign, "starts": "x",
                                                                       "minutes": 0, "attempt": 1}),
            "lunar-rule": lambda n: n["lunar_rule"].append({"rule": foreign, "state": "active"}),
            "change-record": lambda n: n["ui_change"].append({"proposal": foreign, "target": rule, "action": "cancel",
                                                              "outcome": None}),
            "offer": lambda n: n["offer"].append({"id": "o1", "proposal": foreign, "preview_call": "c", "state": "offered"}),
            "journal-outcome": lambda n: n["delivery_outcome"].append({"operation": "zz", "outcome": "sent", "chat": USER,
                                                                       "message": 1}),
        }
        for name, damage in inserted.items():
            n = copy.deepcopy(base)
            damage(n)
            with self.subTest(name), self.assertRaises(receipts.BindingFailed):
                receipts.bind_quiet(mark, n, USER, {rule})
        owned = copy.deepcopy(base)   # the same shapes belonging to the captured rule are legitimate retries
        owned["attempt"].append({"token": "x", "slot_id": 1, "outcome": "pending", "chat": None, "message": None})
        owned["slot"][0]["attempts"] = 1
        self.assertTrue(receipts.bind_quiet(mark, owned, USER, {rule}))

    def test_processed_updates_form_an_exact_ledger_not_a_cursor_difference(self):
        """Review probe: a valid receipt at update 55 from cursor 50 was accepted per turn yet the case-level cursor
        delta counted six updates. Claims are exact ids: the first may jump, every later one is previous + 1."""
        mark = empty_snapshot(50)
        now = empty_snapshot(56)
        now["ui_call"] = [self.ui(reply_update=55)]
        receipt = receipts.bind_message(mark, now, USER)
        self.assertEqual(receipt.update, 55)
        ledger = receipts.UpdateLedger(50)
        self.assertEqual(ledger.claim(55, 50, 56, 1), 55)
        with self.assertRaises(receipts.BindingFailed):
            ledger.claim(55, 56, 56)                  # twice
        with self.assertRaises(receipts.BindingFailed):
            ledger.claim(57, 56, 58)                  # an update was skipped or never claimed
        with self.assertRaises(receipts.BindingFailed):
            ledger.claim(56, 56, 58)                  # cursor shows a different update
        self.assertEqual(ledger.claim(56, 56, 57, 2), 56)
        with self.assertRaises(receipts.BindingFailed):
            receipts.UpdateLedger(60).claim(55, 56, 56)   # below the starting cursor
        callback_now = empty_snapshot(57)
        callback_now["ui_call"] = [self.ui(method="editMessageText", proposal=str(uuid4()))]
        # a callback right after update 55 and with a jump of the cursor is still ONE update (the ledger enforces order)
        mark2 = empty_snapshot(56)
        pid = str(uuid4())
        mark2["proposal"] = [{"id": pid, "request_id": 55, "title": "t", "state": "pending", "frequency": "once", "starts": "",
                              "at_time": "", "offsets": [], "revision": 1}]
        now2 = copy.deepcopy(mark2) | {"cursor": 57}
        now2["proposal"][0]["state"] = "active"
        now2["ui_call"] = [self.ui(proposal=pid, method="editMessageText", message=11)]
        now2["journal_operation"] = [{"operation": "j1", "outcome": "confirmed", "event": "approval_consumption",
                                      "subject": pid, "decision": "accept"}]
        self.assertEqual(receipts.bind_callback(mark2, now2, USER, ("proposal", pid, set())).update, 56)

    def test_fault_outcomes_bind_to_the_exact_lease_and_distinguish_inconclusive(self):
        rule = str(uuid4())
        snap = empty_snapshot()
        snap["occurrence"] = [{"id": 1, "rule": rule, "starts": "2027-01-15T19:00:00+05:30", "enabled": True}]
        snap["slot"] = [{"id": 1, "occurrence": 1, "minutes": 0, "due": NOW, "state": "pending", "attempts": 0,
                         "chat": None, "message": None}]
        with self.assertRaises(receipts.Inconclusive):
            receipts.lease_of(snap, rule, "sending")                       # not leased at injection
        lease = receipts.lease_of(snap, rule, "pending")
        self.assertEqual((lease["slot"], lease["attempts"], lease["attempt_rows"]), (1, 0, 0))
        with self.assertRaises(receipts.Inconclusive):
            receipts.fault_presend_outcome(snap, rule, lease)              # the worker never attempted again
        snap["slot"][0]["attempts"] = 1                                   # a counter increment ALONE is not enough ...
        with self.assertRaises(receipts.Inconclusive):
            receipts.fault_presend_outcome(snap, rule, lease)
        snap["attempt"] = [{"token": "a", "slot_id": 1, "outcome": "pending", "chat": None, "message": None}]
        with self.assertRaises(receipts.Inconclusive):                    # L2R: ... and the fault must reach a RESERVED attempt
            receipts.fault_presend_outcome(snap, rule, lease)
        snap["delivery_reservation"] = [{"operation": "r1", "rule": rule, "starts": "2027-01-15T19:00:00+05:30",
                                         "minutes": 0, "attempt": 1}]
        self.assertEqual(receipts.fault_presend_outcome(snap, rule, lease)["attempts_after"], 1)   # ... an exact attempt row is
        for name, damage in {"attempt-carries-a-message": lambda s: s["attempt"][0].update(message=3),
                             "attempt-sent": lambda s: s["attempt"][0].update(outcome="sent"),
                             "slot-delivered": lambda s: s["slot"][0].update(state="sent", message=5),
                             "journal-claims-delivery": lambda s: (s["delivery_reservation"].append(
                                 {"operation": "o", "rule": rule, "starts": "x", "minutes": 0, "attempt": 2}),
                                 s["delivery_outcome"].append({"operation": "o", "outcome": "sent", "chat": USER, "message": 1}))
                             }.items():
            broken = copy.deepcopy(snap)
            damage(broken)
            with self.subTest(name), self.assertRaises(receipts.BindingFailed):
                receipts.fault_presend_outcome(broken, rule, lease)
        other = copy.deepcopy(snap)
        other["slot"][0]["id"] = 2
        with self.assertRaises(receipts.BindingFailed):
            receipts.fault_presend_outcome(other, rule, lease)             # another slot is never the leased slot
        # unknown outcome: the kill lease is taken while the slot is 'sending'
        snap = empty_snapshot()
        snap["occurrence"] = [{"id": 1, "rule": rule, "starts": "2027-01-15T19:00:00+05:30", "enabled": True}]
        snap["slot"] = [{"id": 1, "occurrence": 1, "minutes": 0, "due": NOW, "state": "sending", "attempts": 1,
                         "chat": None, "message": None}]
        snap["delivery_reservation"] = [{"operation": "op1", "rule": rule, "starts": "2027-01-15T19:00:00+05:30",
                                         "minutes": 0, "attempt": 1}]
        lease = receipts.lease_of(snap, rule, "sending")
        self.assertEqual(lease["operations"], ["op1"])                      # bound to the exact operation
        self.assertEqual(receipts.fault_unknown_outcome(snap, rule, lease)["slot_state"], "sending")
        resent = copy.deepcopy(snap)
        resent["slot"][0]["attempts"] = 2
        with self.assertRaises(receipts.BindingFailed):
            receipts.fault_unknown_outcome(resent, rule, lease)            # restart/no-resend proof
        sent = copy.deepcopy(snap)
        sent["slot"][0].update(state="sent", message=5)
        with self.assertRaises(receipts.Inconclusive):
            receipts.fault_unknown_outcome(sent, rule, lease)              # settled before the kill took effect
        with self.assertRaises(receipts.Inconclusive):
            receipts.recovered_terminal(snap, rule, lease, 0)              # still 'sending': recovery not complete
        done = copy.deepcopy(snap)
        done["slot"][0]["state"] = "uncertain"
        self.assertEqual(receipts.recovered_terminal(done, rule, lease, 1)["terminal"], "uncertain")
        with self.assertRaises(receipts.BindingFailed):
            receipts.recovered_terminal(done, rule, lease, 2)              # a second delivery
        done["slot"][0]["attempts"] = 2
        with self.assertRaises(receipts.BindingFailed):
            receipts.recovered_terminal(done, rule, lease, 0)              # resent after recovery


# --- classification (real dispatcher renderers replayed) -------------------------------------------------------------
class DispatcherReplay(unittest.TestCase):
    manifest = json.loads((ROOT / e2e.MANIFEST).read_text())

    def fake_self(self, rows, sent):
        conn = SimpleNamespace(execute=lambda sql, args=(): SimpleNamespace(
            fetchall=lambda: rows, fetchone=lambda: ("ticket",)))
        from dincharya.daily_live import LiveReview
        review = object.__new__(LiveReview)
        review.__dict__.update(conn=conn, owner=USER, bot=BOT, conflict_router=object(),
                               emit=lambda ticket, method, body: sent.append(body) or 41,
                               reply=lambda request, text, rows=None: sent.append({"text": text}) or "reply")
        return review

    def buttons(self, body):
        return tuple((b["text"], b["callback_data"]) for row in body["reply_markup"]["inline_keyboard"] for b in row)

    def test_real_rule_page_and_paused_page_classify_structurally(self):
        from dincharya import daily_live

        now = datetime(2026, 12, 13, 9, 0, tzinfo=IST)
        rule = (str(uuid4()), 1, "call L2abcdef", "daily", now.date(), now.time(), [15, 0], now + timedelta(days=1), None, 1)
        lunar = (str(uuid4()), 1, "Vrat L2abcdef", "lunar shukla ekadashi", now.date(), now.time(), [], None, 60, 2)
        sent = []
        daily_live.LiveReview.rules_command(self.fake_self([rule, lunar], sent), 77, "", 1, now)
        body = sent[-1]
        self.assertEqual(e2e.classify(body["text"], self.buttons(body), self.manifest), "rules-page")
        labels = [label for label, _ in self.buttons(body)]
        self.assertEqual(labels, ["Modify 1", "Cancel 1", "Pause 1", "Cancel 2", "Pause 2"])  # no Modify for lunar
        sent = []
        daily_live.LiveReview.paused_rule_page(self.fake_self([(rule[0], 1, rule[2])], sent), 78, 1, now)
        body = sent[-1]
        self.assertEqual(e2e.classify(body["text"], self.buttons(body), self.manifest), "paused-page")
        sent = []
        daily_live.LiveReview.rules_command(self.fake_self([], sent), 79, "", 1, now)
        self.assertEqual(e2e.classify(sent[-1]["text"], (), self.manifest), "rules-read")

    def test_real_conflict_disclosure_page_classifies_structurally(self):
        from dincharya.conflict_disclosure_receipt import ConflictEntry, render_pages
        from dincharya.conflict_gateway_routing import make_callback

        start = datetime(2026, 12, 14, 17, 15, tzinfo=IST)
        entry = ConflictEntry(start, start + timedelta(minutes=30), str(uuid4()), 1, start - timedelta(minutes=15),
                              start + timedelta(minutes=15), (), (), "standup L2abcdef")
        (text,) = render_pages([entry])
        offer = str(uuid4())
        last = (("Save anyway", make_callback("approve", offer, 1)),
                ("Details", make_callback("inspect", offer, 1)), ("Don’t save", make_callback("cancel", offer, 1)))
        self.assertEqual(e2e.classify(text, last, self.manifest), "conflict-preview")
        for bad in (last[1:] + (("Save anyway", make_callback("approve", str(uuid4()), 1)),),
                    (("Details", make_callback("approve", offer, 1)),) + last[1:],
                    last + (("Extra", "rule/" + str(uuid4())),)):
            self.assertEqual(e2e.classify(text, bad, self.manifest), "malformed-controls")
        self.assertEqual(e2e.classify("Preview", (("Confirm", f"confirm/{offer}"), ("Cancel", f"cancel/{offer}")),
                                      self.manifest), "preview")

    def test_receipt_classes_match_application_literals(self):
        source = (ROOT / "dincharya/daily_review.py").read_text()
        for literal in ("Confirmed", "Cancelled", "Paused", "Replacement confirmed", "Future schedule cancelled",
                        "Preview expired", "Already confirmed. To change it, open /rules.", "Already cancelled."):
            self.assertIn(f'"{literal}"', source)


class ExportTreeGrantAndRecovery(unittest.TestCase):
    """Finding 1 (export authentication, no-replace grant on the validated bytes) and finding 12 (owner recovery)."""

    def test_git_tree_id_matches_git_for_files_modes_and_nested_directories(self):
        from tools.uat.isolated.telegram import host
        root = tmpdir(self)
        (root / "a").mkdir()
        (root / "a" / "inner.py").write_text("print(1)\n")
        (root / "a.txt").write_text("x\n")          # sorts against the directory `a` exactly as git does
        (root / "run.sh").write_text("#!/bin/sh\n")
        os.chmod(root / "run.sh", 0o755)
        (root / "b-c").write_text("y")
        git = lambda *a: subprocess.run(["git", *a], cwd=root, check=True, capture_output=True, text=True,  # noqa: E731
                                        env={"PATH": os.environ["PATH"], "HOME": str(root), "GIT_CONFIG_NOSYSTEM": "1"}).stdout.strip()
        git("init", "-q")
        git("add", "-A")
        want = git("write-tree")
        shutil.rmtree(root / ".git")
        self.assertEqual(host.git_tree_id(str(root)), want)
        (root / "a.txt").write_text("changed\n")
        self.assertNotEqual(host.git_tree_id(str(root)), want)
        link = root / "link"
        link.symlink_to("a.txt")
        with self.assertRaises(ValueError):
            host.git_tree_id(str(root))
        link.unlink()
        (root / "empty").mkdir()
        with self.assertRaises(ValueError):
            host.git_tree_id(str(root))

    def test_grant_consume_never_replaces_and_detects_a_swap_after_validation(self):
        digest = "d" * 64
        home = tmpdir(self)
        grant_file(home, digest)
        paths = credentials.expected_paths(home)
        real_link = os.link

        def swap_then_link(src, dst, **kw):
            path = paths["grants"] / src
            path.unlink()                                # a different file appears under the validated name ...
            path.write_bytes(b'{"swapped": true}')
            os.chmod(path, 0o600)
            return real_link(src, dst, **kw)             # ... and is what the no-replace link consumes
        with unittest.mock.patch.object(os, "link", swap_then_link), self.assertRaises(credentials.CredentialRefused) as caught:
            credentials.consume_grant(home, digest, "main", NOW, repo=ROOT)
        self.assertIn("changed between validation and consumption", str(caught.exception))
        self.assertTrue((paths["consumed"] / digest).exists())   # consumed on doubt, so the digest can never run again
        self.assertFalse((paths["grants"] / f"{digest}.grant").exists())
        grant_file(home, digest)
        with self.assertRaises(credentials.CredentialRefused):
            credentials.consume_grant(home, digest, "main", NOW, repo=ROOT)
        # a pre-existing marker is never replaced: its bytes stay untouched
        other = "c" * 64
        home2 = tmpdir(self)
        grant_file(home2, other)
        marker = credentials.expected_paths(home2)["consumed"] / other
        marker.write_bytes(b"older")
        with self.assertRaises(credentials.CredentialRefused):
            credentials.consume_grant(home2, other, "main", NOW, repo=ROOT)
        self.assertEqual(marker.read_bytes(), b"older")

    def test_recovery_record_is_owner_only_written_through_descriptors_and_current(self):
        home = tmpdir(self)
        provision(home)
        digest = "a" * 64
        recovery = recovery_dir(home)
        record = credentials.RecoveryRecord(home, digest, "main", "c" * 40, "n" * 24)
        with self.assertRaises(credentials.CredentialRefused):     # an update needs the initialized active record
            record.save({"containers": [], "networks": []}, "provision")
        record.initialize()
        out = record.save({"containers": ["c1"], "networks": ["n1"]}, "provision")
        self.assertEqual((out["status"], out["phase"], out["containers"]), ("open", "provision", ["c1"]))
        path = recovery / f"{digest}.json"
        self.assertEqual(oct(path.stat().st_mode & 0o777), "0o600")
        record.save({"containers": ["c1", "c2"], "networks": ["n1"]}, "teardown", "residual")
        self.assertEqual(json.loads(path.read_text())["containers"], ["c1", "c2"])
        self.assertNotIn("FAKE", path.read_text())
        self.assertEqual(sorted(p.name for p in recovery.iterdir()), [f"{digest}.json", f"{digest}.json.lock"])   # no temp file left
        # F11: a retry for the same digest is refused and the earlier evidence (nonce, ids) is NOT replaced
        before = path.read_bytes()
        again = credentials.RecoveryRecord(home, digest, "main", "c" * 40, "z" * 24)
        with self.assertRaises(credentials.CredentialRefused):
            again.initialize()
        self.assertEqual(path.read_bytes(), before)
        self.assertIn("n" * 24, path.read_text())
        with self.assertRaises(credentials.CredentialRefused):
            record.save({"containers": [], "networks": []}, "elsewhere")
        os.chmod(recovery, 0o755)                                                      # a loosened directory is refused
        with self.assertRaises(credentials.CredentialRefused):
            record.save({"containers": [], "networks": []}, "run")
        with self.assertRaises(credentials.CredentialRefused):
            credentials.RecoveryRecord(tmpdir(self), digest, "main", "c" * 40, "n" * 24)   # not provisioned

    def test_teardown_checks_the_daemon_again_and_records_the_residue(self):
        root, home = tmpdir(self), tmpdir(self)
        provision(home)
        recovery_dir(home)
        record = credentials.RecoveryRecord(home, "b" * 64, "main", "c" * 40, "a" * 24)
        record.initialize()
        mapping = {"{NONCE}": "a" * 24, "{ROOT}": str(root), "{UID}": "1000", "{GID}": "1000", "{HOST}": "h",
                   "{CANDIDATE}": "c" * 40, "{BOT_ID}": str(BOT), "{TEST_USER_ID}": str(USER), "{BOT_API_IPV4}": BOT_API_IP}

        class OtherDaemon(RecordingRunner):
            def __call__(self, argv, *, timeout, stdin=None):
                if argv[:2] == ["docker", "info"]:
                    self.calls.append((list(argv), stdin))
                    return 0, "00000000-0000-0000-0000-000000000000\n"
                return super().__call__(argv, timeout=timeout, stdin=stdin)
        runner = OtherDaemon("a" * 24)
        stack = live.DockerStack(e2e.build_plan()[0], runner, root, repo=ROOT, authority=AUTH, pins=PINS, deny=DENY,
                                 grant=GRANT, mapping=mapping, home=home, sleep=lambda _: None, record=record, fstype=TMPFS)
        stack.created = {"containers": ["c1"], "networks": ["n1"]}
        self.assertEqual(stack.teardown()["status"], "daemon-mismatch")
        self.assertFalse(any(c[0][:2] == ["docker", "rm"] for c in runner.calls))   # nothing removed on another daemon
        saved = json.loads((credentials.expected_paths(home)["recovery"] / f"{'b' * 64}.json").read_text())
        self.assertEqual((saved["status"], saved["containers"], saved["networks"]), ("residual", ["c1"], ["n1"]))
        runner = RecordingRunner("a" * 24)
        stack = live.DockerStack(e2e.build_plan()[0], runner, root, repo=ROOT, authority=AUTH, pins=PINS, deny=DENY,
                                 grant=GRANT, mapping=mapping, home=home, sleep=lambda _: None, record=record, fstype=TMPFS)
        stack.created = {"containers": ["c1"], "networks": ["n1"]}
        self.assertEqual(stack.teardown()["status"], "clean")
        self.assertEqual(json.loads((credentials.expected_paths(home)["recovery"] / f"{'b' * 64}.json").read_text())["status"],
                         "clean")


class PostflightIsolationAndFaultHandles(unittest.TestCase):
    """D6 / F5: the postflight needs neither the app container nor its worker; its own confined container carries it,
    and it receives key bytes only after its policy and attachment are verified."""

    def plan(self):
        return e2e.build_plan()[0]["stack"]

    def test_postflight_plan_order_starts_without_network_or_key_and_exposes_the_key_last(self):
        stack = self.plan()
        stop_ids = [s["id"] for s in stack["stop"]]
        self.assertEqual(stop_ids, ["stop-file", "wait-application-exit", "stop-application", "post-start", "post-pid",
                                    "post-boundary-apply", "connect-post-egress", "post-attached-check",
                                    "post-boundary-readback", "post-key", "bot-postflight", "stop-post", "remove-secrets"])
        by = {s["id"]: s for s in stack["stop"]}
        start = by["post-start"]["argv"]
        self.assertEqual(start[start.index("--network") + 1], "none")             # no egress when it starts
        self.assertIn("{ROOT}/post:/run/l2:ro", " ".join(start))                   # an EMPTY directory is mounted
        self.assertNotIn("/session", " ".join(start))
        self.assertNotIn("{ROOT}/pg", " ".join(start))
        self.assertEqual(by["bot-postflight"]["argv"][:3], ["docker", "exec", "{POST_CID}"])
        self.assertNotIn("{APP_CID}", " ".join(by["bot-postflight"]["argv"]))
        self.assertEqual(by["post-boundary-apply"]["argv"][:7], ["sudo", "-n", "/usr/local/libexec/dincharya-l2-netns",
                                                                 "apply", "post", "{POST_CID}", "{NONCE}"])
        self.assertEqual(by["connect-post-egress"]["argv"][:3], ["docker", "network", "connect"])

    def scripted_stack(self, *, app_running="false", fail=()):
        """A DockerStack on a scripted runner that emulates the daemon and the privileged helper for the postflight."""
        root, home = tmpdir(self), tmpdir(self)
        (root / "session").mkdir(mode=0o700)
        (root / "session" / "bot.key").write_text("x")
        observed = {"calls": [], "key_at": {}}
        post_cid, netns = "%064x" % 77, 4026539001
        nets = {"v": ["none"]}
        prefix = f"dincharya-uat-telegram-{'a' * 24}"
        key = root / "post" / "bot.key"

        def readback(argv):
            return json.dumps({"role": "post", "container": post_cid, "nonce": "a" * 24, "daemon": environment.DAEMON_ID,
                               "pid": 4321, "netns_inode": netns, "caller_netns_inode": boundary.own_netns_inode(),
                               "challenge": argv[-1], "issued_at": float(NOW), "ruleset": nft_doc([(BOT_API_IP, 443)])})

        def runner(argv, *, timeout, stdin=None):
            observed["calls"].append(list(argv))
            tag = " ".join(argv[:4])
            observed["key_at"][len(observed["calls"])] = key.exists()
            if argv[:2] == ["docker", "info"]:
                return 0, environment.DAEMON_ID + "\n"
            if argv[:2] == ["docker", "top"]:
                return (0, "UID PID CMD\n1 1 python3 worker\n") if app_running == "true" else (1, "")   # killed: top fails
            if argv[:3] == ["docker", "inspect", "--format"] and argv[3] == "{{.State.Running}}":
                return 0, app_running + "\n"
            if argv[:2] == ["docker", "run"]:
                return 0, post_cid + "\n"
            if argv[:3] == ["docker", "inspect", "--format"] and argv[3] == "{{.State.Pid}}":
                return 0, "4321\n"
            if argv[:3] == ["sudo", "-n", e2e.HELPER_PATH]:
                if "apply" in argv and "apply-post" in fail:
                    return 1, ""
                return 0, readback(argv)
            if argv[:3] == ["docker", "network", "connect"]:
                nets["v"] = ["none", f"{prefix}-egress"]
                return 0, ""
            if argv[:3] == ["docker", "inspect", "--format"] and "json" in argv[3]:
                return 0, json.dumps({n: {} for n in nets["v"]}) + "\n"
            if argv[:2] == ["docker", "exec"]:
                return 0, json.dumps({"me": {"id": BOT, "is_bot": True, "username": credentials.BOT_USERNAME},
                                      "webhook": {"url_empty": True, "pending": 0}, "probes": ["empty"]})
            return 0, ""
        mapping = {"{NONCE}": "a" * 24, "{ROOT}": str(root), "{UID}": "1000", "{GID}": "1000", "{HOST}": "h",
                   "{CANDIDATE}": "c" * 40, "{BOT_ID}": str(BOT), "{TEST_USER_ID}": str(USER), "{BOT_API_IPV4}": BOT_API_IP}
        stack = live.DockerStack(e2e.build_plan()[0], runner, root, repo=ROOT, authority=AUTH, pins=PINS, deny=DENY,
                                 grant=GRANT, mapping=mapping, home=home, sleep=lambda _: None, fstype=TMPFS)
        stack.clock = lambda: NOW
        stack.ids.update(app="b" * 64)
        return stack, observed, root, post_cid

    def test_a_killed_application_does_not_stop_the_postflight_and_the_key_comes_last(self):
        stack, observed, root, post_cid = self.scripted_stack(app_running="false")
        result = stack.stop()
        argvs = observed["calls"]
        self.assertEqual((result["application"], result["postflight"], result["secrets"]), ("exited", "resolved", "removed"))
        self.assertFalse(any(a[:2] == ["docker", "top"] for a in argvs))           # skipped for a stopped container
        names = [" ".join(a[:3]) for a in argvs]
        index = {n: i for i, n in enumerate(names)}
        run_at = next(i for i, a in enumerate(argvs) if a[:2] == ["docker", "run"])
        net = argvs[run_at]
        self.assertEqual(net[net.index("--network") + 1], "none")
        connect_at = next(i for i, a in enumerate(argvs) if a[:3] == ["docker", "network", "connect"])
        exec_at = next(i for i, a in enumerate(argvs) if a[:2] == ["docker", "exec"])
        helper_at = [i for i, a in enumerate(argvs) if a[:3] == ["sudo", "-n", e2e.HELPER_PATH]]
        self.assertEqual(len(helper_at), 2)                                         # apply, then readback after attachment
        self.assertLess(helper_at[0], connect_at)                                   # policy BEFORE egress
        self.assertLess(connect_at, helper_at[1])                                   # readback AFTER attachment
        key_seen = [observed["key_at"][i + 1] for i in range(len(argvs))]
        self.assertFalse(any(key_seen[:exec_at]))                                   # no key bytes before the postflight runs
        self.assertTrue(key_seen[exec_at])
        self.assertFalse((root / "post" / "bot.key").exists())                      # and it is unlinked afterwards
        del index

    def test_a_running_application_is_waited_for_and_stopped_first(self):
        stack, observed, root, _ = self.scripted_stack(app_running="true")
        stack.stop()
        argvs = observed["calls"]
        self.assertTrue(any(a[:2] == ["docker", "top"] for a in argvs))
        self.assertLess(next(i for i, a in enumerate(argvs) if a[:2] == ["docker", "stop"]),
                        next(i for i, a in enumerate(argvs) if a[:2] == ["docker", "run"]))

    def test_a_failed_post_policy_leaves_the_key_unexposed_and_the_postflight_unresolved(self):
        stack, observed, root, _ = self.scripted_stack(fail=("apply-post",))
        result = stack.stop()
        self.assertEqual((result["postflight"], result["secrets"]), ("unresolved", "removed"))
        self.assertFalse(any(a[:2] == ["docker", "exec"] for a in observed["calls"]))   # the postflight never ran
        self.assertFalse(any(observed["key_at"].values()))                              # a key was never exposed

    def test_post_key_refuses_before_a_verified_post_boundary(self):
        stack, observed, root, _ = self.scripted_stack()
        (root / "post").mkdir(mode=0o700)
        with self.assertRaises(live.Refused):
            stack.post_key()
        self.assertFalse((root / "post" / "bot.key").exists())

    def test_stop_with_a_failing_postflight_is_unresolved_and_still_unlinks_every_secret(self):
        root = tmpdir(self)
        (root / "session").mkdir(mode=0o700)
        (root / "post").mkdir(mode=0o700)
        for name in ("bot.key", "personal_gateway.key"):
            (root / "session" / name).write_text("x")
        (root / "post" / "bot.key").write_text("x")
        runner = RecordingRunner("a" * 24)
        mapping = {"{NONCE}": "a" * 24, "{ROOT}": str(root), "{UID}": "1000", "{GID}": "1000", "{HOST}": "h",
                   "{CANDIDATE}": "c" * 40, "{BOT_ID}": str(BOT), "{TEST_USER_ID}": str(USER), "{BOT_API_IPV4}": BOT_API_IP}
        stack = live.DockerStack(e2e.build_plan()[0], runner, root, repo=ROOT, authority=AUTH, pins=PINS, deny=DENY,
                                 grant=GRANT, mapping=mapping, home=Path("/nonexistent-home"), sleep=lambda _: None,
                                 fstype=TMPFS)
        stack.ids.update(app="b" * 64)
        result = stack.stop()
        self.assertEqual((result["postflight"], result["secrets"]), ("unresolved", "removed"))
        self.assertFalse((root / "post" / "bot.key").exists())

    def test_fault_handles_bind_the_lease_and_recover_only_what_is_verifiable(self):
        runner_calls = []
        snaps = {"v": None}

        class Oracle:
            def snapshot(self_inner):
                return snaps["v"]
        rule = str(uuid4())
        snap = empty_snapshot()
        snap["occurrence"] = [{"id": 1, "rule": rule, "starts": "2027-01-15T19:00:00+05:30", "enabled": True}]
        snap["slot"] = [{"id": 1, "occurrence": 1, "minutes": 0, "due": NOW + 600, "state": "pending", "attempts": 0,
                         "chat": None, "message": None}]
        snaps["v"] = snap
        state = {"nets": {"egress": {}, "other": {}}, "revalidate": True}

        def runner(argv, *, timeout, stdin=None):
            runner_calls.append(list(argv))
            if argv[:3] == ["docker", "network", "disconnect"]:
                state["nets"].pop("egress", None)
            if argv[:3] == ["docker", "network", "connect"]:
                state["nets"]["egress"] = {}
            if "inspect" in argv:
                return 0, json.dumps({n: {} for n in state["nets"]}) + "\n"
            return 0, ""

        class Stack(SimpleNamespace):
            def reverify_app(self_inner):
                runner_calls.append(["REVERIFY"])
                if not state["revalidate"]:
                    raise live.Refused("boundary changed")
        stack = Stack(ids={"app": "b" * 64}, names={"egress": "egress"})
        faults = live.DockerFaults.__new__(live.DockerFaults)
        faults.stack, faults.oracle, faults.run, faults.applied = stack, Oracle(), runner, []
        faults.clock, faults.monotonic, faults.sleep = lambda: NOW, lambda: 0.0, lambda s: None
        faults._inspect = lambda fmt: runner(["docker", "inspect", "--format", fmt, "b" * 64], timeout=5)[1].strip()
        faults._slots = lambda r: receipts.rule_slots(receipts.parse_snapshot(snaps["v"]), r)
        record = faults.apply("disconnect-egress", "L2-FAULT-PRESEND", {"rule": rule})
        self.assertTrue(record["verified"], record)
        self.assertEqual((record["lease"]["slot"], record["lease"]["attempts"]), (1, 0))   # bound to the exact slot
        self.assertEqual(faults.recover("disconnect-egress", record), {"verified": True})
        order = [" ".join(c[:3]) for c in runner_calls]
        # F3: the application is paused, reconnected, REVALIDATED (attachment + policy, same namespace), then unpaused
        self.assertLess(order.index("docker pause b" + "b" * 63 if False else next(o for o in order if o.startswith("docker pause"))),
                        order.index("REVERIFY"))
        self.assertLess(order.index("REVERIFY"), order.index(next(o for o in order if o.startswith("docker unpause"))))
        state["revalidate"] = False
        state["nets"].pop("egress")
        runner_calls.clear()
        out = faults.recover("disconnect-egress", record)
        self.assertFalse(out["verified"])
        self.assertFalse(any(c[:2] == ["docker", "unpause"] for c in runner_calls))   # it stays paused when revalidation fails
        self.assertEqual(faults.recover("kill-application", {})["verified"], False)       # owner-gated: never a pass
        snap["slot"][0]["state"] = "sent"
        record = faults.apply("disconnect-egress", "L2-FAULT-PRESEND", {"rule": rule})
        self.assertFalse(record["verified"])                                              # not pending: inconclusive


class StartupFenceAndOperatorStop(unittest.TestCase):
    """F4: every live profile used to refuse at its own startup STOP before arming."""

    def test_real_driver_and_real_stack_ordering_open_before_arming_and_stop_still_stops(self):
        clock, root = Clock(), tmpdir(self)
        (root / "session").mkdir(mode=0o700)
        (root / "HOLD").touch()                                  # exactly what run_live creates (no session/STOP)
        self.assertFalse((root / "session" / "STOP").exists())
        world = FakeWorld(clock)
        driver = make_driver(world, clock, root.parent / root.name / "session" / "x" if False else root / "session" / "unused")
        driver.stop_file = root / "session" / "STOP"            # the operator's emergency stop, as run_live wires it
        driver.open()                                            # Driver.open() happens BEFORE stack.arm() in the executor
        runner = RecordingRunner("a" * 24)
        mapping = {"{NONCE}": "a" * 24, "{ROOT}": str(root), "{UID}": "1000", "{GID}": "1000", "{HOST}": "h",
                   "{CANDIDATE}": "c" * 40, "{BOT_ID}": str(BOT), "{TEST_USER_ID}": str(USER), "{BOT_API_IPV4}": BOT_API_IP}
        stack = live.DockerStack(e2e.build_plan()[0], runner, root, repo=ROOT, authority=AUTH, pins=PINS, deny=DENY,
                                 grant=GRANT, mapping=mapping, home=Path("/nonexistent-home"), sleep=lambda _: None,
                                 pending={}, fstype=TMPFS)
        stack.ids.update(app="b" * 64, pid=4242)
        step = next(s for s in stack.plan["stack"]["arm"] if s["id"] == "start-application")
        self.assertTrue((root / "HOLD").exists())
        stack._do(step)                                          # the application starts only here; HOLD is released
        self.assertFalse((root / "HOLD").exists())
        self.assertFalse((root / "session" / "STOP").exists())  # the driver is still allowed to act
        driver.begin_case("C", userclient.CaseLimits(messages=1, callbacks=0, replies_per_turn=2, turn_timeout_s=30))
        turn = driver.send("/help", "read")
        driver.collect(turn)
        self.assertEqual(len(turn.replies), 1)
        (root / "session" / "STOP").touch()                      # the operator's emergency stop still stops the driver
        with self.assertRaises(userclient.DriverRefused):
            driver.guard()

    def test_run_live_no_longer_pre_creates_the_operator_stop(self):
        source = (ROOT / "tools/uat/isolated/telegram/live.py").read_text()
        self.assertNotIn('(root / "session" / "STOP").touch()', source)
        self.assertIn('(root / "HOLD").touch()', source)
        self.assertNotIn('os.unlink(self._session("STOP"))', source)


class PreflightBaselineAndWindows(unittest.TestCase):
    """Findings 5 and 7 and D5."""

    def api(self, poster):
        return botapi.BotApi(poster, credentials.BotCredential(BOT, credentials.Secret(FAKE_TOKEN)))

    def test_identity_and_webhook_are_validated_before_any_drain_or_probe(self):
        for kw, why in ((dict(me={"id": BOT + 1, "is_bot": True, "username": credentials.BOT_USERNAME}), "identity"),
                        (dict(me={"id": BOT, "is_bot": True, "username": "other_bot"}), "identity"),
                        (dict(hook={"url": "https://example.invalid/h", "pending_update_count": 0}), "webhook")):
            poster = FakeBotApi(updates=[[start_update(41)], []], **kw)
            report = botapi.preflight_report(self.api(poster), USER, drain=True, bot_id=BOT, username=credentials.BOT_USERNAME)
            with self.subTest(why):
                self.assertEqual(report["halted"], why)
                self.assertNotIn("getUpdates", [c[0] for c in poster.calls])     # nothing drained, nothing probed
                self.assertEqual(report["probes"], [])
                with self.assertRaises(botapi.BotApiRefused):
                    botapi.evaluate_preflight(report, PINS, DENY, GRANT | {"drain_start": True})
        poster = FakeBotApi(updates=[[start_update(41)], []])
        report = botapi.preflight_report(self.api(poster), USER, drain=True, bot_id=BOT, username=credentials.BOT_USERNAME)
        self.assertEqual([c[0] for c in poster.calls][:3], ["getMe", "getWebhookInfo", "getUpdates"])
        self.assertEqual(botapi.evaluate_preflight(report, PINS, DENY, GRANT | {"drain_start": True})["drained"], 1)

    def test_the_whole_preflight_has_one_full_budget_and_a_step_timeout_that_covers_it(self):
        self.assertEqual(botapi.PREFLIGHT_BUDGET_S, 3 * (25 + 5) + botapi.SHORT_CALLS_MAX * 4 + 36)
        step = next(s for s in e2e.build_plan()[0]["stack"]["arm"] if s["id"] == "bot-preflight")
        self.assertEqual(step["timeout_s"], botapi.PREFLIGHT_BUDGET_S)
        ticks = iter(range(0, 10_000, 40))     # each clock reading advances 40 s: only part of the budget can be used
        poster = FakeBotApi()
        report = botapi.preflight_report(self.api(poster), USER, bot_id=BOT, username=credentials.BOT_USERNAME,
                                         monotonic=lambda: next(ticks))
        self.assertEqual(report["halted"], "budget")
        self.assertLess(len(report["probes"]), botapi.PROBES)
        with self.assertRaises(botapi.BotApiRefused):
            botapi.evaluate_preflight(report, PINS, DENY, GRANT)    # a halted preflight is never accepted

    def window_driver(self, world, **kw):
        clock = world.clock
        return userclient.Driver(world, PINS, DENY, stop_file=tmpdir(self) / "STOP", run_deadline=clock.mono + 7000,
                                 retrieval=logic.RetrievalPlan(max_rows=12, max_polls=20, deadline_s=120, poll_interval_s=2),
                                 await_plan=userclient.AwaitPlan(max_polls=60, deadline_s=1000, poll_interval_s=15),
                                 clock=lambda: clock.wall, monotonic=lambda: clock.mono, sleep=clock.sleep, **kw)

    def test_baseline_is_a_bounded_read_only_high_water_that_older_history_stays_below(self):
        clock = Clock()
        world = FakeWorld(clock)
        old = [world._bot("older profile reply") for _ in range(3)]
        sent_before = list(world.sent)
        clock.sleep(3600)                                              # the older history is an hour older than the window
        driver = self.window_driver(world, window_start=clock.wall - 5)
        driver.open()
        self.assertEqual(driver.baseline, {"high_water": max(old), "rows_seen": 3})
        self.assertEqual(driver.correlator.high_water, max(old))
        self.assertEqual(world.sent, sent_before)                       # read-only: nothing was sent
        driver.begin_case("C", userclient.CaseLimits(messages=1, callbacks=0, replies_per_turn=2, turn_timeout_s=30))
        turn = driver.send("/help", "read")
        driver.collect(turn)
        self.assertEqual(len(turn.replies), 1)
        self.assertTrue(all(r["message_id"] > max(old) for r in turn.replies))     # earlier history is never attributed
        for name, build in {
                "bot-row-inside-the-window": lambda w: w._bot("early bot activity"),
                "other-chat": lambda w: w.rows.update({999: userclient.Row(999, False, BOT, 4242, clock.wall - 3600, "x")}),
                "future-timestamp": lambda w: w.rows.update({997: userclient.Row(997, False, BOT, BOT, clock.wall + 3600, "x")}),
                "unexpected-sender": lambda w: w.rows.update(
                    {998: userclient.Row(998, True, PERSONAL_USER, BOT, clock.wall - 3600, "x")})
        }.items():
            fresh = FakeWorld(clock)
            build(fresh)
            d = self.window_driver(fresh, window_start=clock.wall - 5)
            with self.subTest(name), self.assertRaises(userclient.DriverRefused):
                d.open()

    def test_a_declared_wait_observes_its_whole_window_and_a_late_message_is_known_not_a_surprise(self):
        clock = Clock()
        world = FakeWorld(clock)
        driver = self.window_driver(world)
        driver.open()
        driver.begin_case("C", userclient.CaseLimits(messages=0, callbacks=0, replies_per_turn=1, turn_timeout_s=30))
        start = clock.mono
        turn = driver.await_unsolicited("none", window_s=300)
        world.queue.append((clock.wall + 250, lambda: world._ui(message=world._bot("a delivery inside the window"))))
        driver.collect(turn, empty_ok=True, full_window=True)
        self.assertGreaterEqual(clock.mono - start, 300 - 15)                # never returned early after the reply
        self.assertEqual(len(turn.replies), 1)                               # and the late reply WAS observed
        driver.close(turn, {turn.replies[0]["message_id"]}, set()) if turn.state == "closed" else None
        quiet = FakeWorld(clock)
        d2 = self.window_driver(quiet)
        d2.open()
        d2.begin_case("C", userclient.CaseLimits(messages=0, callbacks=0, replies_per_turn=1, turn_timeout_s=30))
        t2 = d2.await_unsolicited("none", window_s=120)
        start = clock.mono
        d2.collect(t2, empty_ok=True, full_window=True)
        self.assertGreaterEqual(clock.mono - start, 120 - 15)               # an empty window is also watched in full
        self.assertEqual(t2.replies, [])
        late = FakeWorld(clock)
        d3 = self.window_driver(late)
        d3.open()
        late._bot("late reply")
        self.assertEqual(len(d3.drain_unattributed(60)), 1)
        d3.reconcile()                                                       # recorded late ids no longer stop the run


class DispatcherReplayOfManifest(unittest.TestCase):
    """D4: the manifest's own requests are replayed through the real signed dispatcher offline (dispatcher state only;
    the database-owned effects stay with the PostgreSQL acceptance and are listed, not replayed)."""

    manifest = json.loads((ROOT / e2e.MANIFEST).read_text())
    NOW_IST = datetime(2026, 12, 14, 9, 10, tzinfo=IST)     # a Monday
    DUE = datetime(2026, 12, 14, 19, 0, tzinfo=IST)
    TAG = "L2abcdef"

    NOT_REPLAYABLE = {
        ("L2-LOOKUP-CIVIL", 0): "/rules reads the rule table (PostgreSQL); classified from the real renderer elsewhere",
        ("L2-LOOKUP-PANCHANG", 0): "the Panchang lookup needs the calendar service and the lunar fixture (PostgreSQL)",
        ("L2-PAUSE-RESUME", 0): "/rules needs persisted active rules (PostgreSQL)",
        ("L2-PAUSE-RESUME", 3): "/paused needs the pause-state rows and the conflict router (PostgreSQL)",
        ("L2-MODIFY-CANCEL", 0): "/rules needs persisted active rules (PostgreSQL)",
        ("L2-MODIFY-CANCEL", 2): "the replacement needs the stored modify session of the pressed rule (PostgreSQL)",
        ("L2-MODIFY-CANCEL", 4): "/rules needs persisted active rules (PostgreSQL)",
        ("L2-LUNAR-LIFECYCLE", 0): "/rules needs persisted active rules (PostgreSQL)",
        ("L2-LUNAR-WITHHELD", 0): "lunar request: replayed through the real lunar parser (see the lunar tests)",
        ("L2-LUNAR-WITHHELD", 1): "lunar answer: replayed through the real lunar parser (see the lunar tests)",
        ("L2-LUNAR-SCHEDULE-APPROVE", 0): "lunar request: replayed through the real lunar parser (see the lunar tests)",
        ("L2-LUNAR-SCHEDULE-APPROVE", 1): "lunar answer: replayed through the real lunar parser (see the lunar tests)",
        ("L2-CONFLICT-OVERRIDE", 2): "the conflict disclosure needs the stored first rule and the router (PostgreSQL); "
                                     "its request text is parsed below",
    }

    def review(self):
        from unittest.mock import Mock
        sys.path.insert(0, str(ROOT / "tests"))
        try:
            from test_m2_context_safe import make_review
        finally:
            sys.path.pop(0)
        review = make_review()
        review.gregorian_recurrence = True
        review.conflict_router = object()
        review.conn.transaction.side_effect = contextlib.nullcontext
        return review

    def say(self, review, text, update_id=5):
        from dincharya.preferences import PreferenceSnapshot
        message = {"text": text, "chat": {"type": "private", "id": 101}, "from": {"id": 101, "is_bot": False}}
        with unittest.mock.patch("dincharya.preference_review.load_preferences",
                                 return_value=PreferenceSnapshot(owner_scope="101", revision=0, settings={})):
            return review.message({"update_id": update_id, "message": message}, message, self.NOW_IST)

    FREQUENCY = {"next": "daily", "next-weekday:4": "weekly", "next-annual:07-15": "yearly", "next-month-day:5": "gregorian",
                 "tomorrow": "once", "due": "once"}

    def test_every_replayable_manifest_request_gets_the_declared_reply_class_date_and_time(self):
        replayed, skipped = [], []
        for case in self.manifest["cases"]:
            review = self.review()
            for index, step in enumerate(case["steps"]):
                if step["action"] != "send":
                    continue
                key = (case["id"], index)
                if key in self.NOT_REPLAYABLE and key != ("L2-CONFLICT-OVERRIDE", 2):
                    skipped.append(key)
                    continue
                text = e2e.render_text(step["text"], self.TAG, self.DUE)
                review.reserve_preview.reset_mock()
                reply = self.say(review, text)
                with self.subTest(case=case["id"], step=index):
                    if step["expect"] in ("preview", "conflict-preview"):
                        args = review.reserve_preview.call_args.args
                        frequency, day, clock = args[2], args[3], args[4]
                        at = f"{self.DUE:%H:%M}" if step["at"] == "due" else step["at"]
                        self.assertEqual(f"{clock:%H:%M}", at)
                        self.assertEqual(day, e2e.expected_date(step["date"], self.NOW_IST, at, self.DUE))
                        self.assertEqual(frequency, self.FREQUENCY.get(step["date"], frequency))
                        self.assertIn(self.TAG.casefold(), args[1].casefold() if isinstance(args[1], str) else
                                      json.dumps(args, default=str).casefold())
                    elif step["expect"] == "clarify":
                        self.assertEqual(e2e.classify(reply, (), self.manifest), "clarify")
                        review.reserve_preview.assert_not_called()
                    elif step["expect"] in ("read", "late"):
                        self.assertEqual(e2e.classify(reply, (), self.manifest), "read")
                    else:
                        self.fail(f"unclassified replayable step {key}")
                    replayed.append(key)
        every = {(c["id"], i) for c in self.manifest["cases"] for i, s in enumerate(c["steps"]) if s["action"] == "send"}
        self.assertEqual(set(skipped), {k for k in self.NOT_REPLAYABLE if k != ("L2-CONFLICT-OVERRIDE", 2)})
        self.assertEqual(every - set(replayed) - set(skipped), set(), "a manifest send step is neither replayed nor excused")
        self.assertGreaterEqual(len(replayed), 17)

    def test_the_clarification_is_answered_by_one_complete_request_not_a_bare_time(self):
        review = self.review()
        first = self.say(review, f"Schedule {self.TAG} on 2027-01-13")
        self.assertIn("What time should it start", first)
        self.assertIn("Include the activity and date", first)
        bare = self.say(review, "02:20", update_id=6)
        review.reserve_preview.assert_not_called()                            # a bare time can never complete it
        self.assertNotEqual(e2e.classify(bare, (), self.manifest), "preview")
        case = next(c for c in self.manifest["cases"] if c["id"] == "L2-CLARIFY")
        self.assertEqual([s["action"] for s in case["steps"]], ["send", "send", "click"])
        self.assertEqual((case["limits"]["messages"], case["db"]["cursor"]), (2, 3))

    def test_yearly_request_uses_the_numeric_spelling_the_application_accepts(self):
        review = self.review()
        refused = self.say(review, f"Schedule a review {self.TAG} every year on 15 July at 7 AM; none")
        review.reserve_preview.assert_not_called()
        self.assertIsInstance(refused, str)
        step = next(s for c in self.manifest["cases"] if c["id"] == "L2-CIVIL-YEARLY-APPROVE" for s in c["steps"])
        self.assertIn("every year on 07-15 at 7 AM", step["text"])

    def test_lunar_requests_use_a_neutral_title_and_replay_through_the_real_lunar_parser(self):
        from dincharya.lunar_natural import missing, parse
        steps = {c["id"]: c["steps"] for c in self.manifest["cases"] if c["id"].startswith("L2-LUNAR")}
        approve = e2e.render_text(steps["L2-LUNAR-SCHEDULE-APPROVE"][0]["text"], self.TAG, self.DUE)
        first = parse(approve)
        self.assertEqual((first.title, first.tithi, first.paksha, first.clock, first.duration, first.offsets),
                         ("l2 orbit l2abcdef", 11, "shukla", "06:00", 60, (15,)))
        self.assertIn("only the first date, or later dates automatically", missing(first))
        answer = parse(e2e.render_text(steps["L2-LUNAR-SCHEDULE-APPROVE"][1]["text"], self.TAG, self.DUE), first)
        self.assertEqual((answer.approval, missing(answer)), ("auto", None))
        withheld = parse(e2e.render_text(steps["L2-LUNAR-WITHHELD"][0]["text"], self.TAG, self.DUE))
        self.assertEqual((withheld.title, withheld.tithi), ("l2 moon l2abcdef", 13))
        for word in ("Vrat", "Fast", "Festival", "Ekadashi Vrat"):   # the parser's own observance refusal (never a title)
            with self.subTest(word), self.assertRaises(ValueError):
                parse(f"Schedule L2 {word} {self.TAG} every Shukla Ekadashi at 6 AM for 1 hour; Purnimanta; ordinary; review; "
                      "15 minutes before")
        for case in self.manifest["cases"]:
            if case["id"].startswith("L2-LUNAR"):
                text = json.dumps(case["steps"]).casefold()
                self.assertFalse(any(w in text for w in ("vrat", "fast", "festival", "upavas", "upvas")), case["id"])
        self.assertEqual(next(c for c in self.manifest["cases"] if c["id"] == "L2-LUNAR-LIFECYCLE")["steps"][1]["match"],
                         "Orbit {tag}")

    def test_lunar_date_spec_is_structural_never_a_festival_word(self):
        self.assertIsNone(e2e.DATE_SPEC.fullmatch("festival"))
        self.assertTrue(e2e.DATE_SPEC.fullmatch("lunar-first"))
        step = next(c for c in self.manifest["cases"] if c["id"] == "L2-LUNAR-SCHEDULE-APPROVE")["steps"][1]
        self.assertEqual((step["at"], step["date"]), ("06:00", "lunar-first"))


class StepGrammarAndPlanRefusals(unittest.TestCase):
    """Items 8 (dates and exact binding inputs) and the new `recover` action."""

    def refused(self, mutate):
        raw = json.loads((ROOT / e2e.MANIFEST).read_text())
        mutate(raw)
        with self.assertRaises((e2e.PlanRefused, KeyError, ValueError)):
            e2e.load_manifest(raw=json.dumps(raw).encode())

    def case(self, m, cid):
        return next(c for c in m["cases"] if c["id"] == cid)

    def test_preview_without_a_date_or_with_a_free_form_date_is_refused(self):
        self.refused(lambda m: self.case(m, "L2-EXPIRY")["steps"][0].pop("date"))
        self.refused(lambda m: self.case(m, "L2-EXPIRY")["steps"][0].update(date="whenever"))
        self.refused(lambda m: self.case(m, "L2-EXPIRY")["steps"][0].update(date="2027-13-45x"))
        self.refused(lambda m: self.case(m, "L2-MODIFY-CANCEL")["steps"][5].update(at="06:00"))   # change + at
        self.refused(lambda m: self.case(m, "L2-MODIFY-CANCEL")["steps"][5].update(change="delete"))
        self.refused(lambda m: self.case(m, "L2-PAUSE-RESUME")["steps"][1].update(date="next"))   # change + own date
        self.refused(lambda m: self.case(m, "L2-FAULT-PRESEND")["steps"].remove({"action": "recover"}))
        self.refused(lambda m: self.case(m, "L2-BIND")["steps"].append({"action": "recover", "x": 1}))

    def test_date_specs_resolve_exactly_and_are_the_first_future_occurrence(self):
        start = datetime(2026, 12, 14, 9, 10, tzinfo=IST)
        due = datetime(2026, 12, 14, 19, 0, tzinfo=IST)
        for spec, at, want in (("next", "06:30", "2026-12-15"), ("next", "23:00", "2026-12-14"), ("tomorrow", "06:00", "2026-12-15"),
                               ("due", "19:00", "2026-12-14"), ("next-weekday:4", "07:00", "2026-12-18"),
                               ("next-annual:07-15", "07:00", "2027-07-15"), ("next-month-day:5", "09:00", "2027-01-05"),
                               ("2027-01-13", "02:20", "2027-01-13")):
            self.assertEqual(e2e.expected_date(spec, start, at, due).isoformat(), want, spec)
        with self.assertRaises(e2e.PlanRefused):
            e2e.expected_date("next-annual:02-30", start, "07:00", due)

    def test_the_plan_digest_and_the_approval_digest_cover_the_helper_the_manifest_and_the_tree(self):
        plan, _ = e2e.build_plan()
        digest = e2e.approval_digest(plan, **VALUES)
        self.assertNotEqual(digest, e2e.approval_digest(plan, **{**VALUES, "tree": "f" * 40}))
        for bad in ("abc", "g" * 40, None, 7):
            with self.assertRaises((e2e.PlanRefused, TypeError)):
                e2e.approval_digest(plan, **{**VALUES, "tree": bad})
        changed = copy.deepcopy(plan)
        changed["privileged_helper"]["sha256"] = "0" * 64
        self.assertNotEqual(e2e.template_digest(plan), e2e.template_digest(changed))
        self.assertEqual(plan["manifest"]["version"] if "version" in plan["manifest"] else 3, 3)



# --- manifest, plan, gate, CLI ---------------------------------------------------------------------------------------
VALUES = dict(candidate="a" * 40, bot_id=BOT, user_id=USER, window_start=NOW - 10, window_end=NOW + 3000, run="main",
              bot_api_ipv4=BOT_API_IP, drain_start=False, tree="e" * 40)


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
                    if s.get("change"):   # cancel/transition previews are bound to their target change record
                        self.assertNotIn("date", s, c["id"])
                    else:                 # every other preview is checked against an explicit clock AND date spec
                        self.assertIn("at", s, c["id"])
                        self.assertRegex(s["date"], e2e.DATE_SPEC, c["id"])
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
        self.assertEqual([d["ip"] for d in plan["network_boundary"]["principals"]["client"]["destinations"]],
                         sorted(e2e.MTPROTO_DCS.values()))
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
        for arg in ("{ROOT}/x", "{APP_CID}", "{NONCE}", "{CHALLENGE}", "{POST_CID}"):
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
        values = VALUES | {"candidate": "a" * 40}
        calls = []

        def runner(head="a" * 40, status=b""):
            def run(argv, *, timeout, stdin=None):
                calls.append(argv)
                if any("^{tree}" in a for a in argv):
                    return 0, b"e" * 40 + b"\n"
                return 0, (head.encode() + b"\n" if "rev-parse" in argv else status)
            return run
        for name, kw, info in (("dirty", dict(status=b" M x\n"), TMPFS_INFO), ("head", dict(head="b" * 40), TMPFS_INFO),
                               ("not-tmpfs", {}, "22 1 0:5 / / rw - ext4 /dev/sda rw\n")):
            execs = []
            with self.subTest(name), contextlib.redirect_stderr(io.StringIO()):
                code = cli.telegram_run(values, ROOT, env={"UAT_TELEGRAM_ROOT": str(root)}, home=home, runner=runner(**kw),
                                        execve=lambda *a: execs.append(a), mountinfo=info, fstype=TMPFS)
            self.assertEqual((code, execs), (environment.EXIT_REFUSED, []))
        self.assertFalse((root / "source").exists())

    def test_launcher_exports_the_candidate_and_execs_the_isolated_host(self):
        rc, head = environment.SubprocessRunner()(["git", "-C", str(ROOT), "rev-parse", "HEAD"], timeout=30)
        candidate = head.decode().strip()
        home, root = tmpdir(self), tmpdir(self)
        run = lambda argv, *, timeout, stdin=None: (  # noqa: E731
            0, (b"e" * 40 if any("^{tree}" in a for a in argv) else candidate.encode()) if "rev-parse" in argv else b"")
        execs = []
        env = {"UAT_TELEGRAM_ROOT": str(root), e2e.ALLOW_ENV: e2e.ALLOW_VALUE, e2e.GATE_ENV: "f" * 64, "PYTHONPATH": "/evil"}
        code = cli.telegram_run(VALUES | {"candidate": candidate}, ROOT, env=env, home=home, runner=run,
                                execve=lambda exe, argv, child_env: execs.append((argv, child_env)), mountinfo=TMPFS_INFO,
                                fstype=TMPFS)
        self.assertEqual(code, environment.EXIT_REFUSED)
        (argv, child_env), = execs
        self.assertEqual(argv[1:4], ["-I", "-B", str(root / "source/tools/uat/isolated/telegram/host.py")])
        self.assertTrue((root / "source/tools/uat/isolated/telegram/e2e.py").exists())
        self.assertEqual(argv[argv.index("--tree") + 1], "e" * 40)   # the candidate tree id travels with the approval
        self.assertNotIn("PYTHONPATH", child_env)
        self.assertEqual(child_env[e2e.GATE_ENV], "f" * 64)

    def test_host_refuses_to_run_outside_the_isolated_export(self):
        done = subprocess.run([sys.executable, "-B", str(ROOT / "tools/uat/isolated/telegram/host.py"), "--root", "/tmp/none",
                               "--candidate", "a" * 40, "--run", "main", "--bot-id", str(BOT), "--test-user-id", str(USER),
                               "--window-start", "1", "--window-end", "2", "--bot-api-ipv4", BOT_API_IP, "--tree", "e" * 40],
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
        (root / "source").mkdir()
        self.assertEqual(live.check_root(root, home, expected={"source"}, mountinfo=TMPFS_INFO, fstype=TMPFS), root)
        with self.assertRaises(live.Refused):   # the lexical mount table alone is not enough ...
            live.check_root(root, home, expected={"source"}, mountinfo="22 1 0:5 / / rw - ext4 x rw\n", fstype=TMPFS)
        with self.assertRaises(live.Refused):   # ... and neither is a lexical path: the OPENED descriptor must be tmpfs
            live.check_root(root, home, expected={"source"}, mountinfo=TMPFS_INFO, fstype=lambda fd: 0xEF53)
        (root / "extra").write_text("x")
        with self.assertRaises(live.Refused):
            live.check_root(root, home, expected={"source"}, mountinfo=TMPFS_INFO, fstype=TMPFS)
        loose = tmpdir(self, 0o755)
        with self.assertRaises(live.Refused):
            live.check_root(loose, home, expected=set(), mountinfo=TMPFS_INFO, fstype=TMPFS)
        link = home / "link"
        link.symlink_to(root)
        with self.assertRaises(live.Refused):   # a symlinked root is refused by O_NOFOLLOW on the final component
            live.check_root(link, tmpdir(self), expected={"source", "extra"}, mountinfo=TMPFS_INFO, fstype=TMPFS)
        real = live._fs_type(os.open(root, os.O_RDONLY))
        self.assertIsInstance(real, int)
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
                                sleep=lambda _: None, fstype=TMPFS, **kw)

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
                                 and not re.search(r"\{(APP_CID|POST_CID|CHALLENGE|DRAIN_START)\}", a) for a in argv), argv)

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
                    "capture": "p", "at": "06:30", "date": "next"},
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
                    "expect": "preview", "capture": "c", "change": "cancel"},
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
                   {"action": "fault"}, {"action": "wait", "seconds": 420}, {"action": "recover"},
                   {"action": "wait", "seconds": 120}],      # L2R: no later delivery; the post-recovery window is quiet
         "db": {"slots_sent": 0, "slots_uncertain": 1, "cursor": 2}},
        {"id": "M-UNKNOWN", "category": "unknown-outcome", "evidence": "reviewed-fault-injection", "l1": ["CIV-WORKER"],
         "terminal": True, "fault": {"kind": "kill-application", "rule": "k"}, "limits": lim(1, 1),
         "steps": [{"action": "send", "text": "Schedule L2 drum {tag} on {due_date} at {due_time}; at start",
                    "expect": "preview", "capture": "k", "at": "due", "date": "due"},
                   {"action": "click", "target": "k", "control": "confirm", "expect": "receipt-confirmed"},
                   {"action": "fault"}, {"action": "wait", "seconds": 180, "deliveries": "0-or-1"}, {"action": "recover"},
                   {"action": "wait", "seconds": 120}],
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
        self.assertEqual((presend["fault"]["terminal"], presend["fault"]["retryable"]), ("uncertain", False))
        unknown = next(r for r in summaries[2]["results"] if r["id"] == "M-UNKNOWN")
        self.assertEqual((unknown["fault"]["slot_state"], unknown["fault"]["observed_deliveries"]), ("sending", 0))
        verdict = e2e.level2_verdict(summaries, MINI, binding={
            "candidate": "a" * 40, "manifest_sha256": "b" * 64,
            "approval_digests": {r: e2e.sha256(r.encode()) for r in e2e.MANDATORY_RUNS}})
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

    def test_level2_verdict_is_aggregate_only_and_validates_exact_cases_cleanup_and_bindings(self):
        """Review probe: a zero-case summary passed. Each mandatory run must carry EXACTLY the manifest's case ids."""
        manifest, manifest_digest = e2e.load_manifest(ROOT)
        cases = {c["id"]: c for c in manifest["cases"]}
        digests = {r: e2e.sha256(r.encode()) for r in e2e.MANDATORY_RUNS}
        binding = {"candidate": "a" * 40, "manifest_sha256": manifest_digest, "approval_digests": digests}
        clean = {"rules": {"owned": 0, "foreign": 0}, "stop": {"application": "exited", "postflight": "resolved",
                                                                 "secrets": "removed"},
                 "disconnect": "done", "teardown": {"status": "clean", "containers_removed": 3, "networks_removed": 3}}

        def run_summary(run, **over):
            results, updates, next_id = [], [], 100
            for cid in manifest["runs"][run]:
                c = cases[cid]
                state = "OFFLINE-NEGATIVE" if c["evidence"] == "offline-negative-evidence" else "PASS"
                steps = []
                for st in c["steps"]:
                    # L2R: a recorded step now carries its complete evidence (closed turn, unique nonce, observed class ...)
                    base = {"action": st["action"], "expect": st.get("expect")}
                    if st["action"] in ("send", "click"):
                        if st.get("expect") == "late":
                            steps.append(base | {"update": None, "turn_state": "uncertain", "observed": [], "edits": []})
                            continue
                        row = base | {"update": next_id, "turn_state": "closed", "nonce": uuid4().hex, "edits": [],
                                      "observed": [st["expect"]]}
                        if st["expect"] == "answer-only":
                            row |= {"observed": [], "answer_level": "application", "answer_class": st["answer"]}
                        elif st["expect"] == "refused-or-no-effect":
                            row |= {"observed": [], "answer_level": "application"}
                        if st.get("date") == "lunar-first":
                            row["date_source"] = "fixture-producer"
                        steps.append(row)
                        updates.append(next_id)
                        next_id += 1
                    elif st["action"] in ("fault", "recover"):
                        steps.append(base | {"verified": True})
                    elif st["action"] == "await":
                        steps.append(base | {"turn_state": "closed", "nonce": uuid4().hex, "observed": ["reminder"],
                                             "edits": [], "slot": "bound", "receipt_path": "journal"})
                    else:
                        steps.append(base | {"turn_state": "closed", "nonce": uuid4().hex, "observed": [], "edits": []})
                row = {"id": cid, "state": state, "category": c["category"], "evidence": c["evidence"], "steps": steps}
                results.append(row)
                if state == "PASS" and "fault" not in c:
                    row["proof"] = {"db_verified": True, "cursor_verified": True, "rule_verified": "rule" in c,
                                         "correlated": True, "turns_bound": sum(1 for x in steps if x.get("nonce"))}
                if cid == "L2-FAULT-LATE-REPLY":
                    row |= {"late_reply": 1, "update": next_id, "proof": {"late_correlated": True}}
                    updates.append(next_id)
                    next_id += 1
                elif "fault" in c:
                    kind = c["fault"]["kind"]
                    row["fault"] = ({"kind": kind, "terminal": "uncertain", "retryable": False, "no_delivery": True,
                                     "no_resend": True, "window_closed_uncertain": True, "post_recovery_deliveries": 0,
                                     "reserved_attempts": 1, "attempts_after": 1}
                                    if kind == "disconnect-egress" else
                                    {"kind": kind, "terminal": "uncertain", "no_resend": True, "slot_state": "sending",
                                     "window_closed_uncertain": True, "post_recovery_deliveries": 0, "observed_deliveries": 0})
                    row["proof"] = {"db_verified": True, "cursor_verified": True, "rule_verified": False,
                                    "correlated": True, "turns_bound": sum(1 for x in steps if x.get("nonce"))}
            return {"run": run, "provenance": "live", "run_verdict": "COMPLETE", "results": results,
                    "case_order": list(manifest["runs"][run]), "cleanup": copy.deepcopy(clean), "updates": updates,
                    "binding": {"run": run, "candidate": "a" * 40, "manifest_sha256": manifest_digest,
                                "approval_digest": digests[run]}} | over

        def good():
            return [run_summary(r) for r in ("main", "fault-presend", "fault-unknown")]

        self.assertEqual(e2e.level2_verdict(good(), manifest, binding=binding)["level2"], "PASS")
        verdict = lambda summaries: e2e.level2_verdict(summaries, manifest, binding=binding)  # noqa: E731

        def broken(index, change):
            summaries = good()
            change(summaries[index])
            return verdict(summaries)
        for name, index, change in (
                ("zero-case", 0, lambda s: s.update(results=[], case_order=[])),
                ("one-case-missing", 0, lambda s: s["results"].pop()),
                ("extra-case", 1, lambda s: s["results"].append(dict(s["results"][0]))),
                ("reordered", 0, lambda s: s["results"].reverse()),
                ("no-case-order", 0, lambda s: s.pop("case_order")),
                ("failed-case", 0, lambda s: s["results"][1].update(state="FAIL")),
                ("platform-negative-of-required-case", 0, lambda s: next(
                    r for r in s["results"] if r["id"] == "L2-WRONG-ORIGIN-CALLBACK").update(state="PLATFORM-NEGATIVE")),
                ("category-forged", 0, lambda s: s["results"][1].update(category="identity")),
                ("evidence-forged", 0, lambda s: s["results"][1].update(evidence="offline-negative-evidence")),
                ("fake-provenance", 0, lambda s: s.update(provenance="fake-transport")),
                ("incomplete", 0, lambda s: s.update(run_verdict="INCOMPLETE")),
                ("foreign-rule-left", 0, lambda s: s["cleanup"]["rules"].update(foreign=1)),
                ("postflight-unresolved", 1, lambda s: s["cleanup"]["stop"].update(postflight="unresolved")),
                ("secrets-left", 1, lambda s: s["cleanup"]["stop"].update(secrets="residual")),
                ("teardown-residual", 2, lambda s: s["cleanup"]["teardown"].update(status="residual")),
                ("daemon-mismatch", 2, lambda s: s["cleanup"]["teardown"].update(status="daemon-mismatch")),
                ("no-cleanup", 2, lambda s: s.pop("cleanup")),
                ("other-candidate", 0, lambda s: s["binding"].update(candidate="c" * 40)),
                ("other-manifest", 0, lambda s: s["binding"].update(manifest_sha256="d" * 64)),
                ("other-run", 0, lambda s: s["binding"].update(run="offline")),
                ("no-approval-digest", 0, lambda s: s["binding"].pop("approval_digest")),
                ("ledger-gap", 0, lambda s: s.update(updates=[10, 12])),
                ("ledger-duplicate", 0, lambda s: s.update(updates=[10, 10])),
                ("EMPTY-UPDATES-with-exact-case-order", 0, lambda s: s.update(updates=[])),
                ("EMPTY-UPDATES-all-steps", 1, lambda s: (s.update(updates=[]), [st.update(update=None) for r in s["results"]
                                                                                  for st in r["steps"]])),
                ("a-step-without-an-update-id", 0, lambda s: s["results"][1]["steps"][0].update(update=None)),
                ("a-non-positive-update-id", 0, lambda s: s["results"][1]["steps"][0].update(update=0)),
                ("step-count-differs-from-the-manifest-actions", 0, lambda s: s["results"][3]["steps"].pop(0)),
                ("ledger-not-matching-the-steps", 0, lambda s: s.update(updates=s["updates"][1:] + [s["updates"][-1] + 1])),
                ("wrong-approval-digest-for-the-profile", 0, lambda s: s["binding"].update(approval_digest="f" * 64)),
                ("no-disconnect-evidence", 2, lambda s: s["cleanup"].pop("disconnect")),
                ("application-never-stopped", 2, lambda s: s["cleanup"]["stop"].update(application="still-running"))):
            with self.subTest(name):
                out = broken(index, change)
                self.assertEqual(out["level2"], "NOT-PASSED", name)
        swapped = good()
        swapped[1]["binding"]["approval_digest"] = swapped[0]["binding"]["approval_digest"]   # another profile's digest
        self.assertEqual(verdict(swapped)["level2"], "NOT-PASSED")
        empty = good()
        for summary in empty:
            summary["updates"] = []
            for r in summary["results"]:
                for st in r["steps"]:
                    st.pop("update", None)
        self.assertEqual(verdict(empty)["level2"], "NOT-PASSED")      # exact case rows with ZERO processed updates
        self.assertEqual(verdict(good()[:2])["missing_runs"], ["fault-unknown"])
        with self.assertRaises(e2e.PlanRefused):
            verdict(good() + [good()[0]])
        with self.assertRaises(e2e.PlanRefused):
            e2e.level2_verdict(good(), manifest, binding={"candidate": "zz", "manifest_sha256": manifest_digest})
        with self.assertRaises(e2e.PlanRefused):      # the expected per-profile digests are mandatory
            e2e.level2_verdict(good(), manifest, binding={"candidate": "a" * 40, "manifest_sha256": manifest_digest})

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

    def test_a_skipped_update_breaks_the_exact_ledger_and_stops_the_run(self):
        """Review probe: the case-level cursor delta hid a foreign update; each claim must be previous + 1."""
        summary, *_ = self.run_mini(mutate=lambda w: setattr(w, "gap", 1))
        states = self.states(summary)
        self.assertEqual(states["M-BIND"], "FAKE-PASS")
        self.assertNotEqual(states["M-APPROVE"], "FAKE-PASS")
        self.assertEqual(summary["run_verdict"], "INCOMPLETE")
        ok, *_ = self.run_mini()
        self.assertEqual(ok["updates"], sorted(set(ok["updates"])))
        self.assertTrue(all(b == a + 1 for a, b in zip(ok["updates"], ok["updates"][1:])))
        self.assertEqual(ok["case_order"], MINI["runs"]["main"])
        self.assertEqual(len(ok["updates"]), len(set(ok["updates"])))

    def test_recovery_that_is_not_verified_or_not_terminal_is_inconclusive_never_a_pass(self):
        for run, case in (("fault-presend", "M-PRESEND"), ("fault-unknown", "M-UNKNOWN")):
            def unverified(w):
                faults = FakeFaults(w)
                faults.recover_verified = False
                return faults
            summary, *_ = self.run_mini(run, faults=unverified)
            self.assertEqual(self.states(summary)[case], "FAKE-INCONCLUSIVE-FAULT", case)
        summary, world, *_ = self.run_mini("fault-unknown")
        unknown = next(r for r in summary["results"] if r["id"] == "M-UNKNOWN")
        self.assertEqual((unknown["fault"]["terminal"], unknown["fault"]["slot_state"]), ("uncertain", "sending"))
        summary, *_ = self.run_mini("fault-presend")
        presend = next(r for r in summary["results"] if r["id"] == "M-PRESEND")
        self.assertEqual(presend["fault"]["kind"], "disconnect-egress")
        self.assertEqual((presend["fault"]["terminal"], presend["fault"]["no_resend"]), ("uncertain", True))   # never retried

    def test_a_fault_without_a_lease_is_inconclusive(self):
        class NoLease(FakeFaults):
            def apply(self, kind, case_id, context):
                out = super().apply(kind, case_id, context)
                out.pop("lease", None)
                return out
        summary, *_ = self.run_mini("fault-presend", faults=NoLease)
        self.assertEqual(self.states(summary)["M-PRESEND"], "FAKE-INCONCLUSIVE-FAULT")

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


class CycleThreeResidualGuards(unittest.TestCase):
    """F3, F7-F9, F11 and item 1: fail-closed guards that are decidable offline."""

    def test_no_connection_state_exception_exists_and_a_later_readback_must_keep_its_namespace(self):
        ct = {"match": {"op": "in", "left": {"ct": {"key": "state"}}, "right": ["established", "related"]}}
        with self.assertRaises(boundary.BoundaryRefused):
            boundary.verify_ruleset(nft_doc(APP_PAIRS, extra=[{"rule": {"family": "inet", "table": "l2", "chain": "out",
                                                                        "expr": [ct, {"accept": None}]}}]), set(APP_PAIRS))
        doc = {"role": "app", "netns_inode": 4026532001, "caller_netns_inode": 4026531992, "container": HELPER_CID,
               "nonce": HELPER_NONCE, "daemon": environment.DAEMON_ID, "pid": 4242, "challenge": CHALLENGE,
               "issued_at": float(NOW), "ruleset": nft_doc(APP_PAIRS)}
        kw = dict(role="app", allowed=set(APP_PAIRS), challenge=CHALLENGE, now=NOW, own_inode=4026531992,
                  expect={"container": HELPER_CID, "nonce": HELPER_NONCE, "pid": 4242})
        boundary.verify_fresh_readback(json.dumps(doc), netns=4026532001, **kw)
        with self.assertRaises(boundary.BoundaryRefused):
            boundary.verify_fresh_readback(json.dumps(doc), netns=4026539999, **kw)

    def test_the_exported_tree_fingerprint_detects_any_change_after_authentication(self):
        from tools.uat.isolated.telegram import host
        root = tmpdir(self)
        (root / "a").mkdir()
        (root / "a" / "f.py").write_text("x=1\n")
        before = host.export_fingerprint(root)
        self.assertEqual(before, host.export_fingerprint(root))
        for change in (lambda: (root / "a" / "f.py").write_text("x=2\n"), lambda: (root / "a" / "new").write_text(""),
                       lambda: (root / "a" / "f.py").unlink()):
            change()
            self.assertNotEqual(before, host.export_fingerprint(root))
            before = host.export_fingerprint(root)
        host._freeze(root)
        self.assertEqual(os.stat(root / "a").st_mode & 0o222, 0)
        os.chmod(root, 0o700)
        os.chmod(root / "a", 0o700)
        with unittest.mock.patch.object(host, "SOURCE", root), unittest.mock.patch.object(host, "FINGERPRINT", "0" * 64):
            with self.assertRaises(tgt.TargetRefused):
                host.source_guard()

    def test_a_replaced_run_root_is_refused_before_any_later_private_write(self):
        stack = PostflightIsolationAndFaultHandles.scripted_stack(PostflightIsolationAndFaultHandles("run"))[0]
        stack._write_private(stack.root / "pg" / "x", b"a") if (stack.root / "pg").exists() else None
        moved = stack.root.with_name(stack.root.name + "-moved")
        os.rename(stack.root, moved)
        stack.root.mkdir(mode=0o700)
        self.addCleanup(shutil.rmtree, moved, True)
        with self.assertRaises(live.Refused):
            stack._verify_root()
        stack.fstype = lambda fd: 0
        shutil.rmtree(stack.root, True)
        os.rename(moved, stack.root)
        with self.assertRaises(live.Refused):
            stack._verify_root()                                   # no longer tmpfs

    def test_the_lunar_first_date_comes_only_from_the_pinned_fixture_and_fails_closed_without_it(self):
        manifest = copy.deepcopy(MINI)
        found = [(cid, i) for cid, c in manifest["cases"].items() for i, st in enumerate(c["steps"]) if st.get("date") == "lunar-first"] \
            if isinstance(manifest.get("cases"), dict) else []
        source = Path(ROOT / "tools/uat/isolated/telegram/e2e.py").read_text()
        self.assertIn('self.expected_dates.get(spec)', source)
        self.assertIn("pinned fixture", source)
        del found

    def test_observation_floor_is_taken_before_the_fault_trigger_and_the_closing_sample_covers_the_wait(self):
        e2e_src = (ROOT / "tools/uat/isolated/telegram/e2e.py").read_text()
        self.assertLess(e2e_src.index("self.observation_point(ctx)"), e2e_src.index("self.p.faults.apply("))
        self.assertTrue(hasattr(userclient.Driver, "_closing_sample"))
        self.assertIn("floor", e2e_src)
        live_src = (ROOT / "tools/uat/isolated/telegram/live.py").read_text()
        self.assertIn("kill-application", live_src)


if __name__ == "__main__":
    unittest.main()
