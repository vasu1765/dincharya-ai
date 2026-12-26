"""Run the unified application path against the pinned, disposable PG17 Unix socket."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import time, timedelta
import os
from pathlib import Path
import re
from secrets import token_bytes
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb

from dincharya.authority_journal import AuthorityJournal
from dincharya.conflict_action_routing import ActionRouter, make_action_data
from dincharya.conflict_occurrence_decision import OccurrenceGateway, occurrence_intent
from dincharya.conflict_review_notice import send_next_review_notice
from dincharya.conflict_rule_transition import RuleTransitionGateway
from dincharya.journal_operations import JournalOperations

OWNER, BOT = 101, 102
DB = "dincharya_personal_candidate"


def require(condition, label):
    if not condition:
        raise AssertionError(label)
    print(f"PASS {label}", flush=True)


class RecordedTransport:
    def __init__(self):
        self.messages = []

    def send(self, chat, content, buttons=()):
        if chat != OWNER or not content:
            raise AssertionError("unexpected synthetic recipient or empty message")
        self.messages.append((chat, content, buttons))
        return {"message_id": 8400 + len(self.messages)}


@contextmanager
def connect(socket, role=None):
    with psycopg.connect(host=socket, port=5432, user="postgres", dbname=DB,
                         autocommit=True, connect_timeout=3) as connection:
        connection.execute("SET lock_timeout = '12s'")
        connection.execute("SET statement_timeout = '25s'")
        if role is not None:
            connection.execute(sql.SQL("SET SESSION AUTHORIZATION {}").format(sql.Identifier(role)))
            if role in ("personal_gateway", "personal_worker"):
                if connection.execute("SELECT beta.acquire()").fetchone() != (True,):
                    raise RuntimeError(f"{role} did not acquire its singleton session")
        yield connection


def draft(connection, request, title, day, starts, duration, *, frequency="once", offsets=None):
    return connection.execute("""
        INSERT INTO beta.proposal(request_id,epoch,expires,title,frequency,starts,at_time,offsets,state,duration_minutes)
        SELECT %s,a.epoch,now()+interval '1 day',%s,%s,%s,%s,%s,'active',%s FROM beta.authority a
        RETURNING id
    """, (request, title, frequency, day, starts, offsets or [0], duration)).fetchone()[0]


def partner(connection, request, title, day, starts, duration):
    rule = draft(connection, request, title, day, starts, duration)
    return connection.execute("""
        INSERT INTO beta.occurrence(rule,starts)
        VALUES (%s,(%s::date+%s::time) AT TIME ZONE 'Asia/Kolkata')
        RETURNING id
    """, (rule, day, starts)).fetchone()[0]


def preview_call(connection, rule):
    # The original rule is already active. Supply its historical preview
    # reservation so the journal-bound occurrence approval can check lineage.
    connection.execute("""
        INSERT INTO beta.ui_call(epoch,proposal,method)
        SELECT epoch,id,'sendMessage' FROM beta.proposal WHERE id=%s
    """, (rule,))


def review_for(connection, rule, expected_path):
    review, path = connection.execute("""
        SELECT id,path FROM beta.occurrence_review WHERE rule=%s
    """, (rule,)).fetchone()
    if path != expected_path:
        raise AssertionError(f"expected {expected_path} review, saw {path}")
    return str(review)


def civil_fixture(connection, request, title, day):
    rule = draft(connection, request, title, day, time(9, 30), 30,
                 frequency="weekly", offsets=[0, 10])
    partner(connection, request + 1, title + " partner", day, time(9, 40), 30)
    preview_call(connection, rule)
    connection.execute("SELECT beta.project_candidates(p,true) FROM beta.proposal p WHERE id=%s", (rule,))
    return rule, review_for(connection, rule, "civil")


def paired_fixture(connection, today, request, first):
    rule = draft(connection, request, "Paired lunar fixture", first, time(15, 30), None, offsets=[0, 10])
    for position, ordinal in ((1, 11), (2, 26)):
        artifact = f'{{"scope":"qualified","fixture":"unified-native-{request}-{position}"}}'
        profile, = connection.execute("""
            INSERT INTO beta.lunar_profile(digest,artifact,first_day,end_day,frequency,
              ordinal,month,convention,intercalation,repeated,birth_basis)
            VALUES (encode(sha256(convert_to(%s,'UTF8')),'hex'),%s,%s,%s,
                    'monthly',%s,NULL,'purnimanta','ordinary','review','explicit_rule')
            RETURNING digest
        """, (artifact, artifact, today + timedelta(days=1), today + timedelta(days=400), ordinal)).fetchone()
        for cycle in (1, 2):
            day = first + timedelta(days=30 * (cycle - 1) + position - 1)
            identity = Jsonb(dict(version=2, convention="purnimanta", month="chaitra", intercalation="ordinary",
                                  lunation_cycle=cycle, paksha="shukla" if ordinal <= 15 else "krishna",
                                  tithi=(ordinal - 1) % 15 + 1))
            connection.execute("""
                INSERT INTO beta.lunar_forecast(profile,identity,cycle,anchor,selected_day,disposition,margin_seconds)
                VALUES (%s,%s,%s,%s,%s,'selected',500)
            """, (profile, identity, cycle, day, day))
            if cycle == 1:
                first_identity = identity
        if position == 1:
            connection.execute("INSERT INTO beta.lunar_generic_rule VALUES (%s,%s,%s,true)",
                               (rule, profile, first_identity))
        else:
            connection.execute("INSERT INTO beta.lunar_rule_member VALUES (%s,2,%s,%s)",
                               (rule, profile, first_identity))
    partner(connection, request + 1, "Second member partner", first + timedelta(days=1), time(15, 30), None)
    preview_call(connection, rule)
    connection.execute("SELECT beta.project_generic_lunar(p,true) FROM beta.proposal p WHERE id=%s", (rule,))
    return rule, review_for(connection, rule, "paired")


def callback(receipt, action, request, **changes):
    return dict(data=make_action_data(action, receipt.offer_id), from_id=OWNER, bot_id=BOT,
                origin=receipt.origin, update_id=request) | changes


def counts(admin, rule):
    return admin.execute("""
        SELECT count(DISTINCT o.id),count(DISTINCT s.id),
               count(DISTINCT o.id) FILTER (WHERE o.override_offer IS NOT NULL)
        FROM beta.occurrence o LEFT JOIN beta.slot s ON s.occurrence=o.id
        WHERE o.rule=%s AND o.enabled
    """, (rule,)).fetchone()


def journal_counts(admin):
    return admin.execute("""
        SELECT count(*),count(m.operation) FROM beta.journal_intent i
        LEFT JOIN beta.journal_operation m USING(operation) WHERE i.event='occurrence_review'
    """).fetchone()


def observe_wait(admin, pids, blocker, futures):
    deadline = monotonic() + 8
    rows = []
    while monotonic() < deadline:
        for future in futures:
            if future.done():
                future.result()
                raise AssertionError("contender returned before both lock waits were witnessed")
        admin.execute("SELECT pg_stat_clear_snapshot()")
        rows = admin.execute("""
            SELECT a.pid, a.wait_event_type, a.wait_event, a.backend_xid IS NULL,
                   %s=ANY(pg_blocking_pids(a.pid)),
                   count(l.pid) FILTER (
                     WHERE NOT l.granted AND l.locktype='advisory' AND l.classid=0
                       AND l.objid=18890421 AND l.objsubid=1 AND l.mode='ExclusiveLock'),
                   count(l.pid) FILTER (WHERE l.granted AND l.locktype IN ('tuple','transactionid'))
            FROM pg_stat_activity a LEFT JOIN pg_locks l ON l.pid=a.pid
            WHERE a.pid=ANY(%s)
            GROUP BY a.pid,a.wait_event_type,a.wait_event,a.backend_xid
            ORDER BY a.pid
        """, (blocker, pids)).fetchall()
        if len(rows) == 2 and all(row[1:] == ("Lock", "advisory", True, True, 1, 0) for row in rows):
            return True
        sleep(0.05)
    raise AssertionError(f"did not witness both advisory-first contenders; last snapshot: {rows}")


def exercise_contention(admin, gateway, worker, operations, journal, router, fixture):
    rule, review, day = fixture
    receipt = router.present_offer(review)
    require(receipt is not None, "UN-contention-offer-delivered")
    before = counts(admin, rule)
    request = 948103
    operation = uuid4()
    obj, evidence = occurrence_intent(receipt, "accept_override", request)
    intent = journal.begin("occurrence_review", obj, evidence, operation_id=str(operation))
    identity = operations._attest(intent)
    pids = [gateway.info.backend_pid, worker.info.backend_pid]
    with ThreadPoolExecutor(max_workers=2) as pool:
        with admin.transaction():
            admin.execute("SELECT pg_advisory_xact_lock(18890421)")
            # The other member was conflict-free in the owner's preview.
            # The lock holder commits a new partner at that member's start.
            partner(admin, 943003, "Queued new member partner", day, time(15, 30), None)
            decision = pool.submit(operations._apply, "occurrence_review", operation,
                                   (OWNER, BOT, receipt.offer_id, receipt.origin, "accept_override", request))
            projection = pool.submit(worker.execute, "SELECT beta.roll_forward()")
            require(observe_wait(admin, pids, admin.info.backend_pid, (decision, projection)),
                    "UN-contention-decision-and-worker-advisory-first")
        verdict = decision.result(timeout=15)
        projection.result(timeout=15)
    require(verdict[0] == "stale" and verdict[3:5] == (0, "conflict_set_changed"),
            "UN-contention-fresh-conflict-set-refused")
    require(operations._finish_committed(identity) == "stale" and counts(admin, rule) == before == (0, 0, 0),
            "UN-contention-stale-marker-and-no-batch-write")
    require(journal_counts(admin) == (3, 3), "UN-contention-exactly-one-marker-per-intent")


def main(socket):
    path = Path(socket)
    if (os.environ.get("STAGE1_NATIVE_ALLOW") != "disposable-only"
            or not re.fullmatch(r"/tmp/dincharya-stage1-native\.[A-Za-z0-9]+/gateway-socket", socket)
            or path.resolve() != path
            or not (path / ".s.PGSQL.5432").is_socket()):
        raise SystemExit("Native unified journey requires the isolated runner socket")

    with connect(socket) as admin:
        fresh, = admin.execute("""
            SELECT current_setting('server_version_num')::int=170011
               AND inet_server_addr() IS NULL
               AND NOT EXISTS(SELECT FROM beta.authority)
               AND NOT EXISTS(SELECT FROM beta.proposal)
               AND to_regclass('beta.occurrence_offer') IS NOT NULL
        """).fetchone()
        if fresh is not True:
            raise RuntimeError("fresh pinned unified candidate required")
        epoch, = admin.execute("""
            INSERT INTO beta.authority(singleton,recipient,bot,enabled,lookback)
            VALUES(true,101,102,true,interval '5 minutes') RETURNING epoch
        """).fetchone()
        today, = admin.execute("SELECT (now() AT TIME ZONE 'Asia/Kolkata')::date").fetchone()
        lunar, lunar_review = paired_fixture(admin, today, 941001, today + timedelta(days=100))
        skipped, skip_review = civil_fixture(admin, 942001, "Skipped civil fixture", today + timedelta(days=13))
        contested_day = today + timedelta(days=201)
        contested, contested_review = paired_fixture(admin, today, 943001, contested_day)
        require(counts(admin, lunar) == (0, 0, 0), "UN-paired-entire-batch-withheld")

        with TemporaryDirectory() as temporary:
            with (AuthorityJournal.create(Path(temporary) / "journal", token_bytes(32),
                                          authority_epoch=str(epoch)) as journal,
                  connect(socket, "personal_gateway") as gateway,
                  connect(socket, "personal_journal_attestor") as attestor,
                  connect(socket, "personal_worker") as worker):
                operations = JournalOperations(journal, attestor, gateway)
                transport = RecordedTransport()
                occurrence = OccurrenceGateway(operations, gateway, OWNER, BOT)
                transitions = RuleTransitionGateway(gateway, OWNER, BOT)

                def new_router():
                    return ActionRouter(owner=OWNER, bot=BOT, occurrence=occurrence, transitions=transitions,
                                        transport=transport, gateway=gateway, durable=True, require_inspection=True)

                router = new_router()
                lunar_receipt = router.present_offer(lunar_review)
                require(lunar_receipt is not None and lunar_receipt.origin > 0,
                        "UN-gateway-paired-preview-acknowledged")
                require(not router.route(callback(lunar_receipt, "approve", 948101)).ok
                        and journal_counts(admin) == (0, 0),
                        "UN-gateway-approval-requires-delivered-inspection")
                inspected = router.dispatch(callback(lunar_receipt, "inspect", 948001))
                require(inspected.ok and any("Second member partner" in page for page in inspected.texts),
                        "UN-gateway-exact-partner-disclosed")
                require(not router.route(callback(lunar_receipt, "approve", 948101, from_id=OWNER + 1)).ok
                        and not router.route(callback(lunar_receipt, "approve", 948101,
                                                      origin=lunar_receipt.origin + 1)).ok
                        and journal_counts(admin) == (0, 0),
                        "UN-gateway-wrong-owner-and-origin-write-nothing")
                approved = router.route(callback(lunar_receipt, "approve", 948101))
                require(approved.ok and approved.state == "approved", "UN-gateway-paired-approval-journaled")
                require(counts(admin, lunar) == (4, 8, 1), "UN-gateway-paired-batch-and-slots-atomic")
                replay = occurrence.decide(lunar_receipt, lunar_receipt.origin, "accept_override", 948101)
                require(replay.status == "approved" and replay.applied == 4 and replay.replayed
                        and journal.head["sequence"] == 2 and journal_counts(admin) == (1, 1),
                        "UN-gateway-approved-replay-read-only")
                restarted = new_router()
                require(not restarted.route(callback(lunar_receipt, "approve", 948101,
                                                     origin=lunar_receipt.origin + 1)).ok,
                        "UN-gateway-restart-rejects-foreign-preview-origin")
                approved_replay = restarted.route(callback(lunar_receipt, "approve", 948101))
                require(approved_replay.ok and approved_replay.state == "approved"
                        and journal_counts(admin) == (1, 1), "UN-gateway-restart-replays-approved-read-only")

                require(send_next_review_notice(gateway, transport, OWNER, BOT, review_entry=True),
                        "UN-gateway-review-notice-delivered")
                notice_origin = 8400 + len(transport.messages)
                notice = dict(data=make_action_data("review", skip_review), from_id=OWNER, bot_id=BOT,
                              origin=notice_origin, update_id=948002)
                router = new_router()
                sent = len(transport.messages)
                require(not router.route(notice | {"origin": notice_origin + 1}).ok
                        and len(transport.messages) == sent,
                        "UN-gateway-restart-rejects-foreign-notice-origin")
                review_route = router.route(notice)
                skip_offer = occurrence.lookup(review_id=skip_review)
                skip_receipt = skip_offer.receipt() if skip_offer is not None else None
                require(review_route.ok and skip_receipt is not None and skip_receipt.origin != notice_origin,
                        "UN-gateway-skip-preview-acknowledged")
                sent = len(transport.messages)
                restarted = new_router()
                again = restarted.present_offer(skip_review)
                require(again is not None and again.offer_id == skip_receipt.offer_id and len(transport.messages) == sent,
                        "UN-gateway-duplicate-preview-sends-nothing")
                router = restarted
                prior = counts(admin, skipped)
                skipped_result = router.route(callback(skip_receipt, "skip", 948102))
                require(skipped_result.ok and skipped_result.state == "skipped",
                        "UN-gateway-explicit-skip-journaled")
                require(counts(admin, skipped) == prior and prior[0] > 0 and journal_counts(admin) == (2, 2),
                        "UN-gateway-skip-preserves-unaffected-occurrences")
                exercise_contention(admin, gateway, worker, operations, journal, router,
                                    (contested, contested_review, contested_day))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: gateway_journey.py /absolute/runner/socket")
    main(sys.argv[1])
