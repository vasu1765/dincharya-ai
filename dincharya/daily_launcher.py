"""Bind an attended daily authorization to independently provisioned custody."""
from contextlib import ExitStack, contextmanager
from hashlib import sha256
import json
import os
import time

from dincharya.authority_journal import InvalidTransition, _digest, canonical
from dincharya.journal_runtime import RuntimeCustody
from dincharya.operational_custody import FileHeadCustody, FileReceiptCustody, _exact_uuid, private_bytes, private_root
from dincharya.segmented_journal import SegmentedJournal


@contextmanager
def provision(root, custody_root, config_sha256, revision, host, *, clock=time.time):
    """Verify private inputs before handing the already provisioned ports to the runtime."""
    from dincharya.daily_live import Approval
    import psycopg

    root,custody_root=private_root(root),private_root(custody_root)
    _digest(config_sha256,"approved custody digest")
    raw=private_bytes(custody_root,"launch.json",8192)
    if sha256(raw).hexdigest()!=config_sha256:
        raise InvalidTransition("Launch custody digest mismatch")
    config=json.loads(raw)
    fields={"version","revision","host","approval_sha256","epoch","expires_at","journal_root","tip_root","receipt_root"}
    if (type(config) is not dict or set(config)!=fields or canonical(config)!=raw
            or type(config["version"]) is not int or config["version"]!=1
            or (config["revision"],config["host"])!=(revision,host)):
        raise InvalidTransition("Launch custody profile mismatch")
    approval=private_bytes(root,"approval.json",65536)
    approved=Approval.read(approval,revision,host,clock)
    if (sha256(approval).hexdigest()!=config["approval_sha256"] or type(config["expires_at"]) is not int
            or approved.profile!="daily" or config["expires_at"]!=approved.end or not approved.start<=clock()<approved.end
            or os.path.lexists(root/"STOP")):
        raise InvalidTransition("Launch custody authorization is expired, stopped or mismatched")
    epoch=_exact_uuid(config["epoch"])
    journal_root,tip_root,receipt_root=(private_root(config[name]) for name in ("journal_root","tip_root","receipt_root"))
    protected=(root,custody_root,journal_root,tip_root,receipt_root)
    if any(a==b or a.is_relative_to(b) or b.is_relative_to(a) for i,a in enumerate(protected) for b in protected[:i]):
        raise InvalidTransition("Custody roots must be separate")
    journal_key=private_bytes(custody_root,"journal.key",32)
    receipt_key=private_bytes(receipt_root,"receipt.key",32)
    if len(journal_key)!=32 or len(receipt_key)!=32 or journal_key==receipt_key:
        raise InvalidTransition("Separate journal and receipt keys are required")
    if any(name.startswith(("PG","DINCHARYA_PG_")) for name in os.environ):
        raise InvalidTransition("Ambient PostgreSQL settings are forbidden")

    tip=FileHeadCustody(tip_root)
    expected=tip.read()
    if expected.get("authority_epoch")!=epoch:
        raise InvalidTransition("Approved custody epoch differs from independent tip")
    with ExitStack() as stack:
        journal=stack.enter_context(SegmentedJournal.open(journal_root,journal_key,trusted_head=expected))
        journal.bind_tip_custodian(tip)
        journal.require_authority_tip()

        def connect(role):
            data=private_bytes(custody_root,role+".key",1024).decode("utf-8").strip()
            if not data or any(ch.isspace() for ch in data):
                raise InvalidTransition("Invalid database credential file")
            # The release target; only the L2/L3 harness launcher overrides it, explicitly (daily_live.TEST_ENVIRON).
            from dincharya.daily_live import pg_settings
            settings={"port":5432,**pg_settings(),"user":role,
                      "autocommit":True,"connect_timeout":3,
                      "options":"-c statement_timeout=5000 -c lock_timeout=2000"}
            settings["password"]=data
            return stack.enter_context(psycopg.connect(**settings))

        yield RuntimeCustody(journal,tip,connect("personal_journal_attestor"),connect("personal_operator"),
                             FileReceiptCustody(receipt_root,receipt_key),config["approval_sha256"])
