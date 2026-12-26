"""Shared offline fixtures for the occurrence-decision tests (fake connections only)."""
from contextlib import contextmanager
from datetime import datetime, timezone
from types import SimpleNamespace

from dincharya.conflict_occurrence_decision import PreviewReceipt

OFFER = "11111111-1111-4111-8111-111111111111"
REVIEW = "22222222-2222-4222-8222-222222222222"
EPOCH = "33333333-3333-4333-8333-333333333333"
RULE = "44444444-4444-4444-8444-444444444444"
OWNER, BOT, ORIGIN = 9001, 9002, 555


def receipt(**changes):
    values = dict(offer_id=OFFER, review_id=REVIEW, epoch=EPOCH, rule_id=RULE, rule_revision=3,
                  conflict_start=datetime(2027, 1, 1, 3, 30, tzinfo=timezone.utc), chat=OWNER, bot=BOT,
                  origin=ORIGIN, candidate_digest="a" * 64, pair_set_digest="b" * 64, digest="c" * 64)
    values.update(changes)
    return PreviewReceipt(**values)


def stored_offer_row(state="approved", **changes):
    """beta.occurrence_offer_lookup row of the acknowledged offer behind receipt(**changes)."""
    r = receipt(**changes)
    return (r.offer_id, r.review_id, r.epoch, r.rule_id, r.rule_revision, r.conflict_start, r.chat, r.bot, r.origin,
            r.candidate_digest, r.pair_set_digest, r.digest, 2, state, False)


class Result:
    def __init__(self, row):
        self.row = row

    def fetchone(self):
        return self.row


class FakeGateway:
    """Routes SQL by function name; records every statement so tests can prove nothing else ran."""
    autocommit = True
    info = SimpleNamespace(transaction_status=0)

    def __init__(self, replay=None, binding=None, reserve=None, binding_error=None, stored=None):
        self.replay, self.binding, self.reserve = replay, binding, reserve
        self.binding_error, self.calls = binding_error, []
        self.stored = stored if stored is not None else stored_offer_row()

    def execute(self, sql, params=()):
        self.calls.append((sql, tuple(params)))
        if "journal_replay_occurrence" in sql:
            return Result(self.replay)
        if "journal_occurrence_binding" in sql:
            if self.binding_error is not None:
                raise self.binding_error
            return Result((self.binding,))
        if "reserve_occurrence_offer" in sql:
            return Result(self.reserve)
        if "occurrence_offer_lookup" in sql:
            return Result(self.stored)
        if "finish_occurrence_offer" in sql:
            return Result((True,))
        raise AssertionError(f"unexpected SQL {sql}")

    @contextmanager
    def transaction(self):
        yield

    def names(self):
        return [next(word for word in sql.split() if "beta." in word) for sql, _ in self.calls]


class RecordingOperations:
    def __init__(self, result=("approved", REVIEW, OFFER, 1)):
        self.result, self.calls = result, []

    def execute(self, event, obj, evidence, parameters, *, operation_id):
        self.calls.append((event, obj, evidence, parameters, operation_id))
        return self.result


class SqlStateError(Exception):
    def __init__(self, sqlstate):
        super().__init__(sqlstate)
        self.sqlstate = sqlstate
