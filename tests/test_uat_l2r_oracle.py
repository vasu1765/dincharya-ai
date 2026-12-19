"""L2R-ORACLE: adversarial offline tests for the Level 2 redesign's oracle side (protocol, correlator, client agent,
journal oracle, waits and clocks, lunar expectation producer, fault expectations and the aggregate).

Offline tests prove LOGIC only. Mocked transport does not satisfy Level 2: nothing here contacts Telegram, a VM or a
database, and no fake run can ever carry live provenance.
"""
import copy
from datetime import date, timedelta
import dataclasses
import hashlib
import json
from pathlib import Path
import re
import sys
import unittest
import unittest.mock
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_uat_isolated_telegram_e2e as base  # noqa: E402  (fakes of the accepted suite are reused, never re-run here)
from tools.uat.isolated import lunar_fixture, target as tgt  # noqa: E402
from tools.uat.isolated.telegram import (agent_client, correlate, e2e, l2r_protocol as proto, logic, receipts,  # noqa: E402
                                         userclient)

USER, BOT, NOW = base.USER, base.BOT, base.NOW
sha = lambda text: hashlib.sha256(text.encode()).hexdigest()  # noqa: E731


def uuid():
    return str(uuid4())


# --- protocol -----------------------------------------------------------------------------------------------------------
class Protocol(unittest.TestCase):
    def test_every_command_of_both_guests_validates_and_nothing_else_does(self):
        rule, digest = uuid(), "a" * 64
        good = {("app", "status"): {}, ("app", "snapshot-sql"): {"statement": "snapshot"},
                ("app", "arm-fault"): {"kind": "disconnect-egress", "rule": rule},
                ("app", "kill-worker"): {"rule": rule},
                ("app", "recover"): {"kind": "kill-application", "grant_sha256": digest, "rule": rule},
                ("app", "clock"): {}, ("client", "identity"): {}, ("client", "send"): {"text": "hello"},
                ("client", "press"): {"message_id": 5, "data": "confirm/x"}, ("client", "fetch"): {"limit": 5, "min_id": 0},
                ("client", "clock"): {}, ("app", "teardown"): {}, ("client", "teardown"): {},
                ("app", "cluster"): {}, ("app", "probe"): {}, ("client", "probe"): {}}
        self.assertEqual(set(good), {(r, c) for r, cs in proto.COMMANDS.items() for c in cs})
        for (role, command), args in good.items():
            with self.subTest(command):
                self.assertEqual(proto.validate_request(proto.request(role, command, args, timeout_s=5))["command"], command)
        for role, command, args in (("app", "send", {}), ("client", "status", {}), ("app", "status", {"x": 1}),
                                    ("app", "snapshot-sql", {"statement": "SELECT 1"}),     # raw SQL is never carried
                                    ("app", "arm-fault", {"kind": "kill-application"}),     # kill has its own command
                                    ("app", "arm-fault", {"kind": "pause-application", "rule": rule}),
                                    ("app", "recover", {"kind": "pause-application"}),     # grant-bound recovery
                                    ("app", "recover", {"kind": "pause-application", "grant_sha256": "zz"}),
                                    ("client", "send", {"text": "a\\nb".replace("\\n", "\n")}),
                                    ("client", "send", {"text": "x" * 501}), ("client", "press", {"message_id": True, "data": "d"}),
                                    ("client", "fetch", {"limit": 5}), ("client", "fetch", {"limit": 5, "min_id": 0, "ids": [1]}),
                                    ("client", "fetch", {"limit": 0, "min_id": 0})):
            with self.subTest((role, command, args)), self.assertRaises(proto.ProtocolError):
                proto.request(role, command, args, timeout_s=5)
        for bad in (0, -1, float("nan"), float("inf"), 1001, True, "5"):
            with self.subTest(bad), self.assertRaises(proto.ProtocolError):
                proto.request("app", "status", {}, timeout_s=bad)
        with self.assertRaises(proto.ProtocolError):
            proto.validate_request({"v": 1, "role": "app", "command": "status", "args": {}, "timeout_s": 5})   # no call id

    def test_results_are_exactly_typed_and_credential_shaped_text_is_refused(self):
        row = {"id": 4, "out": False, "sender_id": BOT, "chat_id": BOT, "date": float(NOW), "text": "hi",
               "buttons": [["Confirm", "confirm/x"], ["Link", None]], "edit_date": None, "reply_to": None, "media": False}
        proto.validate_result("client", "fetch", {"rows": [row, None]})
        proto.validate_result("client", "send", {"message_id": 3, "date": float(NOW)})
        proto.validate_result("client", "press", {"answer": None, "platform_refused": True})
        for command, bad in (("fetch", {"rows": [dict(row, id=True)]}), ("fetch", {"rows": [dict(row, date=float("nan"))]}),
                             ("fetch", {"rows": [dict(row, extra=1)]}), ("fetch", {"rows": [row, dict(row)]}),
                             ("fetch", {"rows": [dict(row, text=f"{BOT}:{'A' * 35}")]}),       # a bot token in text
                             ("send", {"message_id": 3, "date": 1.0, "note": "x"}),
                             ("press", {"answer": "x", "platform_refused": True}),
                             ("press", {"answer": None})):
            with self.subTest(command, bad=str(bad)[:40]), self.assertRaises(proto.ProtocolError):
                proto.validate_result("client", command, bad)
        status = {"app": "running", "worker": "running", "cursor": 5, "updates": [], "sent": []}
        proto.validate_result("app", "status", status)
        for bad in (dict(status, app="weird"), dict(status, cursor=True), dict(status, updates=[{"update_id": 1}]),
                    dict(status, updates=[dict(base_update(2)), dict(base_update(2))]), {**status, "leak": 1}):
            with self.assertRaises(proto.ProtocolError):
                proto.validate_result("app", "status", bad)
        with self.assertRaises(proto.ProtocolError):       # a verified kill must name the exact leased slot
            proto.validate_result("app", "kill-worker", {"verified": True, "lease": None, "killed_wall": 1.0,
                                                          "worker_state": "killed"})
        with self.assertRaises(proto.ProtocolError):       # snapshot shape is the oracle's own shape
            proto.validate_result("app", "snapshot-sql", {"statement": "snapshot", "value": {"cursor": 1}})
        proto.validate_result("app", "snapshot-sql", {"statement": "snapshot", "value": base.empty_snapshot()})

    def test_the_response_envelope_answers_exactly_this_call_with_a_typed_result_or_one_fixed_code(self):
        ok = proto.response_ok(7, {"wall": 1.0, "mono": 2.0})
        self.assertEqual(proto.validate_response("client", "clock", 7, ok), {"wall": 1.0, "mono": 2.0})
        with self.assertRaises(proto.ProtocolError):
            proto.validate_response("client", "clock", 8, ok)                    # another call's answer
        with self.assertRaises(proto.GuestError) as caught:
            proto.validate_response("client", "clock", 7, proto.response_error(7, "uncertain"))
        self.assertEqual(caught.exception.code, "uncertain")
        with self.assertRaises(proto.ProtocolError):
            proto.response_error(7, f"boom {BOT}:{'A' * 35}")                    # exception text is never forwarded
        with self.assertRaises(proto.ProtocolError):
            proto.validate_response("client", "clock", 7, {"v": 1, "call": 7, "ok": False, "error": "free text"})


def base_update(update_id, **over):
    return {"update_id": update_id, "kind": "message", "from_id": USER, "chat_id": USER, "message_id": 40 + update_id,
            "text": "hello", "date": float(NOW), "data": None} | over


# --- client agent -------------------------------------------------------------------------------------------------------
class ClientAgent(unittest.TestCase):
    def setUp(self):
        self.clock = base.Clock()
        self.world = base.FakeWorld(self.clock)
        self.agent = agent_client.ClientAgent(self.world, wall=lambda: self.clock.wall, monotonic=lambda: self.clock.mono)
        self.n = 0

    def call(self, command, args, timeout_s=5):
        self.n += 1
        return self.agent.handle_envelope(proto.request("client", command, args, timeout_s=timeout_s, call=self.n))

    def test_send_press_fetch_and_clock_return_raw_validated_facts_only(self):
        sent = self.call("send", {"text": "/help"})
        self.assertTrue(sent["ok"])
        self.clock.sleep(2)
        rows = self.call("fetch", {"limit": 10, "min_id": 0})["result"]["rows"]
        self.assertEqual([r["text"] for r in rows if not r["out"]], ["Schedule in IST. Send one request."])
        self.assertEqual(self.call("clock", {})["result"]["mono"], self.clock.mono)
        proto.validate_result("client", "fetch", {"rows": rows})
        self.world.platform_refuse = True
        refused = self.call("press", {"message_id": rows[0]["id"], "data": "confirm/not-on-this-message"})
        self.assertEqual(refused["result"], {"answer": None, "platform_refused": True})

    def test_no_oracle_logic_no_retry_and_no_secret_in_any_error(self):
        source = Path(agent_client.__file__).read_text()
        for forbidden in ("receipts", "correlate", "logic", "classify", "snapshot"):
            self.assertNotRegex(source, rf"(?m)^(?:from|import) .*\b{forbidden}\b")
        fail = base.FakeWorld(self.clock)
        fail.fail_send = True
        agent = agent_client.ClientAgent(fail)
        request = proto.request("client", "send", {"text": "x"}, timeout_s=5, call=1)
        self.assertEqual(agent.handle_envelope(request), proto.response_error(1, "uncertain"))
        self.assertEqual(agent.handle_envelope(request), proto.response_error(1, "refused"))      # a call id is never replayed
        self.assertEqual(len(fail.sent), 0)                                             # and never retried

        class Leaky(base.FakeWorld):
            def send_text(self, text, timeout):
                raise RuntimeError(f"MTProto auth_key=abcdef {BOT}:{'A' * 35}")
        out = agent_client.ClientAgent(Leaky(self.clock)).handle_envelope(request)
        self.assertEqual(out, proto.response_error(1, "uncertain"))
        self.assertNotIn("auth_key", json.dumps(out))
        self.assertEqual(agent.handle_envelope({"call": 9, "junk": 1})["error"], "schema")
        self.assertEqual(agent.handle_envelope(proto.request("app", "status", {}, timeout_s=5, call=3))["error"], "refused")   # wrong role

    def test_the_host_inverse_only_turns_validated_facts_into_rows(self):
        row = userclient.Row(4, False, BOT, BOT, float(NOW), "hi", (("Yes", "y/1"),), None, None, False)
        self.assertEqual(agent_client.fact_to_row(agent_client.row_to_fact(row)), row)
        with self.assertRaises(proto.ProtocolError):
            agent_client.fact_to_row({"id": 4})


# --- correlator (item 6) ------------------------------------------------------------------------------------------------
KW = dict(user_id=USER, chat_id=USER, cursor_before=500, cursor_after=501, previous_update=None, skew_s=5.0, window_s=60,
          quiet_complete=True)
SENT = {"id": 10, "text": "hello", "date": float(NOW)}


class Correlator(unittest.TestCase):
    def send(self, updates, **over):
        return correlate.map_send_to_update(SENT, updates, **(KW | over))

    def test_user_send_maps_to_exactly_one_bot_update(self):
        v = self.send([base_update(500)])
        self.assertEqual((v.state, v.detail["update"]), ("PASS", 500))

    def test_every_missing_or_ambiguous_link_is_inconclusive_or_fail_never_pass(self):
        cases = {
            "no-update": ([], "INCONCLUSIVE"),
            "other-text": ([base_update(500, text="other")], "INCONCLUSIVE"),
            "two-identical-texts": ([base_update(500), base_update(501)], "INCONCLUSIVE", {"cursor_after": 502}),
            "other-sender-in-interval": ([base_update(500, from_id=PERSONAL if (PERSONAL := base.PERSONAL_USER) else 0)], "FAIL"),
            "other-chat": ([base_update(500, chat_id=base.PERSONAL_USER)], "FAIL"),
            "unexplained-extra-user-update": ([base_update(500), base_update(501, text="surprise")], "FAIL", {"cursor_after": 502}),
            "callback-in-a-message-turn": ([base_update(500), base_update(501, kind="callback", data="x/1", text="")], "FAIL",
                                           {"cursor_after": 502}),
            "date-before-the-send": ([base_update(500, date=float(NOW - 30))], "FAIL"),
            "date-after-the-window": ([base_update(500, date=float(NOW + 500))], "FAIL"),
            "not-consecutive": ([base_update(500)], "FAIL", {"previous_update": 497}),
            "cursor-differs": ([base_update(500)], "FAIL", {"cursor_after": 503}),
            "quiet-window-incomplete": ([base_update(500)], "INCONCLUSIVE", {"quiet_complete": False}),
            "update-outside-interval": ([base_update(499)], "INCONCLUSIVE"),
        }
        for name, (updates, state, *over) in cases.items():
            with self.subTest(name):
                v = self.send(updates, **(over[0] if over else {}))
                self.assertEqual(v.state, state, v.reason)
                self.assertFalse(v.passed)

    def test_a_press_maps_to_exactly_one_callback_update_with_its_token(self):
        cb = lambda i, **o: base_update(i, **({"kind": "callback", "text": "", "data": "confirm/x"} | o))  # noqa: E731
        kw = dict(user_id=USER, chat_id=USER, cursor_before=500, cursor_after=501, previous_update=None, update=500)
        self.assertTrue(correlate.map_press_to_update("confirm/x", [cb(500)], **kw).passed)
        for name, updates, over, state in (("no-callback", [], {}, "INCONCLUSIVE"),
                                           ("other-token", [cb(500, data="cancel/x")], {}, "INCONCLUSIVE"),
                                           ("two", [cb(500), cb(501)], {"cursor_after": 502}, "INCONCLUSIVE"),
                                           ("other-sender", [cb(500, from_id=base.PERSONAL_USER)], {}, "FAIL"),
                                           ("not-the-database-update", [cb(500)], {"update": 499}, "FAIL"),
                                           ("not-consecutive", [cb(500)], {"previous_update": 10}, "FAIL")):
            with self.subTest(name):
                v = correlate.map_press_to_update("confirm/x", [dict(u, data=u["data"]) for u in updates], **(kw | over))
                self.assertEqual(v.state, state, v.reason)

    def sent_fact(self, mid, text, date=float(NOW)):
        return {"message_id": mid, "chat_id": USER, "text_sha256": sha(text), "date": date, "method": "sendMessage"}

    def test_a_receipt_maps_to_exactly_one_observed_message_by_text_hash_and_date(self):
        obs = [{"id": 21, "text": "one", "date": float(NOW)}, {"id": 22, "text": "two", "date": float(NOW)}]
        facts = [self.sent_fact(21, "one"), self.sent_fact(22, "two")]
        v = correlate.map_receipts_to_observed(facts, obs, {21, 22}, skew_s=5)
        self.assertEqual((v.state, v.detail["mapping"], v.detail["ids_equal"]), ("PASS", {21: 21, 22: 22}, True))
        shifted = correlate.map_receipts_to_observed([self.sent_fact(9, "one")], obs[:1], {9}, skew_s=5)
        self.assertEqual((shifted.state, shifted.detail["mapping"], shifted.detail["ids_equal"]), ("PASS", {9: 21}, False))
        for name, facts_, obs_, ids, state in (
                ("no-send-fact", [], obs[:1], {21}, "INCONCLUSIVE"),
                ("two-send-facts", [self.sent_fact(21, "one"), self.sent_fact(21, "one")], obs[:1], {21}, "FAIL"),
                ("hash-differs", [self.sent_fact(21, "other")], obs[:1], {21}, "INCONCLUSIVE"),
                ("date-beyond-skew", [self.sent_fact(21, "one", float(NOW + 60))], obs[:1], {21}, "INCONCLUSIVE"),
                ("two-observed-same-text", [self.sent_fact(21, "one")], [obs[0], dict(obs[0], id=23)], {21}, "INCONCLUSIVE"),
                ("unaccounted-observed", [self.sent_fact(21, "one")], obs, {21}, "FAIL"),
                ("two-receipts-one-message", [self.sent_fact(21, "one"), self.sent_fact(31, "one")], obs[:1], {21, 31}, "FAIL")):
            with self.subTest(name):
                v = correlate.map_receipts_to_observed(facts_, obs_, ids, skew_s=5)
                self.assertEqual(v.state, state, v.reason)

    def test_a_callback_token_maps_to_its_offer_and_bot_message(self):
        pid, offer = uuid(), "off1"
        snap = base.empty_snapshot()
        snap["ui_call"] = [{"id": "c1", "proposal": pid, "reply_update": 5, "method": "sendMessage", "state": "received",
                            "chat": USER, "message": 21}]
        snap["offer"] = [{"id": offer, "proposal": pid, "preview_call": "c1", "state": "offered"}]
        snap["offer_delivery"] = [{"offer": offer, "state": {"page_message_ids": {"1": 22}}}]
        row = lambda i, data: {"id": i, "text": "t", "date": 1.0, "buttons": [["Go", data]]}  # noqa: E731
        token = f"confirm/{pid}"
        ok = correlate.map_token_to_message(token, row(21, token), [row(21, token)], snap, {21: 21})
        self.assertTrue(ok.passed, ok.reason)
        page = "approve|off1|1"
        self.assertTrue(correlate.map_token_to_message(page, row(22, page), [row(22, page)], snap, {21: 21, 22: 22}).passed)
        for name, args, state in (
                ("pressed-elsewhere", (token, row(30, token), [row(21, token), row(30, "x/1")], snap, {21: 21}), "FAIL"),
                ("token-on-two-messages", (token, row(21, token), [row(21, token), row(23, token)], snap, {21: 21}), "INCONCLUSIVE"),
                ("shape-unknown", ("evil", row(21, "evil"), [row(21, "evil")], snap, {21: 21}), "FAIL"),
                ("no-mapping-for-the-receipt", (token, row(21, token), [row(21, token)], snap, {}), "FAIL"),
                ("another-bot-message", (token, row(99, token), [row(99, token)], snap, {21: 21}), "FAIL"),
                ("unknown-offer", ("approve|nope|1", row(22, "approve|nope|1"), [row(22, "approve|nope|1")], snap, {22: 22}),
                 "INCONCLUSIVE")):
            with self.subTest(name):
                self.assertEqual(correlate.map_token_to_message(*args).state, state)

    def test_the_late_reply_is_the_receipt_of_the_original_update(self):
        mapped = correlate.Verdict("PASS", "", {"mapping": {21: 21}})
        self.assertTrue(correlate.correlate_late_reply([{"id": 21}], 500, {21}, mapped).passed)
        self.assertEqual(correlate.correlate_late_reply([], 500, {21}, mapped).state, "INCONCLUSIVE")
        self.assertEqual(correlate.correlate_late_reply([{"id": 21}, {"id": 22}], 500, {21}, mapped).state, "FAIL")
        self.assertEqual(correlate.correlate_late_reply([{"id": 99}], 500, {21}, mapped).state, "FAIL")
        self.assertFalse(correlate.correlate_late_reply([{"id": 21}], 500, {21}, correlate.Verdict("INCONCLUSIVE", "x")).passed)


# --- journal oracle (F6) ------------------------------------------------------------------------------------------------
class JournalOracle(unittest.TestCase):
    def world(self, state="pending"):
        pid = uuid()
        mark = base.empty_snapshot()
        mark["proposal"] = [{"id": pid, "request_id": 499, "title": "t", "state": state, "frequency": "once",
                             "starts": "2027-01-01", "at_time": "07:00:00", "offsets": [], "revision": 1}]
        now = copy.deepcopy(mark) | {"cursor": 501}
        now["proposal"][0]["state"] = "active"
        now["ui_call"] = [{"id": uuid(), "proposal": pid, "reply_update": None, "method": "editMessageText",
                           "state": "received", "chat": USER, "message": 11}]
        return pid, mark, now

    @staticmethod
    def op(subject, event="approval_consumption", decision="accept", outcome="confirmed", operation=None):
        return {"operation": operation or uuid(), "outcome": outcome, "event": event, "subject": subject, "decision": decision}

    def bind(self, mark, now, pid, decision="accept"):
        return receipts.bind_callback(mark, now, USER, ("proposal", pid, set(), decision))

    def test_a_legitimate_approval_and_a_legitimate_rejection_pass_with_their_exact_operation(self):
        pid, mark, now = self.world()
        now["journal_operation"] = [self.op(pid)]
        self.assertEqual(self.bind(mark, now, pid).edit_ids, {11})
        pid, mark, now = self.world()
        now["proposal"][0]["state"] = "cancelled"
        now["journal_operation"] = [self.op(pid, decision="reject", outcome="cancelled")]
        self.assertEqual(self.bind(mark, now, pid, "reject").edit_ids, {11})
        pid, mark, now = self.world()
        now["journal_operation"] = [self.op(pid, event="preference_change")]       # preference consumption is legitimate too
        self.assertEqual(self.bind(mark, now, pid).edit_ids, {11})

    def test_the_exact_operation_set_of_each_turn_is_enforced(self):
        broken = {
            "decision-without-an-operation": lambda pid, now: None,
            "two-operations": lambda pid, now: now.update(journal_operation=[self.op(pid), self.op(pid)]),
            "an-unrelated-subject": lambda pid, now: now.update(journal_operation=[self.op(uuid())]),
            "another-decision": lambda pid, now: now.update(journal_operation=[self.op(pid, decision="reject")]),
            "a-grant-event": lambda pid, now: now.update(journal_operation=[self.op(pid, event="grant_authorization")]),
            "a-publication-event": lambda pid, now: now.update(journal_operation=[self.op(pid, event="profile_publication")]),
            "no-attested-intent-columns": lambda pid, now: now.update(journal_operation=[{"operation": "o", "outcome": "ok"}]),
            "no-outcome": lambda pid, now: now.update(journal_operation=[self.op(pid, outcome="")]),
            "no-subject": lambda pid, now: now.update(journal_operation=[dict(self.op(pid), subject=None)]),
            "an-extra-delivery-style-operation": lambda pid, now: now.update(
                journal_operation=[self.op(pid), self.op(uuid(), event="occurrence_review")]),
        }
        for name, damage in broken.items():
            pid, mark, now = self.world()
            damage(pid, now)
            with self.subTest(name), self.assertRaises(receipts.BindingFailed):
                self.bind(mark, now, pid)

    def test_a_repeated_press_on_a_decided_preview_writes_no_operation_and_a_stray_one_fails(self):
        pid, mark, now = self.world(state="active")           # already decided before the press
        now["proposal"][0]["state"] = "active"
        self.assertEqual(self.bind(mark, now, pid).sent_ids, set())
        now["journal_operation"] = [self.op(pid)]
        with self.assertRaises(receipts.BindingFailed):
            self.bind(mark, now, pid)

    def test_a_declared_wrong_origin_press_consumes_nothing(self):
        pid, mark, now = self.world()
        now["proposal"][0]["state"] = "pending"
        now["ui_call"] = []
        now["cursor"] = 501
        self.assertEqual(self.bind(mark, now, pid, "none").edit_ids, set())
        now["journal_operation"] = [self.op(pid)]
        with self.assertRaises(receipts.BindingFailed):
            self.bind(mark, now, pid, "none")

    def test_message_quiet_and_delivery_turns_expect_no_operation_at_all(self):
        mark = base.empty_snapshot()
        now = base.empty_snapshot(501)
        now["ui_call"] = [{"id": uuid(), "proposal": None, "reply_update": 500, "method": "sendMessage", "state": "received",
                           "chat": USER, "message": 11}]
        receipts.bind_message(mark, now, USER)
        now["journal_operation"] = [self.op(uuid())]
        with self.assertRaises(receipts.BindingFailed):
            receipts.bind_message(mark, now, USER)
        quiet = copy.deepcopy(mark)
        quiet["journal_operation"] = [self.op(uuid())]
        with self.assertRaises(receipts.BindingFailed):
            receipts.bind_quiet(mark, quiet, USER)

    def test_an_existing_operation_is_immutable(self):
        pid, mark, now = self.world()
        mark["journal_operation"] = [self.op(pid, operation="o1")]
        now["journal_operation"] = [dict(mark["journal_operation"][0], outcome="changed")]
        with self.assertRaises(receipts.BindingFailed):
            self.bind(mark, now, pid)

    def test_a_conflict_offer_press_allows_at_most_one_operation_bound_to_its_own_offer(self):
        pid, offer = uuid(), "off1"
        mark = base.empty_snapshot()
        mark["proposal"] = [{"id": pid, "request_id": 400, "title": "t", "state": "active", "frequency": "once",
                             "starts": "", "at_time": "", "offsets": [], "revision": 1}]
        mark["offer"] = [{"id": offer, "proposal": pid, "preview_call": "c", "state": "offered"}]
        now = copy.deepcopy(mark) | {"cursor": 501}
        now["ui_call"] = [{"id": uuid(), "proposal": pid, "reply_update": None, "method": "editMessageText",
                           "state": "received", "chat": USER, "message": 11}]
        now["offer"][0]["state"] = "approved"
        receipts.bind_callback(mark, now, USER, ("offer", offer))
        now["journal_operation"] = [self.op(pid, event="occurrence_review", decision=None)]
        receipts.bind_callback(mark, now, USER, ("offer", offer))
        now["journal_operation"] = [self.op(uuid())]
        with self.assertRaises(receipts.BindingFailed):
            receipts.bind_callback(mark, now, USER, ("offer", offer))

    def test_consumed_override_requires_exact_receipt_and_linked_marker(self):
        proposal, offer, call, operation = (uuid() for _ in range(4))
        mark = base.empty_snapshot()
        mark["proposal"] = [{"id": proposal, "request_id": 500, "revision": 1, "state": "pending"}]
        mark["ui_call"] = [{"id": call, "proposal": proposal, "method": "sendMessage", "state": "received",
                            "chat": USER, "message": 11}]
        now = copy.deepcopy(mark)
        now["proposal"][0]["state"] = "active"
        now["offer"] = [{"id": offer, "proposal": proposal, "preview_call": call, "state": "consumed",
                         "digest": "9" * 64, "operation": operation, "revision": 1}]
        bind = lambda: receipts.check_callback_marker(mark, now, USER, ("offer", offer), 11)
        with self.assertRaises(receipts.BindingFailed):
            bind()
        receipt_digest = e2e.sha256(f"override-v2:{call}:{USER}:11:{offer}:".encode() + b"9" * 64)
        now["journal_operation"] = [{"operation": operation, "event": "approval_consumption", "subject": proposal,
                                     "decision": "accept", "outcome": "active", "request": "500", "revision": "1",
                                     "receipt_sha256": receipt_digest}]
        bind()
        with self.assertRaises(receipts.BindingFailed):
            now["journal_operation"][0]["outcome"] = "expired"
            bind()

    def test_the_snapshot_joins_each_operation_to_its_attested_intent_read_only(self):
        sql = receipts.SNAPSHOT_SQL
        self.assertIn("beta.journal_operation m JOIN beta.journal_intent i USING(operation)", sql)
        for column in ("i.event", "'proposal_id'", "'change_id'", "'decision'"):
            self.assertIn(column, sql)
        self.assertNotRegex(sql, r"\b(INSERT|UPDATE|DELETE|ALTER|DROP|TRUNCATE)\b")


class Runs:
    """Fake-transport executor runs (never Level 2: fake provenance)."""
    MINI = base.MINI

    def run_mini(self, run="main", manifest=None, *, mutate=None, faults=None, facts=False, live=False, world_cls=None):
        clock = base.Clock()
        world = (world_cls or base.FakeWorld)(clock)
        world.platform_refuse = False
        if mutate:
            mutate(world)
        driver = base.make_driver(world, clock, base.tmpdir(self))
        ports = e2e.Ports(base.FakeStack(), driver, base.FakeOracle(world), (faults or base.FakeFaults)(world),
                          facts=world.facts if facts else None)
        ex = e2e.Executor(manifest or self.MINI, ports, base.PINS, tag="L2abcdef", clock=lambda: clock.wall,
                          monotonic=lambda: clock.mono, sleep=clock.sleep)
        if live:
            ex.provenance = "live"
        return ex.run(run), world, ports

    def run_mini_facts(self, run="main", **kw):
        return self.run_mini(run, facts=kw.pop("facts", True), **kw)

    def states(self, summary):
        return {r["id"]: r["state"] for r in summary["results"]}


# --- clocks and waits (F7) ----------------------------------------------------------------------------------------------
class ScriptedWorld(base.FakeWorld):
    """A world whose one message is dated inside the window but becomes visible only at `visible_mono`; an RPC at or after
    that instant takes `latency` seconds (so the closing fetch really returns after the window)."""

    def __init__(self, clock, *, visible_mono, date, latency=3):
        super().__init__(clock)
        self.visible_mono, self.latency, self.slow_done = visible_mono, latency, False
        self.late = dataclasses.replace(self._new(out=False, sender_id=BOT, text="a reminder"), date=date)
        self.rows[self.late.id] = self.late
        del self.rows[self.late.id]
        self.hidden = self.late

    def fetch(self, min_id, limit, timeout):
        rows = [r for r in self.rows.values() if r.id > min_id]
        if self.clock.mono >= self.visible_mono:
            if not self.slow_done:
                self.slow_done = True
                self.clock.sleep(self.latency)
            rows.append(self.hidden)
        return sorted(rows, key=lambda r: -r.id)[:limit]

    def fetch_ids(self, ids, timeout):
        return [self.hidden if i == self.hidden.id and self.clock.mono >= self.visible_mono else self.rows.get(i) for i in ids]


class WaitsAndClocks(Runs, unittest.TestCase):
    def driver(self, world):
        return userclient.Driver(world, base.PINS, base.DENY, stop_file=base.tmpdir(self) / "STOP",
                                 run_deadline=world.clock.mono + 7000,
                                 retrieval=logic.RetrievalPlan(max_rows=12, max_polls=20, deadline_s=120, poll_interval_s=2),
                                 await_plan=userclient.AwaitPlan(max_polls=60, deadline_s=1000, poll_interval_s=15),
                                 clock=lambda: world.clock.wall, monotonic=lambda: world.clock.mono, sleep=world.clock.sleep)

    def closing(self, date_offset, window=100):
        clock = base.Clock()
        # the row is created BEFORE the turn opens; its id is above the baseline so it is a genuine new bot message
        world = ScriptedWorld(clock, visible_mono=clock.mono + window, date=clock.wall + date_offset)
        driver = self.driver(world)
        driver.open()
        driver.begin_case("C", userclient.CaseLimits(messages=0, callbacks=0, replies_per_turn=2, turn_timeout_s=30))
        turn = driver.await_unsolicited("none", window_s=window)
        driver.collect(turn, empty_ok=True, full_window=True)
        return turn, clock

    def test_an_in_window_message_first_seen_by_the_closing_fetch_is_accepted(self):
        """Review probe: a closing fetch that returned after the correlator's wall-clock window rejected it."""
        turn, clock = self.closing(date_offset=99)
        self.assertEqual(len(turn.replies), 1)
        self.assertGreater(clock.mono - 1000.0, 100)       # the closing fetch really ran after the declared window

    def test_a_message_dated_outside_the_window_is_still_refused_at_the_closing_fetch(self):
        with self.assertRaises(userclient.DriverRefused):
            self.closing(date_offset=140)

    def test_the_correlator_judges_the_window_on_the_host_monotonic_elapsed_time_plus_the_message_date(self):
        c = logic.SerialCorrelator(chat_id=BOT, bot_id=BOT, reply_window_s=60)
        turn = c.open(1, "n" * 16, "await", 0, float(NOW), "none", window_s=100)
        row = lambda i, date: {"chat_id": BOT, "from_id": BOT, "is_bot": True, "message_id": i, "date": date,  # noqa: E731
                               "reply_to": None, "text": "x", "buttons": []}
        wall_later = NOW + 500                          # the wall clock is irrelevant once `elapsed` is supplied
        self.assertIsNone(c.observe(row(5, float(NOW + 150)), wall_later, elapsed=103, grace=11))   # dated after the window
        self.assertIsNone(c.observe(row(6, float(NOW + 99)), wall_later, elapsed=120, grace=11))    # observed far too late
        self.assertIs(c.observe(row(7, float(NOW + 99)), wall_later, elapsed=103, grace=11), turn)  # in window, closing fetch
        self.assertIsNone(c.observe(row(8, float(NOW + 99)), NOW + 99, elapsed=103, grace=0))       # not the closing fetch

    def test_nothing_reads_a_hidden_clock_every_wait_uses_the_injected_host_clocks(self):
        def boom(*a, **k):
            raise AssertionError("a wait read an ambient clock instead of the injected host clock")
        with unittest.mock.patch("time.monotonic", boom), unittest.mock.patch("time.time", boom), \
                unittest.mock.patch("time.sleep", boom):
            summary, *_ = self.run_mini("fault-unknown")
        self.assertEqual({r["id"]: r["state"] for r in summary["results"]}["M-UNKNOWN"], "FAKE-PASS")

    def test_the_lease_wait_cannot_outlive_its_case_window(self):
        window = {}

        class SlowLease(base.FakeFaults):
            def apply(self, kind, case_id, context):
                window["deadline"] = context["deadline"]
                self.world.clock.sleep(10_000)              # the wait for the leased slot never ends in time
                return super().apply(kind, case_id, context)
        summary, *_ = self.run_mini("fault-unknown", faults=SlowLease)
        row = next(r for r in summary["results"] if r["id"] == "M-UNKNOWN")
        self.assertEqual(row["state"], "FAKE-INCONCLUSIVE-FAULT")
        self.assertIn("case window", row["reason"])
        self.assertGreater(window["deadline"], 1000.0)       # the executor handed the host-monotonic deadline to the port

    def test_the_case_window_covers_every_declared_wait_and_the_lease_wait(self):
        ex = e2e.Executor(base.MINI, e2e.Ports(base.FakeStack(), None, None, None), base.PINS, tag="L2abcdef")
        case = next(c for c in base.MINI["cases"] if c["id"] == "M-UNKNOWN")
        declared = sum(s.get("seconds", 0) for s in case["steps"])
        self.assertGreaterEqual(ex.case_window_s(case), declared + ex.due_lead_s)
        late = next(c for c in base.MINI["cases"] if c["id"] == "M-LATE")
        self.assertLess(ex.case_window_s(late), ex.case_window_s(case))


# --- fault expectations (F9) --------------------------------------------------------------------------------------------
class FaultFlows(Runs, unittest.TestCase):
    def kill_with_delivery(self, deliveries):
        """A kill that lands AFTER Telegram delivered `deliveries` reminder(s), with the slot still 'sending' in the DB."""
        class Faults(base.FakeFaults):
            def apply(self, kind, case_id, context):
                out = super().apply(kind, case_id, context)
                if kind == "kill-application":
                    w = self.world
                    rule = next(p for p in w.db["proposal"] if p["id"] == context["rule"])
                    slot = next(s for s in w.db["slot"] if s["state"] == "sending")
                    due = base.datetime.fromtimestamp(slot["due"], base.IST)
                    for _ in range(deliveries):
                        w._bot(f"{rule['title']} · {due:%d %b %Y, %I:%M %p} IST")
                return out
        return Faults

    def test_the_unknown_outcome_observation_starts_at_the_verified_kill(self):
        marks = {}

        class Faults(base.FakeFaults):
            def apply(self, kind, case_id, context):
                out = super().apply(kind, case_id, context)
                if kind == "kill-application":
                    marks["kill"] = self.world.clock.wall
                return out
        summary, world, ports = self.run_mini("fault-unknown", faults=Faults)
        self.assertEqual(self.states(summary)["M-UNKNOWN"], "FAKE-PASS")
        waits = [t for t in ports.user.correlator.turns.values() if t.kind == "await"]
        first = waits[0]
        self.assertGreaterEqual(first.sent_at, marks["kill"] - 1)        # not the minutes-earlier start of the lease wait
        self.assertGreater(first.sent_at, base.NOW + 100)

    def test_zero_or_one_delivery_is_allowed_two_is_not(self):
        for deliveries, state in ((0, "FAKE-PASS"), (1, "FAKE-PASS"), (2, "FAKE-FAIL")):
            summary, *_ = self.run_mini("fault-unknown", faults=self.kill_with_delivery(deliveries))
            row = next(r for r in summary["results"] if r["id"] == "M-UNKNOWN")
            with self.subTest(deliveries):
                self.assertEqual(row["state"], state, row.get("reason"))
                if state == "FAKE-PASS":
                    self.assertEqual((row["fault"]["observed_deliveries"], row["fault"]["terminal"]), (deliveries, "uncertain"))

    def test_the_kill_instant_must_lie_inside_the_fault_call(self):
        class Faults(base.FakeFaults):
            def apply(self, kind, case_id, context):
                out = super().apply(kind, case_id, context)
                if kind == "kill-application":
                    out["kill_wall"] = self.world.clock.wall - 5000
                return out
        summary, *_ = self.run_mini("fault-unknown", faults=Faults)
        self.assertEqual(self.states(summary)["M-UNKNOWN"], "FAKE-INCONCLUSIVE-FAULT")

    def test_recovery_leaves_the_slot_uncertain_and_any_resend_through_the_post_recovery_window_fails(self):
        class Resending(base.FakeWorld):
            resend_at = None

            def _worker(self):
                super()._worker()
                for slot in self.db["slot"]:
                    if self.resend_at is not None and self.clock.wall >= self.resend_at and slot["state"] == "uncertain":
                        slot["attempts"] += 1                  # the quarantined slot is attempted again after recovery
                        self.db["attempt"].append({"token": str(uuid4()), "slot_id": slot["id"], "outcome": "pending",
                                                   "chat": None, "message": None})

        class Faults(base.FakeFaults):
            def recover(self, kind, fault):
                out = super().recover(kind, fault)
                self.world.resend_at = self.world.clock.wall + 30      # inside the 120 s post-recovery window
                return out
        ok, *_ = self.run_mini("fault-unknown")
        self.assertEqual(self.states(ok)["M-UNKNOWN"], "FAKE-PASS")
        clock = base.Clock()
        world = Resending(clock)
        world.platform_refuse = False
        driver = base.make_driver(world, clock, base.tmpdir(self))
        ex = e2e.Executor(base.MINI, e2e.Ports(base.FakeStack(), driver, base.FakeOracle(world), Faults(world)), base.PINS,
                          tag="L2abcdef", clock=lambda: clock.wall, monotonic=lambda: clock.mono, sleep=clock.sleep)
        summary = ex.run("fault-unknown")
        row = next(r for r in summary["results"] if r["id"] == "M-UNKNOWN")
        self.assertEqual(row["state"], "FAKE-FAIL")
        self.assertIn("(resend)", row["reason"])

    def test_a_message_through_the_post_recovery_window_fails(self):
        class Faults(base.FakeFaults):
            def recover(self, kind, fault):
                out = super().recover(kind, fault)
                self.world.queue.append((self.world.clock.wall + 30, lambda: self.world._ui(message=self.world._bot("late"))))
                return out
        summary, *_ = self.run_mini("fault-unknown", faults=Faults)
        self.assertEqual(self.states(summary)["M-UNKNOWN"], "FAKE-FAIL")

    def test_presend_proves_the_reserved_attempt_and_stays_quarantined_never_retryable(self):
        summary, *_ = self.run_mini("fault-presend")
        row = next(r for r in summary["results"] if r["id"] == "M-PRESEND")
        self.assertEqual(row["state"], "FAKE-PASS")
        fault = row["fault"]
        self.assertEqual((fault["terminal"], fault["retryable"], fault["no_delivery"], fault["no_resend"]),
                         ("uncertain", False, True, True))
        self.assertGreaterEqual(fault["reserved_attempts"], 1)
        self.assertFalse([s for s in row["steps"] if s["action"] == "await"])      # no later delivery is expected

    def test_a_presend_fault_that_never_reached_a_reserved_attempt_is_inconclusive(self):
        class Unreserved(base.FakeWorld):
            def _worker(self):
                super()._worker()
                self.db["delivery_reservation"] = []                 # the attempt row exists but no reservation was made
        clock = base.Clock()
        world = Unreserved(clock)
        world.platform_refuse = False
        driver = base.make_driver(world, clock, base.tmpdir(self))
        ex = e2e.Executor(base.MINI, e2e.Ports(base.FakeStack(), driver, base.FakeOracle(world), base.FakeFaults(world)),
                          base.PINS, tag="L2abcdef", clock=lambda: clock.wall, monotonic=lambda: clock.mono, sleep=clock.sleep)
        row = next(r for r in ex.run("fault-presend")["results"] if r["id"] == "M-PRESEND")
        self.assertEqual(row["state"], "FAKE-INCONCLUSIVE-FAULT")
        self.assertIn("reserved", row["reason"])

    def test_a_delivered_presend_slot_after_recovery_is_a_failure_not_a_pass(self):
        class Faults(base.FakeFaults):
            def recover(self, kind, fault):
                out = super().recover(kind, fault)
                slot = next(s for s in self.world.db["slot"] if s["state"] == "uncertain")
                slot["state"] = "pending"                           # a retry path: the slot is made deliverable again
                slot["due"] = self.world.clock.wall
                return out
        summary, *_ = self.run_mini("fault-presend", faults=Faults)
        self.assertNotEqual(self.states(summary)["M-PRESEND"], "FAKE-PASS")

    def test_the_manifest_expects_no_later_delivery_of_a_faulted_slot(self):
        manifest = json.loads((ROOT / e2e.MANIFEST).read_text())
        cases = {c["id"]: c for c in manifest["cases"]}
        for cid in ("L2-FAULT-PRESEND", "L2-FAULT-UNKNOWN-OUTCOME"):
            case = cases[cid]
            self.assertNotIn("await", [s["action"] for s in case["steps"]], cid)
            self.assertEqual(case["steps"][-1]["action"], "wait", cid)                        # the post-recovery window
            self.assertEqual((case["db"]["slots_sent"], case["db"]["slots_uncertain"]), (0, 1), cid)
            self.assertNotIn("delivery", case)
        mutated = copy.deepcopy(manifest)
        c = next(c for c in mutated["cases"] if c["id"] == "L2-FAULT-PRESEND")
        c["steps"].append({"action": "await", "expect": "reminder", "timeout_s": 300, "contains": "L2 gong {tag}"})
        c["delivery"] = {"capture": "gong"}
        with self.assertRaises(e2e.PlanRefused):
            e2e.load_manifest(ROOT, json.dumps(mutated).encode())

    def test_the_late_reply_is_correlated_with_its_original_update_by_the_closing_fetch(self):
        summary, *_ = self.run_mini_facts()
        late = next(r for r in summary["results"] if r["id"] == "M-LATE")
        self.assertEqual((late["state"], late["late_reply"], late["proof"]["late_correlated"]), ("FAKE-PASS", 1, True))

    def test_a_late_reply_that_is_not_the_original_updates_receipt_fails(self):
        def foreign_late(world):
            real = world._handle_text

            def handle(text, update):
                real(text, update)
                if text == "/help":
                    world.sent_facts[-1]["text_sha256"] = sha("some other text")   # the bot's own record disagrees
            world._handle_text = handle
        summary, *_ = self.run_mini_facts(mutate=foreign_late)
        late = next(r for r in summary["results"] if r["id"] == "M-LATE")
        self.assertNotEqual(late["state"], "FAKE-PASS")


# --- cross-API correlation inside the executor (item 6) -----------------------------------------------------------------
class ExecutorCorrelation(Runs, unittest.TestCase):
    def test_every_turn_of_a_full_journey_is_correlated_when_bot_facts_exist(self):
        summary, world, ports = self.run_mini_facts()
        states = {r["id"]: r["state"] for r in summary["results"]}
        self.assertEqual(set(states.values()), {"FAKE-PASS"}, summary["results"][-2:])
        self.assertTrue(all(r["proof"].get("correlated") or r["proof"].get("late_correlated")
                            for r in summary["results"] if "proof" in r))

    def test_a_live_run_without_bot_side_facts_is_inconclusive_never_a_pass(self):
        summary, *_ = self.run_mini_facts(live=True, facts=False)
        self.assertEqual(summary["results"][0]["state"], "INCONCLUSIVE")
        self.assertIn("correlation facts", summary["results"][0]["reason"])

    def test_a_missing_or_surprising_bot_update_stops_the_run(self):
        def drop(world):
            real = world.facts
            world.facts = lambda: dict(real(), updates=[])
        summary, *_ = self.run_mini_facts(mutate=drop)
        self.assertEqual(summary["results"][0]["state"], "FAKE-INCONCLUSIVE")

        def extra(world):
            real = world.facts
            world.facts = lambda: dict(real(), updates=real()["updates"] + [
                base_update(500, text="surprise", date=world.clock.wall)])
        summary, *_ = self.run_mini_facts(mutate=extra)
        self.assertNotEqual(summary["results"][0]["state"], "FAKE-PASS")

    def test_the_press_of_a_token_that_the_bot_never_saw_is_not_correlated(self):
        def rename(world):
            real = world.facts

            def facts():
                out = real()
                for u in out["updates"]:
                    if u["kind"] == "callback":
                        u["data"] = "confirm/" + uuid()
                return out
            world.facts = facts
        summary, *_ = self.run_mini_facts(mutate=rename)
        states = {r["id"]: r["state"] for r in summary["results"]}
        self.assertNotEqual(states["M-APPROVE"], "FAKE-PASS")

    def test_a_substituted_callback_origin_fails_even_when_the_token_matches(self):
        def substitute(world):
            observed = world.facts

            def facts():
                out = observed()
                for update in out["updates"]:
                    if update["kind"] == "callback":
                        update["message_id"] += 1000
                return out

            world.facts = facts

        summary, *_ = self.run_mini_facts(mutate=substitute)
        row = next(r for r in summary["results"] if r["id"] == "M-APPROVE")
        self.assertEqual(row["state"], "FAKE-FAIL")
        self.assertIn("exact pressed message", row["reason"])

    def test_unequal_id_domains_are_reported_even_when_the_mapping_itself_is_unique(self):
        summary, *_ = self.run_mini_facts(mutate=lambda w: setattr(w, "id_offset", 1000))
        self.assertEqual(summary["results"][0]["state"], "FAKE-INCONCLUSIVE")
        self.assertEqual(summary["domain_equality"], "unproven")


# --- lunar expectation producer (F8) ------------------------------------------------------------------------------------
class LunarExpectation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw, cls.index, cls.files = lunar_fixture.load(ROOT)

    def test_the_producer_derives_the_first_date_from_the_reviewed_fixture_alone(self):
        out = lunar_fixture.expected_inputs(ROOT)
        self.assertEqual(out["expected_first_dates"], {"lunar-first": "2027-01-19"})
        self.assertEqual(out["expected_first_dates"]["lunar-first"], lunar_fixture.MATERIALIZED_SHUKLA[0])
        self.assertNotEqual(out["expected_first_dates"]["lunar-first"], lunar_fixture.INCIDENT_SHUKLA[0])  # 12-20 is historical
        source = Path(lunar_fixture.__file__).read_text()
        self.assertNotRegex(source, r"(?m)^\s*(?:from|import)\s+(?:dincharya|tools\.uat\.comprehension)\b")
        self.assertEqual(out["expected_first_dates_source"]["profile"], "incident/purnimanta-11")

    def test_a_tampered_or_inconsistent_review_source_refuses_instead_of_producing_a_date(self):
        def variant(mutate, name="incident/purnimanta-11"):
            files = dict(self.files)
            profile = json.loads(files[f"{name}.profile"])
            mutate(profile)
            files[f"{name}.profile"] = json.dumps(profile).encode()
            return files
        shifted = variant(lambda p: p["forecasts"][0].update(day="2026-12-21"))
        with self.assertRaises(tgt.TargetRefused):
            lunar_fixture.first_date_from_files(shifted)                      # differs from the pinned Delhi expectation
        early = variant(lambda p: p.update(forecasts=[dict(p["forecasts"][0], day="2026-12-15")] + p["forecasts"][1:]))
        with self.assertRaises(tgt.TargetRefused):
            lunar_fixture.first_date_from_files(early)
        twin = variant(lambda p: p["forecasts"][1].update(day="2027-01-20"), "incident/amanta-11")
        with self.assertRaises(tgt.TargetRefused):
            lunar_fixture.first_date_from_files(twin)                         # the Amanta twin must agree
        rule = variant(lambda p: p["rule"].update(ordinal=12))
        with self.assertRaises(tgt.TargetRefused):
            lunar_fixture.first_date_from_files(rule)
        empty = variant(lambda p: p.update(forecasts=[]))
        with self.assertRaises(tgt.TargetRefused):
            lunar_fixture.first_date_from_files(empty)

    def test_the_plan_carries_the_expectation_and_a_missing_fixture_carries_none(self):
        plan, _ = e2e.build_plan(ROOT)
        self.assertEqual(plan["lunar_fixture"]["expected_first_dates"], {"lunar-first": "2027-01-19"})
        with unittest.mock.patch.object(lunar_fixture, "load", side_effect=FileNotFoundError):
            inputs = e2e._lunar_inputs(ROOT)
        self.assertNotIn("expected_first_dates", inputs)
        self.assertIn("fixture_blocker", inputs)

    def test_l2r_expectation_runbook_window_and_successor_clock_share_one_source(self):
        """The L2R first date, the plan's clock window and NATIVE-TELEGRAM.md all derive from FIXTURE_CLOCK."""
        first, last = lunar_fixture.FIXTURE_CLOCK
        out = lunar_fixture.expected_inputs(ROOT)["expected_first_dates"]["lunar-first"]
        self.assertEqual(out, lunar_fixture.MATERIALIZED_SHUKLA[0])
        self.assertGreaterEqual(date.fromisoformat(out), last)
        self.assertIn(lunar_fixture.INCIDENT_SHUKLA[0], lunar_fixture.INCIDENT_SHUKLA)  # historical datum is retained
        self.assertLess(date.fromisoformat(lunar_fixture.INCIDENT_SHUKLA[0]), first)
        plan, _ = e2e.build_plan(ROOT)
        self.assertEqual(plan["lunar_fixture"]["fixture_clock_ist_half_open"], [first.isoformat(), last.isoformat()])
        self.assertEqual(plan["lunar_fixture"]["expected_first_dates"], {"lunar-first": out})
        text = (ROOT / "tools/uat/isolated/NATIVE-TELEGRAM.md").read_text()
        line = next(l for l in text.splitlines() if l.startswith("4. **Lunar clock:**"))
        last_day = (last - timedelta(days=1)).isoformat()
        self.assertIn(first.isoformat(), line)
        self.assertIn(last_day, line)
        self.assertIn(f"[{first.isoformat()}, {last.isoformat()})", line)
        self.assertNotIn("20 Dec 2026", line)

    def lunar_manifest(self):
        manifest = copy.deepcopy(base.MINI)
        case = {"id": "M-LUNAR", "category": "lunar-scheduling", "evidence": "live-telegram", "l1": ["CIV-BIND"],
                "limits": {"messages": 1, "callbacks": 1, "replies_per_turn": 2, "turn_timeout_s": 30},
                "steps": [{"action": "send", "text": "Schedule orbit {tag} every day at 6:30 AM; none", "expect": "preview",
                           "capture": "o", "at": "06:30", "date": "lunar-first"},
                          {"action": "click", "target": "o", "control": "confirm", "expect": "receipt-confirmed"}],
                "db": {"proposals_active": 1, "cursor": 2}}
        manifest["cases"].append(case)
        manifest["runs"]["lunar"] = ["M-LUNAR"]
        return manifest

    def run_lunar(self, expected):
        clock = base.Clock()
        world = base.FakeWorld(clock)
        world.platform_refuse = False
        driver = base.make_driver(world, clock, base.tmpdir(self))
        ports = e2e.Ports(base.FakeStack(), driver, base.FakeOracle(world), base.FakeFaults(world))
        ex = e2e.Executor(self.lunar_manifest(), ports, base.PINS, tag="L2abcdef", clock=lambda: clock.wall,
                          monotonic=lambda: clock.mono, sleep=clock.sleep, expected_dates=expected)
        return ex.run("lunar")["results"][0], clock

    def test_a_lunar_case_has_a_real_expectation_or_it_is_inconclusive(self):
        probe, clock = self.run_lunar(None)
        self.assertEqual(probe["state"], "FAKE-INCONCLUSIVE")                 # absent producer output: INCONCLUSIVE
        tomorrow = (base.datetime.fromtimestamp(clock.wall, base.IST) + base.timedelta(days=1)).date().isoformat()
        good, _ = self.run_lunar({"lunar-first": tomorrow})
        self.assertEqual(good["state"], "FAKE-PASS", good.get("reason"))
        self.assertEqual(good["steps"][0]["date_source"], "fixture-producer")
        wrong, _ = self.run_lunar({"lunar-first": "2027-03-03"})
        self.assertEqual(wrong["state"], "FAKE-FAIL")
        past, _ = self.run_lunar({"lunar-first": "2020-01-01"})
        self.assertEqual(past["state"], "FAKE-FAIL")
        for junk in ({"lunar-first": 5}, {"lunar-first": "tomorrow"}, {}):
            self.assertEqual(self.run_lunar(junk)[0]["state"], "FAKE-INCONCLUSIVE")


# --- aggregate (F10) ----------------------------------------------------------------------------------------------------
CLEAN = {"rules": {"owned": 0, "foreign": 0}, "stop": {"application": "exited", "postflight": "resolved", "secrets": "removed"},
         "disconnect": "done", "teardown": {"status": "clean", "containers_removed": 3, "networks_removed": 3}}


class Aggregate(Runs, unittest.TestCase):
    manifest, manifest_digest = e2e.load_manifest(ROOT)
    digests = {r: e2e.sha256(r.encode()) for r in e2e.MANDATORY_RUNS}
    binding = {"candidate": "a" * 40, "manifest_sha256": manifest_digest, "approval_digests": digests}

    def summary(self, run):
        cases = {c["id"]: c for c in self.manifest["cases"]}
        results, updates, next_id = [], [], 100
        for cid in self.manifest["runs"][run]:
            c = cases[cid]
            steps = []
            for st in c["steps"]:
                base_row = {"action": st["action"], "expect": st.get("expect")}
                if st["action"] in ("send", "click") and st.get("expect") == "late":
                    steps.append(base_row | {"update": None, "turn_state": "uncertain", "observed": [], "edits": []})
                elif st["action"] in ("send", "click"):
                    row = base_row | {"update": next_id, "turn_state": "closed", "nonce": uuid4().hex, "edits": [],
                                      "observed": [st["expect"]]}
                    if st["expect"] == "answer-only":
                        row |= {"observed": [], "answer_level": "application", "answer_class": st["answer"]}
                    if st["expect"] == "refused-or-no-effect":
                        row |= {"observed": [], "answer_level": "application"}
                    if st.get("date") == "lunar-first":
                        row["date_source"] = "fixture-producer"
                    steps.append(row)
                    updates.append(next_id)
                    next_id += 1
                elif st["action"] in ("fault", "recover"):
                    steps.append(base_row | {"verified": True})
                elif st["action"] == "await":
                    steps.append(base_row | {"turn_state": "closed", "nonce": uuid4().hex, "observed": ["reminder"],
                                             "edits": [], "slot": "bound", "receipt_path": "journal"})
                else:
                    steps.append(base_row | {"turn_state": "closed", "nonce": uuid4().hex, "observed": [], "edits": []})
            row = {"id": cid, "state": "OFFLINE-NEGATIVE" if c["evidence"] == "offline-negative-evidence" else "PASS",
                   "category": c["category"], "evidence": c["evidence"], "steps": steps}
            if cid == "L2-FAULT-LATE-REPLY":
                row |= {"late_reply": 1, "update": next_id, "proof": {"late_correlated": True}}
                updates.append(next_id)
                next_id += 1
            elif row["state"] == "PASS":
                row["proof"] = {"db_verified": True, "cursor_verified": True, "rule_verified": "rule" in c, "correlated": True,
                                "turns_bound": sum(1 for x in steps if x.get("nonce"))}
                if "fault" in c:
                    row["fault"] = ({"kind": "disconnect-egress", "terminal": "uncertain", "retryable": False,
                                     "no_delivery": True, "no_resend": True, "window_closed_uncertain": True,
                                     "post_recovery_deliveries": 0, "reserved_attempts": 1, "attempts_after": 1}
                                    if c["fault"]["kind"] == "disconnect-egress" else
                                    {"kind": "kill-application", "terminal": "uncertain", "no_resend": True,
                                     "window_closed_uncertain": True, "post_recovery_deliveries": 0,
                                     "observed_deliveries": 0})
            results.append(row)
        return {"run": run, "provenance": "live", "run_verdict": "COMPLETE", "results": results,
                "case_order": list(self.manifest["runs"][run]), "cleanup": copy.deepcopy(CLEAN), "updates": updates,
                "binding": {"run": run, "candidate": "a" * 40, "manifest_sha256": self.manifest_digest,
                            "approval_digest": self.digests[run]}}

    def good(self):
        return [self.summary(r) for r in e2e.MANDATORY_RUNS]

    def verdict(self, summaries, **kw):
        return e2e.level2_verdict(summaries, self.manifest, binding=kw.get("binding", self.binding))

    def row(self, summaries, cid):
        return next(r for s in summaries for r in s["results"] if r["id"] == cid)

    def test_a_complete_evidence_set_passes_and_labels_the_offline_case_apart(self):
        verdict = self.verdict(self.good())
        self.assertEqual(verdict["level2"], "PASS", verdict["invalid_runs"])
        self.assertEqual((verdict["offline_cases"], verdict["uncovered_cases"], verdict["offline_only"]),
                         (["L2-FOREIGN-ACTOR"], [], ["foreign-actor"]))
        self.assertFalse(any(r["id"] == "L2-FOREIGN-ACTOR" for s in self.good() for r in s["results"]))

    def test_every_missing_piece_of_evidence_blocks_the_pass(self):
        """Review probe: PASS with one update per profile, platform refusals and no late-reply or fault evidence."""
        def drop_proof(s): del self.row([s], "L2-CIVIL-DAILY-APPROVE")["proof"]

        def drop_late(s): self.row([s], "L2-FAULT-LATE-REPLY").pop("proof")

        mutations = {
            "no-proof-block": (0, drop_proof),
            "oracle-counts-unverified": (0, lambda s: self.row([s], "L2-CLARIFY")["proof"].update(db_verified=False)),
            "cursor-unverified": (0, lambda s: self.row([s], "L2-CLARIFY")["proof"].update(cursor_verified=False)),
            "rule-outcome-unverified": (0, lambda s: self.row([s], "L2-CIVIL-DAILY-APPROVE")["proof"].update(rule_verified=False)),
            "correlation-not-proven": (0, lambda s: self.row([s], "L2-CLARIFY")["proof"].update(correlated=False)),
            "turn-bindings-count": (0, lambda s: self.row([s], "L2-CLARIFY")["proof"].update(turns_bound=1)),
            "a-step-never-closed": (0, lambda s: self.row([s], "L2-CLARIFY")["steps"][0].update(turn_state="uncertain")),
            "a-nonce-reused": (0, lambda s: self.row([s], "L2-CLARIFY")["steps"][1].update(
                nonce=self.row([s], "L2-CLARIFY")["steps"][0]["nonce"])),
            "no-nonce": (0, lambda s: self.row([s], "L2-CLARIFY")["steps"][0].pop("nonce")),
            "expected-class-not-observed": (0, lambda s: self.row([s], "L2-CLARIFY")["steps"][0].update(observed=["read"])),
            "late-reply-uncorrelated": (0, drop_late),
            "late-reply-count": (0, lambda s: self.row([s], "L2-FAULT-LATE-REPLY").update(late_reply=2)),
            "late-turn-not-timed-out": (0, lambda s: self.row([s], "L2-FAULT-LATE-REPLY")["steps"][0].update(turn_state="closed")),
            "reminder-not-bound-to-its-slot": (0, lambda s: self.row([s], "L2-REMINDER-DELIVERY")["steps"][2].update(slot="unbound")),
            "reminder-without-the-journal-path": (0, lambda s: self.row([s], "L2-REMINDER-DELIVERY")["steps"][2].update(
                receipt_path="slot-and-attempt")),
            "wait-recorded-a-delivery": (0, lambda s: self.row([s], "L2-REMINDER-DELIVERY")["steps"][3].update(observed=["reminder"])),
            "lunar-date-not-from-the-producer": (0, lambda s: self.row([s], "L2-LUNAR-SCHEDULE-APPROVE")["steps"][1].pop("date_source")),
            "duplicate-press-without-an-application-answer": (0, lambda s: self.row([s], "L2-DUPLICATE-CALLBACK")["steps"][2].update(
                answer_level="platform-refused", update=None)),
            "every-action-marked-a-platform-refusal": (0, lambda s: [st.update(answer_level="platform-refused", update=None)
                                                                      for r in s["results"] for st in r["steps"]]),
            "platform-negative-state": (0, lambda s: self.row([s], "L2-WRONG-ORIGIN-CALLBACK").update(state="PLATFORM-NEGATIVE")),
            "a-step-lost": (0, lambda s: self.row([s], "L2-CLARIFY")["steps"].pop()),
            "no-fault-block": (1, lambda s: self.row([s], "L2-FAULT-PRESEND").pop("fault")),
            "presend-never-reserved": (1, lambda s: self.row([s], "L2-FAULT-PRESEND")["fault"].update(reserved_attempts=0)),
            "presend-claims-retryable": (1, lambda s: self.row([s], "L2-FAULT-PRESEND")["fault"].update(retryable=True)),
            "presend-resend-unproven": (1, lambda s: self.row([s], "L2-FAULT-PRESEND")["fault"].update(no_resend=False)),
            "presend-not-quarantined": (1, lambda s: self.row([s], "L2-FAULT-PRESEND")["fault"].update(terminal="sent")),
            "unknown-two-deliveries": (2, lambda s: self.row([s], "L2-FAULT-UNKNOWN-OUTCOME")["fault"].update(observed_deliveries=2)),
            "unknown-post-window-delivery": (2, lambda s: self.row([s], "L2-FAULT-UNKNOWN-OUTCOME")["fault"].update(
                post_recovery_deliveries=1)),
            "unknown-window-not-closed": (2, lambda s: self.row([s], "L2-FAULT-UNKNOWN-OUTCOME")["fault"].update(
                window_closed_uncertain=False)),
            "fault-step-unverified": (2, lambda s: self.row([s], "L2-FAULT-UNKNOWN-OUTCOME")["steps"][2].update(verified=False)),
            "one-update-per-profile": (0, lambda s: s.update(updates=s["updates"][:1])),
            "wrong-fault-kind": (1, lambda s: self.row([s], "L2-FAULT-PRESEND")["fault"].update(kind="kill-application")),
        }
        for name, (index, change) in mutations.items():
            summaries = self.good()
            change(summaries[index])
            with self.subTest(name):
                self.assertEqual(self.verdict(summaries)["level2"], "NOT-PASSED", name)

    def test_the_expected_per_profile_approval_digest_is_required_and_exclusive(self):
        summaries = self.good()
        summaries[1]["binding"]["approval_digest"] = summaries[0]["binding"]["approval_digest"]
        self.assertEqual(self.verdict(summaries)["level2"], "NOT-PASSED")
        summaries = self.good()
        summaries[2]["binding"].pop("approval_digest")
        self.assertEqual(self.verdict(summaries)["level2"], "NOT-PASSED")
        with self.assertRaises(e2e.PlanRefused):
            self.verdict(self.good(), binding={"candidate": "a" * 40, "manifest_sha256": "b" * 64,
                                               "approval_digests": {"main": "x" * 64}})

    def test_a_case_outside_every_mandatory_run_or_an_offline_pass_in_a_live_run_cannot_pass(self):
        manifest = copy.deepcopy(self.manifest)
        manifest["runs"]["main"].remove("L2-CLARIFY")
        verdict = e2e.level2_verdict(self.good(), manifest, binding=self.binding)
        self.assertEqual(verdict["uncovered_cases"], ["L2-CLARIFY"])
        self.assertEqual(verdict["level2"], "NOT-PASSED")
        summaries = self.good()
        summaries[0]["results"][0]["evidence"] = "offline-negative-evidence"           # relabelling a live case offline
        self.assertEqual(self.verdict(summaries)["level2"], "NOT-PASSED")
        summaries = self.good()
        summaries[0]["results"][0]["state"] = "OFFLINE-NEGATIVE"
        self.assertEqual(self.verdict(summaries)["level2"], "NOT-PASSED")

    def test_the_executor_emits_the_proof_the_aggregate_demands(self):
        """A fake run produces exactly the evidence fields the aggregate checks (it is still never Level 2: not live)."""
        summary, *_ = self.run_mini_facts("fault-presend")
        row = next(r for r in summary["results"] if r["id"] == "M-PRESEND")
        self.assertEqual(set(row["proof"]), {"db_verified", "cursor_verified", "rule_verified", "turns_bound", "correlated"})
        self.assertTrue(row["proof"]["correlated"])
        mini = base.MINI
        for r in summary["results"]:
            case = next(c for c in mini["cases"] if c["id"] == r["id"])
            nonces = set()
            problems = e2e._case_problems(r | {"state": "PASS"}, case, nonces, mini)
            self.assertEqual(problems, [], (r["id"], problems))


if __name__ == "__main__":
    unittest.main()
