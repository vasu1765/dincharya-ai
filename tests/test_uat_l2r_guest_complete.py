"""L2R-GUEST-COMPLETE-02: offline tests for the Bot API forwarder, the privileged guest guard and the new typed commands.

Fakes and temporary directories only (socketpair for SO_PEERCRED). No network, systemd, PostgreSQL, QEMU, Docker or Telegram
is executed, no real TLS handshake is made, and nothing here is Level 2 evidence.
"""
import errno
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
import unittest

from tests import socket_support
from tests import test_uat_l2r_guest_adapters as ga
from tools.uat.isolated.telegram import agent_client, l2r_protocol as proto
from tools.uat.isolated.telegram.l2r_protocol import ChannelValidator, ProtocolError
from tools.uat.isolated.vm import (Refused, botapi_forwarder as fw, guest_adapters, guest_guard, guest_main, guest_native,
                                   guest_witness, provision, supervisor)
from tools.uat.isolated.vm.app_agent import AppAgent

REPO = Path(__file__).resolve().parents[1]
TOKEN_VALUE = "1234567890" + ":" + "Q" * 35          # a token-SHAPED test value assembled at runtime


def good_head(method="sendMessage", *, length=None, extra=b"", host=b"api.telegram.org", verb=b"POST"):
    line = b"%s /bot%s/%s HTTP/1.1\r\n" % (verb, TOKEN_VALUE.encode(), method.encode())
    head = line + b"Host: " + host + b"\r\nContent-Type: application/json\r\n"
    if length is not None:
        head += b"Content-Length: %d\r\n" % length
    return head + extra


def request_bytes(method="sendMessage", body=None):
    body = json.dumps({"chat_id": 55, "text": "hello world"}).encode() if body is None else body
    return good_head(method, length=len(body)) + b"\r\n" + body


def http_reply(status, payload, *, extra=b""):
    body = json.dumps(payload).encode()
    return b"HTTP/1.1 %d X\r\nContent-Length: %d\r\n%s\r\n" % (status, len(body), extra) + body


OK_SEND = {"ok": True, "result": {"message_id": 9, "date": 1_700_000_000, "chat": {"id": 55}}}


class FakeConn:
    """A TLS-socket stand-in: replays request bytes, records what is sent back."""

    def __init__(self, data, *, gone_after=None):
        self.data, self.sent, self.gone_after, self.peeks = bytearray(data), bytearray(), gone_after, 0

    def settimeout(self, _):
        pass

    def recv(self, size, flags=0):
        if flags & socket.MSG_PEEK:
            self.peeks += 1
            return b"" if self.gone_after is not None and self.peeks > self.gone_after else b"x"
        chunk, self.data = bytes(self.data[:size]), self.data[size:]
        return chunk

    def sendall(self, data):
        self.sent += data

    def fileno(self):
        raise ValueError("not selectable")

    def close(self):
        pass


class FakeUpstream(FakeConn):
    def __init__(self, reply, log):
        super().__init__(reply)
        self.log = log

    def sendall(self, data):
        self.log.append(("upstream", bytes(data)))
        super().sendall(data)


class FakeBridge:
    def __init__(self, hold=False, release_after=2):
        self.log, self.hold, self.polls, self.release_after = [], hold, 0, release_after

    def request(self, method, chat_id, text):
        self.log.append(("request", method, chat_id, text))

    def response(self, message_id, date, at):
        self.log.append(("response", message_id, date, at))
        return self.hold

    def released(self):
        self.polls += 1
        return self.polls >= self.release_after

    def abort(self):
        self.log.append(("abort",))

    def update(self, fact):
        self.log.append(("update", fact["update_id"]))


class Forwarding(unittest.TestCase):
    def forwarder(self, reply, *, hold=False, bridge=None, **kw):
        self.bridge = bridge or FakeBridge(hold=hold)
        self.log = self.bridge.log
        self.upstream = FakeUpstream(reply, self.log)
        clock = iter(range(1000, 100000))
        return fw.Forwarder(self.bridge, lambda: self.upstream, wall=lambda: 5.5, monotonic=lambda: next(clock) / 10.0,
                            sleep=lambda _s: None, **kw)

    def test_request_is_observed_before_anything_is_forwarded_and_the_reply_is_relayed(self):
        forwarder = self.forwarder(http_reply(200, OK_SEND))
        client = FakeConn(request_bytes())
        self.assertEqual(forwarder.handle(client), "forwarded")
        self.assertEqual([entry[0] for entry in self.log], ["request", "upstream", "response"])
        self.assertEqual(self.log[0], ("request", "sendMessage", 55, "hello world"))
        self.assertEqual(self.log[2], ("response", 9, 1_700_000_000.0, 5.5))     # `at` is the first-byte instant
        self.assertTrue(bytes(client.sent).startswith(b"HTTP/1.1 200 OK\r\n"))
        self.assertIn(b"Connection: close", self.log[1][1])
        self.assertIn(b"Host: api.telegram.org", self.log[1][1])

    def test_a_held_reply_stays_withheld_until_released_and_then_arrives(self):
        forwarder = self.forwarder(http_reply(200, OK_SEND), hold=True)
        client = FakeConn(request_bytes())
        seen = []
        forwarder.sleep = lambda _s: seen.append(len(client.sent))
        forwarder.client_gone = lambda _c: False
        self.assertEqual(forwarder.handle(client), "forwarded")
        self.assertGreaterEqual(self.bridge.polls, 2)
        self.assertEqual(set(seen), {0})                         # nothing reached the worker while it was held
        self.assertIn(b'"message_id": 9', bytes(client.sent))

    def test_a_worker_that_disappears_during_the_hold_never_receives_the_reply(self):
        forwarder = self.forwarder(http_reply(200, OK_SEND), bridge=FakeBridge(hold=True, release_after=10**9))
        forwarder.client_gone = lambda _c: forwarder.bridge.polls >= 2
        client = FakeConn(request_bytes())
        self.assertEqual(forwarder.handle(client), "dropped")
        self.assertEqual(bytes(client.sent), b"")

    def test_hold_is_bounded(self):
        forwarder = self.forwarder(http_reply(200, OK_SEND), bridge=FakeBridge(hold=True, release_after=10**9))
        times = iter([0.0, 0.0, 0.0] + [fw.HOLD_MAX_S + 1] * 50)
        forwarder.monotonic = lambda: next(times)
        forwarder.client_gone = lambda _c: False
        client = FakeConn(request_bytes())
        self.assertEqual(forwarder.handle(client), "dropped")
        self.assertEqual(bytes(client.sent), b"")

    def test_an_error_reply_is_not_a_witnessed_ack(self):
        forwarder = self.forwarder(http_reply(400, {"ok": False, "error_code": 400, "description": "bad"}))
        client = FakeConn(request_bytes())
        self.assertEqual(forwarder.handle(client), "rejected")
        self.assertIn(("abort",), self.log)
        self.assertNotIn("response", [entry[0] for entry in self.log])
        self.assertTrue(bytes(client.sent).startswith(b"HTTP/1.1 400"))

    def test_upstream_failure_aborts_the_pending_send_and_returns_a_fixed_failure(self):
        bridge = FakeBridge()

        def broken():
            raise OSError(TOKEN_VALUE)
        forwarder = fw.Forwarder(bridge, broken, wall=lambda: 1.0, sleep=lambda _s: None)
        client = FakeConn(request_bytes())
        self.assertEqual(forwarder.handle(client), "refused")
        self.assertEqual(bytes(client.sent), fw.FAILURE)
        self.assertIn(("abort",), bridge.log)
        self.assertNotIn(TOKEN_VALUE.encode(), bytes(client.sent))

    def test_the_token_never_reaches_the_bridge_the_client_failure_path_or_diagnostics(self):
        forwarder = self.forwarder(http_reply(200, OK_SEND))
        client = FakeConn(request_bytes())
        forwarder.handle(client)
        for entry in self.log:
            if entry[0] != "upstream":                      # the upstream request legitimately carries the path
                self.assertNotIn(TOKEN_VALUE, json.dumps(entry, default=str))
        self.assertNotIn(TOKEN_VALUE.encode(), bytes(client.sent))
        described = fw.describe_error(RuntimeError(f"failed /bot{TOKEN_VALUE}/sendMessage"), TOKEN_VALUE)
        self.assertNotIn(TOKEN_VALUE, described)
        self.assertNotIn("Q" * 35, described)
        with self.assertRaises(Refused):
            fw.assert_clean({"text": f"x {TOKEN_VALUE}"})
        self.assertTrue(fw.assert_clean({"text": "reminder"}))

    def test_a_send_whose_text_carries_a_credential_shape_is_refused_before_any_forwarding(self):
        body = json.dumps({"chat_id": 55, "text": f"see {TOKEN_VALUE}"}).encode()
        forwarder = self.forwarder(http_reply(200, OK_SEND))
        client = FakeConn(request_bytes(body=body))
        self.assertEqual(forwarder.handle(client), "refused")
        self.assertEqual(self.log, [])

    def test_unreviewed_or_malformed_requests_are_refused_without_any_upstream_contact(self):
        bad = [good_head("deleteChat", length=2) + b"\r\n{}",
               good_head("sendMessage", length=2, host=b"evil.example") + b"\r\n{}",
               good_head("sendMessage", length=2, extra=b"Transfer-Encoding: chunked\r\n") + b"\r\n{}",
               good_head("sendMessage", length=2, extra=b"Content-Length: 2\r\n") + b"\r\n{}",
               good_head("sendMessage", length=fw.MAX_BODY + 1) + b"\r\n{}",
               good_head("sendMessage") + b"\r\n{}",                         # POST without a length
               good_head("sendMessage", length=2, verb=b"PUT") + b"\r\n{}",
               b"POST /bot/sendMessage HTTP/1.1\r\nHost: api.telegram.org\r\nContent-Length: 2\r\n\r\n{}",
               request_bytes(body=b"[]"), request_bytes(body=b'{"chat_id": true, "text": "x"}'),
               request_bytes(body=b'{"chat_id": 5, "text": ""}'), request_bytes(body=b"\xff"),
               b"X" * (fw.MAX_HEAD + 10)]
        for raw in bad:
            with self.subTest(raw[:40]):
                forwarder = self.forwarder(http_reply(200, OK_SEND))
                client = FakeConn(raw)
                self.assertEqual(forwarder.handle(client), "refused")
                self.assertEqual(bytes(client.sent), fw.FAILURE)
                self.assertEqual(self.log, [])

    def test_response_bounds_and_encodings(self):
        forwarder = self.forwarder(b"HTTP/1.1 200 OK\r\nContent-Length: 600000\r\n\r\n" + b"x" * 1000)
        self.assertEqual(forwarder.handle(FakeConn(request_bytes())), "refused")
        forwarder = self.forwarder(b"HTTP/1.1 200 OK\r\nContent-Encoding: gzip\r\nContent-Length: 2\r\n\r\n{}")
        self.assertEqual(forwarder.handle(FakeConn(request_bytes())), "refused")
        forwarder = self.forwarder(b"HTTP/1.1 200 OK\r\n" + b"A: b\r\n" * 40 + b"\r\n{}")
        self.assertEqual(forwarder.handle(FakeConn(request_bytes())), "refused")
        body = json.dumps(OK_SEND).encode()
        chunked = (b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n%x\r\n%s\r\n0\r\n\r\n" % (len(body), body))
        forwarder = self.forwarder(chunked)
        client = FakeConn(request_bytes())
        self.assertEqual(forwarder.handle(client), "forwarded")
        self.assertIn(b"Content-Length: %d" % len(body), bytes(client.sent))
        with self.assertRaises(fw.Refusal):
            fw.decode_chunked(b"zz\r\n")
        with self.assertRaises(fw.Refusal):
            fw.decode_chunked(b"5\r\nabcde")

    def test_get_updates_reports_increasing_typed_facts_once(self):
        message = {"update_id": 5, "message": {"message_id": 3, "from": {"id": 55}, "chat": {"id": 55}, "date": 10,
                                               "text": "hi"}}
        callback = {"update_id": 6, "callback_query": {"from": {"id": 55}, "data": "ok",
                                                       "message": {"message_id": 3, "chat": {"id": 55}, "date": 10}}}
        other = {"update_id": 7, "edited_channel_post": {}}
        leaked = {"update_id": 8, "message": {"message_id": 4, "from": {"id": 55}, "chat": {"id": 55}, "date": 11,
                                              "text": f"x {TOKEN_VALUE}"}}
        reply = http_reply(200, {"ok": True, "result": [callback, message, other, leaked]})
        forwarder = self.forwarder(reply)
        client = FakeConn(good_head("getUpdates", length=2) + b"\r\n{}")
        self.assertEqual(forwarder.handle(client), "forwarded")
        self.assertEqual([e for e in self.log if e[0] == "update"], [("update", 5), ("update", 6)])
        self.upstream = FakeUpstream(reply, self.log)
        self.log.clear()
        forwarder.handle(FakeConn(good_head("getUpdates", length=2) + b"\r\n{}"))
        self.assertEqual([e for e in self.log if e[0] == "update"], [])          # nothing re-reported

    def test_other_methods_are_forwarded_without_a_witness_call(self):
        forwarder = self.forwarder(http_reply(200, {"ok": True, "result": {"id": 1}}))
        self.assertEqual(forwarder.handle(FakeConn(good_head("getMe", verb=b"GET") + b"\r\n")), "forwarded")
        self.assertEqual([e[0] for e in self.log], ["upstream"])

    def test_upstream_dialing_verifies_the_hostname_and_only_the_pinned_address(self):
        calls = []

        class Context:
            def wrap_socket(self, raw, server_hostname):
                calls.append(("wrap", server_hostname))
                return raw

        class Raw:
            def close(self):
                pass
        opener = fw.upstream_opener("10.0.2.100", Context(), connect=lambda addr, timeout: calls.append(("dial", addr)) or Raw())
        opener()
        self.assertEqual(calls, [("dial", ("10.0.2.100", 443)), ("wrap", "api.telegram.org")])

    def test_local_identity_uses_fixed_argv_and_never_a_token(self):
        argv = fw.openssl_argv("/run/x/.key.pem", "/run/x/ca.pem")
        self.assertEqual(argv[0], "/usr/bin/openssl")
        self.assertIn("subjectAltName=DNS:api.telegram.org", argv)
        self.assertFalse(fw.TOKEN_ANYWHERE.search(" ".join(argv)))

    def test_no_credential_value_in_module_constants(self):
        for name in dir(fw):
            value = getattr(fw, name)
            if isinstance(value, str):
                self.assertFalse(fw.TOKEN_ANYWHERE.search(value), name)


class RealWitnessBridge(unittest.TestCase):
    """The bridge in front of the REAL `GuestTransportWitness`, over a socketpair with SO_PEERCRED."""

    def setUp(self):
        from hashlib import sha256
        reserved = {"operation": ga.OPERATION, "attempt": 1, "lease_token": ga.LEASE,
                    "transport": {"chat_id": 55, "text_sha256": sha256(b"hello").hexdigest()}}     # TC03-A2 T-07a intent
        self.witness = guest_adapters.GuestTransportWitness(lambda rule: reserved, wall=lambda: 42.0)
        self.witness.arm(ga.RULE)

    def pair(self, uid):
        server_end, client_end = socket_support.socketpair()
        bridge = fw.BridgeServer(self.witness, uid)
        thread = threading.Thread(target=bridge.serve_connection, args=(server_end,), daemon=True)
        thread.start()
        return bridge, client_end, thread

    def test_hold_and_release_through_the_real_witness(self):
        _bridge, conn, thread = self.pair(os.getuid())
        agent = fw.AgentBridge(lambda: conn)
        agent.request("sendMessage", 55, "hello")
        self.assertTrue(agent.response(9, 1_700_000_000.0, 41.0))
        self.assertFalse(agent.released())
        self.witness.release()
        self.assertTrue(agent.released())
        kinds = [e["kind"] for e in self.witness.events()]
        self.assertEqual(kinds, ["send-begin", "transport-ack", "barrier-held", "barrier-released"])
        self.assertEqual(self.witness.events()[1]["wall"], 41.0)
        self.assertEqual(self.witness.sent_fact()["message_id"], 9)
        conn.close()
        thread.join(2)

    def test_a_peer_with_another_uid_is_refused_and_nothing_is_recorded(self):
        _bridge, conn, thread = self.pair(os.getuid() + 1)
        agent = fw.AgentBridge(lambda: conn)
        with self.assertRaises(fw.Refusal):
            agent.request("sendMessage", 55, "hello")
        conn.close()
        thread.join(2)
        self.assertEqual(self.witness.events(), [])

    def test_malformed_bridge_messages_and_credential_text_are_refused(self):
        bridge = fw.BridgeServer(self.witness, os.getuid())
        for message in ({"op": "request", "method": "getMe", "chat_id": 1, "text": "x"},
                        {"op": "request", "method": "sendMessage", "chat_id": True, "text": "x"},
                        {"op": "request", "method": "sendMessage", "chat_id": 1, "text": TOKEN_VALUE},
                        {"op": "nope"}, {"op": "released", "extra": 1}, {"op": "update", "fact": {"update_id": 1}}):
            self.assertEqual(bridge.handle(json.dumps(message).encode()), {"ok": False})
        self.assertEqual(bridge.handle(b"not json"), {"ok": False})
        self.assertEqual(self.witness.events(), [])

    def test_failure_clears_the_pending_send(self):
        bridge = fw.BridgeServer(self.witness, os.getuid())
        bridge.handle(json.dumps({"op": "request", "method": "sendMessage", "chat_id": 1, "text": "x"}).encode())
        self.assertIsNotNone(self.witness.pending)
        self.assertEqual(bridge.handle(b'{"op":"abort"}'), {"ok": True})
        self.assertIsNone(self.witness.pending)


# --- guard ---------------------------------------------------------------------------------------------------------------
class BoundPeer:
    def check(self, pid):
        return True


class GuardTree(ga.Tree):
    def setUp(self):
        super().setUp()
        self.calls = []
        self.state = {"MainPID": "0", "ActiveState": "inactive"}
        self.roots = {key: value for key, value in self.storage_roots().items() if key != "unit_show"}

    def runner(self, argv, *, timeout):
        self.calls.append(list(argv))
        action = argv[1]
        if action == "start":
            ga.make_proc(self.proc, 4242, ticks=777)
            self.state = {"MainPID": "4242", "ActiveState": "active"}
        elif action == "kill":
            import shutil
            shutil.rmtree(f"{self.proc}/4242", ignore_errors=True)
            self.state = {"MainPID": "0", "ActiveState": "failed"}
        elif action == "stop":
            self.state = {"MainPID": "0", "ActiveState": "inactive"}
        elif action == "show" and "--property=LimitCORE" in argv:
            return 0, "LimitCORE=0\n"
        elif action == "show":
            return 0, "".join(f"{k}={v}\n" for k, v in self.state.items())
        return 0, ""

    def guard(self, role="app", *, agent_uid=None, **over):
        args = dict(stage_dir=self.stage, agent_uid=os.getuid() if agent_uid is None else agent_uid, consumer_uids=(),
                    runner=self.runner, proc_root=self.proc, teardown_roots=self.roots, sleep=lambda _s: None,
                    peer_binding=BoundPeer())      # the invocation binding is covered by tests/test_tc03_a2.py
        return guest_guard.Guard(role, **(args | over))


class GuardCommands(GuardTree):
    def ask(self, guard, message, uid=None, pid=None):
        raw = message if isinstance(message, bytes) else json.dumps(message).encode()
        return guard.handle(raw, os.getuid() if uid is None else uid, os.getpid() if pid is None else pid)

    def test_the_command_set_is_exactly_the_reviewed_one(self):
        self.assertEqual(guest_guard.COMMANDS, ("start-worker", "worker-state", "kill-worker", "stop-worker", "unstage",
                                                "witness"))
        guard = self.guard()
        for bad in ({"cmd": "run"}, {"cmd": "exec", "argv": ["/bin/sh"]}, {"cmd": "start-worker", "unit": "x"},
                    {"cmd": "kill-worker"}, {"cmd": "kill-worker", "pid": True, "start_ticks": 1},
                    {"cmd": "kill-worker", "pid": 1, "start_ticks": 1, "signal": 9}, {"cmd": "unstage", "path": "/etc"},
                    [], b"not json", b"x" * 600, b""):
            with self.subTest(bad):
                self.assertEqual(self.ask(guard, bad), {"ok": False, "error": "refused"})
        self.assertEqual(self.calls, [])                       # nothing ran for any refused request

    def test_a_peer_that_is_not_the_agent_is_refused_before_parsing(self):
        guard = self.guard()
        self.assertEqual(self.ask(guard, {"cmd": "start-worker"}, uid=os.getuid() + 1), {"ok": False, "error": "refused"})
        self.assertEqual(self.ask(guard, {"cmd": "start-worker"}, uid=0), {"ok": False, "error": "refused"})
        self.assertEqual(self.calls, [])

    def test_start_runs_fixed_argv_and_reports_the_exact_instance(self):
        guard = self.guard()
        reply = self.ask(guard, {"cmd": "start-worker"})
        self.assertEqual(reply, {"ok": True, "result": {"pid": 4242, "start_ticks": 777}})
        unit = guest_guard.WORKER_UNIT
        self.assertEqual(unit, "dincharya-l2-worker.service")
        self.assertEqual(self.calls[0], [guest_guard.SYSTEMCTL, "start", unit])
        self.assertEqual(self.calls[1], [guest_guard.SYSTEMCTL, "show", "--property=MainPID", "--property=ActiveState", unit])
        self.assertEqual(self.ask(guard, {"cmd": "worker-state"})["result"], {"active": True, "pid": 4242, "start_ticks": 777})

    def test_kill_needs_the_exact_leased_instance_and_proves_death(self):
        """TC03-A2 T-06a: the kill goes through a pidfd of the exact process, never `systemctl kill`; the real-process
        behaviour is in tests/test_tc03_a2.py, here the guard's request handling is exercised on a real child."""
        import subprocess
        import sys
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        self.addCleanup(lambda: (child.kill(), child.wait()))
        ticks = guest_guard.start_ticks("/proc", child.pid)
        guard = self.guard(proc_root="/proc")
        self.state = {"MainPID": str(child.pid), "ActiveState": "active"}
        for pid, wrong in ((1, ticks), (child.pid, ticks + 1)):
            self.assertEqual(self.ask(guard, {"cmd": "kill-worker", "pid": pid, "start_ticks": wrong})["ok"], False)
        self.assertIsNone(child.poll())
        reply = self.ask(guard, {"cmd": "kill-worker", "pid": child.pid, "start_ticks": ticks})
        self.assertEqual(reply, {"ok": True, "result": {"gone": True}})
        self.assertNotIn("kill", [call[1] for call in self.calls])
        self.assertEqual(child.wait(5), -9)

    def test_stop_reports_only_a_positively_inactive_unit(self):
        guard = self.guard()
        self.ask(guard, {"cmd": "start-worker"})
        self.assertEqual(self.ask(guard, {"cmd": "stop-worker"})["result"], {"stopped": True})

    def test_no_request_value_ever_reaches_an_argv(self):
        guard = self.guard()
        self.ask(guard, {"cmd": "start-worker"})
        self.ask(guard, {"cmd": "kill-worker", "pid": 4242, "start_ticks": 777})
        for call in self.calls:
            self.assertEqual(call[0], guest_guard.SYSTEMCTL)
            self.assertNotIn("4242", " ".join(call))

    def test_unstage_zeroes_unlinks_and_reads_back_absent(self):
        ga.stage_client(self.stage)
        seen = []
        real = os.unlink

        def spy(path, *a, **k):
            seen.append(Path(path).read_bytes())
            return real(path, *a, **k)
        from unittest.mock import patch
        with patch("tools.uat.isolated.vm.guest_witness.os.unlink", spy):
            reply = self.ask(self.guard("client"), {"cmd": "unstage"})
        self.assertEqual(reply["result"]["credential_files"]["state"], "removed")
        self.assertEqual(os.listdir(self.stage), [])
        self.assertTrue(all(set(data) <= {0} for data in seen) and len(seen) == 2)
        witnessed = self.ask(self.guard("client"), {"cmd": "witness"})["result"]["items"]
        self.assertEqual(witnessed["credential_files"]["state"], "removed")
        ga.stage_client(self.stage)
        self.assertEqual(self.ask(self.guard("client"), {"cmd": "witness"})["result"]["items"]["credential_files"]["state"],
                         "uncertain")                                # witness is a pure readback: it never deletes

    def test_witness_returns_the_credential_free_item_records(self):
        reply = self.ask(self.guard(), {"cmd": "witness"})
        items = reply["result"]["items"]
        self.assertEqual(tuple(items), proto.TEARDOWN_ITEMS)
        for name, item in items.items():
            self.assertEqual((name, item["state"]), (name, "removed"))
            self.assertEqual(set(item), {"state", "scanned"})
        # a root-visible descriptor on a staged file makes `processes` uncertain; an unreadable root fd table too
        ga.make_proc(self.proc, 900, uid=0, targets=(f"{self.stage}/bot-token",))
        items = self.ask(self.guard(), {"cmd": "witness"})["result"]["items"]
        self.assertEqual(items["processes"]["state"], "uncertain")

    def test_the_requesting_agent_is_not_counted_as_a_foreign_consumer_process(self):
        Path(self.proc, str(os.getpid()), "status").write_text("Name:\tx\nKthread:\t0\nUid:\t4001\t4001\t4001\t4001\n")
        items = self.ask(self.guard(consumer_uids=(4001,)), {"cmd": "witness"})["result"]["items"]
        self.assertEqual(items["processes"]["state"], "removed")
        ga.make_proc(self.proc, 901, uid=4001, cmdline="other")
        items = self.ask(self.guard(consumer_uids=(4001,)), {"cmd": "witness"})["result"]["items"]
        self.assertEqual(items["processes"]["state"], "uncertain")


class GuardSocket(GuardTree):
    def serve(self, guard):
        server_end, client_end = socket_support.socketpair()
        thread = threading.Thread(target=guest_guard.serve_connection, args=(guard, server_end), daemon=True)
        thread.start()
        return client_end, thread

    def test_peercred_accepts_the_agent_uid_and_refuses_any_other(self):
        conn, thread = self.serve(self.guard())
        client = guest_guard.GuardClient(connect=lambda: conn)
        self.assertEqual(client.call("start-worker"), {"pid": 4242, "start_ticks": 777})
        thread.join(2)
        conn, thread = self.serve(self.guard(agent_uid=os.getuid() + 1))
        with self.assertRaises(guest_guard.GuardError) as raised:
            guest_guard.GuardClient(connect=lambda: conn).call("start-worker")
        self.assertEqual(str(raised.exception), "refused")
        conn.close()
        thread.join(2)
        self.assertEqual([c[1] for c in self.calls], ["start", "show"])           # the refused peer ran nothing

    def test_client_failures_carry_fixed_codes_only(self):
        def broken():
            raise OSError(TOKEN_VALUE)
        with self.assertRaises(guest_guard.GuardError) as raised:
            guest_guard.GuardClient(connect=broken).call("witness")
        self.assertEqual(str(raised.exception), "unavailable")
        with self.assertRaises(Refused):
            guest_guard.GuardClient(connect=broken).call("format-disk")

    def test_main_refuses_bad_arguments(self):
        self.assertEqual(guest_guard.main(["serve"]), 64)
        self.assertEqual(guest_guard.main(["serve", "--role", "x"]), 64)
        self.assertEqual(guest_guard.main(["serve", "--role", "app"], getpwnam=lambda n: (_ for _ in ()).throw(KeyError(n))), 69)


class GuardedTeardownEndToEnd(GuardTree):
    class DirectGuard:
        def __init__(self, guard, fail=()):
            self.guard, self.fail = guard, fail

        def call(self, command, **args):
            if command in self.fail:
                raise guest_guard.GuardError("unavailable")
            reply = self.guard.handle(json.dumps({"cmd": command, **args}).encode(), os.getuid(), os.getpid())
            if not reply["ok"]:
                raise guest_guard.GuardError(reply["error"])
            return reply["result"]

    def run_teardown(self, role, fail=()):
        stops = []
        result = guest_witness.GuardedTeardown(self.DirectGuard(self.guard(role), fail),
                                               lambda: stops.append(1) or True).run(role)
        ChannelValidator().validate_result(role, "teardown", result)
        return result, stops

    def test_every_item_reaches_removed_with_positive_evidence_for_both_roles(self):
        ga.stage_client(self.stage)
        result, stops = self.run_teardown("client")
        self.assertEqual(stops, [1])
        self.assertTrue(result["stopped"])
        for name, item in result["items"].items():
            self.assertEqual((name, item["state"]), (name, "removed"))
            self.assertGreaterEqual(item["scanned"], 1)
        write = ga.write
        write(f"{self.stage}/bot-token", "synthetic-staged-value")
        result, _ = self.run_teardown("app")
        self.assertTrue(all(item["state"] == "removed" for item in result["items"].values()))
        self.assertEqual(os.listdir(self.stage), [])
        self.assertNotIn("synthetic-staged-value", json.dumps(result))

    def test_guard_failure_is_uncertain_with_no_scanned_count(self):
        ga.stage_client(self.stage)
        result, _ = self.run_teardown("client", fail=("witness",))
        for item in result["items"].values():
            self.assertEqual(item, {"state": "uncertain", "scanned": 0})
        result, _ = self.run_teardown("client", fail=("unstage", "witness"))
        self.assertTrue(all(item["state"] == "uncertain" for item in result["items"].values()))

    def test_a_failed_unstage_keeps_credential_files_uncertain_even_if_the_witness_sees_nothing(self):
        result, _ = self.run_teardown("client", fail=("unstage",))
        self.assertEqual(result["items"]["credential_files"]["state"], "uncertain")
        self.assertEqual(result["items"]["core_dumps"]["state"], "removed")

    def test_malformed_guard_items_are_never_trusted(self):
        class Lying:
            def call(self, command, **_):
                bad = {"state": "removed", "scanned": 0}
                return {"credential_files": bad} if command == "unstage" else {"items": {n: bad for n in proto.TEARDOWN_ITEMS}}
        result = guest_witness.GuardedTeardown(Lying(), lambda: True).run("app")
        self.assertTrue(all(item["state"] == "uncertain" for item in result["items"].values()))
        ChannelValidator().validate_result("app", "teardown", result)

    def test_a_failed_stop_is_reported(self):
        result = guest_witness.GuardedTeardown(self.DirectGuard(self.guard()), lambda: False).run("app")
        self.assertFalse(result["stopped"])


# --- guarded worker through Adapters ------------------------------------------------------------------------------------------------
class AdaptersWithGuard(ga.AppConfigTree):
    def setUp(self):
        super().setUp()
        for d in (self.stage, self.proc):
            os.makedirs(d, exist_ok=True)
        self.guard_calls = []

    class FakeGuard:
        def __init__(self, test):
            self.test = test

        def call(self, command, **args):
            self.test.guard_calls.append((command, args))
            if command == "start-worker":
                ga.make_proc(self.test.proc, 4242, ticks=777)
                return {"pid": 4242, "start_ticks": 777}
            if command == "kill-worker":
                import shutil
                shutil.rmtree(f"{self.test.proc}/4242")
                return {"gone": True}
            if command == "stop-worker":
                return {"stopped": True}
            raise guest_guard.GuardError("refused")

    def adapters(self, **over):
        args = dict(runner=self.psql, config_path=self.config_path, proc_root=self.proc, wall=self.clock,
                    monotonic=self.clock, connect_worker=lambda: None, guard=self.FakeGuard(self),
                    bridge_factory=lambda witness: ("bridge", witness))
        return guest_adapters.Adapters(**(args | over))

    def test_app_components_use_the_guarded_worker_and_publish_the_witness_to_the_bridge(self):
        adapters = self.adapters()
        parts = adapters.app(self.stage)
        self.assertEqual(set(parts), guest_native.APP_COMPONENTS)
        self.assertIsInstance(parts["process"], guest_adapters.GuardedWorker)
        self.assertEqual(self.guard_calls, [("start-worker", {})])
        self.assertEqual(adapters.bridge, ("bridge", parts["witness"]))
        self.assertEqual(parts["process"].current(), {"pid": 4242, "start_ticks": 777})
        self.assertEqual(parts["process"].worker_state(), "running")
        with self.assertRaises(guest_adapters.GuestOutcome):
            parts["process"].kill(4242, 1)
        self.assertEqual(parts["process"].kill(4242, 777)["gone"], True)
        self.assertEqual(parts["process"].worker_state(), "killed")
        self.assertEqual(self.guard_calls[-1], ("kill-worker", {"pid": 4242, "start_ticks": 777}))
        self.assertTrue(parts["process"].stop())

    def test_a_guard_that_cannot_start_the_worker_refuses_the_handler(self):
        class Down:
            def call(self, *a, **k):
                raise guest_guard.GuardError("unavailable")
        with self.assertRaises(Refused):
            self.adapters(guard=Down()).app(self.stage)

    def test_app_handler_answers_cluster_and_probe_and_tears_down_through_the_guard(self):
        ga.write(f"{self.stage}/bot-token", "synthetic-staged-value")
        probes = []
        adapters = self.adapters(probe_net=NetFake({}))
        original = adapters.probe
        adapters.probe = lambda role, stage: probes.append(role) or original(role, stage)
        handler = guest_native.handler_for("app", stage_dir=self.stage, loader=lambda: adapters)
        self.assertIsInstance(handler, AppAgent)
        self.assertEqual(handler.handle("cluster", {}, timeout=5), {"system_identifier": ga.DATABASE})
        result = handler.handle("probe", {}, timeout=5)
        self.assertEqual(probes, ["app"])
        self.assertFalse(result["credentials_absent"])                          # the staged file is present
        proto.validate_result("app", "probe", result)
        self.assertEqual(handler.handle("cluster", {"x": 1}, timeout=5), {"error": "schema"})

    def test_cluster_refuses_when_the_database_identity_is_unavailable(self):
        ga.write(f"{self.stage}/bot-token", "synthetic-staged-value")
        handler = guest_native.handler_for("app", stage_dir=self.stage,
                                           loader=lambda: self.adapters(runner=ga.FakePsql(returncode=1)))
        self.assertEqual(handler.handle("cluster", {}, timeout=5), {"error": "uncertain"})


# --- new typed commands ---------------------------------------------------------------------------------------------------------------
GOOD_PROBE = {"booted": True, "credentials_absent": True, "denials": {name: "denied" for name in proto.PROBE_DENIALS}}


class NewCommands(unittest.TestCase):
    def test_denial_names_are_exactly_the_supervisors_and_the_probe_specifications(self):
        from tools.uat.isolated.vm import probe
        self.assertEqual(proto.PROBE_DENIALS, supervisor.DENIALS)
        self.assertEqual(proto.PROBE_DENIALS, probe._DENY)

    def test_requests_and_results_are_strict(self):
        for role, command in (("app", "cluster"), ("app", "probe"), ("client", "probe")):
            self.assertIn(command, proto.COMMANDS[role])
            self.assertEqual(proto.request(role, command, {}, timeout_s=5)["args"], {})
            with self.assertRaises(ProtocolError):
                proto.request(role, command, {"x": 1}, timeout_s=5)
        with self.assertRaises(ProtocolError):
            proto.request("client", "cluster", {}, timeout_s=5)
        self.assertEqual(proto.validate_result("app", "cluster", {"system_identifier": "123"}), {"system_identifier": "123"})
        for bad in ({"system_identifier": "0123"}, {"system_identifier": 5}, {"system_identifier": "1" * 21},
                    {"system_identifier": "1", "x": 1}, {}, {"system_identifier": ""}):
            with self.assertRaises(ProtocolError):
                proto.validate_result("app", "cluster", bad)
        for role in ("app", "client"):
            self.assertEqual(proto.validate_result(role, "probe", GOOD_PROBE), GOOD_PROBE)
            for mutate in (lambda p: p.update(booted=1), lambda p: p.update(credentials_absent="yes"),
                           lambda p: p.update(extra=1), lambda p: p.pop("booted"),
                           lambda p: p["denials"].pop("dns"), lambda p: p["denials"].update(extra="denied"),
                           lambda p: p["denials"].update(dns="verified-denied"),
                           lambda p: p["denials"].update(dns=True)):
                probe = json.loads(json.dumps(GOOD_PROBE))
                mutate(probe)
                with self.subTest(role=role), self.assertRaises(ProtocolError):
                    proto.validate_result(role, "probe", probe)

    def test_app_agent_handlers(self):
        class Cluster:
            def system_id(self, deadline):
                return "4242"
        agent = AppAgent(reader=None, worker=None, cluster=Cluster(), probe=lambda: dict(GOOD_PROBE))
        self.assertEqual(agent.handle("cluster", {}, timeout=5), {"system_identifier": "4242"})
        self.assertEqual(agent.handle("probe", {}, timeout=5), GOOD_PROBE)
        self.assertEqual(AppAgent(reader=None, worker=None).handle("cluster", {}, timeout=5), {"error": "refused"})
        self.assertEqual(AppAgent(reader=None, worker=None).handle("probe", {}, timeout=5), {"error": "refused"})
        liar = AppAgent(reader=None, worker=None, probe=lambda: {**GOOD_PROBE, "booted": "yes"})
        self.assertEqual(liar.handle("probe", {}, timeout=5), {"error": "schema"})

    def test_client_agent_probe(self):
        agent = agent_client.ClientAgent(None, probe=lambda: dict(GOOD_PROBE))
        self.assertEqual(agent.handle("probe", {}), GOOD_PROBE)
        self.assertEqual(agent_client.ClientAgent(None).handle("probe", {}), {"error": "refused"})
        self.assertEqual(agent.handle("probe", {"x": 1}), {"error": "schema"})


class NetFake:
    """Maps an attempt kind (or kind+target) to an outcome."""

    def __init__(self, outcomes, default="unknown"):
        self.outcomes, self.default, self.attempts = outcomes, default, []

    def attempt(self, kind, target):
        self.attempts.append((kind, target))
        return self.outcomes.get(kind, self.default)


class GuestProbeTests(ga.Tree):
    def probe(self, role="app", net=None, **kw):
        return guest_adapters.GuestProbe(role, self.stage, net=net, proc_root=self.proc, environ=kw.pop("environ", {}),
                                         run_systemd=kw.pop("run_systemd", str(self.root)))

    def booted_proc(self):
        Path(self.proc, "1").mkdir(exist_ok=True)
        Path(self.proc, "1", "comm").write_text("systemd\n")
        Path(self.proc, "uptime").write_text("12.5 3.0\n")

    def test_denied_only_with_a_refused_attempt(self):
        self.booted_proc()
        net = NetFake({"tcp4": "denied", "udp4": "denied", "tcp6": "denied", "unix": "denied", "abstract-scan": "unknown"})
        result = self.probe(net=net).run()
        proto.validate_result("app", "probe", result)
        self.assertTrue(result["booted"] and result["credentials_absent"])
        self.assertEqual(result["denials"]["abstract-unix"], "unproven")
        self.assertEqual({k for k, v in result["denials"].items() if v == "denied"}, set(proto.PROBE_DENIALS) - {"abstract-unix"})
        self.assertEqual(len(net.attempts), len(proto.PROBE_DENIALS))
        reached = self.probe(net=NetFake({}, default="reached")).run()
        self.assertTrue(all(v == "unproven" for v in reached["denials"].values()))

    def test_cross_role_targets_the_other_guests_virtual_address(self):
        net = NetFake({})
        self.probe("client", net).denials()
        self.assertIn(("tcp4", (guest_adapters.VIRTUAL_ADDRESSES["app"], 443)), net.attempts)
        net = NetFake({})
        self.probe("app", net).denials()
        self.assertIn(("tcp4", (guest_adapters.VIRTUAL_ADDRESSES["client"], 443)), net.attempts)
        from tools.uat.isolated.vm import VIRTUAL
        self.assertEqual(guest_adapters.VIRTUAL_ADDRESSES, VIRTUAL)

    def test_a_configured_proxy_leaves_the_proxy_denial_unproven(self):
        net = NetFake({"tcp4": "denied"})
        self.assertEqual(self.probe(net=net, environ={"HTTPS_PROXY": "x"}).denials()["proxy"], "unproven")
        self.assertEqual(self.probe(net=net).denials()["proxy"], "denied")

    def test_booted_and_credentials_absent_are_derived_not_assumed(self):
        probe = self.probe(net=NetFake({}))
        self.assertFalse(probe.booted())
        self.booted_proc()
        self.assertTrue(probe.booted())
        self.assertFalse(self.probe(net=NetFake({}), run_systemd=str(self.root / "missing")).booted())
        Path(self.proc, "1", "comm").write_text("bash\n")
        self.assertFalse(probe.booted())
        self.assertTrue(probe.credentials_absent())
        ga.write(f"{self.stage}/bot-token", "synthetic-staged-value")
        self.assertFalse(probe.credentials_absent())
        os.unlink(f"{self.stage}/bot-token")
        os.rmdir(self.stage)
        self.assertTrue(probe.credentials_absent())

    def test_socket_net_classifies_errnos_and_never_calls_a_refused_connection_denied(self):
        def factory_raising(code):
            class Sock:
                def __init__(self, *a):
                    pass

                def __enter__(self):
                    return self

                def __exit__(self, *a):
                    return False

                def settimeout(self, _):
                    pass

                def connect(self, _):
                    raise OSError(code, "x")

                def send(self, _):
                    raise OSError(code, "x")
            return Sock
        for code, want in ((errno.EPERM, "denied"), (errno.ENETUNREACH, "denied"), (errno.ECONNREFUSED, "unknown"),
                           (errno.ETIMEDOUT, "unknown")):
            self.assertEqual(guest_adapters.SocketNet(socket_factory=factory_raising(code)).attempt("tcp4", ("192.0.2.1", 443)), want)
        self.assertEqual(guest_adapters.SocketNet(socket_factory=factory_raising(errno.ENOENT)).attempt("unix", "/x"), "denied")
        self.assertEqual(guest_adapters.SocketNet(socket_factory=factory_raising(errno.ENOENT)).attempt("tcp4", ("1.2.3.4", 1)), "unknown")

    def test_abstract_scan_needs_a_real_refused_attempt(self):
        listing = self.root / "unix"
        listing.write_text("Num RefCount Protocol Flags Type St Inode Path\n0: 0 0 0 1 1 5 @abstract-one\n")
        calls = []

        def factory(*a):
            class Sock:
                def __enter__(s):
                    return s

                def __exit__(s, *x):
                    return False

                def settimeout(s, _):
                    pass

                def connect(s, name):
                    calls.append(name)
                    raise OSError(errno.ECONNREFUSED, "x")
            return Sock()
        net = guest_adapters.SocketNet(socket_factory=factory, proc_net_unix=str(listing))
        self.assertEqual(net.attempt("abstract-scan", None), "denied")
        self.assertEqual(calls, ["\0abstract-one"])
        listing.write_text("Num RefCount Protocol Flags Type St Inode Path\n")
        self.assertEqual(net.attempt("abstract-scan", None), "unknown")          # nothing attempted proves nothing


class CredentialFreeBoot(ga.Tree):
    def test_probe_only_handler_serves_clock_and_probe_and_nothing_else(self):
        probes = []
        handler = guest_native.probe_handler("client", stage_dir=self.stage,
                                             probe_factory=lambda: probes.append(1) or dict(GOOD_PROBE))
        self.assertEqual(handler.handle("probe", {}, timeout=5), GOOD_PROBE)
        self.assertGreater(handler.handle("clock", {}, timeout=5)["wall"], 1e9)
        for command, args in (("send", {"text": "x"}), ("fetch", {"limit": 1, "min_id": 0}), ("identity", {}),
                              ("teardown", {})):
            self.assertEqual(handler.handle(command, args, timeout=5), {"error": "refused"})
        self.assertEqual(handler.handle("nope", {}, timeout=5), {"error": "schema"})
        self.assertEqual(handler.handle("probe", {"x": 1}, timeout=5), {"error": "schema"})

    def test_it_exists_only_for_a_positively_empty_stage_directory(self):
        self.assertIsNotNone(guest_native.probe_handler("app", stage_dir=self.stage, probe_factory=lambda: GOOD_PROBE))
        ga.write(f"{self.stage}/bot-token", "synthetic-staged-value")
        self.assertIsNone(guest_native.probe_handler("app", stage_dir=self.stage, probe_factory=lambda: GOOD_PROBE))
        self.assertIsNone(guest_native.probe_handler("app", stage_dir=str(self.root / "missing"), probe_factory=lambda: GOOD_PROBE))

    def test_main_falls_back_to_the_probe_agent_only_when_no_native_handler_exists(self):
        from tools.uat.isolated.vm import plan
        directory = self.root / "creds"
        directory.mkdir()
        ga.write(directory / plan.RUN_BINDING, guest_main.binding_document("app", "a" * 32, b"s" * 32), 0o600)
        environ = {"CREDENTIALS_DIRECTORY": str(directory)}
        asked = []
        run = lambda probe_factory: guest_main.main(["serve", "--role", "app"], environ=environ, port=os.devnull,
                                                    handler_factory=lambda role: None, probe_factory=probe_factory)
        self.assertEqual(run(lambda role: None), 69)                              # still unavailable without either handler
        self.assertEqual(run(lambda role: asked.append(role) or object()), 0)
        self.assertEqual(asked, ["app"])


# --- provisioning ----------------------------------------------------------------------------------------------------------------------
def provisioned(role):
    return {f.path: f for f in provision.guest_files(role, ga.provision_config())}


class Provisioning(unittest.TestCase):
    def test_constants_match_the_guard_and_forwarder_modules(self):
        self.assertEqual(provision.GUARD_SOCKET, guest_guard.SOCKET_PATH)
        self.assertEqual((guest_guard.AGENT_USER, guest_guard.WORKER_USER), (provision.AGENT_USER, provision.WORKER_USER))
        self.assertEqual(fw.FORWARDER_USER, "dincharya-l2-botapi")
        self.assertEqual(guest_adapters.GUEST_CONFIG, provision.GUEST_CONFIG)

    def test_guard_units_are_root_networkless_socket_activated_and_peer_bound(self):
        for role in ("app", "client"):
            files = provisioned(role)
            sock = files["/etc/systemd/system/dincharya-l2-guard.socket"].content
            for needle in (f"ListenStream={provision.GUARD_SOCKET}", "SocketMode=0600",
                           f"SocketUser={provision.AGENT_USER}", "Accept=yes"):
                self.assertIn(needle, sock)
            service = files["/etc/systemd/system/dincharya-l2-guard@.service"].content
            for needle in ("User=root", "PrivateNetwork=yes", "IPAddressDeny=any", "RestrictAddressFamilies=AF_UNIX",
                           "StandardInput=socket", "NoNewPrivileges=yes", f"ReadWritePaths={provision.STAGE_DIR}",
                           f"--role {role}", "CapabilityBoundingSet=CAP_DAC_OVERRIDE CAP_DAC_READ_SEARCH CAP_FOWNER CAP_KILL CAP_SYS_PTRACE"):
                self.assertIn(needle, service)
            self.assertNotIn("IPAddressAllow", service)
            launcher = files[f"{provision.GUEST_ROOT}/bin/l2r-guard"].content
            self.assertIn("guest_guard import main", launcher)
            agent = files["/etc/systemd/system/dincharya-l2-agent.service"].content
            self.assertIn("dincharya-l2-guard.socket", agent)
            for kept in ("NoNewPrivileges=yes", "CapabilityBoundingSet=\n", "ProtectSystem=strict", f"ReadOnlyPaths={provision.STAGE_DIR}"):
                self.assertIn(kept, agent)

    def test_forwarder_units_and_the_worker_boundary(self):
        files = provisioned("app")
        sock = files["/etc/systemd/system/dincharya-l2-botapi.socket"].content
        self.assertIn("ListenStream=127.0.0.1:443", sock)
        unit = files["/etc/systemd/system/dincharya-l2-botapi.service"].content
        for needle in (f"User={fw.FORWARDER_USER}", "IPAddressDeny=any", "IPAddressAllow=127.0.0.1/32 10.0.2.100/32",
                       "RestrictAddressFamilies=AF_UNIX AF_INET", "CapabilityBoundingSet=\n", "NoNewPrivileges=yes",
                       "ExecStartPre=", "l2r-botapi prepare", "l2r-botapi serve", "LimitCORE=0"):
            self.assertIn(needle, unit)
        worker = files["/etc/systemd/system/dincharya-l2-worker.service.d/10-l2-boundary.conf"].content
        self.assertIn("IPAddressAllow=127.0.0.1/32\n", worker)
        self.assertNotIn("10.0.2.100", worker)                                  # the worker no longer reaches the pinned peer
        self.assertIn(f"Environment=SSL_CERT_FILE={fw.CA_PATH}", worker)
        self.assertIn("dincharya-l2-botapi.service", worker)
        self.assertEqual(files["/etc/hosts"].content, "127.0.0.1 localhost api.telegram.org\n")
        self.assertIn(fw.FORWARDER_USER, files["/etc/sysusers.d/dincharya-l2.conf"].content)
        agent = files["/etc/systemd/system/dincharya-l2-agent.service"].content
        self.assertIn("RuntimeDirectory=dincharya-l2-agent", agent)
        self.assertEqual(fw.BRIDGE_PATH, "/run/dincharya-l2-agent/witness.sock")
        client = provisioned("client")
        self.assertFalse([p for p in client if "botapi" in p])
        self.assertEqual(provision.guest_enable("client"), ["dincharya-l2-agent.service", "dincharya-l2-credential-stage.service",
                                                          "dincharya-l2-guard.socket", "var-tmp.mount",
                                                          "var-lib-dincharya\\x2dl2.mount", "var-log.mount",
                                                          "dincharya-l2-rootro.service"])      # TC03-A2 B-3 persistence units
        self.assertIn("dincharya-l2-botapi.service", provision.guest_enable("app"))

    def test_no_credential_shaped_value_in_any_provisioned_content(self):
        for role in ("app", "client"):
            for spec in provisioned(role).values():
                self.assertFalse(provision.scan_for_credentials(spec.content), spec.path)

    def test_installer_accepts_the_new_file_set(self):
        import tempfile
        with tempfile.TemporaryDirectory(dir=Path.cwd(), prefix=".l2r-complete-") as temp:
            fs = provision.RealFs(temp, chown=lambda *a: None)
            report = provision.Installer(fs, lambda argv: "enabled" if argv[:2] == ["systemctl", "is-enabled"] else "").install(
                list(provisioned("app").values()), enable=provision.guest_enable("app"), masks=provision.MASKS)
        self.assertTrue(report["complete"])

    def show(self, role, kind, **over):
        text = provisioned(role)[f"/etc/systemd/system/{provision.GUEST_UNIT_FILES[kind]}"].content
        want = provision.parse_unit(text)
        state = {"User": want.get("User", "dincharya-l2-worker"), "ProtectSystem": want.get("ProtectSystem", "strict"),
                 "DevicePolicy": want.get("DevicePolicy", "closed"), "KillMode": want.get("KillMode", "control-group"),
                 "Restart": "no", "LimitCORE": "0", "NoNewPrivileges": "yes",
                 "CapabilityBoundingSet": want.get("CapabilityBoundingSet", "").lower(),
                 "IPAddressDeny": "any", "IPAddressAllow": want.get("IPAddressAllow", "").replace("/32", ""),
                 "RestrictAddressFamilies": want["RestrictAddressFamilies"], "PrivateNetwork": "yes",
                 "ExecStart": "{ path=" + want.get("ExecStart", "x").split()[0] + " }",
                 "Environment": f"SSL_CERT_FILE={fw.CA_PATH}"}
        state.update(over)
        return "".join(f"{k}={v}\n" for k, v in state.items())

    def test_readback_accepts_the_reviewed_units_and_refuses_each_deviation(self):
        cfg = ga.provision_config()
        for role, kind in (("app", "agent"), ("app", "guard"), ("app", "botapi"), ("app", "worker"),
                           ("client", "agent"), ("client", "guard")):
            with self.subTest(role=role, kind=kind):
                result = provision.verify_guest_unit_readback(role, cfg, kind, self.show(role, kind))
                self.assertEqual((result["role"], result["unit"]), (role, kind))
        for kind, over in (("guard", {"User": "dincharya-l2-agent"}), ("guard", {"PrivateNetwork": "no"}),
                           ("guard", {"CapabilityBoundingSet": "cap_sys_admin"}), ("guard", {"IPAddressAllow": "10.0.2.100"}),
                           ("botapi", {"IPAddressAllow": "127.0.0.1"}), ("botapi", {"IPAddressAllow": "127.0.0.1 10.0.2.100 8.8.8.8"}),
                           ("botapi", {"CapabilityBoundingSet": "cap_net_bind_service"}),
                           ("botapi", {"RestrictAddressFamilies": "AF_UNIX AF_INET AF_INET6"}),
                           ("worker", {"IPAddressAllow": "10.0.2.100"}), ("worker", {"Environment": "FOO=bar"}),
                           ("botapi", {"NoNewPrivileges": "no"}), ("botapi", {"IPAddressDeny": ""}), ("guard", {"LimitCORE": "infinity"})):
            with self.subTest(kind=kind, over=over), self.assertRaises(Refused):
                provision.verify_guest_unit_readback("app", cfg, kind, self.show("app", kind, **over))
        with self.assertRaises(Refused):
            provision.verify_guest_unit_readback("client", cfg, "botapi", "")
        with self.assertRaises(Refused):
            provision.verify_guest_unit_readback("app", cfg, "guard", "User=root\nUser=root\n")
        with self.assertRaises(Refused):
            provision.verify_guest_unit_readback("app", cfg, "guard", "")


class NoTelethon(unittest.TestCase):
    def test_new_modules_never_import_telethon(self):
        code = ("import sys\n"
                "import tools.uat.isolated.vm.guest_guard, tools.uat.isolated.vm.botapi_forwarder, "
                "tools.uat.isolated.vm.guest_adapters, tools.uat.isolated.vm.guest_native, tools.uat.isolated.vm.provision\n"
                "assert 'telethon' not in sys.modules\n")
        done = subprocess.run([sys.executable, "-B", "-c", code], cwd=REPO, env={"PYTHONPATH": str(REPO), "PATH": os.environ["PATH"]},
                              capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(done.returncode, 0, done.stderr[-300:])

    def test_outputs_carry_no_credential_shapes(self):
        samples = [GOOD_PROBE, {"state": "removed", "scanned": 3}, fw.FAILURE.decode(), provisioned("app")["/etc/hosts"].content]
        for sample in samples:
            self.assertFalse(fw.TOKEN_ANYWHERE.search(json.dumps(sample)))


if __name__ == "__main__":
    unittest.main()
