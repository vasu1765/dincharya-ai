"""One unprivileged numeric TCP relay per slirp cmd: connection."""

from contextlib import contextmanager
import fcntl
import os
import stat
import select
import socket
import sys
import time

from . import CONNECTOR_LIMIT, ENVIRONMENT, PORT, finite, public_ipv4, require
from .plan import runtime_path

CHUNK = 16 * 1024


def _relay(peer, source, sink, deadline, cap, clock, wait):
    """Bound both directions together and propagate EOF in the upstream direction."""
    request, reply = bytearray(), bytearray()
    reading, receiving, write_open, total = True, True, True, 0
    fd = peer.fileno()
    while receiving or reply:
        remaining = deadline - clock()
        require(remaining > 0, "relay deadline elapsed")
        if not reading and not request and write_open:
            peer.shutdown(socket.SHUT_WR)
            write_open = False
        readers = ([source] if reading and not request and receiving else [])
        if receiving and not reply:
            readers.append(fd)
        writers = ([fd] if request and receiving else []) + ([sink] if reply else [])
        ready_read, ready_write, _ = wait(readers, writers, [], remaining)
        require(clock() < deadline and (ready_read or ready_write), "relay deadline elapsed")
        for ready, buffer, read in ((source, request, lambda size: os.read(source, size)),
                                    (fd, reply, peer.recv)):
            if ready not in ready_read:
                continue
            try:
                data = read(min(CHUNK, cap - total + 1))
            except BlockingIOError:
                continue
            total += len(data)
            require(total <= cap, "relay byte budget exhausted")
            buffer.extend(data)
            if not data and ready == source:
                reading = False
            elif not data:
                receiving = False
        for ready, buffer, write in ((fd, request, peer.send), (sink, reply, lambda data: os.write(sink, data))):
            if ready in ready_write:
                try:
                    sent = write(buffer)
                except BlockingIOError:
                    continue
                require(sent > 0, "relay output closed")
                del buffer[:sent]
    return total


def relay(pin, *, clock=time.monotonic, socket_factory=socket.socket, wait=select.select, source=0, sink=1,
          seconds=ENVIRONMENT["stream_seconds"], cap=ENVIRONMENT["stream_bytes"]):
    pin = public_ipv4(pin)
    require(finite(seconds) and 0 < seconds <= ENVIRONMENT["stream_seconds"] and
            type(cap) is int and 0 < cap <= ENVIRONMENT["stream_bytes"], "invalid relay limits")
    require(source != sink, "relay streams must be distinct")
    deadline = clock() + seconds
    with socket_factory(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP) as peer:
        remaining = deadline - clock()
        require(remaining > 0, "relay connect deadline elapsed")
        peer.settimeout(remaining)
        # IPv4Address has already reduced the value to a numeric IPv4 literal.
        peer.connect((pin, PORT))
        require(clock() < deadline, "relay connect deadline elapsed")
        peer.setblocking(False)
        os.set_blocking(source, False)
        os.set_blocking(sink, False)
        return _relay(peer, source, sink, deadline, cap, clock, wait)


@contextmanager
def connector_slot(directory, *, owner=0):
    """Exclusive slots in an owner-created directory that the connector cannot mutate."""
    root = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW)
    try:
        info = os.fstat(root)
        require(info.st_uid == owner and not info.st_mode & 0o022, "untrusted connector slot directory")
        for slot in range(CONNECTOR_LIMIT):
            fd = os.open(f"stream-{slot}", os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC | os.O_NOFOLLOW, dir_fd=root)
            try:
                entry = os.fstat(fd)
                require(stat.S_ISREG(entry.st_mode) and entry.st_nlink == 1 and entry.st_uid == owner
                        and not entry.st_mode & 0o022, "untrusted connector slot")
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    continue
                yield
                return
            finally:
                os.close(fd)
        raise ValueError("connector stream cap reached")
    finally:
        os.close(root)


def main(argv=None):
    values = sys.argv[1:] if argv is None else argv
    # The static role entry must also strip inherited descriptors on exec.
    try:
        require(len(values) == 3 and os.geteuid() != 0, "unprivileged connector invocation required")
        pin, nonce, role = values
        with connector_slot(runtime_path(nonce, role) + "/relay"):
            relay(pin)
    except (ValueError, OSError):
        return 1  # Never log payloads, paths or exception text.
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
