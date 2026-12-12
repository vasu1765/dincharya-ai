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


APP_CID = "a" * 64


class FakeDocker:
    """Offline command model. Git operations read the actual committed tree."""

    def __init__(self, target, candidate="a" * 40, **flags):
        self.t, self.candidate, self.f = target, candidate, flags
        self.calls, self.timeouts, self.removed, self.containers = [], [], [], {}
        self.git = environment.SubprocessRunner()

    def doc(self, cid):
        t, f = self.t, self.f
        pg = cid == CID
        mount_src = f.get("socket_source", str(t.socket_dir))
        mounts = [{"Type": "bind", "Source": mount_src, "Destination": environment.SOCKET, "RW": pg,
                   "Propagation": "rprivate"}]
        if not pg:
            mounts.append({"Type": "bind", "Source": str(t.root / "source"), "Destination": "/repo",
                           "RW": f.get("writable_source", False), "Propagation": "rprivate"})
        mounts += f.get("extra_mounts", [])
        env = environment.PG_ENV if pg else environment.APP_ENV
        return [{"Id": f.get("inspect_json_id", cid),
                 "Name": "/dincharya-uat-isolated-" + t.nonce + ("" if pg else "-smoke"),
                 "Image": tgt.PG_IMAGE if pg else tgt.APP_IMAGE, "State": {"Running": self.containers[cid]},
                 "Config": {"Labels": {tgt.LABEL: f.get("label", t.nonce), **f.get("extra_labels", {})},
                            "Env": [f"{k}={v}" for k, v in env.items()] + f.get("extra_env", [])},
                 "HostConfig": {"NetworkMode": f.get("network", "none"), "Privileged": f.get("privileged", False),
                                "ReadonlyRootfs": True, "PortBindings": f.get("port_bindings", {}),
                                "SecurityOpt": ["no-new-privileges"], "CapDrop": [] if pg else ["ALL"],
                                "Tmpfs": environment.PG_TMPFS if pg else environment.APP_TMPFS},
                 "NetworkSettings": {"Ports": f.get("ports", {}),
                                     "Networks": f.get("attached", {"none": {}}) if self.containers[cid] else {}},
                 "Mounts": mounts}]

    def __call__(self, argv, *, timeout, stdin=None):
        from tools.uat.isolated import native_smoke

        self.calls.append((list(argv), stdin))
        self.timeouts.append(timeout)
        j, f = " ".join(argv), self.f
        fail = f.get("fail_at")
        if fail and fail in j + " " + (hashlib_hex(stdin) if stdin else ""):
            return 1, ""
        if argv[:2] == ["docker", "info"]:
            return 0, environment.DAEMON_ID
        if argv[:3] == ["docker", "image", "inspect"]:
            return 0, json.dumps([{"Id": argv[-1], "Config": {"Env": []}}])
        if argv[0] == "git":
            return self.git(argv, timeout=timeout, stdin=stdin)
        if argv[:3] == ["docker", "container", "ls"]:
            if f.get("inventory_rc") and self.removed:
                return 1, ""
            return 0, " ".join([*self.containers, *f.get("collision_ids", [])])
        if argv[:3] in (["docker", "volume", "ls"], ["docker", "network", "ls"]):
            return 0, f.get("volume_ids", "") if argv[1] == "volume" else ""
        if argv[:2] == ["docker", "create"]:
            if f.get("ambiguous_create"):
                return 124, f["ambiguous_create"]
            cid = CID if tgt.PG_IMAGE in argv else APP_CID
            self.containers[cid] = False
            return 0, cid + "\n"
        if argv[:2] == ["docker", "start"]:
            self.containers[argv[-1]] = True
            return 0, argv[-1]
        if argv[:2] == ["docker", "stop"]:
            self.containers[argv[-1]] = False
            return 0, argv[-1]
        if argv[:2] == ["docker", "inspect"]:
            return 0, json.dumps(self.doc(argv[-1]))
        if argv[:2] == ["docker", "rm"]:
            if f.get("rm_rc"):
                return 1, ""
            self.removed.append(argv[-1])
            del self.containers[argv[-1]]
            return 0, argv[-1]
        if "pg_control_system" in j:
            applied = any(data is not None for _, data in self.calls)
            beta_absent = "false" if applied else "true"
            base = f"dincharya_personal_candidate|{SYSID}|/var/run/postgresql|{beta_absent}|0"
            return 0, f.get("identity", base) + "|true|170011"
        if "to_regprocedure" in j:
            return 0, "t"
        if " /proc/1/comm" in j:
            return 0, f.get("pid_one", "postgres")
        if " /proc/self/mountinfo" in j:
            cid = argv[2]
            entries = [(environment.SOCKET, "rw" if cid == CID else "ro", "ext4")]
            entries += [(path, "rw", "tmpfs") for path in
                        (environment.PG_TMPFS if cid == CID else environment.APP_TMPFS)
                        if path != f.get("missing_tmpfs")]
            if cid == APP_CID:
                entries.append(("/repo", "ro", "ext4"))
            return 0, "\n".join(f"1 2 0:1 / {p} {rw} - {fs} none rw" for p, rw, fs in entries)
        if "SELECT 1" in argv:
            return 0, "1"
        if environment.SMOKE_MODULE in argv:
            ids = f.get("child_ids", native_smoke.IDS)
            rows = [{"id": step, "outcome": "pass", "reason": ""} for step in ids]
            if f.get("harness_outcome"):
                for row in rows:
                    row.update(outcome="not-run")
                rows[0].update(outcome=f["harness_outcome"], reason="synthetic failure")
            return f.get("child_rc", 0), json.dumps({"nonce": f.get("child_nonce", self.t.nonce),
                "system_identifier": SYSID, "evidence": "real-persistence",
                "blocked_scope": native_smoke.BLOCKED, "results": rows, "child_cleanup": f.get("child_cleanup", "closed")})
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
