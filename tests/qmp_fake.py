"""Test doubles for the QEMU QMP monitor: a real unix-socket QMP-protocol server and a record-level stub."""
import json
import os
import socket
import threading
from unittest.mock import Mock

CLEAN = {'event': 'SHUTDOWN', 'data': {'guest': True, 'reason': 'guest-shutdown'},
         'timestamp': {'seconds': 1, 'microseconds': 2}}


def shutdown(reason='guest-shutdown', guest=True):
    return CLEAN | {'data': {'guest': guest, 'reason': reason}}


class FakeQemuQmp:
    """Listens at ``path`` like ``-qmp unix:PATH,server=on,wait=off``: greeting, qmp_capabilities, query-block,
    then (on ``release``) the given events and EOF, exactly like a QEMU that powered off."""
    def __init__(self, path, drives, events=None):
        self.drives = drives
        self.events = [CLEAN] if events is None else events
        self.server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.server.bind(path)
        self.server.listen(1)
        self.go = threading.Event()
        self.commands = []
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    def _serve(self):
        try:
            conn, _ = self.server.accept()
            with conn, conn.makefile('rwb') as stream:
                stream.write(b'{"QMP": {"version": {"qemu": {"major": 8}}, "capabilities": ["oob"]}}\n')
                stream.flush()
                for line in stream:
                    request = json.loads(line)
                    self.commands.append(request['execute'])
                    if request['execute'] == 'qmp_capabilities':
                        reply = {'return': {}}
                    else:
                        reply = {'return': [{'device': f'virtio{i}', 'inserted': {'file': name, 'ro': ro, 'drv': 'x'}}
                                            for i, (name, ro) in enumerate(self.drives.items())]}
                        stream.write(json.dumps(reply).encode() + b'\n')
                        stream.flush()
                        break
                    stream.write(json.dumps(reply).encode() + b'\n')
                    stream.flush()
                self.go.wait(15)
                for event in self.events:
                    stream.write(json.dumps(event).encode() + b'\n')
                stream.flush()
        except OSError:
            pass
        finally:
            self.server.close()

    def release(self):
        self.go.set()
        self.thread.join(5)


def stub_witness(events=None, pid_override=None):
    """Factory standing in for QmpWitness where QEMU itself is a Mock: same record shape as ``finish``."""
    def factory(path, pid, drives):
        witness = Mock()
        witness.open.return_value = witness
        witness.finish.return_value = {'pid': pid if pid_override is None else pid_override,
                                       'drives': dict(sorted(drives.items())), 'shutdown': 'guest-shutdown',
                                       'events': events or ['SHUTDOWN']}
        return witness
    return factory


def mock_process(pid=None):
    process = Mock()
    process.pid = os.getpid() if pid is None else pid
    return process


def guest_pins(provisioning):
    """The 'guest' part of an approved plan that run_guests cross-checks against the artifacts it hashes."""
    from pathlib import Path
    from tools.uat.isolated import timeshift as ts
    return {'provisioning': {'qemu_sha256': ts.file_digest(Path(provisioning.qemu_binary)),
                             'qemu_img_sha256': ts.file_digest(Path(provisioning.qemu_img))}}
