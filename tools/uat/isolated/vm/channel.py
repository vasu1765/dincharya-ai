"""Bounded authenticated JSON lines on a dedicated virtio-serial Unix stream."""

from hashlib import sha256
import hmac
import socket
import struct
import threading
import time
from typing import Protocol

from . import ENVIRONMENT, ROLES, Refused, canonical, decode, finite, hex_value, require
from .plan import runtime_path
from ..telegram.l2r_protocol import GuestOutcome

FRAME_BYTES = 128 * 1024
MAX_SEQUENCE = 2**53 - 1


class Validator(Protocol):
    """The oracle supplies schema validation. Invalid requests/results raise."""

    def validate_request(self, role: str, command: str, args: dict) -> None: ...

    def validate_result(self, role: str, command: str, result: dict) -> dict: ...


def role_key(secret, nonce, role):
    require(type(secret) is bytes and len(secret) == 32 and hex_value(nonce, 32) and role in ROLES,
            "invalid channel identity or key")
    return hmac.digest(secret, canonical(["dincharya-l2r-v1", nonce, role]), sha256)


class Frames:
    """Shared envelope codec for both ends. Direction and sequence are authenticated."""

    def __init__(self, key, nonce, role):
        require(type(key) is bytes and len(key) == 32 and hex_value(nonce, 32) and role in ROLES,
                "invalid channel parameters")
        self._key, self.nonce, self.role = key, nonce, role

    def _body(self, direction, seq, command, fields):
        require(direction in {"request", "response"} and type(seq) is int and 1 <= seq <= MAX_SEQUENCE
                and isinstance(command, str) and 0 < len(command) <= 48 and type(fields) is dict,
                "invalid channel envelope")
        return [1, self.nonce, self.role, direction, seq, command, fields]

    def encode(self, direction, seq, command, fields):
        body = self._body(direction, seq, command, fields)
        line = canonical([body, hmac.digest(self._key, canonical(body), sha256).hex()]) + b"\n"
        require(len(line) <= FRAME_BYTES, "channel frame exceeds size cap")
        return line

    def read(self, line, direction, seq, command=None):
        require(len(line) <= FRAME_BYTES and line.endswith(b"\n") and line.count(b"\n") == 1,
                "incomplete or oversized channel frame")
        frame = decode(line[:-1])
        require(type(frame) is list and len(frame) == 2, "invalid channel frame")
        body, mac = frame
        require(type(body) is list and len(body) == 7 and hex_value(mac, 64)
                and hmac.compare_digest(mac, hmac.digest(self._key, canonical(body), sha256).hex()),
                "invalid channel authentication")
        name, fields = body[-2:]
        require((command is None or name == command) and
                canonical(body) == canonical(self._body(direction, seq, name, fields)),
                "channel replay or envelope mismatch")
        return name, fields


def unix_dialer(role_uids):
    """The installed launcher supplies the verified dedicated UIDs."""
    require(set(role_uids) == set(ROLES) and len(set(role_uids.values())) == len(ROLES)
            and all(type(uid) is int and uid > 0 for uid in role_uids.values()), "invalid role UIDs")

    def dial(nonce, role, timeout):
        stream = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            stream.settimeout(timeout)
            stream.connect(f"{runtime_path(nonce, role)}/control/agent.sock")
            _, uid, _ = struct.unpack("3i", stream.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
            require(uid == role_uids[role], "control peer UID differs")
            return stream
        except BaseException:
            stream.close()
            raise

    return dial


class GuestPort:
    """Own a serial call stream per role. An ambiguous exchange burns the stream."""

    def __init__(self, *, nonce, key, dial, validator: Validator, deadline, monotonic=time.monotonic, derived=None):
        """`key` is the per-run secret (coordinator). A role supervisor that only holds its delivered, role-derived key
        (`binding.json`) passes `key=None` and `derived={role: key}`; only those roles can then be called."""
        require(finite(deadline), "finite run deadline required")
        self._nonce, self._dial, self._validator = nonce, dial, validator
        self._deadline, self._clock = deadline, monotonic
        if derived is None:
            self._frames = {role: Frames(role_key(key, nonce, role), nonce, role) for role in ROLES}
        else:
            require(key is None and type(derived) is dict and derived and set(derived) <= set(ROLES),
                    "invalid derived channel keys")
            self._frames = {role: Frames(value, nonce, role) for role, value in derived.items()}
        self._locks = {role: threading.Lock() for role in ROLES}
        self._streams = {}
        self._sequences = dict.fromkeys(ROLES, 1)
        self._failed = set()

    def _remaining(self, deadline):
        left = deadline - self._clock()
        require(finite(left) and left > 0, "control deadline elapsed")
        return left

    def call(self, role, command, args, deadline) -> dict:
        require(role in ROLES and role in self._frames and finite(deadline), "invalid control role or deadline")
        now = self._clock()
        require(finite(now), "invalid monotonic clock")
        deadline = min(deadline, self._deadline, now + ENVIRONMENT["rpc_seconds"])
        lock = self._locks[role]
        require(lock.acquire(timeout=self._remaining(deadline)), "control role busy past deadline")
        try:
            require(role not in self._failed, "control stream fenced after failure")
            seq = self._sequences[role]
            frames = self._frames[role]
            try:
                require(self._validator.validate_request(role, command, args) is None,
                        "control request rejected")
            except Exception:
                raise Refused("invalid control request") from None
            try:
                stream = self._streams.get(role)
                if stream is None:
                    stream = self._dial(self._nonce, role, self._remaining(deadline))
                    self._streams[role] = stream
                timeout = self._remaining(deadline)
                wire = frames.encode("request", seq, command, {"args": args, "timeout_s": timeout})
                stream.settimeout(timeout)
                stream.sendall(wire)
                reply = bytearray()
                while True:
                    stream.settimeout(self._remaining(deadline))
                    chunk = stream.recv(min(4096, FRAME_BYTES - len(reply)))
                    require(chunk, "control peer closed or frame cap reached")
                    reply.extend(chunk)
                    newline = chunk.find(b"\n")
                    if newline != -1:
                        require(newline == len(chunk) - 1, "unexpected bytes after control frame")
                        break
                _, result = frames.read(bytes(reply), "response", seq, command)
                self._remaining(deadline)
                result = self._validator.validate_result(role, command, result)
                require(type(result) is dict, "control result rejected")
                self._remaining(deadline)
            except GuestOutcome:
                self._sequences[role] += 1
                raise
            except Exception:
                self._failed.add(role)
                self._close(role)
                raise Refused("control exchange failed") from None
            self._sequences[role] += 1
            return result
        finally:
            lock.release()

    def _close(self, role):
        stream = self._streams.pop(role, None)
        if stream is not None:
            try:
                stream.close()
            except OSError:
                pass

    def close(self):
        for role in ROLES:
            with self._locks[role]:
                self._failed.add(role)
                self._close(role)


class GuestDispatcher:
    """Authenticate a request before giving its command to the in-guest handler."""

    def __init__(self, frames, handler):
        self._frames, self._handler, self._next = frames, handler, 1
        self._fenced = False

    def exchange(self, request):
        require(not self._fenced, "guest control stream fenced")
        self._fenced = True
        command, fields = self._frames.read(request, "request", self._next)
        require(set(fields) == {"args", "timeout_s"}, "guest control frame omits its bounded duration")
        timeout = fields["timeout_s"]
        require(finite(timeout) and 0 < timeout <= ENVIRONMENT["rpc_seconds"], "guest control duration outside bounds")
        result = self._handler.handle(command, fields["args"], timeout=timeout)
        reply = self._frames.encode("response", self._next, command, result)
        self._next += 1
        self._fenced = False
        return reply
