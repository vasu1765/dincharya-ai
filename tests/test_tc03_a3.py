"""TC03-A3: the production transport-intent source (T-07a). The REAL product worker path is the text formatter."""
from hashlib import sha256
import copy
import unittest
from uuid import uuid4

from dincharya.attended_gateway import identity, positive, private
from dincharya.authority_journal import canonical
from dincharya.journal_delivery import DeliveryEvidence
from dincharya.journal_runtime import RuntimeCustody
from tests import test_uat_isolated_telegram_e2e as base
from tools.uat.isolated.telegram import l2r_protocol as proto
from tools.uat.isolated.telegram.l2r_protocol import GuestOutcome
from tools.uat.isolated.vm import fault_controller, guest_adapters, transport_intent

RULE = "11111111-1111-4111-8111-111111111111"
OPERATION = "22222222-2222-4222-8222-222222222222"
LEASE = "33333333-3333-4333-8333-333333333333"
CHAT, BOT = base.USER, base.BOT
STARTS = "2026-12-10 12:00:00+00"           # 17:30 IST
TITLE = "L2 drum t0123456"
EXPECTED = f"{TITLE} · 10 Dec 2026, 05:30 PM IST"       # the reviewed worker format, written out by hand
DIGEST = sha256(EXPECTED.encode()).hexdigest()


def pending_snapshot(*, title=TITLE, state="active", slot_state="pending", attempts=0, chat=CHAT):
    snap = base.empty_snapshot(777)
    occurrence = str(uuid4())
    snap["proposal"] = [{"id": RULE, "request_id": 9, "title": title, "state": state, "frequency": "once",
                         "starts": "2026-12-10", "at_time": "17:30:00", "offsets": [0], "revision": 1}]
    snap["ui_call"] = [{"id": 1, "proposal": RULE, "reply_update": 10, "method": "sendMessage", "state": "received",
                        "chat": chat, "message": 5}]
    snap["occurrence"] = [{"id": occurrence, "rule": RULE, "starts": STARTS, "enabled": True}]
    snap["slot"] = [{"id": 5, "occurrence": occurrence, "minutes": 0, "due": 1.0, "state": slot_state,
                     "attempts": attempts, "chat": None, "message": None}]
    return snap


def reserved_snapshot(**extra):
    snap = pending_snapshot()
    snap["slot"][0].update(state="sending", attempts=1)
    snap["attempt"] = [{"token": LEASE, "slot_id": 5, "outcome": None, "chat": CHAT, "message": None}]
    snap["delivery_reservation"] = [{"operation": OPERATION, "rule": RULE, "starts": STARTS, "minutes": 0, "attempt": 1,
                                     "lease": LEASE, "intent_sha256": "a" * 64} | extra]
    return snap


class Reader:
    def __init__(self, snapshot):
        self.value = snapshot

    def snapshot(self, deadline):
        return copy.deepcopy(self.value)


def reservations(reader, source):
    cluster = type("C", (), {"identity": lambda s: {"system_id": "9977766"}})()
    return guest_adapters.SnapshotReservations(reader, cluster, intent=source)


def source():
    return transport_intent.ProductionTransportIntent(bot_id=BOT)


class Witness:
    def __init__(self, snapshot):
        self.reader = Reader(snapshot)
        self.source = source()
        self.reservations = reservations(self.reader, self.source)
        self.witness = guest_adapters.GuestTransportWitness(lambda rule: self.reservations.reservation(rule), wall=lambda: 1.0)


class DerivationEqualsTheProductWorker(unittest.TestCase):
    def test_text_is_what_the_real_worker_closure_sends(self):
        """An independent run of the REAL `RuntimeCustody.worker` with a recording `record` (a valid Bot API echo)."""
        sent = []
        epoch = str(uuid4())

        class Cur:
            def __init__(self, row):
                self.row = row

            def fetchone(self):
                return self.row

        class Conn:
            autocommit = True
            info = type("I", (), {"transaction_status": 0})()

            def __init__(self, rows):
                self.rows = rows

            def execute(self, statement, args=()):
                return Cur(next(row for key, row in self.rows.items() if key in statement))

        class Journal:
            head = {"authority_epoch": epoch}
            records = []

            def require_authority_tip(self):
                pass

            def begin(self, event, obj, evidence, operation_id):
                return {key: None for key in ("version", "stream_id", "recovery_generation", "sequence", "previous_digest",
                                              "operation_id", "authority_epoch", "writer_role", "event", "phase", "object",
                                              "evidence", "auth_tag")}

            def reminder_outcome(self, *a):
                pass

        class Receipts:
            def record(self, claim, operation, payload):
                return DeliveryEvidence("sent", payload, "tag")

            def authenticate(self, *a):
                return True

        from datetime import datetime, timezone
        start = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
        worker = Conn({"journal_test_claim": (epoch, RULE, start, 0, LEASE, 1), "journal_reminder_body": (CHAT, TITLE),
                       "journal_test_finish": (True,)})
        attestor = Conn({"journal_test_reserve": (True,), "journal_test_attest_outcome": (True,)})

        def record(method, body):
            sent.append((method, body))
            return {"ok": True, "result": {"from": {"id": BOT, "is_bot": True}, "chat": {"id": CHAT, "type": "private"},
                                           "message_id": 41, "text": body["text"]}}

        RuntimeCustody(journal=Journal(), tip=None, attestor=attestor, operator=None, receipts=Receipts()).worker(
            worker, record, CHAT, BOT)()
        self.assertEqual(len(sent), 1)
        method, body = sent[0]
        self.assertEqual((method, body["chat_id"], body["text"]), ("sendMessage", CHAT, EXPECTED))
        derived = source().establish(RULE, pending_snapshot(), chat=CHAT)
        self.assertEqual(derived, {"chat_id": CHAT, "text_sha256": sha256(body["text"].encode()).hexdigest()})
        self.assertEqual(derived["text_sha256"], DIGEST)

    def test_the_captured_body_is_exactly_the_product_body(self):
        body = transport_intent.product_reminder_body(chat_id=CHAT, bot_id=BOT, title=TITLE,
                                                      starts_utc=__import__("datetime").datetime(2026, 12, 10, 12, 0, tzinfo=__import__("datetime").timezone.utc),
                                                      minutes=0, rule=RULE)
        self.assertEqual(body, {"method": "sendMessage", "chat_id": CHAT, "text": EXPECTED})


class HoldOnlyTheExactSend(unittest.TestCase):
    def armed(self):
        w = Witness(reserved_snapshot())
        w.source.establish(RULE, pending_snapshot(), chat=CHAT)
        w.witness.arm(RULE)
        return w

    def test_matching_send_is_held(self):
        w = self.armed()
        w.witness.observe_request("sendMessage", CHAT, EXPECTED)
        self.assertTrue(w.witness.observe_response(77, 100.0))
        self.assertEqual([e["kind"] for e in w.witness.events()], ["send-begin", "transport-ack", "barrier-held"])
        self.assertEqual(w.witness.sent_fact()["text_sha256"], DIGEST)

    def test_same_chat_different_text_is_forwarded_and_recorded(self):
        w = self.armed()
        w.witness.observe_request("sendMessage", CHAT, EXPECTED + "!")
        self.assertFalse(w.witness.observe_response(78, 100.0))
        self.assertEqual(w.witness.events(), [])
        self.assertEqual(len(w.witness.sent_facts()), 1)

    def test_different_chat_same_text_is_forwarded_and_recorded(self):
        w = self.armed()
        w.witness.observe_request("sendMessage", CHAT + 1, EXPECTED)
        self.assertFalse(w.witness.observe_response(79, 100.0))
        self.assertEqual((w.witness.events(), len(w.witness.sent_facts())), ([], 1))

    def test_other_method_is_forwarded(self):
        w = self.armed()
        w.witness.observe_request("editMessageText", CHAT, EXPECTED)
        self.assertFalse(w.witness.observe_response(80, 100.0))

    def test_a_reservation_for_another_occurrence_or_operation_is_never_held(self):
        for extra in ({"minutes": 15}, {"starts": "2026-12-10 13:00:00+00"}):
            w = Witness(reserved_snapshot(**extra))
            w.source.establish(RULE, pending_snapshot(), chat=CHAT)
            w.witness.arm(RULE)
            w.witness.observe_request("sendMessage", CHAT, EXPECTED)
            self.assertFalse(w.witness.observe_response(81, 1.0), extra)
        w = self.armed()
        w.witness.observe_request("sendMessage", CHAT, EXPECTED)               # pins the first reservation
        w.witness.observe_failure()
        w.reader.value["delivery_reservation"][0]["operation"] = "44444444-4444-4444-8444-444444444444"
        w.reader.value["slot"][0]["attempts"] = 1
        self.assertIsNone(w.source(RULE, w.reader.value["delivery_reservation"][0]))

    def test_no_establishment_means_no_hold(self):
        w = Witness(reserved_snapshot())
        w.witness.arm(RULE)
        w.witness.observe_request("sendMessage", CHAT, EXPECTED)
        self.assertFalse(w.witness.observe_response(82, 1.0))


class ArmRefusesWithoutAnExactIdentity(unittest.TestCase):
    def refuses(self, snapshot, chat=CHAT, **kw):
        s = transport_intent.ProductionTransportIntent(bot_id=kw.pop("bot", BOT))
        with self.assertRaises(GuestOutcome):
            s.establish(RULE, snapshot, chat=chat)
        self.assertEqual(s.established, {})

    def test_each_missing_or_inexact_field_refuses(self):
        self.refuses(pending_snapshot(), chat=None)
        self.refuses(pending_snapshot(), chat="7")
        self.refuses(pending_snapshot(), chat=BOT)
        self.refuses(pending_snapshot(), chat=CHAT + 1)                      # not the chat of the rule's conversation
        self.refuses(pending_snapshot(chat=None))                            # no conversation row names a chat
        self.refuses(pending_snapshot(title=""))
        self.refuses(pending_snapshot(title="drum t0123456"))                # not the manifest case's L2 drum title
        self.refuses(pending_snapshot(state="paused"))
        self.refuses(pending_snapshot(slot_state="sending", attempts=1))     # already reserved: too late to arm
        self.refuses(pending_snapshot(attempts=2))
        self.refuses(base.empty_snapshot(1))                                 # unknown rule
        two = pending_snapshot()
        two["slot"].append(dict(two["slot"][0], id=6))
        self.refuses(two)                                                    # ambiguous slot
        dis = pending_snapshot()
        dis["occurrence"][0]["enabled"] = False
        self.refuses(dis)
        bad = pending_snapshot()
        bad["occurrence"][0]["starts"] = "2026-12-10 12:00:00.5+00"
        self.refuses(bad)
        bad["occurrence"][0]["starts"] = "2026-12-10 12:00:00"
        self.refuses(bad)
        with self.assertRaises(GuestOutcome):
            transport_intent.ProductionTransportIntent(bot_id=None)

    def test_controller_refuses_to_arm_and_stays_unarmed(self):
        reader = Reader(base.empty_snapshot(1))
        res = reservations(reader, source())
        witness = type("W", (), {"armed": [], "arm": lambda s, rule: s.armed.append(rule)})()
        controller = fault_controller.WorkerFaultController(witness, None, None, res, None, mono=lambda: 1.0, wall=lambda: 2.0)
        with self.assertRaises(GuestOutcome):
            controller.handle("arm-fault", {"kind": "kill-application", "rule": RULE, "chat": CHAT}, 0)
        self.assertEqual((witness.armed, controller.rule), ([], None))
        reader.value = pending_snapshot()
        with self.assertRaises(GuestOutcome):                                # the host did not send the chat
            controller.handle("arm-fault", {"kind": "kill-application", "rule": RULE}, 0)
        self.assertEqual(witness.armed, [])
        self.assertTrue(controller.handle("arm-fault", {"kind": "kill-application", "rule": RULE, "chat": CHAT}, 0)["verified"])
        self.assertEqual(witness.armed, [RULE])


class ProductionWiring(unittest.TestCase):
    def test_the_native_adapters_use_the_production_source_by_default(self):
        self.assertIsNotNone(guest_adapters.ADAPTERS.transport_intent_factory)
        self.assertIsNone(guest_adapters.ADAPTERS.transport_intent)
        built = guest_adapters.ADAPTERS.transport_intent_factory(
            guest_adapters.AppConfig("l", "/s", "d", "api.telegram.org", BOT))
        self.assertIsInstance(built, transport_intent.ProductionTransportIntent)
        with self.assertRaises(GuestOutcome):
            guest_adapters.ADAPTERS.transport_intent_factory(guest_adapters.AppConfig("l", "/s", "d", "h"))

    def test_the_arm_request_carries_only_a_synthetic_chat_for_the_kill_arm(self):
        proto._args_arm({"kind": "kill-application", "rule": RULE, "chat": CHAT})
        for args in ({"kind": "kill-application", "rule": RULE, "chat": "1"}, {"kind": "kill-application", "rule": RULE, "chat": 0},
                     {"kind": "pause-application", "chat": CHAT}, {"kind": "disconnect-egress", "rule": RULE, "chat": CHAT}):
            with self.assertRaises(Exception):
                proto._args_arm(args)

    def test_manifest_case_marker(self):
        self.assertEqual(transport_intent.case_marker(), "L2 drum")


if __name__ == "__main__":
    unittest.main()
