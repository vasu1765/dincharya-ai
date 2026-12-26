"""Socket creation helpers for offline tests: skip, with the reason, ONLY when the sandbox genuinely refuses to create a
socket (EPERM/EACCES). Every other error, and every failure after a socket exists, still fails the test."""

import errno
import socket
import unittest

DENIED = (errno.EPERM, errno.EACCES)


def _skip(exc):
    raise unittest.SkipTest(f"sandbox refuses socket creation ({errno.errorcode.get(exc.errno, exc.errno)}): {exc.strerror}")


def socketpair():
    try:
        return socket.socketpair()
    except OSError as exc:
        if exc.errno in DENIED:
            _skip(exc)
        raise


def unix_socket():
    try:
        return socket.socket(socket.AF_UNIX)
    except OSError as exc:
        if exc.errno in DENIED:
            _skip(exc)
        raise
