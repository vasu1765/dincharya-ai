"""Typed app-guest control endpoints with an injected, read-only evidence reader."""

import time

from ..telegram.l2r_protocol import ChannelValidator, GuestOutcome, ProtocolError


class AppAgent:
    def __init__(self, *, reader, worker, wall=time.time, monotonic=time.monotonic, teardown=None, cluster=None,
                 probe=None):
        self.reader, self.worker, self.teardown = reader, worker, teardown
        self.cluster, self.probe = cluster, probe
        self.wall, self.monotonic = wall, monotonic

    def handle(self, command, args, *, timeout):
        validator = ChannelValidator()
        try:
            validator.validate_request("app", command, args)
            end = self.monotonic() + timeout
            if command == "clock":
                result = {"wall": self.wall(), "mono": self.monotonic()}
            elif command == "teardown":
                if self.teardown is None:
                    return {"error": "refused"}
                result = self.teardown()
            elif command == "cluster":
                if self.cluster is None:
                    return {"error": "refused"}
                result = {"system_identifier": self.cluster.system_id(end)}
            elif command == "probe":
                if self.probe is None:
                    return {"error": "refused"}
                result = self.probe()
            elif command == "status":
                result = self.reader.status(end)
            elif command == "snapshot-sql":
                statement = args["statement"]
                result = {"statement": statement, "value": self.reader.read(statement, end)}
            else:
                result = self.worker.handle(command, args, end)
            if self.monotonic() >= end:
                return {"error": "timeout"}
            return validator.validate_result("app", command, result)
        except ProtocolError:
            return {"error": "schema"}
        except GuestOutcome as exc:
            return {"error": exc.code}
        except TimeoutError:
            return {"error": "timeout"}
        except Exception:
            return {"error": "uncertain"}
