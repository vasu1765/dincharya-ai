from contextlib import contextmanager
from datetime import date, datetime, time, timedelta
from hashlib import sha256
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory, TemporaryFile
from unittest import TestCase
from unittest.mock import Mock, patch

from dincharya.authority_journal import InvalidTransition
from dincharya.daily_checkpoint import IST, SnapshotState, _identity, capture, retention, verify_replica
from dincharya.segmented_journal import SegmentedJournal
from test_segmented_journal import FileTip


class CheckpointTests(TestCase):
    def setUp(self):
        # Keep the synthetic scrub and capture on the same clock even if WSL resyncs.
        # test_segmented_journal covers backward and expired readings separately.
        self.enterContext(patch("dincharya.segmented_journal.time_ns", return_value=1_800_000_000_000_000_000))
        scratch=TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root=Path(scratch.name)
        self.state=self.root/"state"
        self.state.mkdir(mode=0o700)
        self.stop=self.state/"STOP"
        self.stop.touch(mode=0o600)
        self.spool=self.root/"spool"
        self.spool.mkdir(mode=0o700)
        self.journal=self.enterContext(SegmentedJournal.create(self.root/"journal",b"p"*32))
        self.tip=FileTip(self.root/"head-custody")
        self.tip.setup(self.journal.head)
        self.journal.bind_tip_custodian(self.tip)
        self.stable=SnapshotState(self.journal.head["authority_epoch"],"3"*64,False,False)
        self.inspect=Mock(return_value=self.stable)
        self.payload=b"networkless synthetic archive fixture\x00\x01"

        @contextmanager
        def dump(observed):
            self.assertEqual(observed,self.stable)
            with TemporaryFile(mode="w+b") as handle:
                handle.write(self.payload)
                handle.seek(0)
                yield handle

        self.dump=Mock(side_effect=dump)

    def run_capture(self, when, cert=None, digest=None):
        return capture(self.journal,now=when,clock=time(3),state_root=self.state,spool=self.spool,
                       certificate=cert,certificate_sha256=digest,observe=self.inspect,dump=self.dump)

    def certificate(self):
        key=self.root/"recipient.key"
        cert=self.root/"recipient.crt"
        subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","1",
                        "-subj","/CN=Disposable journal checkpoint","-keyout",str(key),"-out",str(cert)],
                       stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True)
        return key,cert,sha256(cert.read_bytes()).hexdigest()

    def test_daily_checkpoint_commits_exact_encrypted_archive_once(self):
        key,cert,digest=self.certificate()
        when=datetime(2026,12,3,3,30,tzinfo=IST)
        self.assertIsNone(self.run_capture(when-timedelta(hours=1)))
        self.inspect.assert_not_called()
        result=self.run_capture(when,cert,digest)
        self.assertEqual(self.run_capture(when+timedelta(minutes=10)),result)
        self.dump.assert_called_once()
        path=self.spool/result
        self.assertEqual(sha256(path.read_bytes()).hexdigest(),path.stem)
        with path.open("rb") as cipher:
            plain=subprocess.run(["openssl","cms","-decrypt","-binary","-inform","DER",
                                  "-recip",str(cert),"-inkey",str(key)],stdin=cipher,capture_output=True,check=True)
        self.assertEqual(plain.stdout,self.payload)
        self.assertTrue(verify_replica(path.stem,lambda digest:(self.spool/(digest+".cms")).open("rb")))
        self.assertEqual(self.tip.read(),self.journal.head)
        operation,_=_identity(self.journal.head,when.date())
        _,record=self.journal.operation(operation)
        self.assertEqual(record["evidence"],dict(database_head_sha256="3"*64,ciphertext_sha256=path.stem))

    def test_live_or_changed_snapshot_cannot_gain_checkpoint_authority(self):
        when=datetime(2026,12,3,3,30,tzinfo=IST)
        self.inspect.return_value=SnapshotState(self.stable.epoch,"3"*64,False,True)
        with self.assertRaises(InvalidTransition):
            self.run_capture(when)
        self.dump.assert_not_called()
        self.inspect.side_effect=(self.stable,SnapshotState(self.stable.epoch,"4"*64,False,False))
        _,cert,digest=self.certificate()
        with self.assertRaises(InvalidTransition):
            self.run_capture(when,cert,digest)
        self.assertEqual(self.journal.head["sequence"],0)

    def test_missing_stop_or_mismatched_recipient_fails_closed(self):
        when=datetime(2026,12,3,3,30,tzinfo=IST)
        self.stop.unlink()
        with self.assertRaises(FileNotFoundError):
            self.run_capture(when)
        self.dump.assert_not_called()
        self.stop.touch(mode=0o600)
        _,cert,_=self.certificate()
        with self.assertRaisesRegex(ValueError,"recipient pin"):
            self.run_capture(when,cert,"0"*64)
        self.assertEqual(self.journal.head["sequence"],0)

    def test_retention_proposes_only_verified_ciphertext_and_keeps_history(self):
        first=date(2026,1,5)
        names={}
        for index in range(40):
            day=first+timedelta(days=index)
            data=f"synthetic sealed bytes for {day.isoformat()}".encode()
            digest=sha256(data).hexdigest()
            f=self.spool/(digest+".cms")
            with f.open("xb") as h:
                h.write(data)
            f.chmod(0o600)
            names[index]=f.name
            op,cp=_identity(self.journal.head,day)
            self.journal.checkpoint(cp,"8"*64,digest,operation_id=op)
        (self.spool/"unrelated.txt").touch()
        calendar_days=[first+timedelta(days=i) for i in range(40)]
        plan=retention(self.journal,self.spool,calendar_days)
        self.assertEqual(plan.daily,tuple(names[i] for i in range(39,32,-1)))
        self.assertEqual(plan.weekly,tuple(names[i] for i in (39,34,27,20)))
        self.assertEqual(len(plan.surplus),31)
        self.assertEqual(len(list(self.spool.iterdir())),41)
        self.assertEqual(self.journal.head["sequence"],40)
        (self.spool/names[27]).write_bytes(b"corruption")
        with self.assertRaises(InvalidTransition):
            retention(self.journal,self.spool,calendar_days)
        self.assertEqual(self.journal.head["sequence"],40)
