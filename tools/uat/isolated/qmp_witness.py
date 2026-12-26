"""Host-side QMP witness: independent evidence that the guest powered itself off (TC03-C V-1).

The canonical QEMU argv carries a private ``-qmp unix:<phase dir>/qmp.sock,server=on,wait=off``. The host connects
right after the process starts and

* binds the connection to the exact QEMU process (``SO_PEERCRED`` pid equals the Popen pid),
* binds it to the exact media (``query-block`` lists exactly the overlay, the read-only input and the evidence drive),
* records every event until QEMU closes the socket, and
* accepts only exactly one ``SHUTDOWN`` event ``{"guest": true, "reason": "guest-shutdown"}`` and nothing else
  abnormal (guest reset, triple fault, panic, extra or missing shutdown).

Standard library only. The class speaks the real QMP line protocol; tests run it against a real unix socket.
"""
import json
import socket
import struct
import threading
import time

from . import target

MAX_BYTES = 1 << 20
MAX_MESSAGES = 512
ALLOWED_EVENTS = frozenset({"SHUTDOWN", "RTC_CHANGE"})
CLEAN_SHUTDOWN = {"guest": True, "reason": "guest-shutdown"}
UNIX_PATH_LIMIT = 100  # sun_path is 108 bytes on Linux


def check_socket_path(path):
    refuse = target.refuse
    refuse(not isinstance(path, str) or len(path.encode()) > UNIX_PATH_LIMIT, "QMP socket path too long")
    return path


def verify_shutdown(events):
    """Exactly one guest-initiated poweroff; every other event kind is abnormal."""
    target.refuse(type(events) is not list or not events, "missing shutdown evidence")
    for event in events:
        target.refuse(type(event) is not dict or type(event.get("event")) is not str
                      or set(event) - {"event", "data", "timestamp"}, "malformed QMP event")
        target.refuse(event["event"] not in ALLOWED_EVENTS, "abnormal QMP event: " + event["event"][:40])
    shutdowns = [event for event in events if event["event"] == "SHUTDOWN"]
    target.refuse(not shutdowns, "missing shutdown evidence")
    target.refuse(len(shutdowns) != 1, "more than one shutdown event")
    data = shutdowns[0].get("data")
    target.refuse(type(data) is not dict or set(data) != set(CLEAN_SHUTDOWN) or data["guest"] is not True
                  or data["reason"] != CLEAN_SHUTDOWN["reason"], "shutdown was not a guest-initiated poweroff")
    return "guest-shutdown"


class QmpWitness:
    def __init__(self, path, pid, drives):
        """``drives`` maps each expected image file to its expected read-only flag."""
        self.path, self.pid, self.drives = check_socket_path(path), pid, dict(drives)
        self.events, self.error, self._thread, self._sock, self._buffer = [], None, None, None, b""

    # setup

    def open(self, *, connect_seconds=10.0, alive=lambda: True):
        deadline = time.monotonic() + connect_seconds
        while True:
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            try:
                sock.connect(self.path)
                break
            except OSError:
                sock.close()
                target.refuse(time.monotonic() > deadline or not alive(), "QMP socket unavailable")
                time.sleep(0.05)
        self._sock = sock
        sock.settimeout(5.0)
        try:
            pid, _uid, _gid = struct.unpack("3i", sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED,
                                                                  struct.calcsize("3i")))
            target.refuse(pid != self.pid or type(self.pid) is not int, "QMP peer is not the launched QEMU process")
            greeting = self._message()
            target.refuse(set(greeting) != {"QMP"} or type(greeting["QMP"]) is not dict, "unexpected QMP greeting")
            self._command({"execute": "qmp_capabilities"})
            blocks = self._command({"execute": "query-block"})
            self._check_drives(blocks)
        except (OSError, ValueError, UnicodeError) as exc:
            self.close()
            raise target.TargetRefused("QMP handshake failed") from exc
        except target.TargetRefused:
            self.close()
            raise
        sock.settimeout(1.0)
        self._thread = threading.Thread(target=self._pump, daemon=True)
        self._thread.start()
        return self

    def _check_drives(self, blocks):
        target.refuse(type(blocks) is not list, "unexpected query-block result")
        seen = {}
        for block in blocks:
            inserted = block.get("inserted") if type(block) is dict else None
            target.refuse(type(inserted) is not dict or type(inserted.get("file")) is not str
                          or inserted["file"] in seen, "unexpected QEMU block device")
            seen[inserted["file"]] = bool(inserted.get("ro"))
        target.refuse(seen != self.drives, "QEMU media differ from the reviewed overlay, input and evidence drives")

    # protocol

    def _message(self):
        while b"\n" not in self._buffer:
            chunk = self._sock.recv(65536)
            target.refuse(not chunk, "QMP connection closed")
            self._buffer += chunk
            target.refuse(len(self._buffer) > MAX_BYTES, "QMP message too large")
        line, self._buffer = self._buffer.split(b"\n", 1)
        value = json.loads(line.decode("utf-8"))
        target.refuse(type(value) is not dict, "QMP message must be an object")
        return value

    def _command(self, request):
        self._sock.sendall(json.dumps(request).encode() + b"\n")
        for _ in range(MAX_MESSAGES):
            message = self._message()
            if "event" in message:
                self.events.append(message)
                continue
            target.refuse("error" in message or "return" not in message, "QMP command failed")
            return message["return"]
        raise target.TargetRefused("QMP command flooded")

    def _pump(self):
        total = 0
        try:
            while True:
                try:
                    while b"\n" not in self._buffer:
                        chunk = self._sock.recv(65536)
                        if not chunk:
                            return
                        self._buffer += chunk
                        total += len(chunk)
                        target.refuse(total > MAX_BYTES or len(self.events) > MAX_MESSAGES, "QMP stream too large")
                except socket.timeout:
                    continue
                line, self._buffer = self._buffer.split(b"\n", 1)
                message = json.loads(line.decode("utf-8"))
                target.refuse(type(message) is not dict or "event" not in message, "unexpected QMP message")
                self.events.append(message)
        except (OSError, ValueError, UnicodeError, target.TargetRefused) as exc:
            self.error = exc

    def close(self):
        if self._sock is not None:
            self._sock.close()

    def finish(self, timeout=10.0):
        """After QEMU exited: wait for the stream to end and return the verified witness record."""
        thread = self._thread
        target.refuse(thread is None, "QMP witness was not opened")
        thread.join(timeout)
        alive = thread.is_alive()
        self.close()
        target.refuse(alive, "QMP stream did not end with the QEMU process")
        target.refuse(self.error is not None, "QMP stream malformed")
        verify_shutdown(self.events)
        return {"pid": self.pid, "drives": dict(sorted(self.drives.items())), "shutdown": "guest-shutdown",
                "events": [event["event"] for event in self.events]}
