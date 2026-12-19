"""W-04 offline logic tests for the native-gated worker restart, journal reopen and receipt custody probe.

Real journal, tip custody and receipt vault code over a temporary directory; PostgreSQL and the worker process are
fakes. Nothing here starts a process or opens a database."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from secrets import token_bytes
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4

from dincharya.authority_journal import _atomic_write, canonical
from dincharya.journal_delivery import Claim
from dincharya.operational_custody import FileHeadCustody, FileReceiptCustody
from dincharya.segmented_journal import SegmentedJournal
from tools.uat.isolated import native_worker_restart as restart
from tools.uat.isolated.lifecycle import HarnessBlocked

CANDIDATE, SYSTEM, ARGV = "a" * 40, "1234567890123", ("worker", "--synthetic")


class Cursor:
    def __init__(self, rows):
        self.rows = rows

    def fetchall(self):
        return self.rows


class FakeWorker:
    def __init__(self, pid):
        self.pid, self.killed, self.exit = pid, False, None

    def kill(self):
        self.killed, self.exit = True, -9

    def wait(self, timeout):
        return self.exit


class Fixture:
    def __init__(self, test):
        root = Path(test.enterContext(TemporaryDirectory()))
        for name in ("tip", "receipts"):
            (root / name).mkdir(mode=0o700)
        self.root, self.key = root, token_bytes(32)
        self.journal = SegmentedJournal.create(root / "journal", self.key, authority_epoch=str(uuid4()))
        test.addCleanup(self.close)
        _atomic_write(root / "tip", "head.json", canonical(self.journal.head))
        _atomic_write(root / "tip", "custody.lock", b"")
        self.tip = FileHeadCustody(root / "tip")
        self.journal.bind_tip_custodian(self.tip)
        self.receipts = FileReceiptCustody(root / "receipts", token_bytes(32))
        claim = Claim(str(uuid4()), str(uuid4()), "2026-12-13T06:07:00+00:00", 0, str(uuid4()), 1)
        self.operation = str(uuid4())
        self.evidence = self.receipts.record(claim, self.operation, b'{"chat":1,"message":2}')
        self.claim = claim
        self.rows = {"slot": {8: dict(id=8, state="uncertain", attempts=1, lease=None, chat=None, message=None)},
                     "journal_delivery_reservation": {self.operation: dict(operation=self.operation, attempt=1)},
                     "journal_delivery_outcome": {self.operation: dict(operation=self.operation, outcome="sent")},
                     "attempt": {}}
        self.transport, self.backend, self.locks, self.spawned = 0, [100], [[]], []
        self.reopened = None

    def close(self):
        for journal in (self.reopened, self.journal):
            if journal is not None:
                journal.close()

    def admin(self):
        return self

    def execute(self, sql, args=()):
        assert sql == restart.LOCK_SQL
        return Cursor(self.locks[-1])

    def probe(self, *, respawn_pid=222):
        def spawn():
            self.backend.append(self.backend[-1] + 1)
            self.locks.append([(self.backend[-1],)])
            self.spawned.append(FakeWorker(respawn_pid))
            return self.spawned[-1]

        self.locks[-1] = [(self.backend[-1],)]  # the first worker owns the advisory lock
        probe = restart.WorkerRestartProbe(
            admin=self, rows=lambda: deepcopy(self.rows), spawn=spawn, journal_path=self.root / "journal",
            journal_key=self.key, tip=self.tip, receipts=self.receipts,
            receipt_claims=[(self.claim, self.operation, self.evidence)], transport_calls=lambda: self.transport,
            backend_pid=lambda: self.backend[-1], sleeper=lambda _: None)
        return probe

    def kill_hook(self, worker):
        """Killing the first worker releases its advisory ownership."""
        kill = worker.kill

        def release():
            kill()
            self.locks[-1] = []

        worker.kill = release
        return worker


class GrantTests(unittest.TestCase):
    def grant(self, **override):
        values = dict(candidate=CANDIDATE, system_id=SYSTEM, argv=ARGV) | override
        return restart.grant_digest(**values)

    def test_absent_wrong_or_differently_bound_grant_refuses_before_any_side_effect(self):
        with TemporaryDirectory() as marker:
            built = []
            for label, environ in (("absent", {}), ("garbage", {restart.GRANT_ENV: "0" * 64}),
                                   ("other candidate", {restart.GRANT_ENV: self.grant(candidate="b" * 40)}),
                                   ("other cluster", {restart.GRANT_ENV: self.grant(system_id="999")}),
                                   ("other command", {restart.GRANT_ENV: self.grant(argv=("worker", "--live"))})):
                with self.subTest(label), self.assertRaises(HarnessBlocked):
                    restart.run_native(environ, marker, CANDIDATE, SYSTEM, ARGV, lambda: built.append(1))
            self.assertEqual((built, list(Path(marker).iterdir())), ([], []))

    def test_grant_is_consumed_before_the_first_side_effect_and_never_repeats(self):
        with TemporaryDirectory() as marker:
            environ, built = {restart.GRANT_ENV: self.grant()}, []

            def factory():
                built.append(1)
                raise RuntimeError("native step failed after consumption")

            with self.assertRaises(RuntimeError):
                restart.run_native(environ, marker, CANDIDATE, SYSTEM, ARGV, factory)
            self.assertEqual([p.name for p in Path(marker).iterdir()], [f"{self.grant()}.consumed"])
            with self.assertRaisesRegex(HarnessBlocked, "already consumed"):
                restart.run_native(environ, marker, CANDIDATE, SYSTEM, ARGV, factory)
            self.assertEqual(built, [1])

    def test_malformed_candidate_is_refused_and_module_has_no_entry_point(self):
        with self.assertRaises(HarnessBlocked):
            restart.grant_digest("main", SYSTEM, ARGV)
        self.assertFalse(hasattr(restart, "main"))
        self.assertNotIn("__main__", Path(restart.__file__).read_text().split('"""', 2)[2])


class RestartProbeTests(unittest.TestCase):
    def run_probe(self, fixture, **kwargs):
        probe = fixture.probe(**kwargs)
        first = fixture.kill_hook(FakeWorker(111))
        probe.run(fixture.journal, first)
        fixture.reopened = probe.journal
        return probe, first

    def test_clean_restart_preserves_quarantine_journal_tip_and_receipt_custody(self):
        fixture = Fixture(self)
        probe, first = self.run_probe(fixture)
        self.assertTrue(first.killed)
        self.assertEqual((len(fixture.spawned), fixture.spawned[0].pid), (1, 222))
        self.assertEqual(probe.journal.head, fixture.tip.read())
        self.assertIsNot(probe.journal, fixture.journal)
        self.assertEqual(fixture.rows["slot"][8]["state"], "uncertain")
        self.assertEqual(fixture.transport, 0)

    def expect_mismatch(self, mutate, text, *, errors=(restart.RestartMismatch,)):
        fixture = Fixture(self)
        probe = fixture.probe()
        first = fixture.kill_hook(FakeWorker(111))
        spawn = probe.spawn

        def tampering_spawn():
            worker = spawn()
            mutate(fixture)
            return worker

        probe.spawn = tampering_spawn
        with self.assertRaisesRegex(errors, text):
            probe.run(fixture.journal, first)
        # the quarantined slot was not settled by the probe itself
        return fixture

    def test_a_resend_a_released_slot_or_a_new_attempt_is_a_mismatch(self):
        cases = (("transport", lambda f: setattr(f, "transport", 1), "called the transport"),
                 ("pending", lambda f: f.rows["slot"][8].update(state="pending"), "slots changed|left uncertain"),
                 ("sent", lambda f: f.rows["slot"][8].update(state="sent", chat=1, message=2), "left uncertain"),
                 ("attempt", lambda f: f.rows["attempt"].update({"t": {}}), "attempts changed"),
                 ("reservation", lambda f: f.rows["journal_delivery_reservation"].clear(), "reservations changed"),
                 ("outcome", lambda f: f.rows["journal_delivery_outcome"].clear(), "outcomes changed"))
        for label, mutate, text in cases:
            with self.subTest(label):
                self.expect_mismatch(mutate, text)

    def test_receipt_vault_tampering_extra_receipt_and_journal_drift_are_mismatches(self):
        def tamper(f):
            path = f.root / "receipts" / f"{f.operation}.json"
            path.write_bytes(path.read_bytes().replace(b"1", b"3", 1))

        def extra(f):
            (f.root / "receipts" / f"{uuid4()}.json").write_bytes(b"{}")

        def drift(f):
            f.tip.read = lambda: dict(f.journal.head, sequence=f.journal.head["sequence"] + 1)

        for label, mutate, text in (("tamper", tamper, "vault inventory or bytes changed|no longer authenticates"),
                                    ("extra", extra, "vault inventory or bytes changed"),
                                    ("drift", drift, "journal head differs")):
            with self.subTest(label):
                self.expect_mismatch(mutate, text, errors=restart.RestartMismatch)

    def test_unreleased_ownership_or_reused_pid_or_same_backend_is_refused(self):
        fixture = Fixture(self)
        probe = fixture.probe()
        stubborn = FakeWorker(111)  # kill does not release the lock
        with self.assertRaisesRegex(HarnessBlocked, "still holds advisory ownership"):
            probe.run(fixture.journal, stubborn)
        fixture = Fixture(self)
        with self.assertRaisesRegex(restart.RestartMismatch, "reused the killed pid"):
            fixture.probe(respawn_pid=111).run(fixture.journal, fixture.kill_hook(FakeWorker(111)))
        fixture = Fixture(self)
        probe = fixture.probe()
        first = fixture.kill_hook(FakeWorker(111))
        spawn = probe.spawn
        probe.spawn = lambda: (lambda w: (fixture.backend.append(fixture.backend[0]), w)[1])(spawn())
        with self.assertRaisesRegex(restart.RestartMismatch, "backend session was not replaced"):
            probe.run(fixture.journal, first)

    def test_worker_that_does_not_exit_blocks_before_reopening_the_journal(self):
        fixture = Fixture(self)
        probe = fixture.probe()

        class Hung(FakeWorker):
            def wait(self, timeout):
                return None

        with self.assertRaisesRegex(HarnessBlocked, "did not exit"):
            probe.run(fixture.journal, Hung(111))
        self.assertEqual(fixture.spawned, [])
        self.assertIsNone(probe.journal)


if __name__ == "__main__":
    unittest.main()
