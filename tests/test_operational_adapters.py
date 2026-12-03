from contextlib import contextmanager
from datetime import date
from hashlib import sha256
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import time as wall
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock,patch
from uuid import uuid4

from dincharya.authority_journal import InvalidTransition, JournalError, _atomic_write, canonical, record_bytes
from dincharya.checkpoint_pg import PgDump17, health
from dincharya.checkpoint_review import RestoreReviews, verified_retention
from dincharya.daily_checkpoint import _identity
from dincharya.daily_launcher import provision
from dincharya.daily_live import main, run
from dincharya.journal_delivery import Claim, DeliveryEvidence
from dincharya.operational_custody import FileHeadCustody, FileReceiptCustody
from dincharya.segmented_journal import SCRUB_MAX_AGE_NS, SegmentedJournal


class OperationalTests(TestCase):
    def setUp(self):
        scratch=self.enterContext(TemporaryDirectory())
        self.root=Path(scratch)
        for name in ("state","config","tip","receipts","backups","reviews"):
            (self.root/name).mkdir(mode=0o700)
        self.key=b"x"*32
        self.path=self.root/"journal"
        with SegmentedJournal.create(self.path,self.key) as journal:
            self.tip_value=journal.head
        _atomic_write(self.root/"tip","custody.lock",b"")
        _atomic_write(self.root/"tip","head.json",canonical(self.tip_value))
        self.tip=FileHeadCustody(self.root/"tip")
        self.start=int(wall.time())-15
        self.end=self.start+300
        self.revision="1"*40
        self.host="synthetic-reviewed-host"
        self.approval=dict(owner=101,bot=102,bot_username="FixtureBetaBot",revision=self.revision,host=self.host,
                           profile="daily",start=self.start,end=self.end,commands=[])
        _atomic_write(self.root/"config","journal.key",self.key)
        _atomic_write(self.root/"receipts","receipt.key",b"y"*32)
        self.layout=dict(version=1,revision=self.revision,host=self.host,epoch=self.tip_value["authority_epoch"],
                         expires_at=self.end,journal_root=str(self.path),tip_root=str(self.root/"tip"),
                         receipt_root=str(self.root/"receipts"),approval_sha256=sha256(canonical(self.approval)).hexdigest())
        for role in ("personal_journal_attestor","personal_operator"):
            _atomic_write(self.root/"config",role+".key",f"synthetic-{role}".encode())
        self.config(self.layout)
        _atomic_write(self.root/"state","approval.json",canonical(self.approval))

    def config(self,value):
        raw=canonical(value)
        _atomic_write(self.root/"config","launch.json",raw)
        return sha256(raw).hexdigest()

    def launch(self,digest):
        return ["--authorized-root",str(self.root/"state"),"--revision",self.revision,"--host",self.host,
                "--custody-root",str(self.root/"config"),"--custody-sha256",digest]

    def test_custody_mismatch_expiry_and_missing_inputs_stop_before_transport_and_db(self):
        with patch.dict(os.environ,{},clear=True),patch("psycopg.connect") as connect,patch("dincharya.daily_live.run") as runtime:
            for value in (dict(self.layout,epoch=str(uuid4())),dict(self.layout,expires_at=self.start),
                          dict(self.layout,approval_sha256="2"*64),dict(self.layout,tip_root=self.layout["journal_root"])):
                with self.subTest(value=tuple(value)):
                    with self.assertRaises(SystemExit):
                        main(self.launch(self.config(value)))
            pin=self.config(self.layout)
            with self.assertRaises(SystemExit):
                main(self.launch("0"*64))
            (self.root/"tip"/"custody.lock").unlink()
            with self.assertRaises(SystemExit):
                main(self.launch(pin))
            connect.assert_not_called()
            runtime.assert_not_called()

    def test_explicit_provision_wires_distinct_scoped_connections(self):
        with patch.dict(os.environ,{},clear=True),patch("psycopg.connect") as connect:
            connect.side_effect=[self.enterContext(self.fake_connection()),self.enterContext(self.fake_connection())]
            with provision(self.root/"state",self.root/"config",self.config(self.layout),self.revision,self.host) as custody:
                self.assertEqual(custody.journal.head,self.tip.read())
                self.assertIsNot(custody.attestor,custody.operator)
                self.assertEqual([c.kwargs["user"] for c in connect.call_args_list],
                                 ["personal_journal_attestor","personal_operator"])
                gateway,worker=Mock(),Mock()
                for role,connection in (("personal_gateway",gateway),("personal_worker",worker),
                        ("personal_journal_attestor",custody.attestor),("personal_operator",custody.operator)):
                    connection.autocommit=True
                    connection.info.transaction_status=0
                    connection.execute.return_value.fetchone.return_value=(
                        "dincharya_personal_candidate",role,role,self.layout["epoch"],"fixture",None,None)
                self.assertIs(custody.bind(gateway,worker).operations.journal,custody.journal)
                with self.assertRaises(JournalError):
                    custody.journal.bind_tip_custodian(FileHeadCustody(self.root/"tip"))

    def test_runtime_rejects_approval_changed_after_custody_is_loaded(self):
        with patch("psycopg.connect") as connect,patch("dincharya.attended_runtime.telegram_tls") as transport:
            with self.assertRaisesRegex(ValueError,"changed after custody"):
                run(self.root/"state",self.revision,self.host,recovery=SimpleNamespace(approval_sha256="0"*64))
            connect.assert_not_called()
            transport.assert_not_called()

    @staticmethod
    @contextmanager
    def fake_connection():
        value=Mock()
        value.__enter__=Mock(return_value=value)
        value.__exit__=Mock(return_value=False)
        yield value

    def test_receipt_vault_durable_exact_identity(self):
        vault=FileReceiptCustody(self.root/"receipts",b"y"*32)
        claim=Claim(str(uuid4()),str(uuid4()),"2027-02-02T04:00:00Z",15,str(uuid4()),1)
        operation=str(uuid4())
        evidence=vault.record(claim,operation,b'{"chat":101,"message":301}')
        self.assertTrue(vault.authenticate(claim,operation,evidence))
        self.assertFalse(vault.authenticate(claim,str(uuid4()),evidence))
        self.assertFalse(vault.authenticate(claim,operation,DeliveryEvidence("sent",b"altered",evidence.tag)))
        with self.assertRaises(FileExistsError):
            vault.record(claim,operation,b"altered")
        self.assertTrue(vault.authenticate(claim,operation,evidence))

    def test_stale_scrub_read_fences_health_and_startup(self):
        class Observer:
            autocommit=True
            info=SimpleNamespace(transaction_status=0)
            def execute(self,sql):
                value=(("dincharya_personal_candidate","personal_observer","personal_observer",170000)
                       if sql.startswith("SELECT current_database") else (True,False,False,0,0,0,0))
                if "pg_stat_activity" in sql:
                    value=(False,)
                return SimpleNamespace(fetchone=lambda:value)
            @contextmanager
            def transaction(self):
                yield

        @contextmanager
        def connect():
            yield Observer()

        now=wall.time_ns()
        self.assertEqual(health(connect,journal_root=self.path,key=self.key,tip=self.tip,now_ns=now)["status"],"available")
        self.assertEqual(health(connect,journal_root=self.path,key=self.key,tip=self.tip,
                                now_ns=now+SCRUB_MAX_AGE_NS+1)["status"],"journal_scrub_required")
        with patch.dict(os.environ,{},clear=True),patch("dincharya.segmented_journal.time_ns",return_value=now+SCRUB_MAX_AGE_NS+1), \
                patch("psycopg.connect") as connect,patch("dincharya.daily_live.run") as runtime:
            with self.assertRaises(SystemExit):
                main(self.launch(self.config(self.layout)))
            connect.assert_not_called()
            runtime.assert_not_called()

    def test_reviewed_dump_fences_wrong_binary_before_spawning(self):
        root=self.root/"state"
        binary=root/"pg_dump_fixture"
        program=b"#!/bin/sh\nif [ \"$1\" = --version ]; then echo 'pg_dump (PostgreSQL) 17.0'; else printf 'fixture'; fi\n"
        _atomic_write(root,binary.name,program)
        binary.chmod(0o700)
        passfile=root/".pgpass"
        _atomic_write(root,passfile.name,b"fixture")
        with self.assertRaisesRegex(InvalidTransition,"executable pin mismatch"):
            with PgDump17(binary,"0"*64,passfile,"db")("00000003-00000015-1"):
                self.fail("unreviewed exporter ran")
        with PgDump17(binary,sha256(program).hexdigest(),passfile,"db")("00000003-00000015-1") as stream:
            self.assertEqual(stream.read(),b"fixture")

    def test_retention_requires_exact_independent_signed_restore(self):
        day=date(2027,1,2)
        cipher=b"synthetic encrypted archive"
        digest=sha256(cipher).hexdigest()
        _atomic_write(self.root/"backups",digest+".cms",cipher)
        review_root=self.root/"reviews"
        signer=self.root/"signer.pem"
        result=review_root/"reviewer.pem"
        subprocess.run(["openssl","genpkey","-algorithm","ED25519","-out",signer],check=True,capture_output=True)
        subprocess.run(["openssl","pkey","-in",signer,"-pubout","-out",result],check=True,capture_output=True)
        result.chmod(0o600)
        reviews=RestoreReviews(review_root,sha256(result.read_bytes()).hexdigest())
        with SegmentedJournal.open(self.path,self.key,trusted_head=self.tip.read()) as journal:
            journal.bind_tip_custodian(self.tip)
            op,checkpoint=_identity(journal.head,day)
            record=journal.checkpoint(checkpoint,"9"*64,digest,operation_id=op)
            self.assertEqual(verified_retention(journal,self.root/"backups",[day],reviews).daily,())
            signed=canonical(dict(version=1,day=day.isoformat(),ciphertext_sha256=digest,
                                  checkpoint_sha256=sha256(record_bytes(record)).hexdigest(),database_head_sha256="9"*64,
                                  epoch=record["authority_epoch"],restore_fenced=True,origin_cluster="111",restore_cluster="222"))
            _atomic_write(review_root,digest+".json",signed)
            signature=review_root/(digest+".sig")
            subprocess.run(["openssl","pkeyutl","-sign","-inkey",signer,"-rawin",
                            "-in",review_root/(digest+".json"),"-out",signature],check=True,capture_output=True)
            signature.chmod(0o600)
            self.assertEqual(verified_retention(journal,self.root/"backups",[day],reviews).daily,(digest+".cms",))
            _atomic_write(review_root,digest+".sig",bytes(64))
            with self.assertRaises(InvalidTransition):
                verified_retention(journal,self.root/"backups",[day],reviews)
            self.assertEqual(journal.head["sequence"],1)
            self.assertTrue((self.root/"backups"/(digest+".cms")).exists())
