"""Offline tests for the durable (restart-safe) gateway paths: lookup, duplicate-safe present, notice entry, paged
inspection gate and the application callback hook. Fake collaborators only; no SQL, network or process is started."""
from datetime import datetime, timezone
from types import SimpleNamespace
import unittest
from unittest.mock import Mock
from uuid import uuid4

from dincharya.conflict_action_routing import ActionRouter, is_action_data, make_action_data
from dincharya.conflict_occurrence_decision import OccurrenceGateway, OccurrenceRefused, OfferRecord, Outcome
from dincharya.conflict_review_notice import send_next_review_notice

try:
    from .occurrence_fixtures import BOT, EPOCH, FakeGateway, OFFER, ORIGIN, OWNER, REVIEW, RULE, Result
    from .test_action_routing import ROW, SpyGateway, SpyTransitions, SpyTransport, update
except ImportError:  # discovered with tests/experimental_unified as the top-level directory
    from occurrence_fixtures import BOT, EPOCH, FakeGateway, OFFER, ORIGIN, OWNER, REVIEW, RULE, Result
    from test_action_routing import ROW, SpyGateway, SpyTransitions, SpyTransport, update

START = datetime(2027, 1, 1, 3, 30, tzinfo=timezone.utc)


def record(**changes):
    values = dict(offer=OFFER, review=REVIEW, epoch=EPOCH, rule=RULE, rule_revision=3, conflict_start=START, chat=OWNER,
                  bot=BOT, origin=ORIGIN, candidate_digest="a" * 64, pair_set_digest="b" * 64, digest="c" * 64,
                  pair_count=2, state="offered", live=True)
    values.update(changes)
    return OfferRecord(**values)


class DurableOccurrence:
    """Spy with a durable store: lookup() returns whatever the 'database' holds for the offer or the open review offer."""

    def __init__(self, stored=None, reserve=ROW, ack=True):
        self.stored, self.reserve_row, self.ack, self.events = stored, reserve, ack, []

    def lookup(self, *, offer_id=None, review_id=None):
        self.events.append(("lookup", offer_id, review_id))
        if isinstance(self.stored, Exception):
            raise self.stored
        return self.stored

    def reserve(self, review):
        self.events.append("reserve")
        return self.reserve_row

    def acknowledge(self, offer, origin):
        self.events.append(("acknowledge", offer, origin))
        return self.ack

    def decide(self, receipt, origin, decision, request):
        self.events.append(("decide", receipt.offer_id, origin, decision, request))
        return Outcome("approved" if decision == "accept_override" else "skipped", REVIEW, OFFER, 2)

    def notice_origin(self, review):
        return ORIGIN

    def dismissal_origins(self, review):
        return {ORIGIN}

    def status(self, review):
        self.events.append(("status", review))
        return None

    def scope(self, offer):
        return ("civil", [START])


def router(occurrence, **kwargs):
    parts = dict(occurrence=occurrence, transitions=SpyTransitions(), transport=SpyTransport(ORIGIN), gateway=SpyGateway())
    parts.update(kwargs)
    return ActionRouter(owner=OWNER, bot=BOT, durable=kwargs.pop("durable", True), **{
        k: v for k, v in parts.items() if k != "durable"}), parts


class OccurrenceGatewayLookupTests(unittest.TestCase):
    def gateway(self, row):
        fake = FakeGateway()
        fake.execute = lambda sql, params=(): (fake.calls.append((sql, tuple(params))), Result(row))[1]
        return OccurrenceGateway(Mock(), fake, OWNER, BOT), fake

    def row(self, **changes):
        base = [OFFER, REVIEW, EPOCH, RULE, 3, START, OWNER, BOT, ORIGIN, "a" * 64, "b" * 64, "c" * 64, 2, "offered", True]
        for index, value in changes.items():
            base[int(index[1:])] = value
        return tuple(base)

    def test_lookup_is_owner_bound_read_only_and_builds_the_exact_receipt(self):
        gateway, fake = self.gateway(self.row())
        found = gateway.lookup(offer_id=OFFER)
        self.assertEqual(fake.calls, [("SELECT * FROM beta.occurrence_offer_lookup(%s,%s,%s,%s)",
                                       (OWNER, BOT, OFFER, None))])
        self.assertEqual((found.receipt().origin, found.receipt().chat, found.pair_count), (ORIGIN, OWNER, 2))

    def test_lookup_requires_exactly_one_key_and_rejects_foreign_or_malformed_rows(self):
        gateway, _ = self.gateway(self.row())
        for kwargs in ({}, dict(offer_id=OFFER, review_id=REVIEW)):
            with self.assertRaises(ValueError):
                gateway.lookup(**kwargs)
        for bad in (self.row(c6=OWNER + 1), self.row(c7=BOT + 1), self.row(c0="nope"), self.row(c9="x"),
                    self.row(c8=0), self.row(c14="yes"), self.row(c5=START.replace(tzinfo=None)), None):
            self.assertIsNone(self.gateway(bad)[0].lookup(review_id=REVIEW), bad)

    def test_unacknowledged_offer_has_no_receipt(self):
        self.assertIsNone(record(origin=None).receipt())


class RestartSafePresentTests(unittest.TestCase):
    def test_acknowledged_open_offer_is_registered_not_resent_and_then_decidable(self):
        occurrence = DurableOccurrence(stored=record())
        r, parts = router(occurrence)
        receipt = r.present_offer(REVIEW)
        self.assertEqual((receipt.offer_id, receipt.origin), (OFFER, ORIGIN))
        self.assertEqual(parts["transport"].sent, [])
        self.assertEqual(occurrence.events, [("lookup", None, REVIEW), "reserve"])     # lookup BEFORE reserve
        self.assertTrue(r.route(update(make_action_data("approve", OFFER))).ok)

    def test_reserved_but_unacknowledged_offer_is_an_uncertain_send_and_is_not_repeated(self):
        occurrence = DurableOccurrence(stored=record(origin=None))
        r, parts = router(occurrence)
        self.assertIsNone(r.present_offer(REVIEW))
        self.assertIsNone(r.present_offer(REVIEW))
        self.assertEqual(parts["transport"].sent, [])
        self.assertFalse(r.route(update(make_action_data("approve", OFFER))).ok)

    def test_a_new_or_retired_offer_is_sent_once(self):
        for stored in (None, record(offer=str(uuid4())), record(live=False)):
            occurrence = DurableOccurrence(stored=stored)
            r, parts = router(occurrence)
            self.assertIsNotNone(r.present_offer(REVIEW), stored)
            self.assertEqual(len(parts["transport"].sent), 1)
            self.assertIsNotNone(r.present_offer(REVIEW))                  # registered: no second push
            self.assertEqual(len(parts["transport"].sent), 1)

    def test_lookup_failure_fails_closed_before_reserve_or_send(self):
        occurrence = DurableOccurrence(stored=RuntimeError("function missing"))
        r, parts = router(occurrence)
        self.assertIsNone(r.present_offer(REVIEW))
        self.assertEqual((occurrence.events, parts["transport"].sent), ([("lookup", None, REVIEW)], []))

    def test_non_durable_mode_never_calls_lookup(self):
        occurrence = DurableOccurrence(stored=record())
        r, _ = router(occurrence, durable=False)
        r.present_offer(REVIEW)
        self.assertNotIn(("lookup", None, REVIEW), occurrence.events)


class RestartedCallbackTests(unittest.TestCase):
    def test_callback_after_restart_is_verified_against_the_stored_receipt(self):
        occurrence = DurableOccurrence(stored=record())
        r, _ = router(occurrence)                                   # fresh process: nothing registered
        result = r.route(update(make_action_data("approve", OFFER), update_id=77))
        self.assertEqual((result.ok, result.state), (True, "approved"))
        self.assertEqual(occurrence.events[-1], ("decide", OFFER, ORIGIN, "accept_override", 77))

    def test_wrong_origin_missing_or_unacknowledged_store_rows_are_unknown(self):
        for stored, origin in ((record(), ORIGIN + 1), (None, ORIGIN), (record(origin=None), ORIGIN)):
            occurrence = DurableOccurrence(stored=stored)
            r, _ = router(occurrence)
            result = r.route(update(make_action_data("skip", OFFER), origin=origin))
            self.assertEqual((result.ok, result.reason), (False, "unknown offer"))
            self.assertFalse(any(e[0] == "decide" for e in occurrence.events if isinstance(e, tuple)))

    def test_terminal_offer_after_restart_reaches_the_database_replay(self):
        occurrence = DurableOccurrence(stored=record(state="approved", live=False))
        r, _ = router(occurrence, require_inspection=True)          # a committed decision is replayed, not re-gated
        self.assertTrue(r.route(update(make_action_data("approve", OFFER))).ok)

    def test_refusal_from_the_database_still_carries_the_fresh_review_path(self):
        occurrence = DurableOccurrence(stored=record())
        occurrence.decide = lambda *a: (_ for _ in ()).throw(OccurrenceRefused("offer is not open", fresh_review=True))
        r, _ = router(occurrence)
        result = r.route(update(make_action_data("approve", OFFER)))
        self.assertEqual((result.ok, result.fresh_review), (False, True))

    def test_inspect_after_restart_uses_the_frozen_disclosure_of_the_stored_offer(self):
        rows = [(START, START, str(uuid4()), 1, "Dentist", START, START, [10], [5]),
                (START, START, str(uuid4()), 1, "Walk", START, START, [10], [5])]
        occurrence = DurableOccurrence(stored=record())
        r, parts = router(occurrence, gateway=SpyGateway(rows))
        result = r.route(update(make_action_data("inspect", OFFER)))
        self.assertTrue(result.ok)
        self.assertEqual(parts["gateway"].calls, ["SELECT * FROM beta.occurrence_offer_disclosure(%s,%s,%s)"])
        self.assertFalse(any(e[0] == "status" for e in occurrence.events if isinstance(e, tuple)))


class InspectionGateTests(unittest.TestCase):
    def rows(self, count):
        return [(START, START, str(uuid4()), 1, f"Item {n}", START, START, [10], [5]) for n in range(count)]

    def presented(self, rows, **kwargs):
        r, parts = router(DurableOccurrence(), durable=False, gateway=SpyGateway(rows), require_inspection=True, **kwargs)
        self.assertIsNotNone(r.present_offer(REVIEW))
        return r, parts

    def test_partial_disclosure_is_never_shown_or_counted(self):
        r, parts = self.presented(self.rows(1))                      # the offer froze two pairs
        result = r.route(update(make_action_data("inspect", OFFER)))
        self.assertEqual((result.ok, result.reason), (False, "incomplete disclosure"))
        self.assertEqual(parts["transport"].sent[1:], [])

    def test_approve_waits_for_every_page_to_be_delivered_but_skip_does_not(self):
        r, parts = self.presented(self.rows(2))
        refused = r.route(update(make_action_data("approve", OFFER)))
        self.assertEqual((refused.ok, refused.reason), (False, "inspection required"))
        self.assertTrue(r.route(update(make_action_data("skip", OFFER, ), update_id=5002)).ok)
        # a plain route() only renders; delivering through dispatch() marks the offer inspected
        self.assertEqual(len(parts["transport"].sent), 1)
        shown = r.dispatch(update(make_action_data("inspect", OFFER)))
        self.assertTrue(shown.ok)
        self.assertEqual(len(parts["transport"].sent), 1 + len(shown.texts))
        self.assertTrue(r.route(update(make_action_data("approve", OFFER), update_id=5003)).ok)

    def test_uncertain_page_delivery_leaves_the_offer_uninspected(self):
        r, parts = self.presented(self.rows(2))
        parts["transport"].error = TimeoutError()
        shown = r.dispatch(update(make_action_data("inspect", OFFER)))
        self.assertEqual((shown.ok, shown.reason), (False, "disclosure delivery uncertain"))
        parts["transport"].error = None
        self.assertEqual(r.route(update(make_action_data("approve", OFFER))).reason, "inspection required")

    def test_dispatch_of_other_actions_sends_nothing_extra(self):
        r, parts = self.presented(self.rows(2))
        r.dispatch(update(make_action_data("skip", OFFER)))
        self.assertEqual(len(parts["transport"].sent), 1)


class NoticeEntryTests(unittest.TestCase):
    def notice_connection(self, review):
        connection = Mock(autocommit=True, info=SimpleNamespace(transaction_status=0))
        reserved, ack = Mock(), Mock()
        reserved.fetchone.return_value = (review, "ticket", "Walk", START, 1)
        ack.fetchone.return_value = (True,)
        connection.execute.side_effect = lambda sql, params: reserved if "reserve_" in sql else ack
        return connection

    def test_notice_carries_a_review_button_and_registers_its_origin_after_the_stored_ack(self):
        transport, seen = Mock(), []
        transport.send.return_value = {"message_id": 321}
        connection = self.notice_connection(REVIEW)
        self.assertTrue(send_next_review_notice(connection, transport, OWNER, BOT, review_entry=True,
                                                on_acknowledged=lambda *a: seen.append(a)))
        owner, text, buttons = transport.send.call_args.args
        self.assertEqual(buttons, [("Review", f"ovr|{REVIEW}"), ("Dismiss", f"ovd|{REVIEW}")])
        self.assertTrue(is_action_data(buttons[0][1]))
        self.assertEqual(seen, [(REVIEW, 321)])

    def test_unconfirmed_send_or_ack_never_registers_and_default_send_is_unchanged(self):
        seen = []
        transport = Mock()
        transport.send.side_effect = TimeoutError
        self.assertFalse(send_next_review_notice(self.notice_connection(REVIEW), transport, OWNER, BOT,
                                                 review_entry=True, on_acknowledged=lambda *a: seen.append(a)))
        transport = Mock()
        transport.send.return_value = {"message_id": 5}
        send_next_review_notice(self.notice_connection(REVIEW), transport, OWNER, BOT)
        self.assertEqual((seen, len(transport.send.call_args.args)), ([], 2))

    def test_review_callback_presents_the_offer_once_and_checks_the_notice_origin(self):
        occurrence = DurableOccurrence(stored=None)
        r, parts = router(occurrence)
        r.register_notice(REVIEW, 321)
        wrong = r.route(update(make_action_data("review", REVIEW), origin=322))
        self.assertEqual((wrong.ok, wrong.reason), (False, "mismatch: origin"))
        self.assertEqual((occurrence.events, parts["transport"].sent), ([], []))
        first = r.route(update(make_action_data("review", REVIEW), origin=321))
        again = r.route(update(make_action_data("review", REVIEW), origin=321, update_id=5002))
        self.assertEqual((first.ok, first.state, again.ok), (True, "offered", True))
        self.assertEqual(len(parts["transport"].sent), 1)

    def test_review_without_live_conflict_or_with_a_database_refusal_is_a_plain_refusal(self):
        r, parts = router(DurableOccurrence(reserve=None))
        self.assertEqual(r.route(update(make_action_data("review", REVIEW))).reason, "no confirmed offer")
        occurrence = DurableOccurrence()
        occurrence.reserve = lambda review: (_ for _ in ()).throw(RuntimeError("P2112"))
        r, parts = router(occurrence)
        self.assertEqual(r.route(update(make_action_data("review", REVIEW))).reason, "review unavailable")
        self.assertEqual(parts["transport"].sent, [])


try:
    from dincharya.daily_live import LiveReview
except Exception:  # httpx or another runtime dependency is not installed in the offline interpreter
    LiveReview = None


@unittest.skipIf(LiveReview is None, "daily_live runtime dependencies unavailable")
class ApplicationCallbackHookTests(unittest.TestCase):
    def callback(self, **changes):
        q = dict(id="cb", data=make_action_data("approve", OFFER), **{"from": {"id": OWNER, "is_bot": False}},
                 message={"message_id": ORIGIN, "chat": {"id": OWNER, "type": "private"},
                          "from": {"id": BOT, "is_bot": True}})
        q.update(changes)
        return q

    def app(self, router_obj):
        app = SimpleNamespace(owner=OWNER, bot=BOT, conflict_router=router_obj, rule_actions={}, notice=Mock())
        app.conflict_callback = lambda *a: LiveReview.conflict_callback(app, *a)
        app.callback = Mock(return_value="legacy")
        return app

    def test_conflict_buttons_go_to_the_router_with_verified_context(self):
        routed = Mock()
        routed.dispatch.return_value = SimpleNamespace(ok=True, state="approved", action="approve")
        app = self.app(routed)
        self.assertEqual(LiveReview.conflict_callback(app, routed, 5001, self.callback()), "approved")
        self.assertEqual(routed.dispatch.call_args.args[0],
                         dict(data=make_action_data("approve", OFFER), from_id=OWNER, bot_id=BOT, origin=ORIGIN,
                              update_id=5001))

    def test_foreign_sender_chat_message_author_or_bad_update_id_never_reach_the_router(self):
        routed = Mock()
        app = self.app(routed)
        stranger = {"id": OWNER + 1, "is_bot": False}
        group = {"message_id": ORIGIN, "chat": {"id": OWNER, "type": "group"}, "from": {"id": BOT, "is_bot": True}}
        human = {"message_id": ORIGIN, "chat": {"id": OWNER, "type": "private"}, "from": {"id": BOT, "is_bot": False}}
        for q, request in ((self.callback(**{"from": stranger}), 5001), (self.callback(message=group), 5001),
                           (self.callback(message=human), 5001), (self.callback(), 0), (self.callback(message=None), 5001),
                           (None, 5001)):
            self.assertEqual(LiveReview.conflict_callback(app, routed, request, q), "denied")
        routed.dispatch.assert_not_called()

    def test_router_refusal_is_denied(self):
        routed = Mock()
        routed.dispatch.return_value = SimpleNamespace(ok=False, state=None, action="approve", reason="stale")
        self.assertEqual(LiveReview.conflict_callback(self.app(routed), routed, 5001, self.callback()), "denied")

    def test_callback_update_dispatches_only_with_an_attached_router_and_valid_payload(self):
        routed = Mock()
        routed.dispatch.return_value = SimpleNamespace(ok=True, state="skipped", action="skip")
        app = self.app(routed)
        self.assertEqual(LiveReview.callback_update(app, 5001, self.callback(data=make_action_data("skip", OFFER)),
                                                    datetime.now(timezone.utc)), "skipped")
        routed.dispatch.reset_mock()
        app.conflict_router = None
        # Without a router the payload is not consumed: control reaches the legacy chain (zero-argument super() cannot
        # bind to this stand-in object, which is the observable proof that the router path was skipped).
        with self.assertRaises(TypeError):
            LiveReview.callback_update(app, 5001, self.callback(data=make_action_data("skip", OFFER)),
                                       datetime.now(timezone.utc))
        routed.dispatch.assert_not_called()


    def test_series_callback_replays_only_the_received_final_page(self):
        from dincharya.conflict_gateway_routing import make_callback

        app = self.app(None)
        app.series_conflicts = Mock()
        app.series_conflicts.repo.get_offer.return_value = SimpleNamespace(
            consumed=True, page_count=2, page_message_ids={1: ORIGIN - 1, 2: ORIGIN})
        app.conn = Mock()
        app.conn.execute.return_value.fetchone.return_value = ("active",)
        now = datetime.now(timezone.utc)
        app.reply = Mock()
        callback = self.callback(data=make_callback("approve", OFFER, 2))
        self.assertEqual(LiveReview.series_conflict_callback(app, 5001, callback, now), "active")
        self.assertEqual(app.conn.execute.call_args.args[1], (OWNER, BOT, OFFER, ORIGIN))
        self.assertIn("journal_replay_override", app.conn.execute.call_args.args[0])
        app.conn.reset_mock()
        callback["message"]["message_id"] = ORIGIN - 1
        LiveReview.series_conflict_callback(app, 5001, callback, now)
        app.conn.execute.assert_not_called()

    def test_series_disclosure_reserves_once_and_binds_approval_to_the_final_page(self):
        app = self.app(None)
        app.series_conflicts = Mock()
        gateway = app.series_conflicts
        gateway.repo.reserve_offer.return_value = (OFFER, 2, "digest", START)
        saved = SimpleNamespace(page_count=2, page_message_ids={1: ORIGIN - 1, 2: ORIGIN})
        gateway.repo.get_offer.side_effect = [None, saved, saved]
        gateway.open_offer.return_value = SimpleNamespace(digest="digest", page_count=2), ("first", "second")
        gateway.send_page.return_value = True
        app.conn = Mock()
        app.conn.execute.return_value.fetchone.return_value = (3,)

        self.assertEqual(LiveReview.present_series_conflicts(app, RULE), (True, ORIGIN))
        first, second = gateway.send_page.call_args_list
        self.assertTrue(all(not value.startswith("approve|") for _, value in first.kwargs["buttons"]))
        self.assertIn(("Save anyway", f"approve|{OFFER}|2"), second.kwargs["buttons"])
        self.assertEqual(LiveReview.present_series_conflicts(app, RULE), (True, ORIGIN))
        self.assertEqual(gateway.send_page.call_count, 2)


if __name__ == "__main__":
    unittest.main()
