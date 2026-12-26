"""Real n8n with the exact inactive daily renderer, recorded updates and fake delivery."""
from contextlib import ExitStack
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import json
import os
import runpy
import secrets
import time

import httpx

from dincharya.attended_operator import RELAY, signed_route
from dincharya.authority_journal import _atomic_write, _read_json, canonical
from dincharya.daily_live import LiveReview, dispatch
from dincharya.journal_delivery import DeliveryEvidence, SyntheticTransportVerifier
from dincharya.journal_runtime import RuntimeCustody, bind_runtime
from dincharya.lunar_service import envelope
from dincharya.personal_recorded import Recorder
from dincharya.segmented_journal import SegmentedJournal

from native_recovery_receipt import DurableFixtureTip, FRESH, STATE, check, connect


RENDER_SHA = "a8eaa133fcfdafd2bea1c5e567f39fa230a822e5eabc7f6081539972f71600da"
FIXTURE_EMAIL = "fixture@example.invalid"
DB = "dincharya_personal_candidate"


def render():
    current = runpy.run_path(str(Path("scripts/daily-release-config.py")))["workflow"]()
    raw = (json.dumps(current) + "\n").encode()
    check(sha256(raw).hexdigest() == RENDER_SHA, "exact rendered workflow digest")
    check(not current["active"] and not any("credentials" in node for node in current["nodes"]),
          "inactive credential-free native workflow lineage")
    check(current["nodes"][1]["parameters"]["url"] == "http://dincharya-lunar:8080/lunar", "exact internal listener")
    return raw, current


def ready(http):
    for _ in range(45):
        try:
            if http.get("/healthz/readiness").status_code == 200:
                return
        except httpx.ConnectError:
            pass
        time.sleep(1)
    check(False, "n8n health readiness")


def register(http, first, raw, workflow, state):
    ready(http)
    if first:
        credentials = dict(email=FIXTURE_EMAIL, firstName="Synthetic", lastName="Fixture")
        credentials["password"] = "A7" + secrets.token_urlsafe(30)
        http.post("/rest/owner/setup", json=credentials).raise_for_status()
        created = http.post("/rest/workflows", content=raw, headers={"content-type":"application/json"})
        created.raise_for_status()
        record = created.json()["data"]
        check(record["active"] is False, "imported workflow remained inactive")
        check(http.post(RELAY,json={}).status_code == 404, "inactive webhook cannot execute")
        for name in ("name","nodes","connections"):
            check(record[name]==workflow[name], "import persisted reviewed workflow structure")
        state.update(login=credentials["password"],flow=record["id"])
        print("PASS exact_rendered_digest=1 inactive_import=1 inactive_webhook_denied=1", flush=True)
        http.post(f"/rest/workflows/{record['id']}/activate",json={"versionId":record["versionId"]}).raise_for_status()
        state["version"]=record["versionId"]
    else:
        auth={"emailOrLdapLoginId":FIXTURE_EMAIL}
        auth["password"]=state["login"]
        http.post("/rest/login",json=auth).raise_for_status()
        record=http.get(f"/rest/workflows/{state['flow']}")
        record.raise_for_status()
        data=record.json()["data"]
        check(data["active"] is True and data["id"]==state["flow"] and data["versionId"]==state["version"],
              "restart retained the same active workflow and version")
        for name in ("name","nodes","connections"):
            check(data[name]==workflow[name], "restart retained exact reviewed workflow structure")
        print("PASS same_workflow_version_active_after_n8n_restart", flush=True)


def wait_webhook(http):
    for _ in range(24):
        status=http.post(RELAY,json={},headers={"x-dincharya-signature":"fixture-invalid"}).status_code
        if status in (403,500,502):
            return status
        check(status==404,"unexpected webhook readiness status")
        time.sleep(0.25)
    check(False,"registered webhook readiness")


class FixtureReceipts(SyntheticTransportVerifier):
    def record(self, claim, operation, payload):
        evidence=DeliveryEvidence("sent",payload,self.tag(claim,operation,"sent",payload))
        if (STATE/"paired-receipt.json").exists():
            raise AssertionError("fake reminder was repeated")
        _atomic_write(STATE,"paired-receipt.json",canonical(dict(operation=operation,evidence=evidence.tag)))
        return evidence


def _recorded_update(request,text,now,*,actor=101,chat=101):
    return {"update_id":request,"message":{"text":text,"date":int(now.timestamp()),
            "from":{"id":actor,"is_bot":False},"chat":{"id":chat,"type":"private"}}}


def _signed(update,key,now,recipient=101):
    return envelope(key,dict(operation="daily_review",recipient=recipient,bot_id=102,update=update),
                    update["update_id"],now.timestamp)


def run(first):
    check(FRESH,"only the pinned fresh-cluster fixture is supported")
    raw,workflow=render()
    if first:
        STATE.mkdir(mode=0o700)
        state=dict(journal=os.urandom(32).hex(),receipts=os.urandom(32).hex(),relay=secrets.token_hex(32))
    else:
        state=_read_json(STATE,"relay-fixture.json")
    with ExitStack() as stack:
        print("STAGE journal_runtime_and_exclusive_ownership",flush=True)
        admin=connect(stack,DB)
        if first:
            admin.execute("GRANT personal_journal_runtime TO personal_gateway,personal_worker,"
                          "personal_journal_attestor,personal_operator")
        gateway,worker,attestor,operator=(connect(stack,DB,role) for role in
            ("personal_gateway","personal_worker","personal_journal_attestor","personal_operator"))
        epoch,=admin.execute("SELECT epoch FROM beta.authority").fetchone()
        for role, session in (("personal_gateway",gateway),("personal_worker",worker)):
            check(session.execute("SELECT beta.acquire()").fetchone()==(True,),"one exclusive operator and worker")
            contender=connect(stack,DB,role)
            check(contender.execute("SELECT beta.acquire()").fetchone()==(False,),"competing role denied")
            contender.close()
        witness=DurableFixtureTip()
        journal_key=bytes.fromhex(state["journal"])
        if first:
            journal=stack.enter_context(SegmentedJournal.create(STATE/"journal",journal_key,authority_epoch=str(epoch)))
            witness.initialize(journal.head)
        else:
            journal=stack.enter_context(SegmentedJournal.open(STATE/"journal",journal_key,trusted_head=witness.read()))
        custody=RuntimeCustody(journal,witness,attestor,operator,FixtureReceipts(bytes.fromhex(state["receipts"])))
        app=bind_runtime(gateway,worker,custody)
        if first:
            state["approval"]=sha256(b"published-free synthetic relay qualification").hexdigest()
            admin.execute("INSERT INTO beta.live_release(epoch,digest,profile,opens,closes) VALUES (%s,%s,'daily',"
                          "now()-interval '10 minutes',now()+interval '20 minutes')",(epoch,state["approval"]))
        gate="SELECT beta.journal_live_gate(101::bigint,102::bigint,%s,'daily',%s,%s)"
        check(gateway.execute(gate,(state["approval"],"start",None)).fetchone()==((0 if first else 48003),),
              "exact daily release and durable cursor")

        print("STAGE n8n_inactive_import" if first else "STAGE n8n_restart_readback",flush=True)
        http=stack.enter_context(httpx.Client(base_url="http://relay:5678",timeout=8,trust_env=False,
                                            transport=httpx.HTTPTransport(retries=0,trust_env=False)))
        submit=stack.enter_context(signed_route(state["relay"],http))
        register(http,first,raw,workflow,state)
        rejection=wait_webhook(http)
        print(f"PASS invalid_relay_http={rejection}",flush=True)
        now=datetime.now(timezone.utc)
        count=0
        approval=SimpleNamespace(owner=101,bot=102,profile="daily",start=0)
        transport=SimpleNamespace(approval=approval,callback_id=None)
        recorder=Recorder(101,102)
        review=LiveReview(gateway,state["relay"],approval,recorder,lambda *_:None)
        review.journal_application=app
        out=Recorder(101,102,allocate=lambda:47002)

        def safe_send(method, value):
            check(first,"restart must never send again")
            return out(method,value)

        def relay(value,signature):
            nonlocal count
            submit(value,signature)
            count+=1

        if first:
            print("STAGE signature_identity_and_response",flush=True)
            foreign=_recorded_update(48000,"/today",now,actor=103)
            forged=_recorded_update(48000,"/today",now,chat=103)
            for update in (foreign,forged):
                dispatch(review,transport,update,now,relay)
                payload,sig=_signed(update,state["relay"],now)
                check(review.handle(payload,sig,now)=="denied","signed envelope cannot override foreign identity")
            check(count==0,"foreign and forged updates never relayed")
            original=_recorded_update(48000,"/today",now)
            payload,sig=_signed(original,state["relay"],now)
            check(review.handle(payload,"0"*64,now)=="denied","bad application signature denied")
            response=http.post("http://127.0.0.1:8080/lunar",json=payload,headers={"x-dincharya-signature":sig})
            check(response.status_code==403 and response.json()=={"status":"denied"},"unsolicited signed echo denied")
            try:
                submit(payload,"0"*64)
            except httpx.HTTPStatusError as error:
                check(error.response.status_code==500,"exact n8n workflow forwards the gateway rejection")
            else:
                check(False,"invalid signature reached an active pending echo")
            original_post=http.post
            def altered_response(*args,**kwargs):
                returned=original_post(*args,**kwargs)
                check(returned.status_code==200,"valid signed echo reached the response check")
                return httpx.Response(200,json={"status":"tampered"},request=returned.request)
            with patch.object(http,"post",altered_response):
                try:
                    submit(payload,sig)
                except ValueError:
                    pass
                else:
                    check(False,"altered n8n response acknowledged a real signed echo")
            for mocked in ({"status":"accepted"},{"status":"tampered"}):
                with httpx.Client(transport=httpx.MockTransport(lambda _request:httpx.Response(200,json=mocked))) as fake:
                    # Same listener lifetime as the production route. A fabricated reply must not replace its callback.
                    try:
                        with patch.object(http,"post",fake.post):
                            submit(payload,sig)
                    except ValueError:
                        pass
                    else:
                        check(False,"fabricated response cannot stand in for signed echo")
            check(admin.execute("SELECT count(*) FROM beta.ui_call").fetchone()==(0,),"forgery caused no attempts")
            print("PASS invalid_signature_denied=1 invalid_pending_echo_denied=1 forged_identity_denied=2 unsolicited_echo_denied=1 false_ack_denied=3",flush=True)

            print("STAGE signed_journal_decision_and_fake_worker",flush=True)
            update=_recorded_update(48001,"Schedule Class tomorrow from 06:00 to 07:15; 15 minutes before",now)
            dispatch(review,transport,update,now,relay)
            preview=recorder.messages[max(recorder.messages)]
            query=dict(id="synthetic-native-review",message=preview,
                       data=preview["reply_markup"]["inline_keyboard"][0][0]["callback_data"],
                       **{"from":{"id":101,"is_bot":False}})
            callback={"update_id":48002,"callback_query":query}
            dispatch(review,transport,callback,now,relay)
            check(admin.execute("SELECT state,duration_minutes,offsets FROM beta.proposal WHERE request_id=48001").fetchone()
                  ==("active",75,[15]),"signed proposal committed through the journal")
            check(journal.head["sequence"]==2,"one durable approval intent and commit")
            custody.worker(worker,safe_send,101,102)()
            check(list(out.calls)==["sendMessage"],"exactly one fake reminder")
            check(admin.execute("SELECT count(*) FROM beta.journal_delivery_outcome WHERE outcome='sent' AND message=47002").fetchone()
                  ==(1,),"exact paired fake reminder settlement")
            # The gate returns its pre-operation row for ack. Read the committed
            # cursor separately and verify it again in a fresh gateway session.
            check(gateway.execute(gate,(state["approval"],"ack",48003)).fetchone()==(0,),"prior cursor returned at ack")
            check(gateway.execute(gate,(state["approval"],"check",None)).fetchone()==(48003,),"cursor committed")
            check(count==2 and journal.head["sequence"]==4,"two signed calls, one decision and one reminder")
            state.update(callback=query,sequence=journal.head["sequence"])
            _atomic_write(STATE,"relay-fixture.json",canonical(state))
            print("PASS signed_requests=2 journal_decisions=1 fake_reminders=1 paired_receipts=1 competing_roles_denied=2",flush=True)
        else:
            print("STAGE signed_replay_after_cold_restart",flush=True)
            repeated={"update_id":48004,"callback_query":state["callback"]}
            dispatch(review,transport,repeated,now,relay)
            check(count==1,"persistent webhook serves the signed retry")
            check(journal.head["sequence"]==state["sequence"],"replay did not append another decision")
            custody.worker(worker,safe_send,101,102)()
            check(not out.calls,"no transport during restart check")
            check(admin.execute("SELECT count(*) FROM beta.journal_operation WHERE outcome='active'").fetchone()==(1,),
                  "replay preserved exactly one approved mutation")
            print("PASS signed_restart_replay=1 duplicate_decisions=0 duplicate_reminders=0 competing_roles_denied=2",flush=True)
        check(witness.read()==journal.head,"original exact independent tip advanced correctly")
