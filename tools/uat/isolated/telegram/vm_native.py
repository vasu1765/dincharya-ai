"""Native adapter layer for the Profile B VM journey (L2R-NATIVE-ADAPTER-01). Source only, FENCED.

`NativeVmOps` implements every method `vmhost.OfflineJourney.run` and `vmhost.drive` call on `ops`. Every external action
(systemd, git, findmnt, the installed launcher) goes through one injected `Runner` (argv list, no shell, explicit timeout,
deadline from the host monotonic clock); every file system root is injected so tests never touch systemd, QEMU, /run or /opt.
`vmhost.main` still returns 65 and constructs nothing from this module. Nothing here reads, prints or passes a credential;
unexpected readback raises `Refused` (fail closed) and leaves media and the recovery fence in place.
"""

from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import secrets
import stat
import subprocess
import time
from typing import Protocol

from . import vmhost
from .config import BOT_USERNAME
from ..vm import ENVIRONMENT, ROLES, STORE, Refused, canonical, decode, digest, finite, hex_value, require
from ..vm import cleanup, credential_removal, custody, guest_main, host_witness, plan, proc_identity, probe, provision, supervisor
from ..vm.admission import endpoint_pins
from ..vm.channel import unix_dialer

COMMAND_SECONDS = 30.0
OUTPUT_LIMIT = 1024 * 1024
EVIDENCE_LIMIT = 8 * 1024 * 1024
_ENV = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C"}
_DIR = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
SHOW_UNIT = ("Id", "InvocationID", "ActiveState", "ControlGroup", "Job", "Restart", "User", "Group", "ProtectSystem",
             "ProtectHome", "DevicePolicy", "KillMode", "NoNewPrivileges", "PrivateTmp", "PrivateMounts",
             "RestrictSUIDSGID", "LockPersonality", "CapabilityBoundingSet", "AmbientCapabilities", "IPAddressDeny",
             "IPAddressAllow", "RestrictAddressFamilies", "TasksMax", "MemoryMax", "MemorySwapMax", "LimitNOFILE",
             "LimitNPROC", "LimitCORE", "ExecStart", "ExecStartPre", "ExecStartPost", "ExecStop",
             "ExecStopPost", "ExecReload", "ExecCondition", "Environment", "EnvironmentFiles", "DropInPaths",
             "FragmentPath")
SHOW_STATE = ("Id", "InvocationID", "ActiveState", "ControlGroup", "Job", "Restart")


# One Runner protocol for the coordinator and the role supervisor (L2R-HOST-COMPLETE-02): the supervisor's definition,
# including its optional `hold` seconds of open stdin, is canonical. `_exec` passes `hold` only when it is non-zero, so a
# Runner without the keyword still satisfies every call that does not hold stdin.
Completed, Runner, SubprocessRunner = supervisor.Completed, supervisor.Runner, supervisor.SubprocessRunner
EVIDENCE_BYTES = 65536          # equals `timeshift.EVIDENCE_BYTES`, the size the evidence medium has always had
MEDIA_MODE = 0o660              # overlay and evidence: root owner, role group; QEMU (the role user) writes through the group


class NativeVmOps(vmhost.NativeOps):
    def __init__(self, runner, *, runtime_fd, runtime_root=plan.RUNTIME, owner_uid=0, role_ids, repo, store_root=STORE,
                 monotonic=time.monotonic, sleep=time.sleep, secret_factory=lambda: secrets.token_bytes(32),
                 chown=os.chown, owner_sources_opener, read_bytes=lambda path: Path(path).read_bytes(),
                 cgroup_root="/sys/fs/cgroup", proc_root="/proc", dial=None, evidence_sink=None, witness_policy=None):
        require(set(role_ids.get("uids", {})) == set(role_ids.get("gids", {})) == set(ROLES), "role identities required")
        self.runner, self.runtime_fd, self.runtime_root, self.owner_uid = runner, runtime_fd, runtime_root, owner_uid
        self.role_ids, self.repo, self.store_root = role_ids, Path(repo), store_root
        self.monotonic, self.sleep, self._secret_factory, self._chown = monotonic, sleep, secret_factory, chown
        self._opener, self._read, self.cgroup_root, self.proc_root = owner_sources_opener, read_bytes, cgroup_root, proc_root
        self._dial, self._evidence_sink = dial, evidence_sink
        self._witness_policy = witness_policy
        self.admission = self.media_handle = self.guest = self._end = self._secret = self.invocations = None
        self.pids, self.evidence_digests, self.binding_zeroized = {}, {}, {}
        self.exit_records, self.host_witness = {}, None
        self.guest_teardowns, self.credential_removal, self.final_identity = {}, None, None
        self.probe_witness = {}
        self.media_prepared = False
        self.wipe_records, self.launched_argv, self.last_cleanup = {}, {}, None

    # ---- host command plumbing -----------------------------------------------------------------------------------
    def _exec(self, argv, end, *, cap=COMMAND_SECONDS, hold=0.0):
        require(type(argv) is list and argv and all(type(item) is str and item and "\0" not in item for item in argv),
                "invalid host command")
        provision.assert_host_clean(_ENV, argv)
        left = end - self.monotonic()
        require(finite(left) and left > 0, "host command deadline elapsed")
        try:
            done = self.runner.run(list(argv), timeout=min(cap, left), env=dict(_ENV), **({"hold": hold} if hold else {}))
        except Exception:
            raise Refused("host command failed") from None
        require(type(done) is Completed and type(done.stdout) is str and len(done.stdout) <= OUTPUT_LIMIT
                and done.returncode == 0, "host command failed")
        require(self.monotonic() <= end, "host command deadline elapsed")
        require(not provision.scan_for_credentials(done.stdout, hashes=False), "credential-shaped host output")
        return done.stdout

    def _show(self, unit, props, end):
        text = self._exec(["systemctl", "show", "--no-pager", "-p", ",".join(props), "--", unit], end)
        state = provision.parse_show(text)
        require(set(props) <= set(state), "unit readback is incomplete")
        return text, state

    def _path(self, nonce, role, *parts):
        return "/".join((self.runtime_root, nonce, role, *parts))

    def _pins(self, admission=None):
        return endpoint_pins((admission or self.admission).binding)

    def _members(self, group):
        if not group:
            return []
        base = Path(self.cgroup_root) / group.lstrip("/")
        found, unreadable = proc_identity.cgroup_members(base)
        require(not unreadable, "cgroup membership could not be fully read")      # unverified, never an empty or partial set
        return found

    def _cmdline(self, pid, strict=False):
        """The argv bytes, or None when the process has exited. With `strict`, an entry that cannot be read for any other
        reason refuses (unverified is not absent)."""
        try:
            return Path(self.proc_root, str(pid), "cmdline").read_bytes().split(b"\0")[:-1]
        except FileNotFoundError:
            return None
        except OSError:
            require(not strict, "a process command line is unreadable; absence is unverified")
            return None

    # ---- OfflineJourney surface ----------------------------------------------------------------------------------
    def media(self, nonce):
        """Run tree first (root-owned, role-writable control dir only), then the cleanup handle."""
        provision.provision_run_tree(self.runtime_fd, nonce, uids=self.role_ids["uids"], gids=self.role_ids["gids"],
                                     owner=self.owner_uid, chown=self._chown)
        self.media_handle = cleanup.RunMedia(self.runtime_fd, nonce, uid=self.owner_uid)
        return self.media_handle

    def prepare_media(self, admission, end):
        """Create each role's disposable overlay and zero evidence medium. Fresh files only; any existing entry refuses.

        Both are created by the injected Runner (`qemu-img create`, root), checked by readback (qemu-img chain JSON for the
        overlay, descriptor-relative lstat for sizes and identity) and then handed to the role group with the provisioning
        contract: root owner (so `RunMedia` removal accepts them), role group, mode 0660."""
        binding = admission.binding
        paths = plan.artifact_paths(binding["bundle"])
        sealed = paths["base_qcow2"]
        for role in ROLES:
            overlay, evidence = (self._path(admission.nonce, role, name) for name in (plan.MEDIA[0], plan.MEDIA[2]))
            for path in (overlay, evidence):
                require(not os.path.lexists(path), "role medium already exists")
            self._exec([paths["qemu_img"], "create", "-f", "qcow2", "-F", "qcow2", "-b", sealed, overlay], end)
            chain = json.loads(self._exec([paths["qemu_img"], "info", "--output=json", "--backing-chain", overlay], end))
            require(type(chain) is list and chain and type(chain[0]) is dict and chain[0].get("filename") == overlay,
                    "overlay chain readback differs")
            chain[0] = dict(chain[0], filename=f"{plan.runtime_path(admission.nonce, role)}/{plan.MEDIA[0]}")
            plan.validate_qcow_chain(chain, nonce=admission.nonce, role=role, bundle=binding["bundle"])
            self._exec([paths["qemu_img"], "create", "-f", "raw", evidence, str(EVIDENCE_BYTES)], end)
            for path in (overlay, evidence):
                os.chmod(path, MEDIA_MODE, follow_symlinks=False)
                self._chown(path, self.owner_uid, self.role_ids["gids"][role])
            for path, size in ((overlay, None), (evidence, EVIDENCE_BYTES)):
                info = os.lstat(path)
                require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and stat.S_IMODE(info.st_mode) == MEDIA_MODE
                        and (info.st_size == size if size is not None else info.st_size > 0), "role medium readback differs")
            with open(evidence, "rb") as handle:
                require(not handle.read(EVIDENCE_BYTES + 1).strip(b"\0"), "evidence medium is not zero")
        self.media_prepared = True

    def reserve_units(self, admission, units, end):
        pins = endpoint_pins(admission.binding)
        require(units == plan.render_units(pins), "rendered units differ from the reviewed plan")
        self.admission, self._end = admission, end
        owner = f"dincharya-l2@{admission.selector}.service"
        _, state = self._show(owner, SHOW_STATE, end)
        require(state["Id"] == owner and state["InvocationID"] == admission.owner_invocation
                and state["ActiveState"] == "active", "owner unit identity differs")
        found = {"owner": (owner, state["InvocationID"])}
        for role in ROLES:
            unit = f"dincharya-l2-{role}@{admission.nonce}.service"
            self._exec(["systemctl", "start", "--no-block", "--", unit], end)
            _, state = self._show(unit, SHOW_STATE, end)
            require(state["Id"] == unit and hex_value(state["InvocationID"], 32) and state["ActiveState"] in
                    ("active", "activating") and state["Restart"] == "no", "role unit start unproven")
            found[role] = (unit, state["InvocationID"])
        self.invocations = admission.invocations(found)
        return found

    def probe(self, spec, end):
        """Probe phase: for each role a credential-free probe guest is PREPARED here (blank credential medium, its own
        per-probe binding written 0600 before launch, its own launch record, all under `<role>/probe`), BOOTED by that role's
        supervisor through the same runner/QEMU path when `--probe` starts its probe phase (the supervisor dials the probe
        guest's own socket and stops it after probing), and after `--probe` returns it is zeroized and removed with
        witnesses. Any deviation raises and keeps the media (the final cleanup then removes the same subtree, with witnesses,
        only after the units stopped). The real boot proceeds only after this method returned a report."""
        require(spec == probe.probe_plan(self.admission, self.invocations), "probe specification differs")
        self.prepare_probe_guests(end)
        out = self._exec([plan.LAUNCHER, "--probe", "--run", self.admission.nonce, "--spec", digest(spec)], end,
                         cap=ENVIRONMENT["probe_seconds"])
        report = decode(out.strip().encode("ascii", "strict"))
        self.remove_probe_guests(end)
        return report

    def prepare_probe_guests(self, end):
        """Per role: `<role>/probe/{root.qcow2,credential.raw (blank),evidence.raw,control/{binding.json,launch.json}}`.
        Everything is fresh (an existing entry refuses), created by the injected Runner or exclusively, and handed to the
        role with the same contract as the real media. The binding key is the probe guest's own (a fresh secret)."""
        binding = self.admission.binding
        paths, pins = plan.artifact_paths(binding["bundle"]), self._pins()
        for role in ROLES:
            root = self._path(self.admission.nonce, role, plan.PROBE_DIR)
            require(not os.path.lexists(root), "probe guest tree already exists")
            os.mkdir(root, 0o2750)
            os.chmod(root, 0o2750)
            self._chown(root, self.owner_uid, self.role_ids["gids"][role])
            control = f"{root}/control"
            os.mkdir(control, 0o700)
            self._chown(control, self.role_ids["uids"][role], self.role_ids["gids"][role])
            overlay, credential, evidence = (f"{root}/{name}" for name in plan.MEDIA)
            self._exec([paths["qemu_img"], "create", "-f", "qcow2", "-F", "qcow2", "-b", paths["base_qcow2"], overlay], end)
            chain = json.loads(self._exec([paths["qemu_img"], "info", "--output=json", "--backing-chain", overlay], end))
            require(type(chain) is list and chain and type(chain[0]) is dict and chain[0].get("filename") == overlay,
                    "probe overlay chain readback differs")
            chain[0] = dict(chain[0], filename=f"{plan.runtime_path(self.admission.nonce, role)}/{plan.PROBE_DIR}/{plan.MEDIA[0]}")
            plan.validate_qcow_chain(chain, nonce=self.admission.nonce, role=role, bundle=binding["bundle"], probe=True)
            self._exec([paths["qemu_img"], "create", "-f", "raw", credential, str(custody.CREDENTIAL_DISK_BYTES)], end)
            self._exec([paths["qemu_img"], "create", "-f", "raw", evidence, str(EVIDENCE_BYTES)], end)
            for path, mode in ((overlay, MEDIA_MODE), (evidence, MEDIA_MODE), (credential, 0o440)):
                os.chmod(path, mode, follow_symlinks=False)
                self._chown(path, self.owner_uid, self.role_ids["gids"][role])
            for path, size, mode in ((overlay, None, MEDIA_MODE), (credential, custody.CREDENTIAL_DISK_BYTES, 0o440),
                                     (evidence, EVIDENCE_BYTES, MEDIA_MODE)):
                info = os.lstat(path)
                require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and stat.S_IMODE(info.st_mode) == mode
                        and (info.st_size == size if size is not None else info.st_size > 0),
                        "probe guest medium readback differs")
            for path in (credential, evidence):      # blank means blank: the probe guest holds no credential by construction
                with open(path, "rb") as handle:
                    require(not handle.read(custody.CREDENTIAL_DISK_BYTES + 1).strip(b"\0"), "probe medium is not blank")
            key = f"{control}/binding.json"        # the per-probe binding, strictly before the launch record
            guest_main.write_binding(key, role, self.admission.nonce, self._secret_factory())
            self._chown(key, self.role_ids["uids"][role], self.role_ids["gids"][role])
            argv = plan.qemu_argv(role, nonce=self.admission.nonce, bundle=binding["bundle"], pin=pins[role], probe=True)
            plan.validate_argv(argv, role, nonce=self.admission.nonce, bundle=binding["bundle"], pin=pins[role], probe=True)
            provision.assert_host_clean(_ENV, argv)
            self._write(f"{control}/launch.json", canonical(argv), role)

    def remove_probe_guests(self, end):
        """After `--probe`: no probe QEMU may remain (exact-argv process scan), then zeroize and remove every probe
        artifact with a witness per role. Anything else refuses and the media stay."""
        nonce = self.admission.nonce
        for entry in os.listdir(self.proc_root):
            if not entry.isdecimal():
                continue
            argv = self._cmdline(int(entry), strict=True)
            require(not (argv and nonce.encode() in b"\0".join(argv) and
                         f"/{plan.PROBE_DIR}/".encode() in b"\0".join(argv)), "a probe guest process is still running")
        witnesses = {}
        for role in ROLES:
            directory = self.media_handle.open_role(role)
            try:
                self.media_handle.verify_role(role, directory)
                witnesses[role] = cleanup.remove_probe(directory, self.owner_uid, role)
            finally:
                os.close(directory)
            row = witnesses[role]
            require(row["present"] and row["removed"] and row["credential_zeroized"] and row["binding_zeroized"]
                    and sorted(row["media"]) == sorted(plan.MEDIA), "probe guest removal unproven")
            require(not os.path.lexists(self._path(nonce, role, plan.PROBE_DIR)), "probe guest tree remains")
        self.probe_witness = witnesses

    @contextmanager
    def owner_sources(self, role):
        require(role in ROLES, "invalid role")
        with self._opener(role) as inputs:
            yield inputs

    def verify_storage(self, directory, role):
        end = self._end
        path = os.readlink(f"{self.proc_root}/self/fd/{directory}")
        mount = self._exec(["findmnt", "--noheadings", "--output", "FSTYPE,OPTIONS", "--target", path], end).split()
        require(len(mount) == 2, "mount readback differs")
        swap = self._exec(["swapon", "--noheadings", "--show=NAME"], end)
        dumps = (Path(self.proc_root, "sys/kernel/core_pattern").read_text().strip(),
                 Path(self.proc_root, "sys/fs/suid_dumpable").read_text().strip())
        out = self._exec([plan.LAUNCHER, "--attest-storage", "--run", self.admission.nonce, "--role", role], end)
        guest = decode(out.strip().encode("ascii", "strict"))
        require(type(guest) is dict and set(guest) == {"guest_swap_disabled", "probe_guests_gone"}
                and all(type(value) is bool for value in guest.values()), "guest storage attestation differs")
        binding = self.admission.binding
        argv = plan.qemu_argv(role, nonce=self.admission.nonce, bundle=binding["bundle"], pin=self._pins()[role])
        provision.validate_credential_separation(self.admission.nonce, bundle=binding["bundle"], pins=self._pins())
        return {"role": role, "tmpfs": mount[0] == "tmpfs", "mount_noswap": "noswap" in mount[1].split(","),
                "host_swap_disabled": swap.strip() == "", "guest_swap_disabled": guest["guest_swap_disabled"],
                "dumps_disabled": dumps == ("|/bin/false", "0"),
                "snapshots_disabled": not {"-snapshot", "-incoming", "-loadvm"} & set(argv),
                "role_isolated": True,
                "probe_guests_gone": guest["probe_guests_gone"] and self._probe_evidence(role)}

    def _probe_evidence(self, role):
        """Proven from the removal witness taken after `--probe`, not from the launcher's word alone."""
        row = self.probe_witness.get(role)
        return (type(row) is dict and row.get("present") is True and row.get("removed") is True
                and row.get("credential_zeroized") is True and row.get("binding_zeroized") is True
                and not os.path.lexists(self._path(self.admission.nonce, role, plan.PROBE_DIR)))

    def boot(self, args, admission, invocations, end):
        binding, pins = admission.binding, self._pins(admission)
        require(type(args) is dict and set(args) == set(ROLES), "both role invocations are required")
        for role in ROLES:
            plan.validate_argv(args[role], role, nonce=admission.nonce, bundle=binding["bundle"], pin=pins[role])
            provision.assert_host_clean(_ENV, args[role])
        require(self.media_prepared, "disposable media were not prepared before credential injection")
        self._secret = self._secret_factory()
        for role in ROLES:      # the per-run binding exists, private to the role, strictly before any QEMU starts
            path = self._path(admission.nonce, role, plan.BINDING_FILE)
            guest_main.write_binding(path, role, admission.nonce, self._secret)
            self._chown(path, self.role_ids["uids"][role], self.role_ids["gids"][role])
        for role in ROLES:
            unit, invocation = invocations[role]
            _, state = self._show(unit, SHOW_STATE, end)
            require(state["InvocationID"] == invocation and state["ActiveState"] in ("active", "activating"),
                    "role invocation changed before boot")
            launch = self._path(admission.nonce, role, "control", "launch.json")
            self._write(launch, canonical(args[role]), role)
        for role in ROLES:
            while True:
                try:
                    os.stat(f"{admission.nonce}/{role}/control/agent.sock", dir_fd=self.runtime_fd, follow_symlinks=False)
                    break
                except FileNotFoundError:
                    require(self.monotonic() < end, "guest control socket never appeared")
                    self.sleep(min(0.2, max(end - self.monotonic(), 0.0)))
        uids = self.role_ids["uids"]
        guest = provision.make_guest_port(admission, self._secret, uids, deadline=self._journey_end(admission),
                                          monotonic=self.monotonic, dial=self._dial)
        try:
            for role in ROLES:
                guest.call(role, "clock", {}, end)
        except BaseException:
            guest.close()
            raise
        self.guest = guest
        return guest

    def _journey_end(self, admission):
        return admission.deadline - admission.binding["limits"]["cleanup_seconds"]

    def _write(self, path, data, role):
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
        try:
            os.write(fd, data)
            os.fsync(fd)
        finally:
            os.close(fd)
        self._chown(path, self.role_ids["uids"][role], self.role_ids["gids"][role])

    def verify_live(self, guest, admission, proof, end):
        require(guest is self.guest and proof.nonce == admission.nonce, "live proof belongs to another run")
        invocations, pins, binding = dict(proof.invocations), self._pins(admission), admission.binding
        require(admission.invocations(invocations) == self.invocations, "invocations differ from the reservation")
        provision.validate_credential_separation(admission.nonce, bundle=binding["bundle"], pins=pins)
        provision.verify_installed_launchers(self._read)        # the launchers the units execute are the rendered ones
        for role in ROLES:
            unit, invocation = invocations[role]
            text, state = self._show(unit, SHOW_UNIT, end)
            provision.verify_unit_readback(role, text, pins)
            require(state["Id"] == unit and state["InvocationID"] == invocation and state["ActiveState"] == "active"
                    and state["ControlGroup"] == f"/system.slice/{unit}", "live unit identity differs")
            want = plan.qemu_argv(role, nonce=admission.nonce, bundle=binding["bundle"], pin=pins[role])
            argvs = {}
            for pid in self._members(state["ControlGroup"]):
                argvs[pid] = [part.decode("utf-8", "strict") for part in (self._cmdline(pid) or [])]
            qemu = [pid for pid, argv in argvs.items() if argv[:1] == [want[0]]]
            require(len(qemu) == 1 and argvs[qemu[0]] == want, "live QEMU invocation differs")
            require(all(proc_identity.program(argv) in (plan.CONNECTOR, plan.LAUNCHER) for pid, argv in argvs.items()
                        if pid != qemu[0]), "unexpected process in the role cgroup")
            self.pids[role] = qemu[0]
        return True

    def guest_utc(self, role, result):
        value = result["wall"] if type(result) is dict else None
        require(finite(value) and type(value) is not bool, "invalid guest clock result")
        return float(value)

    def _identity(self, guest, admission, end):
        ids = admission.binding["identities"]
        want = {"bot_id": ids["bot_id"], "user_id": ids["test_user_id"], "bot_username": BOT_USERNAME}
        require(guest.call("client", "identity", {}, end) == want, "dedicated Telegram identity differs")
        require(guest.call("app", "status", {}, end)["app"] in ("running", "paused", "killed", "stopped"),
                "application status unproven")
        return True

    def preflight(self, guest, admission, end):
        return self._identity(guest, admission, end)

    def postflight(self, guest, admission, end):
        """The identity facts are read once more at the last moment the guests can answer (`_GuestStack` records them just
        before its teardown commands). If teardown already began, that final read is the postflight proof."""
        if self.final_identity is not None:
            return self.final_identity is True
        return self._identity(guest, admission, end)

    def application_stack(self, admission, deadline):
        return _GuestStack(self, deadline)

    def deny_pins(self, admission):
        raw = self._read(plan.artifact_paths(admission.binding["bundle"])["deny_pins"])
        require(sha256(raw).hexdigest() == admission.binding["artifacts"]["deny_pins"], "deny pins differ from the grant")
        value = json.loads(raw)
        provision._deny(value)
        return value

    def stop_path(self, admission):
        return f"{self.store_root}/STOP"

    def host_fault_control(self, admission):
        return _HostFaults(self, admission)

    def database_id(self, admission):
        """CANONICAL source: the typed ("app", "cluster") command on the coordinator's own exclusive channel. The launcher
        `--database-id` mode stays fail-closed (a second client would desynchronise the authenticated sequence)."""
        require(self.guest is not None and admission.nonce == self.admission.nonce, "application guest is not connected")
        result = self.guest.call("app", "cluster", {}, self._end)
        require(type(result) is dict and set(result) == {"system_identifier"}
                and type(result["system_identifier"]) is str
                and re.fullmatch(r"[1-9][0-9]{0,19}", result["system_identifier"]) is not None,
                "database identifier differs")
        return result["system_identifier"]

    def verified_source(self, admission):
        binding, end = admission.binding, self._end
        git = ["git", "-C", str(self.repo)]
        require(self._exec([*git, "rev-parse", "HEAD"], end).strip() == binding["candidate"], "repository commit differs")
        require(self._exec([*git, "rev-parse", "HEAD^{tree}"], end).strip() == binding["tree"], "repository tree differs")
        require(self._exec([*git, "status", "--porcelain", "--untracked-files=all"], end).strip() == "",
                "repository has uncommitted changes")
        return self.repo

    def stop(self, invocations, deadline):
        """Stop both roles, read every witness back, and only then scrub the per-run binding files."""
        failures, readback = 0, {}
        for role in reversed(ROLES):
            try:
                self._exec(["systemctl", "stop", "--", invocations[role][0]], deadline, cap=60.0)
            except Refused:
                failures += 1
        for role in ROLES:
            unit, invocation = invocations[role]
            _, state = self._show(unit, SHOW_STATE, deadline)
            require(state["InvocationID"] == invocation, "stopped invocation differs")
            members = self._members(state["ControlGroup"])
            readback[role] = {"unit": unit, "invocation": invocation, "state": state["ActiveState"],
                              "restart_disabled": state["Restart"] == "no", "pending_job": bool(state["Job"]),
                              "populated": bool(members), "recursive_members": members,
                              "media_handles": self._handles(self.admission.nonce, role)}
        require(not failures, "role unit stop failed")
        cleanup.verify_stopped(invocations, readback)
        for role in ROLES:
            self._scrub(role)
        return readback

    def _handles(self, nonce, role):
        prefix, found = self._path(nonce, role) + "/", []
        for entry in os.listdir(self.proc_root):
            if entry.isdecimal():
                try:
                    links = [os.readlink(f"{self.proc_root}/{entry}/fd/{fd}")
                             for fd in os.listdir(f"{self.proc_root}/{entry}/fd")]
                except FileNotFoundError:
                    continue                      # exited (or that descriptor closed meanwhile)
                except OSError:
                    found.append(-int(entry))     # an unreadable descriptor table is an UNVERIFIED holder, never none
                    continue
                found += [int(entry)] if any(link.startswith(prefix) for link in links) else []
        return found

    def _scrub(self, role):
        directory = self.media_handle.open_role(role)
        try:
            control = os.open("control", _DIR, dir_fd=directory)
            try:
                for name in supervisor.CONTROL_FILES:
                    try:
                        os.stat(name, dir_fd=control, follow_symlinks=False)
                    except FileNotFoundError:
                        continue
                    if name == supervisor.EXIT:
                        self.exit_records[role] = self._bounded_exit(control)
                    if name == supervisor.LAUNCH:    # the argv the supervisor actually executed, read before the wipe
                        self.launched_argv[role] = self._launch_argv(control)
                    record = cleanup.zeroize(control, name)
                    self.wipe_records[f"{role}/{name}"] = record
                    os.unlink(name, dir_fd=control)
                    if name == "binding.json":
                        self.binding_zeroized[role] = True
                os.fsync(control)
            finally:
                os.close(control)
        finally:
            os.close(directory)

    @staticmethod
    def _launch_argv(control):
        fd = os.open(supervisor.LAUNCH, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=control)
        try:
            data = os.pread(fd, supervisor.LAUNCH_LIMIT + 1, 0)
        finally:
            os.close(fd)
        try:
            argv = decode(data) if len(data) <= supervisor.LAUNCH_LIMIT else None
        except Refused:
            return None
        return argv if type(argv) is list and all(type(part) is str for part in argv) else None

    @staticmethod
    def _bounded_exit(control):
        """The supervisor's bounded exit record, kept for the run record (it carries no credential)."""
        fd = os.open(supervisor.EXIT, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=control)
        try:
            data = os.pread(fd, 4097, 0)
        finally:
            os.close(fd)
        try:
            return decode(data) if len(data) <= 4096 else None
        except Refused:
            return None

    def _witness_inputs(self, admission):
        binding = admission.binding
        policy = self._witness_policy or host_witness.Policy(
            runtime_root=self.runtime_root, owned_roots=(self.store_root,), proc_root=self.proc_root,
            cgroup_root=self.cgroup_root)
        argv = {role: plan.qemu_argv(role, nonce=admission.nonce, bundle=binding["bundle"], pin=self._pins(admission)[role])
                for role in ROLES}
        return binding["bundle"], policy, argv

    def collect_evidence(self, media, admission, deadline):
        """Sanitized, bounded read of each role's evidence medium after the guests are gone."""
        for role in ROLES:
            directory = media.open_role(role)
            try:
                try:
                    fd = os.open("evidence.raw", os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=directory)
                except OSError:
                    raise Refused("evidence medium is unavailable") from None
                try:
                    info = os.fstat(fd)
                    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= EVIDENCE_LIMIT,
                            "evidence medium is unexpected")
                    data = os.pread(fd, info.st_size, 0).rstrip(b"\0")
                finally:
                    os.close(fd)
            finally:
                os.close(directory)
            require(not provision.scan_for_credentials(data.decode("latin-1"), hashes=False),
                    "credential-shaped guest evidence")
            self.evidence_digests[role] = sha256(data).hexdigest()
            if self._evidence_sink is not None:
                self._evidence_sink(role, data)
            require(self.monotonic() <= deadline, "evidence collection deadline elapsed")
        return True

    def _host_witness(self, nonce, bundle, policy, units, readback, observed, media):
        if policy is None:
            return {"version": host_witness.VERSION, "nonce": nonce, "status": "uncertain", "witnesses": {}}
        return host_witness.collect(nonce=nonce, bundle=bundle, units=units, readback=readback, observed=observed,
                                    wipes={**getattr(media, "wipes", {}), **self.wipe_records}, policy=policy)

    def cleanup_record(self, recovery, media, readback, *, run):
        """Process witnesses plus `cleanup.cleanup_profile`. Native drivers call this in place of a bare `finish`."""
        nonce, process = recovery.nonce, {}
        _, units = recovery.witnesses()
        observed = None
        try:     # identity readback while the media still exist; any failure leaves the witnesses uncertain
            bundle, policy, argvs = self._witness_inputs(self.admission)
            observed = host_witness.observe(nonce=nonce, bundle=bundle, policy=policy, qemu_argv=argvs,
                                            units=units, launched_argv=dict(self.launched_argv),
                                            execute=lambda argv: self._exec(argv, self.admission.deadline))
        except Exception:
            bundle = policy = None
        classes, unverified = proc_identity.scan(self.proc_root, nonce, connector=plan.CONNECTOR, launcher=plan.LAUNCHER)
        # interpreter-backed connectors are identified by their script path; an unreadable process table entry is an
        # UNVERIFIED process (counted as still present), never an absent one
        connectors = [*classes["connector"], *([-1] if unverified else [])]
        emulators = classes["qemu"]
        for role in ROLES:
            members = readback[role]["recursive_members"] if type(readback.get(role)) is dict else ["unknown"]
            marker = plan.runtime_path(nonce, role).encode()
            alive = any(marker in b"\0".join(self._cmdline(pid) or []) for pid in emulators) or \
                self.pids.get(role) in emulators
            process[role] = {"role": role, "unit": units[role][0], "invocation": units[role][1],
                             "owned_pid_alive": alive, "cgroup_procs": members, "connector_procs": sorted(connectors)}
        self.credential_removal = None

        def gate():
            """Runs AFTER the media are removed and BEFORE the fence closes: the complete host + guest G-1 join. The fence
            closes only when it is `removed`; every missing, unobserved or unverified witness leaves it open."""
            self.host_witness = self._host_witness(nonce, bundle, policy, units, readback, observed, media)
            self.credential_removal = credential_removal.evaluate(self.host_witness, dict(self.guest_teardowns))
            return self.credential_removal["status"] == "removed"

        record = cleanup.cleanup_profile(recovery, media, run=run, readback=readback, process=process, evidence=gate)
        if self.credential_removal is None:      # removal never happened (an earlier witness failed): still report them
            self.host_witness = self._host_witness(nonce, bundle, policy, units, readback, observed, media)
            self.credential_removal = credential_removal.evaluate(self.host_witness, dict(self.guest_teardowns))
        record["host_witness"] = self.host_witness
        # removal witnesses: taken right after `--probe`, or by the final removal of a subtree a refused probe left behind
        record["probe_witness"] = {**getattr(media, "probe_witness", {}), **self.probe_witness}
        record["credential_removal"] = self.credential_removal
        self.last_cleanup = record        # the closing driver refuses a non-clean record and drops it; keep it for diagnosis
        return record


class _GuestStack:
    """Application lifecycle through typed guest commands. `stop` reads status, re-reads the final identity facts and
    asks the application guest for its G-1 teardown; `teardown` asks the client guest for its own. The aggregate stays
    fail-closed: `secrets` is reported `unverified` and `status` `uncertain` whatever the guests answer, because the
    contract that would let `credential_removal` say `removed` awaits independent review. The full host-and-guest join
    exists only after the VMs stopped, so it is attached by `NativeVmOps.cleanup_record`; the copy here is the guest half
    with the host witness still pending."""

    def __init__(self, ops, deadline):
        self.ops, self.deadline = ops, deadline

    def _status(self):
        return self.ops.guest.call("app", "status", {}, self.deadline)

    def provision(self):
        require(self._status()["app"] == "running", "application guest is not running")

    arm = provision

    def _teardown(self, role):
        """Typed teardown; never raises. A failed or malformed answer is recorded as such and stays uncertain."""
        try:
            result = self.ops.guest.call(role, "teardown", {}, self.deadline)
        except Exception:
            result = None
        self.ops.guest_teardowns[role] = {"nonce": self.ops.admission.nonce, "teardown": result}
        return result

    def _provisional(self):
        return credential_removal.evaluate({"version": host_witness.VERSION, "nonce": self.ops.admission.nonce,
                                            "witnesses": {}}, dict(self.ops.guest_teardowns))

    def stop(self):
        try:     # the last moment the client guest can answer; teardown of the app guest stops its worker afterwards
            self.ops.final_identity = bool(self.ops._identity(self.ops.guest, self.ops.admission, self.deadline))
        except Exception:
            self.ops.final_identity = False
        self._teardown("app")
        state = self._status()["app"]       # read AFTER the typed teardown stopped the worker, never before it
        return {"application": "stopped" if state in ("stopped", "killed") else state,
                "postflight": "resolved" if state in ("stopped", "killed") else "unresolved", "secrets": "unverified"}

    def teardown(self):
        self._teardown("client")
        return {"status": "uncertain", "credential_removal": self._provisional()}


class _HostFaults:
    """Host-side pause (cgroup freezer) and egress disconnect (runtime IPAddressAllow reset) of the application unit."""

    def __init__(self, ops, admission):
        self.ops, self.unit = ops, f"dincharya-l2-app@{admission.nonce}.service"
        self.pin = endpoint_pins(admission.binding)["app"]

    def _freezer(self, command, expected, deadline):
        self.ops._exec(["systemctl", command, "--", self.unit], deadline)
        _, state = self.ops._show(self.unit, ("FreezerState",), deadline)
        return state["FreezerState"] == expected

    def _allow(self, value, deadline, expected):
        self.ops._exec(["systemctl", "set-property", "--runtime", "--", self.unit, f"IPAddressAllow={value}"], deadline)
        _, state = self.ops._show(self.unit, ("IPAddressAllow", "IPAddressDeny"), deadline)
        return (set(state["IPAddressAllow"].split()) in expected
                and state["IPAddressDeny"].split() in (["any"], ["0.0.0.0/0", "::/0"]))

    def pause(self, deadline):
        return self._freezer("freeze", "frozen", deadline)

    def resume(self, deadline):
        return self._freezer("thaw", "running", deadline)

    def disconnect(self, deadline):
        return self._allow("", deadline, [set()])

    def reconnect(self, deadline):
        return self._allow(f"{self.pin}/32", deadline, [{f"{self.pin}/32"}, {self.pin}])
