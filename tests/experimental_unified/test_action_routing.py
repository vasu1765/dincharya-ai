from datetime import datetime, timezone
import re
from types import SimpleNamespace
import unittest
from uuid import uuid4

from dincharya.conflict_action_routing import (ActionRouter, MAX_CALLBACK_BYTES, BadAction, make_action_data,
                                               parse_action_data)
from dincharya.conflict_occurrence_decision import OccurrenceRefused, Outcome
from dincharya.conflict_rule_transition import TransitionPreview, TransitionRefused

try:
    from . import unified_sql as sql
    from .occurrence_fixtures import BOT, EPOCH, OFFER, ORIGIN, OWNER, REVIEW, RULE, receipt
except ImportError:  # discovered with tests/experimental_unified as the top-level directory
    import unified_sql as sql
    from occurrence_fixtures import BOT, EPOCH, OFFER, ORIGIN, OWNER, REVIEW, RULE, receipt


class SpyOccurrence:
    def __init__(self, reserve=None, ack=True, decide=None, status=None):
        self.reserve_row, self.ack, self.decide_result, self.status_row = reserve, ack, decide, status
        self.events = []

    def reserve(self, review):
        self.events.append("reserve")
        return self.reserve_row

    def acknowledge(self, offer, origin):
        self.events.append(("acknowledge", offer, origin))
        return self.ack

    def decide(self, rcpt, origin, decision, request):
        self.events.append(("decide", decision, origin, request))
        if isinstance(self.decide_result, Exception):
            raise self.decide_result
        return self.decide_result or Outcome("approved" if decision == "accept_override" else "skipped", REVIEW, OFFER, 1)

    def status(self, review):
        self.events.append(("status", review))
        return self.status_row

    # Read-only scope of an offer (B4). Not recorded in `events`: it reads and never writes.
    SCOPE = ("paired", [datetime(2027, 1, 1, 3, 30, tzinfo=timezone.utc), datetime(2027, 1, 16, 3, 30, tzinfo=timezone.utc),
                        datetime(2027, 1, 31, 3, 30, tzinfo=timezone.utc), datetime(2027, 2, 15, 3, 30, tzinfo=timezone.utc)])

    def scope(self, offer):
        return self.SCOPE


class SpyTransitions:
    def __init__(self, error=None, state="paused"):
        self.error, self.state, self.events = error, state, []

    def preview(self, rule, action):
        self.events.append(("preview", rule, action))
        return TransitionPreview(rule, action, 4, "a" * 64, "b" * 64)

    def apply(self, preview, request):
        self.events.append(("apply", preview.action, request))
        if self.error:
            raise self.error
        return self.state


class SpyTransport:
    def __init__(self, message=777, error=None):
        self.message, self.error, self.sent = message, error, []

    def send(self, owner, text, buttons=None):
        self.sent.append((owner, text, buttons))
        if self.error:
            raise self.error
        return {"message_id": self.message}


class SpyGateway:
    def __init__(self, rows=()):
        self.rows, self.calls = rows, []

    def execute(self, text, params=()):
        self.calls.append(text)
        return SimpleNamespace(fetchall=lambda: self.rows)


ROW = (OFFER, 2, "c" * 64, None, "a" * 64, "b" * 64, RULE, 3, EPOCH, datetime(2027, 1, 1, 3, 30, tzinfo=timezone.utc))


def build(**kwargs):
    parts = dict(occurrence=SpyOccurrence(reserve=ROW), transitions=SpyTransitions(), transport=SpyTransport(ORIGIN),
                 gateway=SpyGateway())
    parts.update(kwargs)
    router = ActionRouter(owner=OWNER, bot=BOT, **parts)
    return router, parts


def update(data, **changes):
    base = dict(data=data, from_id=OWNER, bot_id=BOT, origin=ORIGIN, update_id=5001)
    base.update(changes)
    return base


class CallbackDataTests(unittest.TestCase):
    def test_every_action_round_trips_within_the_telegram_limit(self):
        item = str(uuid4())
        for action in ("approve", "skip", "inspect", "pause", "resume"):
            data = make_action_data(action, item)
            self.assertLessEqual(len(data.encode()), MAX_CALLBACK_BYTES)
            self.assertEqual(parse_action_data(data), (action, item))

    def test_malformed_unknown_and_oversized_data_is_refused(self):
        item = str(uuid4())
        for data in (None, 7, b"ova|" + item.encode(), "", "ova", "ova|", "ova|x", f"zzz|{item}", f"ova|{item.upper()}",
                     f"ova|{item}\n", f"ova|{item}|1", f" ova|{item}", f"ova|{item}" + "0" * 40, "ova|" + "é" * 20,
                     f"ova|{'0' * 36}", f"cancel|{item}", f"ova/{item}"):
            with self.assertRaises(BadAction, msg=repr(data)):
                parse_action_data(data)
        with self.assertRaises(BadAction):
            make_action_data("cancel", item)


class RoutingRefusalTests(unittest.TestCase):
    def assert_no_effects(self, parts):
        self.assertEqual((parts["occurrence"].events, parts["transitions"].events, parts["transport"].sent,
                          parts["gateway"].calls), ([], [], [], []))

    def test_unknown_or_malformed_callbacks_have_no_side_effects(self):
        router, parts = build()
        for bad in (None, [], "ova", {}, {"data": None}, update(None), update(f"ova|{uuid4()}x"), update("ova|1"),
                    update(f"xxx|{uuid4()}")):
            result = router.route(bad)
            self.assertFalse(result.ok)
        self.assert_no_effects(parts)

    def test_wrong_owner_bot_origin_or_update_identity_is_refused_before_any_collaborator(self):
        router, parts = build()
        data = make_action_data("approve", OFFER)
        for changes in (dict(from_id=OWNER + 1), dict(bot_id=BOT + 1), dict(from_id=str(OWNER)), dict(from_id=True),
                        dict(origin=None), dict(origin=0), dict(origin=True), dict(update_id=None), dict(update_id=0),
                        dict(update_id=True), dict(update_id=2**63)):
            self.assertFalse(router.route(update(data, **changes)).ok, changes)
        self.assert_no_effects(parts)

    def test_unregistered_offer_transition_or_review_is_refused_without_decision(self):
        router, parts = build()
        for action in ("approve", "skip", "pause", "resume"):
            self.assertFalse(router.route(update(make_action_data(action, str(uuid4())))).ok)
        self.assertEqual(parts["occurrence"].events, [])
        self.assertEqual(parts["transitions"].events, [])
        result = router.route(update(make_action_data("inspect", str(uuid4()))))
        self.assertEqual((result.ok, result.reason), (False, "unknown item"))
        self.assertEqual(parts["occurrence"].events[0][0], "status")      # read-only lookup only


class DecisionRoutingTests(unittest.TestCase):
    def presented(self, **kwargs):
        router, parts = build(**kwargs)
        self.assertIsNotNone(router.present_offer(REVIEW))
        return router, parts

    def test_reserve_precedes_send_and_acknowledgement_binds_the_message(self):
        router, parts = build()
        order = []
        original = parts["transport"].send
        parts["transport"].send = lambda *a, **k: (order.append(list(parts["occurrence"].events)), original(*a, **k))[1]
        rcpt = router.present_offer(REVIEW)
        self.assertEqual(order[0], ["reserve"])                           # send happened after reserve, before ack
        self.assertEqual(parts["occurrence"].events, ["reserve", ("acknowledge", OFFER, ORIGIN)])
        self.assertEqual((rcpt.origin, rcpt.chat, rcpt.bot, rcpt.digest), (ORIGIN, OWNER, BOT, "c" * 64))
        buttons = parts["transport"].sent[0][2]
        self.assertEqual([label for label, _ in buttons], ["Approve", "Skip", "Details"])

    def test_uncertain_or_unacknowledged_send_registers_nothing_and_is_not_repeated(self):
        for kwargs in (dict(transport=SpyTransport(error=TimeoutError())), dict(transport=SpyTransport(message=0)),
                       dict(transport=SpyTransport(message=True)), dict(occurrence=SpyOccurrence(reserve=ROW, ack=False))):
            router, parts = build(**kwargs)
            self.assertIsNone(router.present_offer(REVIEW))
            self.assertIsNone(router.present_offer(REVIEW))               # same reservation: no second push
            self.assertLessEqual(len(parts["transport"].sent), 1)
            self.assertFalse(router.route(update(make_action_data("approve", OFFER))).ok)

    def test_nothing_is_sent_when_no_live_conflict_remains(self):
        router, parts = build(occurrence=SpyOccurrence(reserve=None))
        self.assertIsNone(router.present_offer(REVIEW))
        self.assertEqual(parts["transport"].sent, [])

    def test_approve_and_skip_route_the_exact_origin_and_update_identity(self):
        router, parts = self.presented()
        for action, decision, state in (("approve", "accept_override", "approved"), ("skip", "skip", "skipped")):
            result = router.route(update(make_action_data(action, OFFER)))
            self.assertEqual((result.ok, result.state), (True, state))
            self.assertEqual(parts["occurrence"].events[-1], ("decide", decision, ORIGIN, 5001))

    def test_a_callback_from_another_message_is_refused(self):
        router, parts = self.presented()
        result = router.route(update(make_action_data("approve", OFFER), origin=ORIGIN + 1))
        self.assertEqual((result.ok, result.reason), (False, "mismatch: origin"))
        self.assertFalse(any(e[0] == "decide" for e in parts["occurrence"].events[2:]))

    def test_stale_decisions_surface_a_fresh_review_refusal(self):
        router, _ = self.presented(occurrence=SpyOccurrence(
            reserve=ROW, decide=OccurrenceRefused("conflict_set_changed", fresh_review=True)))
        result = router.route(update(make_action_data("approve", OFFER)))
        self.assertEqual((result.ok, result.reason, result.fresh_review), (False, "conflict_set_changed", True))

    def test_inspect_renders_the_frozen_disclosure_without_writing(self):
        start = datetime(2027, 1, 1, 3, 30, tzinfo=timezone.utc)
        rows = [(start, start, str(uuid4()), 2, "Dentist", start, start, [10], [5]),
                (start, start, str(uuid4()), 1, "Review", start, start, [10], [5])]   # ROW declares two pairs
        router, parts = self.presented(gateway=SpyGateway(rows))
        result = router.route(update(make_action_data("inspect", OFFER)))
        self.assertTrue(result.ok)
        # B4: the first page is the complete scope; the frozen conflict disclosure follows.
        self.assertTrue(result.texts[0].startswith("This decision covers 4 occurrences:"))
        self.assertIn("Skip permanently suppresses all 4", result.texts[0])
        self.assertIn("Dentist", result.texts[1])
        self.assertEqual(parts["gateway"].calls, ["SELECT * FROM beta.occurrence_offer_disclosure(%s,%s,%s)"])
        self.assertFalse(any(e[0] == "decide" for e in parts["occurrence"].events))


class TransitionRoutingTests(unittest.TestCase):
    def test_pause_and_resume_route_through_the_registered_preview_and_origin(self):
        for action, state in (("pause", "paused"), ("resume", "active")):
            router, parts = build(transitions=SpyTransitions(state=state))
            token = str(uuid4())
            self.assertIsNotNone(router.present_transition(RULE, action, token))
            result = router.route(update(make_action_data(action, token)))
            self.assertEqual((result.ok, result.state), (True, state))
            self.assertEqual(parts["transitions"].events[-1], ("apply", action, 5001))
            wrong = router.route(update(make_action_data(action, token), origin=ORIGIN + 9))
            self.assertEqual((wrong.ok, wrong.reason), (False, "mismatch: origin"))

    def test_a_token_registered_for_pause_cannot_resume(self):
        router, parts = build()
        token = str(uuid4())
        router.present_transition(RULE, "pause", token)
        self.assertFalse(router.route(update(make_action_data("resume", token))).ok)
        self.assertEqual([e for e in parts["transitions"].events if e[0] == "apply"], [])

    def test_fresh_review_and_conflict_refusals_are_reported_not_retried(self):
        for reason, fresh in (("rule_revision_changed", True), ("conflict", False)):
            router, parts = build(transitions=SpyTransitions(error=TransitionRefused(reason, fresh_review=fresh)))
            token = str(uuid4())
            router.present_transition(RULE, "resume", token)
            result = router.route(update(make_action_data("resume", token)))
            self.assertEqual((result.ok, result.reason, result.fresh_review), (False, reason, fresh))
            self.assertEqual(len([e for e in parts["transitions"].events if e[0] == "apply"]), 1)

    def test_uncertain_transition_send_registers_nothing(self):
        router, parts = build(transport=SpyTransport(error=TimeoutError()))
        token = str(uuid4())
        self.assertIsNone(router.present_transition(RULE, "pause", token))
        self.assertFalse(router.route(update(make_action_data("pause", token))).ok)


class DisclosureSqlShapeTests(unittest.TestCase):
    def test_disclosure_function_is_stable_read_only_and_owner_bound(self):
        header, body = sql.functions("e0035_07_gateway_actions.sql")["beta.occurrence_offer_disclosure"]
        text = sql.read("e0035_07_gateway_actions.sql")
        self.assertIn("STABLE", text.split("CREATE FUNCTION beta.occurrence_offer_disclosure")[1][:600])
        for token in ("INSERT", "UPDATE", "DELETE", "FOR UPDATE", "pg_advisory"):
            self.assertNotIn(token, body)
        for token in ("o.chat=actor", "o.bot=bot_id", "o.epoch=ep", "a.enabled"):
            self.assertIn(token, body)

    def test_columns_match_the_existing_frozen_disclosure_renderer(self):
        from dincharya import conflict_disclosure_receipt as cd
        header = sql.functions("e0035_07_gateway_actions.sql")["beta.occurrence_offer_disclosure"][0]
        columns = header.split("RETURNS TABLE(")[1].split("LANGUAGE")[0]
        names = re.findall(r"(\w+) (?:timestamptz|text|integer)(?:\[\])?", columns)
        self.assertEqual(names, list(cd._SQL_COLUMNS))
