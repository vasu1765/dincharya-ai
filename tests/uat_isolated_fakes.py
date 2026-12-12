"""Fakes for UAT-ISOLATED offline tests. Everything here is FAKE evidence and is labelled so."""
import json
import os
from pathlib import Path
import stat
from uuid import uuid4

from tools.uat.isolated import environment, target as tgt

CID = "c" * 64
SYSID = "7000000000000000001"


class Stat:
    def __init__(self, mode):
        self.st_mode = mode


def socket_lstat(_):
    return Stat(stat.S_IFSOCK | 0o600)


class FakeDocker:
    """Models the docker/git/psql commands the plan issues. Flags break one property each."""

    def __init__(self, target, candidate="a" * 40, **flags):
        self.t, self.candidate, self.f = target, candidate, flags
        self.calls, self.removed, self.started = [], False, False

    def doc(self):
        t = self.t
        mount_src = self.f.get("socket_source", str(t.socket_dir))
        mounts = [{"Type": "bind", "Source": mount_src, "Destination": "/var/run/postgresql", "RW": True}]
        mounts += self.f.get("extra_mounts", [])
        return [{"Id": self.f.get("inspect_json_id", CID), "Image": tgt.PG_IMAGE, "State": {"Running": True},
                 "Config": {"Labels": {tgt.LABEL: self.f.get("label", t.nonce), **self.f.get("extra_labels", {})}},
                 "HostConfig": {"NetworkMode": self.f.get("network", "none"), "Privileged": self.f.get("privileged", False),
                                "ReadonlyRootfs": True, "PortBindings": self.f.get("port_bindings", {})},
                 "NetworkSettings": {"Ports": self.f.get("ports", {})}, "Mounts": mounts}]

    def __call__(self, argv, *, timeout, stdin=None):
        self.calls.append((list(argv), stdin))
        j = " ".join(argv)
        fail = self.f.get("fail_at")
        if fail and fail in j + " " + (hashlib_hex(stdin) if stdin else ""):
            return 1, ""
        if argv[:2] == ["docker", "info"]:
            return 0, environment.DAEMON_ID
        if argv[:3] == ["docker", "image", "inspect"]:
            return 0, argv[-1]
        if argv[0] == "git" and "rev-parse" in argv:
            return 0, self.candidate
        if argv[0] == "git":
            return 0, ""
        if argv[:3] == ["docker", "container", "ls"]:
            if self.f.get("inventory_rc") and "--no-trunc" in argv and self.removed:
                return 1, ""
            return 0, "" if (self.removed or not self.started) else CID
        if argv[:3] in (["docker", "volume", "ls"], ["docker", "network", "ls"]):
            return 0, (self.f.get("volume_ids", "") if argv[1] == "volume" else "")
        if argv[:2] == ["docker", "run"] and "-d" in argv:
            self.started = True
            return 0, CID + "\n"
        if argv[:2] == ["docker", "run"]:  # the harness
            ok = [{"id": f"LIFECYCLE-{n}", "outcome": self.f.get("harness_outcome", "pass")} for n in ("a", "b")]
            return 0, "log\n" + json.dumps({"evidence": "real-persistence", "results": ok}) + "\n"
        if argv[:2] == ["docker", "inspect"]:
            if "{{.Id}}" in j:
                return 0, self.f.get("inspect_id", CID)
            if "Labels" in j:
                return 0, self.f.get("cleanup_label", self.t.nonce)
            return 0, json.dumps(self.doc())
        if argv[:2] == ["docker", "rm"]:
            if self.f.get("rm_rc"):
                return 1, ""
            self.removed = True
            return 0, ""
        if argv[:2] == ["docker", "volume"] and argv[2] == "inspect":
            return 0, self.f.get("volume_label", "")
        if "pg_control_system" in j:
            return 0, self.f.get("identity", f"dincharya_personal_candidate|{SYSID}|/var/run/postgresql|true|0")
        if "to_regprocedure" in j:
            return 0, "t"
        return 0, ""


def hashlib_hex(data):
    import hashlib
    return hashlib.sha256(data).hexdigest()


class FakeHarness:
    """In-memory model of a CORRECT application (evidence='fake-harness'); `defects` switch on one fault each."""
    evidence = "fake-harness"

    def __init__(self, **defects):
        self.d, self.rows, self.occ, self.slots, self.n = defects, {}, [], [], 1000
        self.delivered, self.last, self.modifying, self.replaces = set(), None, None, {}

    def oracle(self):
        proposals = [[u, s, 1, "t", "once", "d", t, [0]] for u, (s, _, t) in sorted(self.rows.items())]
        return {"proposals": proposals, "occurrences": [list(o) for o in self.occ],
                "slots": [list(s) for s in self.slots], "operations": [[0]]}

    def preview(self, text, now):
        self.n += 1
        u = str(uuid4())
        at = "11:00:00" if "11:00" in text else "09:00:00"
        self.rows[u] = ("active" if self.d.get("preview_mutates") else "pending", self.n, at)
        if text.startswith("Replace with") and self.modifying:
            self.replaces[u] = self.modifying
        return {"proposal": u, "message_id": self.n, "confirm": f"confirm/{u}", "cancel": f"cancel/{u}"}

    def press(self, data, mid, now):
        from dincharya import daily_review as dr
        verb, _, ident = data.partition("/")
        if verb == "confirm":
            row = self.rows.get(ident)
            if self.d.get("accept_any"):
                return dr.NOTICE["active"]
            if row and (row[0] == "pending" and row[1] == mid or self.d.get("stale_ok")):
                self.rows[ident] = ("active", mid, row[2])
                self.occ.append((len(self.occ) + 1, ident, "start", True))
                self.slots.append((len(self.slots) + 1, len(self.occ), 0, "pending", 0, None, None))
                old = self.replaces.pop(ident, None)
                if old:
                    self.rows[old] = ("replaced", self.rows[old][1], self.rows[old][2])
                    self.occ = [(i, r, st, False if r == old else e) for i, r, st, e in self.occ]
                return dr.NOTICE["active"]
            if row and row[0] == "removing" and row[1] == mid:
                self.rows[ident] = ("cancelled", mid, row[2])
                self.occ = [(i, r, s, False if r == ident else e) for i, r, s, e in self.occ]
                return dr.NOTICE["removed"]
            return "denied"
        if verb == "cancel_rule":
            self.rows[ident] = ("removing", self.n + 1, self.rows[ident][2])
            self.n += 1
            self.last = ("confirm/" + ident, self.n)
            return "Cancel future occurrences?"
        if verb == "pause":
            self.rows[ident] = ("paused", mid, self.rows[ident][2])
            if self.d.get("pause_wrong_rule"):
                other = next((u for u in self.rows if u != ident), None)
                if other:
                    self.rows[other] = ("paused", 0, self.rows[other][2])
            return "preview"
        if verb == "resume":
            self.rows[ident] = ("active", mid, self.rows[ident][2])
            return "preview"
        if verb == "modify":
            return "Send the complete replacement"
        return "denied"

    def rules(self, now):
        return {u: {a: (f"{a}/{u}" if a != "cancel" else f"cancel_rule/{u}", 7) for a in ("modify", "cancel", "pause", "resume")}
                for u, (s, _, _) in self.rows.items() if s in ("active", "paused")}

    def begin_modify(self, rule_id, now):
        from tools.uat.isolated import lifecycle
        self.modifying = rule_id
        return self.d.get("modify_prompt", lifecycle.MODIFY_PROMPT)

    def cancel_confirmation(self, rule_id):
        return self.last

    def deliver_due(self, now):
        from tools.uat.isolated import lifecycle
        if self.d.get("blocked_clock"):
            raise lifecycle.HarnessBlocked("no injected clock")
        out = []
        for slot in self.slots:
            if slot[0] not in self.delivered or self.d.get("duplicate_slot"):
                self.delivered.add(slot[0])
                out.append((slot[0], 5000 + len(out) + (97 if self.d.get("duplicate_slot") and out else 0)))
        if self.d.get("duplicate_slot") and out:
            out.append((out[0][0], 9999))  # the SAME slot again, with a different message id
        self.slots = [(s[0], s[1], s[2], "sent" if s[0] in self.delivered else s[3], 1, s[5], s[6]) for s in self.slots]
        return out

    def cleanup(self):
        if not self.d.get("residue"):
            self.rows, self.occ, self.slots, self.delivered = {}, [], [], set()

    def close(self):
        pass
