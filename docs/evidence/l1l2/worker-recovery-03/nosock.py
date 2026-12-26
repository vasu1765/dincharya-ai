"""Simulate a sandbox that forbids socket creation (EPERM), then run unittest args. Usage: nosock.py ARGS..."""
import errno, faulthandler, socket, sys, unittest, os
faulthandler.dump_traceback_later(int(os.environ.get("HANG_S", "40")), exit=True)
class Denied(socket.socket):
    def __init__(self, *a, **k): raise PermissionError(errno.EPERM, "Operation not permitted")
_orig_pair = socket.socketpair
def denied_pair(*a, **k): raise PermissionError(errno.EPERM, "Operation not permitted")
socket.socket = Denied; socket.socketpair = denied_pair
import asyncio.selector_events as se, asyncio.base_events as be
sys.path.insert(0, "tests")
unittest.main(module=None, argv=["x", *sys.argv[1:]])
