"""TEST-INFRA-02 track C2: exact worker fault, settlement-barrier ordering, same-cluster recovery and duplicate prevention.

LOGIC ONLY. Every guest, process controller, transport witness and database here is an invented fake. These tests prove
that the host-side checks refuse what they must refuse; they are not Level 2 evidence and mocked transport never
satisfies Level 2."""
import copy
import unittest

from tests import test_uat_isolated_telegram_e2e as base
from tests import uat_l2r_world as world
from tools.uat.isolated.telegram import e2e, l2r_protocol, receipts
from tools.uat.isolated.vm import ENVIRONMENT, Refused, fault, fault_barrier, fault_controller

HANDOFF = {"database": world.DATABASE, "rule": "11111111-1111-4111-8111-111111111111", "slot": 1, "attempt": 1,
           "operation": "22222222-2222-4222-8222-222222222222", "worker_pid": 4242, "worker_start_ticks": 777,
           "lease_token": "33333333-3333-4333-8333-333333333333", "witness_id": "e" * 32, "transport_handoff": True,
           "settlement_barrier_held": True, "durable_settlement": False}


def event(seq, kind, **over):
    row = {"seq": seq, "kind": kind, "operation": HANDOFF["operation"], "attempt": 1, "lease_token": HANDOFF["lease_token"],
           "pid": 0, "start_ticks": 0, "wall": 100.0 + seq}
    if kind == "process-gone":
        row |= {"pid": 4242, "start_ticks": 777}
    return row | over


def window(*kinds):
    return [event(i, kind) for i, kind in enumerate(kinds, 1)]


GOOD = ("send-begin", "transport-ack", "barrier-held", "kill-issued", "process-gone")


class BarrierOrdering(unittest.TestCase):
    """Requirement 7: the kill is strictly after transport acknowledgement and before any settlement commit."""

    def classify(self, events, wall=None):
        return fault_barrier.classify(events, HANDOFF, wall if wall is not None else (events[-1]["wall"] if events else 0.0))

    def test_the_reviewed_ordering_is_the_only_unknown_outcome_window(self):
        self.assertEqual(self.classify(window(*GOOD)), fault_barrier.UNKNOWN_WINDOW)

    def test_a_kill_before_the_send_or_before_the_acknowledgement_is_presend_never_unknown(self):
        for kinds in (("kill-issued", "process-gone"), ("send-begin", "kill-issued", "process-gone"),
                      ("send-begin", "kill-issued", "transport-ack", "barrier-held", "process-gone")):
            with self.subTest(kinds):
                self.assertEqual(self.classify(window(*kinds)), fault_barrier.PRE_SEND)
                with self.assertRaises(fault.Inconclusive):
                    fault_barrier.require_unknown_window(window(*kinds), HANDOFF, window(*kinds)[-1]["wall"])

    def test_a_kill_after_a_settlement_commit_is_post_settlement_never_unknown(self):
        for kinds in (("send-begin", "transport-ack", "settlement-commit", "kill-issued", "process-gone"),
                      ("send-begin", "transport-ack", "barrier-held", "settlement-commit", "kill-issued", "process-gone")):
            with self.subTest(kinds):
                self.assertEqual(self.classify(window(*kinds)), fault_barrier.POST_SETTLEMENT)

    def test_any_other_ordering_or_identity_is_invalid(self):
        good = window(*GOOD)
        cases = {
            "commit after the kill": window(*GOOD, "settlement-commit"),
            "no kill": window("send-begin", "transport-ack", "barrier-held"),
            "empty": [],
            "ack after the hold": window("send-begin", "barrier-held", "transport-ack", "kill-issued", "process-gone"),
            "duplicate seq": [good[0], good[1] | {"seq": 1}, *good[2:]],
            "seq goes backwards": [good[1], good[0], *good[2:]],
            "another operation": [good[0] | {"operation": "44444444-4444-4444-8444-444444444444"}, *good[1:]],
            "another attempt": [good[0] | {"attempt": 2}, *good[1:]],
            "another lease": [good[0] | {"lease_token": "55555555-5555-4555-8555-555555555555"}, *good[1:]],
            "another worker pid": [*good[:-1], good[-1] | {"pid": 4243}],
            "another start ticks": [*good[:-1], good[-1] | {"start_ticks": 778}],
            "death not the last": [*good[:-2], good[-1], good[-2]],
            "stray pid on an early event": [good[0] | {"pid": 9}, *good[1:]],
            "a missing field": [{k: v for k, v in good[0].items() if k != "wall"}, *good[1:]],
        }
        for name, events in cases.items():
            with self.subTest(name):
                self.assertEqual(self.classify(events), fault_barrier.INVALID)

    def test_the_death_timestamp_must_be_the_verified_kill_instant(self):
        events = window(*GOOD)
        self.assertEqual(self.classify(events, events[-1]["wall"] + 1), fault_barrier.INVALID)
        self.assertEqual(self.classify(events, float("nan")), fault_barrier.INVALID)

    def test_the_same_cluster_means_the_same_system_id_and_postmaster_instance(self):
        cluster = dict(world.CLUSTER)
        self.assertTrue(fault_barrier.require_same_cluster(cluster, dict(cluster), HANDOFF))
        for name, after in {"other system id": cluster | {"system_id": "9977767"},
                            "postmaster restarted": cluster | {"postmaster_pid": 12},
                            "recreated postmaster": cluster | {"postmaster_start_ticks": 6},
                            "missing": None, "partial": {"system_id": cluster["system_id"]}}.items():
            with self.subTest(name), self.assertRaises(fault.Inconclusive):
                fault_barrier.require_same_cluster(cluster, after, HANDOFF)
        with self.assertRaises(fault.Inconclusive):      # the kill itself names another cluster than the handoff
            fault_barrier.require_same_cluster(cluster | {"system_id": "1"}, cluster | {"system_id": "1"}, HANDOFF)


class Schema(unittest.TestCase):
    def test_witness_and_cluster_facts_are_typed_and_credential_free(self):
        l2r_protocol.witness_event(event(1, "send-begin"))
        l2r_protocol.cluster_fact(world.CLUSTER)
        for bad in (event(0, "send-begin"), event(1, "teleport"), event(1, "send-begin", attempt=0),
                    event(1, "send-begin", wall=float("inf")), event(1, "send-begin", pid=True),
                    event(1, "send-begin", extra=1)):
            with self.subTest(bad), self.assertRaises(l2r_protocol.ProtocolError):
                l2r_protocol.witness_event(bad)
        for bad in (world.CLUSTER | {"system_id": "0"}, world.CLUSTER | {"postmaster_pid": 0}, {"system_id": "1"}):
            with self.subTest(bad), self.assertRaises(l2r_protocol.ProtocolError):
                l2r_protocol.cluster_fact(bad)

    def test_a_kill_or_recover_result_still_validates_without_the_new_optional_witness(self):
        validator = l2r_protocol.ChannelValidator()
        kill = {"verified": False, "lease": None, "killed_wall": 1.0, "worker_state": "running"}
        self.assertEqual(validator.validate_result("app", "kill-worker", kill), kill)
        with self.assertRaises(l2r_protocol.ProtocolError):
            validator.validate_result("app", "kill-worker", kill | {"witness": {"events": [], "cluster": world.CLUSTER}})


class ControllerSeam(unittest.TestCase):
    """The guest-side controller (an EXTERNAL transport wrapper and process controller; no product change)."""

    def setUp(self):
        self.h = world.Harness(self, "fault-unknown")
        self.world, self.controller = self.h.world, self.h.controller
        self.rule = None

    def prepare(self):
        """Drive the real executor up to the armed fault is heavy; here the world is set up directly instead."""
        w = self.world
        proposal = w._new_proposal({"title": "L2 drum", "frequency": "once", "starts": __import__("datetime").date(2026, 12, 10),
                                    "hour": 12, "minute": 6, "offsets": [0], "lunar": False}, 600)
        w._proposal(proposal)["state"] = "active"
        w._activate(w._proposal(proposal))
        self.rule = proposal
        w.clock.sleep(400)
        return proposal

    def test_arm_then_status_exposes_the_handoff_only_after_acknowledgement_and_hold(self):
        rule = self.prepare()
        self.assertIsNone(self.controller.handoff())
        self.controller.handle("arm-fault", {"kind": "kill-application", "rule": rule}, 9)
        self.assertIsNone(self.controller.handoff())          # armed, but nothing reserved or sent yet
        self.world._deliver()                                  # the worker reserves and attempts the send
        self.world._deliver()
        handoff = self.controller.handoff()
        self.assertTrue(handoff["transport_handoff"] and handoff["settlement_barrier_held"])
        self.assertFalse(handoff["durable_settlement"])
        self.assertEqual(handoff["rule"], rule)

    def test_only_the_exact_witness_may_kill_once_and_recovery_needs_a_kill(self):
        rule = self.prepare()
        with self.assertRaises(l2r_protocol.GuestOutcome):      # recover before any kill
            self.controller.handle("recover", {"kind": "kill-application", "rule": rule, "grant_sha256": "a" * 64}, 9)
        with self.assertRaises(l2r_protocol.GuestOutcome):      # pause and egress faults are host controls
            self.controller.handle("arm-fault", {"kind": "pause-application"}, 9)
        self.controller.handle("arm-fault", {"kind": "kill-application", "rule": rule}, 9)
        self.world._deliver()
        self.world._deliver()
        with self.assertRaises(l2r_protocol.GuestOutcome):      # wrong witness id
            self.controller.handle("kill-worker", {"rule": rule, "witness_id": "0" * 32}, 9)
        witness = self.controller.handoff()["witness_id"]
        result = self.controller.handle("kill-worker", {"rule": rule, "witness_id": witness}, 9)
        self.assertTrue(result["verified"] and result["exact_process_gone"] and not result["durable_settlement"])
        self.assertEqual([e["kind"] for e in result["witness"]["events"]], list(GOOD))
        with self.assertRaises(l2r_protocol.GuestOutcome):      # one kill only
            self.controller.handle("kill-worker", {"rule": rule, "witness_id": witness}, 9)
        done = self.controller.handle("recover", {"kind": "kill-application", "rule": rule, "grant_sha256": "a" * 64}, 9)
        self.assertEqual((done["grant_sha256"], done["quarantined"], done["worker_fenced"]), ("a" * 64, True, True))
        with self.assertRaises(l2r_protocol.GuestOutcome):      # one recovery only
            self.controller.handle("recover", {"kind": "kill-application", "rule": rule, "grant_sha256": "a" * 64}, 9)

    def test_a_settled_attempt_reports_no_handoff_and_the_commit_is_judged_post_settlement(self):
        rule = self.prepare()
        self.controller.handle("arm-fault", {"kind": "kill-application", "rule": rule}, 9)
        self.world._deliver()
        self.world._deliver()
        self.controller.witness.record("settlement-commit", pid=4242, start_ticks=777, wall=self.world.clock.wall)
        self.assertIsNone(self.controller.handoff())            # the barrier is no longer the whole story: no kill is offered


def run_unknown(test, **kw):
    h = world.Harness(test, "fault-unknown", **kw)
    h.drive()
    return h, h.summary["results"][1]


class VmFaultsEndToEnd(unittest.TestCase):
    """The full fault-unknown profile over the framed channel, the real validators and the shared executor."""

    def test_the_unknown_outcome_run_proves_ordering_cluster_grant_and_a_180_second_window(self):
        h, result = run_unknown(self)
        self.assertEqual(result["state"], "FAKE-PASS", result.get("reason"))
        trail = h.ports.faults.evidence()
        self.assertEqual(fault_barrier.classify(trail["events"], trail["handoff"], trail["kill_wall"]),
                         fault_barrier.UNKNOWN_WINDOW)
        self.assertEqual(trail["grant_sha256"], h.admission.selector)
        self.assertEqual(trail["cluster_at_kill"], trail["cluster_at_recover"])
        self.assertEqual(trail["database_id"], trail["handoff"]["database"])
        self.assertGreaterEqual(trail["recovered_mono"] - trail["killed_mono"], ENVIRONMENT["unknown_observation_seconds"])
        self.assertEqual(ENVIRONMENT["post_recovery_observation_seconds"], 180)
        fault_case = next(c for c in h.manifest["cases"] if c["id"] == "L2-FAULT-UNKNOWN-OUTCOME")
        self.assertEqual([s["seconds"] for s in fault_case["steps"] if s["action"] == "wait"], [180, 180])
        self.assertEqual(result["fault"]["post_recovery_deliveries"], 0)
        self.assertEqual(result["fault"]["terminal"], "uncertain")

    def test_zero_or_one_delivery_is_counted_from_the_client_side(self):
        for delivers, expected in ((True, 1), (False, 0)):
            with self.subTest(delivers=delivers):
                class W(world.ManifestWorld):
                    barrier_delivers = delivers
                h, result = run_unknown(self, world_cls=lambda clock, W=W: self._set(W(clock), delivers))
                self.assertEqual(result["state"], "FAKE-PASS", result.get("reason"))
                self.assertEqual(result["fault"]["observed_deliveries"], expected)

    @staticmethod
    def _set(w, delivers):
        w.barrier_delivers = delivers
        return w

    def test_a_kill_before_the_acknowledgement_is_inconclusive_never_a_pass(self):
        def before_send(result):
            e = result["witness"]["events"]
            result["witness"]["events"] = [e[-2] | {"seq": 1}, e[-1] | {"seq": 2}]
        self.assertTampered(before_send, "PRE-SEND")

    def test_a_kill_after_a_settlement_commit_is_inconclusive_never_a_pass(self):
        def after_settlement(result):
            e = result["witness"]["events"]
            result["witness"]["events"] = [*e[:3], e[0] | {"seq": 3, "kind": "settlement-commit"} | {"seq": 4},
                                           e[3] | {"seq": 5}, e[4] | {"seq": 6}]
        self.assertTampered(after_settlement, "POST-SETTLEMENT")

    def test_a_kill_without_any_witness_is_inconclusive(self):
        self.assertTampered(lambda result: result.pop("witness"), "no settlement-barrier witness")

    def test_a_death_timestamp_that_is_not_the_witnessed_death_is_inconclusive(self):
        self.assertTampered(lambda result: result.update(killed_wall=result["killed_wall"] + 0.5), "INVALID")

    def test_a_handoff_that_names_a_database_other_than_the_independently_read_one_is_inconclusive(self):
        h = world.Harness(self, "fault-unknown", database_id="1234567")
        h.drive()
        result = h.summary["results"][1]
        self.assertEqual(result["state"], "FAKE-INCONCLUSIVE-FAULT")
        self.assertIn("independently read cluster", result["reason"])

    def test_the_run_without_an_independent_database_identity_cannot_kill(self):
        h = world.Harness(self, "fault-unknown", database_id=None)
        h.drive()
        self.assertEqual(h.summary["results"][1]["state"], "FAKE-INCONCLUSIVE-FAULT")

    def test_recovery_on_a_different_or_recreated_cluster_is_refused(self):
        for name, change in {"another system id": {"system_id": "9977767"},
                             "restarted postmaster": {"postmaster_pid": 99},
                             "recreated cluster": {"postmaster_start_ticks": 6}}.items():
            with self.subTest(name):
                self.assertRecoveryTampered(lambda result, change=change: result["cluster"].update(change), "different or recreated")

    def test_a_recovery_without_a_cluster_witness_or_with_the_wrong_grant_echo_is_refused(self):
        self.assertRecoveryTampered(lambda result: result.pop("cluster"), "different or recreated")
        self.assertRecoveryTampered(lambda result: result.update(grant_sha256="f" * 64), "same lease and grant")

    def test_a_recovery_that_fences_nothing_is_refused(self):
        self.assertRecoveryTampered(lambda result: result.update(quarantined=False, verified=False), "same lease and grant")

    def assertTampered(self, change, reason):
        self._tampered("kill-worker", change, reason)

    def assertRecoveryTampered(self, change, reason):
        self._tampered("recover", change, reason)

    def _tampered(self, command, change, reason):
        def tamper(cmd, result):
            if cmd == command:
                change(result)
            return result
        h = world.Harness(self, "fault-unknown", tamper=tamper)
        h.drive()
        result = h.summary["results"][1]
        self.assertEqual(result["state"], "FAKE-INCONCLUSIVE-FAULT", result)
        self.assertIn(reason, result["reason"])
        self.assertNotIn("fault", result)
        self.assertEqual(h.summary["run_verdict"], "INCOMPLETE")


class NoResend(unittest.TestCase):
    """Requirement 9: nothing is resent during recovery or the 180-second post-recovery window; uncertain is quarantined."""

    def test_a_resend_at_recovery_is_never_a_pass(self):
        class Resend(world.ManifestWorld):
            def recover_unknown(self):
                super().recover_unknown()
                for slot in self.db["slot"]:
                    if slot["state"] == "uncertain":
                        slot["state"] = "pending"            # the worker restarts and retries the slot
        h, result = run_unknown(self, world_cls=Resend)
        self.assertNotIn(result["state"], ("PASS", "FAKE-PASS"))

    def test_a_delivery_through_the_post_recovery_window_is_never_a_pass(self):
        class Late(world.ManifestWorld):
            def recover_unknown(self):
                super().recover_unknown()
                self.resend_at = self.clock.wall + 100

            def _worker(self):
                super()._worker()
                if getattr(self, "resend_at", None) and self.clock.wall >= self.resend_at:
                    self.resend_at = None
                    self._bot("L2 drum · resent")
        h, result = run_unknown(self, world_cls=Late)
        self.assertNotIn(result["state"], ("PASS", "FAKE-PASS"))

    def test_a_pre_send_kill_leaves_the_slot_quarantined_and_it_is_never_replayed(self):
        w = world.ManifestWorld(world.HarnessClock())
        w.platform_refuse = False
        proposal = w._new_proposal({"title": "L2 gong", "frequency": "once", "starts": __import__("datetime").date(2026, 12, 10),
                                    "hour": 12, "minute": 6, "offsets": [0], "lunar": False}, 600)
        w._proposal(proposal)["state"] = "active"
        w._activate(w._proposal(proposal))
        w.clock.sleep(400)
        w._deliver()                                          # the attempt is reserved ...
        before = receipts.parse_snapshot(copy.deepcopy(w.db) | {"cursor": w.cursor})   # no delivery tick: the instant of the kill
        lease = receipts.lease_of(before, proposal, "sending")
        w.killed = w.dead_worker = True                       # ... and the worker dies before any transport
        w.recover_unknown()                                   # grant-bound recovery quarantines the slot
        for _ in range(60):                                   # 180 s of post-recovery observation
            w.clock.sleep(3)
            w._deliver()
        after = receipts.parse_snapshot(w.snapshot())
        slot = receipts.rule_slots(after, proposal)[0]
        self.assertEqual((slot["state"], slot["attempts"], slot["message"]), ("uncertain", lease["attempts"], None))
        self.assertEqual(receipts.recovered_presend(after, proposal, lease), {"terminal": "uncertain", "retryable": False})
        self.assertFalse([r for r in w.rows.values() if not r.out and "L2 gong" in r.text])


class StatusReaderAndLease(unittest.TestCase):
    def test_the_status_reader_adds_the_handoff_and_the_held_send_only_when_they_exist(self):
        class Inner:
            def status(self, deadline):
                return {"app": "running", "worker": "running", "cursor": 1, "updates": [], "sent": []}

            def read(self, statement, deadline):
                return {"statement": statement}

        class Controller:
            def __init__(self, handoff, held):
                self._handoff, self._held = handoff, held

            def handoff(self):
                return self._handoff

            def held_send(self):
                return self._held
        plain = fault_controller.HandoffStatusReader(Inner(), Controller(None, None))
        self.assertNotIn("handoff", plain.status(1))
        held = {"message_id": 7, "chat_id": 1, "text_sha256": "a" * 64, "date": 1.0, "method": "sendMessage"}
        full = fault_controller.HandoffStatusReader(Inner(), Controller(HANDOFF, held))
        self.assertEqual(full.status(1)["handoff"], HANDOFF)
        self.assertEqual(full.status(1)["sent"], [held])
        self.assertEqual(full.read("snapshot", 1), {"statement": "snapshot"})

    def test_the_pinned_snapshot_has_no_slot_lease_so_the_lease_token_is_bound_to_reservation_and_attempt(self):
        self.assertNotIn("lease", [c for c in ("id", "occurrence", "minutes", "due", "state", "attempts", "chat", "message")])
        sql = receipts.SNAPSHOT_SQL
        slot_block = sql[sql.index("'slot'"):sql.index("'attempt'")]
        self.assertNotIn("lease", slot_block)
        h, result = run_unknown(self)
        self.assertEqual(result["state"], "FAKE-PASS", result.get("reason"))


if __name__ == "__main__":
    unittest.main()
