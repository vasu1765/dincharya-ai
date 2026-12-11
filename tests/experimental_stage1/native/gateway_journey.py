"""Native PostgreSQL and simulated Telegram journey. Invoke through the authorized Stage 1 runner."""

from contextlib import closing
from datetime import datetime, time, timedelta, timezone
import os
from pathlib import Path
from secrets import token_bytes
import sys
from tempfile import TemporaryDirectory

import psycopg

from dincharya.authority_journal import AuthorityJournal
from dincharya.conflict_disclosure_receipt import Gateway
from dincharya.conflict_gateway_routing import make_callback, route_callback
from dincharya.conflict_postgres import PostgresConflictRepository
from dincharya.journal_operations import JournalOperations

OWNER, BOT = 101, 102


def require(condition, label):
    if not condition:
        raise AssertionError(label)
    print(f"PASS {label}")


class RecordedTransport:
    def __init__(self):
        self.messages = []

    def send(self, chat_id, text):
        if chat_id != OWNER or not text:
            raise AssertionError("synthetic transport received unexpected data")
        self.messages.append(text)
        return {"message_id": 8100+len(self.messages)}


def main(socket):
    if os.environ.get("STAGE1_NATIVE_ALLOW") != "disposable-only" or not Path(socket).is_absolute():
        raise SystemExit("Native gateway journey requires the isolated runner")
    if not (Path(socket)/".s.PGSQL.5432").is_socket():
        raise SystemExit("Private PostgreSQL Unix socket unavailable")

    def connect(role=None):
        conn = psycopg.connect(host=socket,port=5432,user="postgres",
                               dbname="dincharya_personal_candidate",autocommit=True)
        if role == "gateway":
            conn.execute("SET SESSION AUTHORIZATION personal_gateway")
            require(conn.execute("SELECT beta.acquire()").fetchone()==(True,),"gateway-session-owned")
        elif role == "attestor":
            conn.execute("SET SESSION AUTHORIZATION personal_journal_attestor")
        return closing(conn)

    with connect() as admin, connect("attestor") as attestor, TemporaryDirectory() as scratch:
        epoch = admin.execute("""
          INSERT INTO beta.authority(singleton,recipient,bot,enabled,lookback)
          VALUES(true,101,102,true,interval '5 minutes') RETURNING epoch
        """).fetchone()[0]
        admin.execute("GRANT personal_journal_runtime TO personal_gateway")
        day = admin.execute("SELECT (now() AT TIME ZONE 'Asia/Kolkata')::date+2").fetchone()[0]
        for request, title, local_date, at, duration in (
            (611001,"पाठ",day,time(23,30),30),
            (611002,"Midnight review",day+timedelta(days=1),time(0),20),
        ):
            rule = admin.execute("""
                INSERT INTO beta.proposal(request_id,epoch,expires,title,frequency,starts,at_time,offsets,state,duration_minutes)
                VALUES(%s,%s,now()+interval '1 day',%s,'once',%s,%s,ARRAY[0],'active',%s) RETURNING id
            """,(request,epoch,title,local_date,at,duration)).fetchone()[0]
            admin.execute("INSERT INTO beta.occurrence(rule,starts) VALUES(%s,(%s::date+%s::time) AT TIME ZONE 'Asia/Kolkata')",
                          (rule,local_date,at))
        transport = RecordedTransport()
        key = token_bytes(32)
        path = Path(scratch)/"journal"
        with AuthorityJournal.create(path,key,authority_epoch=str(epoch)) as journal, connect("gateway") as connection:
            repo = PostgresConflictRepository(connection,JournalOperations(journal,attestor,connection),OWNER,BOT)
            service = Gateway(repo,transport)
            proposal, _ = connection.execute("SELECT * FROM beta.ui_draft_v2(%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (OWNER,BOT,611003,"Cross midnight","once",day,time(23,45),[0,5],35)).fetchone()
            offer_id, count, digest, expires = repo.reserve_offer(proposal)
            offer_id = str(offer_id)
            offer, texts = service.open_offer(offer_id=offer_id,owner_id=OWNER,bot_id=BOT,origin="chat:101",
                proposal_id=str(proposal),proposal_revision=1,spans=(),expires_at=expires,max_items=1,declared_count=count)
            require(count==2 and offer.digest==digest and len(texts)==2,"gateway-two-frozen-cross-midnight-conflicts")
            require(not service.serve_pages(offer,texts,OWNER),"gateway-every-page-acknowledged")
            previous_head = journal.head

        with AuthorityJournal.open(path,key,trusted_head=previous_head) as journal, connect("gateway") as connection:
            repo = PostgresConflictRepository(connection,JournalOperations(journal,attestor,connection),OWNER,BOT)
            restarted = Gateway(repo,transport)
            now = datetime.now(timezone.utc)
            stored = repo.get_offer(offer_id)
            require(stored.page_message_ids=={1:8101,2:8102},"gateway-restart-recovers-page-receipts")
            callback = dict(data=make_callback("approve",offer_id,2), from_id=OWNER, bot_id=BOT,
                            origin="chat:101", message_id=8102, update_id=8120)

            def route(update):
                return route_callback(restarted,update,owner_id=OWNER,bot_id=BOT,origin="chat:101",now=now)

            require(not route(dict(callback,message_id=8101)).ok,"gateway-foreign-page-cannot-approve")
            require(not route(dict(callback,from_id=999)).ok,"gateway-foreign-owner-cannot-approve")
            result = route(callback)
            require(result.ok and result.intent[0]=="active","gateway-journal-applied-exact-disclosed-offer")
            require(not route(callback).ok and repo.get_offer(offer_id).consumed,"gateway-duplicate-owner-callback-closed")
            replay = connection.execute("SELECT status,ticket FROM beta.journal_replay_override(%s,%s,%s,%s,true)",
                        (OWNER,BOT,offer_id,8102)).fetchone()
            require(replay==("active",None),"gateway-replay-read-only")
            state = admin.execute("""
                SELECT count(DISTINCT o.id),count(DISTINCT s.id),count(DISTINCT f.operation)
                FROM beta.occurrence o JOIN beta.slot s ON s.occurrence=o.id
                JOIN beta.override_offer f ON f.id=o.override_offer WHERE o.rule=%s AND o.enabled
            """,(proposal,)).fetchone()
            require(state==(1,2,1) and journal.head["sequence"]==2,"gateway-occurrence-slots-journal-single-commit")


if __name__=="__main__":
    main(sys.argv[1])
