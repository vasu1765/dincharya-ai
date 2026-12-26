"""BL-17: the authority journal across a real remount that changes the device number, as a WSL restart does.

Disposable and unprivileged: a user namespace mounts an overlay over a temporary directory. The kernel gives each mount a
new device number and keeps inodes, sizes and times. A worker is killed in one mount and restarted in the next."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import unittest
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
KEY = b"r" * 32
RULE = "11111111-1111-4111-8111-111111111111"
MOUNT = """set -eu
cd "$1"; mkdir -p upper work lower view
mount -t overlay journal -o lowerdir=lower,upperdir=upper,workdir=work view
rc=0; "$2" -B "$3" "$4" "$1/view" || rc=$?
umount view
mount -t tmpfs other lower        # takes the released device number, so the next mount gets another one
exit $rc
"""


def reminder(journal, minutes, number=1):
    return journal.begin("reminder", dict(rule_id=RULE, occurrence_start="2026-12-27T03:30:00Z", offset_minutes=minutes,
                                          attempt_lease=str(uuid4()), attempt_number=number), {})


def phase(name, view):
    """Runs inside the mount."""
    from dincharya.authority_journal import InvalidTransition, JournalError, _atomic_write, canonical
    from dincharya.operational_custody import FileHeadCustody
    from dincharya.segmented_journal import SegmentedJournal
    root, tip, notes = view / "authority", view / "tip", view / "notes.json"
    segment = root / "segment-00000000.log"
    if name == "killed":
        tip.mkdir(mode=0o700)
        with SegmentedJournal.create(root, KEY) as journal:
            _atomic_write(tip, "head.json", canonical(journal.head))
            os.close(os.open(tip / "custody.lock", os.O_CREAT | os.O_WRONLY, 0o600))
            custodian = FileHeadCustody(tip)
            journal.bind_tip_custodian(custodian)
            journal.checkpoint(RULE, "1" * 64, "2" * 64)
            sent = reminder(journal, 15)
            journal.reminder_outcome(sent["operation_id"], "sent", "4" * 64)
            pending = reminder(journal, 30)
            notes.write_text(json.dumps(dict(device=os.stat(segment).st_dev, sent=sent["operation_id"],
                                             pending=pending["operation_id"], head=journal.head, bytes=segment.read_bytes().hex())))
            os.kill(os.getpid(), signal.SIGKILL)
    before = json.loads(notes.read_text())
    assert os.stat(segment).st_dev != before["device"], "the mount kept its device number"
    custodian = FileHeadCustody(tip)
    if name == "altered":
        with segment.open("r+b") as file:
            file.write(b"!")
        info = os.stat(segment)
        os.utime(segment, ns=(info.st_atime_ns, info.st_mtime_ns))
        try:
            SegmentedJournal.open(root, KEY, trusted_head=custodian.read())
        except JournalError:
            return
        raise AssertionError("altered history was accepted")
    with SegmentedJournal.open(root, KEY, trusted_head=custodian.read()) as journal:
        journal.bind_tip_custodian(custodian)
        journal.require_authority_tip()
        assert journal.head == custodian.read() == before["head"]
        assert segment.read_bytes().hex() == before["bytes"], "history changed"
        assert journal.operation(before["sent"])[-1]["evidence"]["outcome"] == "sent"
        # A fresh lease, as a first or a next attempt, must not send either one again.
        repeats = [lambda m=m, n=n: reminder(journal, m, n) for m in (15, 30) for n in (1, 2)]
        for refused in (*repeats, journal.require_settled_operations):
            try:
                refused()
            except InvalidTransition:
                continue
            raise AssertionError("a sent or unresolved reminder could be repeated")
        assert journal.head == before["head"]
    SegmentedJournal.scrub(root, KEY, trusted_head=custodian.read())


class JournalRestart(unittest.TestCase):
    def test_a_killed_worker_recovers_after_the_device_number_changes(self):
        if subprocess.run(["unshare", "-Urm", "true"], capture_output=True).returncode:
            self.skipTest("user namespaces are not available")
        with tempfile.TemporaryDirectory() as tmp:
            steps = "; ".join(f'bash -c "$MOUNT" mount "$0" "$1" "$2" {name}; echo {name}=$?'
                              for name in ("killed", "restarted", "restarted", "altered"))
            done = subprocess.run(["unshare", "-Urm", "bash", "-c", steps, tmp, sys.executable, __file__],
                                  env=dict(os.environ, MOUNT=MOUNT, PYTHONPATH=str(ROOT)), capture_output=True, text=True, timeout=60)
            # overlay keeps a mode-000 work directory that only the namespace could enter
            subprocess.run(["chmod", "-R", "u+rwx", tmp], capture_output=True)
        self.assertEqual(done.stdout.split(), ["killed=137", "restarted=0", "restarted=0", "altered=0"], done.stderr[-2000:])


if __name__ == "__main__":
    if len(sys.argv) == 3:
        phase(sys.argv[1], Path(sys.argv[2]))
    else:
        unittest.main()
