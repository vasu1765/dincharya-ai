"""VM-03-01 (guest reaped after QMP handshake failure) and the dual kernel command-line record. No VM or QEMU."""
import os
import socket
import subprocess
import sys
import threading
import time
from unittest import TestCase
from unittest.mock import Mock, patch

from tools.uat.isolated import clock_qualification as cq, timeshift as ts
from test_uat_vm_clock_qualification import NONCE, kmsg
from test_uat_vm_corrections_01 import Host, zeros
from test_uat_vm_h03_08_09 import FakeRunner


class RealChildRunner(FakeRunner):
    """Starts a REAL child process standing in for QEMU; its QMP socket answers garbage (or nothing)."""
    garbage = b'not json\n'

    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        self.child = None
        self.media_at_reap = None
        self.listeners = []

    def start(self, argv):
        self.started.append(argv)
        self.child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'],
                                      stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        path = next(a for a in argv if a.startswith('unix:')).split(':', 1)[1].split(',')[0]
        listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        listener.bind(path)
        listener.listen(1)
        self.listeners.append(listener)

        def answer():
            try:
                conn, _ = listener.accept()
                conn.sendall(self.garbage)
                time.sleep(2)
                conn.close()
            except OSError:
                pass
            finally:
                listener.close()
        threading.Thread(target=answer, daemon=True).start()
        return self.child

    def qmp(self, path, process, drives):
        return ts.qmp_witness.QmpWitness(path, process.pid, drives).open(connect_seconds=2.0,
                                                                         alive=lambda: process.poll() is None)


class Vm0301(Host):
    def tearDown(self):
        # Never leave a stand-in child behind even if the code under test fails to reap it.
        self.runner_ref.child and self.runner_ref.child.poll() is None and self.runner_ref.child.kill()
        for listener in self.runner_ref.listeners:
            listener.close()

    def check_reaped(self, garbage):
        runner = self.runner_ref = RealChildRunner(self.clock)
        runner.garbage = garbage
        with self.assertRaises(Exception):
            self.go(runner)
        self.assertEqual(len(runner.started), 1)  # no second phase
        self.assertIsNotNone(runner.child.poll(), 'guest stand-in still running after handshake failure')
        self.assertEqual(list(self.run_root.iterdir()), [])  # media removed only after reaping

    def test_vm_03_01_guest_reaped_after_garbage_qmp_handshake(self):
        self.check_reaped(b'not json\n')

    def test_vm_03_01_guest_reaped_after_silent_qmp_socket(self):
        self.check_reaped(b'')

    def test_vm_03_01_media_not_removed_while_guest_runs(self):
        runner = self.runner_ref = RealChildRunner(self.clock)
        seen = []
        real_rmtree = cq.shutil.rmtree

        def spying_rmtree(path, *a, **k):
            seen.append(runner.child.poll())
            return real_rmtree(path, *a, **k)
        with patch.object(cq.shutil, 'rmtree', spying_rmtree), self.assertRaises(Exception):
            self.go(runner)
        self.assertEqual(len(seen), 1)
        self.assertIsNotNone(seen[0], 'media removed while the guest was still running')

    def test_vm_03_01_unreapable_guest_retains_media_with_zeroed_evidence(self):
        runner = self.runner_ref = RealChildRunner(self.clock)
        real_start = runner.start

        def stubborn_start(argv):
            child = real_start(argv)
            stub = Mock()
            stub.pid = child.pid
            stub.poll.return_value = None
            stub.wait.side_effect = subprocess.TimeoutExpired('qemu', 1)
            return stub
        runner.start = stubborn_start
        with patch.object(ts, 'REAP_SECONDS', 0.05), self.assertRaises(Exception):
            self.go(runner)
        stub_calls = None  # the real child is killed by tearDown
        directory = self.run_root / 'out-of-horizon'
        self.assertTrue(directory.is_dir())  # retained: the guest was never confirmed gone
        self.assertTrue(zeros(directory / 'evidence.raw'))


class DualCommandLine(TestCase):
    def log(self, kernel_line, plain_line='root=/dev/vda1 no-kvmclock'):
        lines = kmsg().split('\n')[:-1]
        lines.insert(2, f'6,2,6,-;Kernel command line: {kernel_line}')
        # renumber sequence so the log stays continuous
        out = []
        for index, line in enumerate(lines):
            head, rest = line.split(';', 1)
            parts = head.split(',')
            parts[1] = str(index)
            parts[2] = str(index * 10)
            out.append(','.join(parts) + ';' + rest)
        return '\n'.join(out) + '\n'

    def analyze(self, text):
        return cq.analyze_kernel_log(text, 'in-horizon', NONCE)

    def test_both_consistent_records_accepted(self):
        self.assertEqual(self.analyze(self.log('root=/dev/vda1 no-kvmclock'))['watchdog_lines'], 0)

    def test_inconsistent_duplicate_refused(self):
        with self.assertRaises(cq.Unqualified):
            self.analyze(self.log('root=/dev/vda1 no-kvmclock quiet'))

    def test_repeated_same_prefix_refused(self):
        text = self.log('root=/dev/vda1 no-kvmclock').replace('boot message 9', 'Command line: root=/dev/vda1 no-kvmclock')
        with self.assertRaises(cq.Unqualified):
            self.analyze(text)

    def test_no_kvmclock_still_required_in_both(self):
        with self.assertRaises(cq.Unqualified):
            self.analyze(self.log('root=/dev/vda1').replace('no-kvmclock', ''))
