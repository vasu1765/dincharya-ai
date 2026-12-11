"""Offline checks of the SQL repository protocol. The native runner tests actual PostgreSQL."""

from datetime import datetime, timedelta, timezone
import json
import unittest
from unittest.mock import Mock

from dincharya.conflict_disclosure_receipt import ApprovalRefused, Offer, receipt_sha256
from dincharya.conflict_postgres import PostgresConflictRepository
from dincharya.conflict_sql_digest import override_receipt


class RepositoryTests(unittest.TestCase):
    def setUp(self):
        self.conn = Mock(autocommit=True)
        self.ops = Mock(operation_connection=self.conn)
        self.now = datetime(2027,1,1,tzinfo=timezone.utc)
        self.offer = Offer("offer-a",101,102,"chat:101","proposal-a",1,"epoch-a",
                           "a"*64,2,self.now+timedelta(minutes=5),conflict_count=2,
                           page_digests={1:"b"*64,2:"c"*64})
        self.version, self.snapshot = 0,None
        self.conn.execute.side_effect = self.execute
        self.repo = PostgresConflictRepository(self.conn,self.ops,101,102)

    def execute(self, sql, args):
        if "ui_save_override_delivery" in sql:
            self.assertEqual(args[:3],(101,102,self.offer.offer_id))
            self.assertEqual(args[3],self.version)
            self.snapshot = args[4]
            self.version += 1
            if args[5] is not None:
                self.assertEqual(json.loads(self.snapshot)["page_message_ids"]["2"],args[5])
            return Mock(fetchone=Mock(return_value=(True,)))
        if "ui_override_delivery" in sql:
            return Mock(fetchone=Mock(return_value=(self.version,json.loads(self.snapshot),"offered","call-a")))
        if "journal_override_binding" in sql:
            evidence = {"request_id":8181, "receipt_sha256":override_receipt("call-a",101,42,"offer-a","a"*64)}
            obj = {"proposal_id":"proposal-a","revision":1,"decision":"accept"}
            return Mock(fetchone=Mock(return_value=({"object":obj,"evidence":evidence},)))
        self.fail(f"Unexpected SQL {sql}")

    def test_acknowledgements_survive_repository_restart_and_submit_exact_preview(self):
        self.repo.create_offer(self.offer)
        for page, message in [(1,41),(2,42)]:
            attempt = self.repo.record_send_attempt(self.offer.offer_id,page)
            self.repo.record_page_ack(self.offer.offer_id,page,message,attempt)
        restarted = PostgresConflictRepository(self.conn,self.ops,101,102)
        saved = restarted.get_offer(self.offer.offer_id)
        self.assertEqual(saved.page_message_ids,{1:41,2:42})
        restarted.consume_offer(self.offer.offer_id,receipt_sha256(saved),9191,self.now)
        event, obj, evidence, arguments = self.ops.execute.call_args.args
        self.assertEqual(event,"approval_consumption")
        self.assertEqual(obj["proposal_id"],"proposal-a")
        self.assertEqual(evidence["request_id"],8181)
        self.assertEqual(arguments,(101,102,"proposal-a",42,True))

    def test_stale_send_attempt_cannot_acknowledge_the_page(self):
        self.repo.create_offer(self.offer)
        first = self.repo.record_send_attempt(self.offer.offer_id,1)
        second = self.repo.record_send_attempt(self.offer.offer_id,1)
        self.assertGreater(second,first)
        with self.assertRaises(ApprovalRefused):
            self.repo.record_page_ack(self.offer.offer_id,1,41,first)
        self.assertEqual(self.repo.get_offer(self.offer.offer_id).page_message_ids,{})
