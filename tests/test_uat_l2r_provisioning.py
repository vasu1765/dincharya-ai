"""Track C1 provisioning, identity, credential, boundary and cleanup tests. Everything is mocked or local.

Nothing here boots a VM, runs systemd, contacts Telegram or reads a credential. Passing these tests proves
offline logic only and never satisfies Level 2.
"""

from copy import deepcopy
import io
import json
import os
from pathlib import Path
import struct
import tempfile
import unittest

from tools.uat.isolated.telegram.config import BOT_USERNAME
from tools.uat.isolated.vm import CONNECTOR_LIMIT, ROLES, Refused, canonical
from tools.uat.isolated.vm import admission, channel, cleanup, custody, guest_main, plan, provision
from tests.test_uat_l2r_vm import NONCE, PINS, admitted, stopped
from tests import test_uat_l2r_vm as vmtests

DENY = {"bot_ids": [8000000001], "user_ids": [8000000002]}
CONFIG = {
    "version": 1, "bot_id": 7000000001, "bot_username": BOT_USERNAME, "test_user_id": 7000000002,
    "api_id": 123456, "bot_api_host": "api.telegram.org", "mtproto_dc": 2,
    "bot_api_ipv4": PINS["app"], "mtproto_ipv4": PINS["client"],
    "credential_disks": provision.CREDENTIAL_DISKS,
}


def raw(**changes):
    value = deepcopy(CONFIG)
    value.update(changes)
    return json.dumps(value).encode()


def config():
    return provision.parse_identity_config(raw(), DENY)


class IdentityConfiguration(unittest.TestCase):
    def test_valid_schema_yields_exact_grant_fragments_and_roundtrips(self):
        cfg = config()
        self.assertEqual(cfg.grant_fragments()["identities"], {"bot_id": 7000000001, "test_user_id": 7000000002})
        self.assertEqual(cfg.grant_fragments()["endpoints"]["port"], 443)
        self.assertEqual(provision.parse_identity_config(provision.render_identity_config(cfg), DENY), cfg)

    def test_deny_pin_overlap_in_any_direction_is_refused(self):
        for changes in ({"bot_id": 8000000001}, {"bot_id": 8000000002}, {"test_user_id": 8000000002},
                        {"test_user_id": 8000000001}):
            with self.assertRaises(Refused, msg=changes):
                provision.parse_identity_config(raw(**changes), DENY)

    def test_missing_or_malformed_deny_pins_refuse_live_configuration(self):
        for deny in (None, {}, {"bot_ids": [], "user_ids": [1]}, {"bot_ids": [1], "user_ids": ["x"]},
                     {"bot_ids": [1], "user_ids": [2], "extra": 1}):
            with self.assertRaises(Refused):
                provision.parse_identity_config(raw(), deny)

    def test_personal_or_unlisted_bot_usernames_are_refused(self):
        for name in ("my_personal_bot", "dincharya_prod_bot", "dincharya_bot", "dincharya_acceptance_test_bot2"):
            with self.assertRaises(Refused, msg=name):
                provision.parse_identity_config(raw(bot_username=name), DENY)
        deny = dict(DENY, bot_usernames=[BOT_USERNAME.upper()])
        with self.assertRaises(Refused):
            provision.parse_identity_config(raw(), deny)

    def test_unknown_secret_like_and_duplicate_members_and_fixture_ids_are_refused(self):
        for extra in ({"bot_token": "x"}, {"session": "x"}, {"api_hash": "x"}, {"note": "x"}):
            with self.assertRaises(Refused, msg=extra):
                provision.parse_identity_config(raw(**extra), DENY)
        with self.assertRaises(Refused):
            provision.parse_identity_config(raw(bot_id=101), DENY)
        with self.assertRaises(Refused):
            provision.parse_identity_config(b'{"version":1,"version":1}', DENY)

    def test_credential_values_never_enter_configuration(self):
        token = "7000000001:" + "A" * 35
        for changes in ({"bot_api_host": token}, {"bot_api_host": "0123456789abcdef" * 2}):
            with self.assertRaises(Refused):
                provision.parse_identity_config(raw(**changes), DENY)
        with self.assertRaises(Refused):
            provision.parse_identity_config(raw(credential_disks={"app": {"media": token, "fields": []},
                                                                  "client": {}}), DENY)

    def test_endpoint_numeric_and_domain_pins(self):
        for changes in ({"mtproto_dc": 6}, {"mtproto_dc": True}, {"bot_api_ipv4": "10.0.0.1"},
                        {"mtproto_ipv4": PINS["app"]}, {"bot_api_host": "evil.example"},
                        {"api_id": 2**31}, {"test_user_id": 7000000001}):
            with self.assertRaises(Refused, msg=changes):
                provision.parse_identity_config(raw(**changes), DENY)


class CredentialSeparation(unittest.TestCase):
    def test_plan_separates_media_fields_and_validates(self):
        cfg = config()
        credentials = provision.credential_plan(NONCE)
        self.assertNotEqual(credentials["app"]["disk"], credentials["client"]["disk"])
        self.assertEqual(credentials["app"]["fields"], ["bot-token"])
        self.assertEqual(credentials["client"]["fields"], ["mtproto-session", "mtproto-api"])
        files = {role: provision.guest_files(role, cfg) for role in ROLES}
        self.assertTrue(provision.validate_credential_separation(
            NONCE, bundle="b" * 64, pins=cfg.endpoint_pins(), guest_files=files))

    def test_cross_role_reference_in_a_guest_file_is_detected(self):
        cfg = config()
        files = {role: provision.guest_files(role, cfg) for role in ROLES}
        bad = provision.FileSpec("/etc/x", 0o644, "root", "root", "path=/run/mtproto-session\n")
        with self.assertRaises(Refused):
            provision.validate_credential_separation(NONCE, bundle="b" * 64, pins=cfg.endpoint_pins(),
                                                     guest_files={"app": files["app"] + [bad], "client": files["client"]})
        bad = provision.FileSpec("/etc/x", 0o644, "root", "root", "load bot-token\n")
        with self.assertRaises(Refused):
            provision.validate_credential_separation(NONCE, bundle="b" * 64, pins=cfg.endpoint_pins(),
                                                     guest_files={"client": files["client"] + [bad]})
        leaked = provision.FileSpec("/etc/y", 0o644, "root", "root", "t=" + "7000000001:" + "A" * 35)
        with self.assertRaises(Refused):
            provision.validate_credential_separation(NONCE, bundle="b" * 64, pins=cfg.endpoint_pins(),
                                                     guest_files={"client": [leaked]})

    def test_host_environment_and_argv_must_be_credential_free(self):
        provision.assert_host_clean({"PATH": "/usr/bin"}, ["qemu", "-m", "1536"])
        with self.assertRaises(Refused):
            provision.assert_host_clean({"BOT_TOKEN": "x"}, [])
        with self.assertRaises(Refused):
            provision.assert_host_clean({}, ["x", "7000000001:" + "A" * 35])

    def test_zeroization_plan_orders_exit_before_overwrite_before_unlink(self):
        for steps in provision.zeroization_plan(NONCE).values():
            self.assertLess(steps.index("verify-qemu-and-connector-exit"), steps.index("overwrite-zero-credential-media"))
            self.assertLess(steps.index("overwrite-zero-credential-media"), steps.index("unlink-credential-media"))

    def test_credential_disk_parser_is_role_exact(self):
        def disk(fields):
            body = b"L2RCRED1" + struct.pack(">I", len(fields)) + b"".join(struct.pack(">I", len(v)) for v in fields)
            return (body + b"".join(fields)).ljust(custody.CREDENTIAL_DISK_BYTES, b"\0")
        self.assertEqual(custody.read_credential_disk(b"\0" * 4096, "app"), {})
        self.assertEqual(custody.read_credential_disk(disk([b"A" * 40]), "app"), {"bot-token": b"A" * 40})
        self.assertEqual(set(custody.read_credential_disk(disk([b"s" * 10, b"a" * 20]), "client")),
                         {"mtproto-session", "mtproto-api"})
        for role, data in (("client", disk([b"A" * 40])), ("app", disk([b"s" * 10, b"a" * 20])),
                           ("app", disk([b"A" * 300])), ("app", b"junk" * 10)):
            with self.assertRaises(Refused):
                custody.read_credential_disk(data, role)

    def test_guest_staging_writes_only_own_role_fields_and_reports_names_only(self):
        body = b"L2RCRED1" + struct.pack(">I", 1) + struct.pack(">I", 40) + b"A" * 40
        with tempfile.TemporaryDirectory(dir=Path.cwd(), prefix=".l2r-stage-") as temp:
            fd = os.open(temp, os.O_RDONLY | os.O_DIRECTORY)
            try:
                result = guest_main.stage_credentials("app", body, fd, owner_uid=os.geteuid(),
                                                       owner_gid=os.getegid(), chown=lambda *a: None)
                self.assertEqual(result, {"role": "app", "staged": ["bot-token"], "credentials_absent": False})
                self.assertEqual(sorted(os.listdir(temp)), ["bot-token"])
                self.assertEqual(oct(os.stat(f"{temp}/bot-token").st_mode & 0o777), "0o400")
                with self.assertRaises(Refused):
                    guest_main.stage_credentials("client", body, fd, owner_uid=0, owner_gid=0, chown=lambda *a: None)
                blank = guest_main.stage_credentials("client", b"\0" * 64, fd, owner_uid=0, owner_gid=0,
                                                      chown=lambda *a: None)
                self.assertTrue(blank["credentials_absent"])
            finally:
                os.close(fd)


def show_for(role, cfg=None, **overrides):
    cfg = cfg or config()
    pins = cfg.endpoint_pins()
    want = provision.parse_unit(plan.render_units(pins)[f"dincharya-l2-{role}@.service"])
    state = {
        "User": want["User"], "Group": want["Group"], "ProtectSystem": "strict", "ProtectHome": "yes",
        "DevicePolicy": "closed", "KillMode": "control-group", "Restart": "no", "NoNewPrivileges": "yes",
        "PrivateTmp": "yes", "PrivateMounts": "yes", "RestrictSUIDSGID": "yes", "LockPersonality": "yes",
        "CapabilityBoundingSet": "", "AmbientCapabilities": "", "IPAddressDeny": "0.0.0.0/0 ::/0",
        "IPAddressAllow": pins[role], "RestrictAddressFamilies": "AF_UNIX AF_INET",
        "TasksMax": "64", "MemoryMax": str(2 * 1024**3), "MemorySwapMax": "0", "LimitNOFILE": "256",
        "LimitNPROC": "64", "LimitCORE": "0",
        "Id": f"dincharya-l2-{role}@{'5' * 32}.service",
        "ExecStart": f"{{ path={plan.LAUNCHER} ; argv[]={plan.LAUNCHER} --role {role} --run {'5' * 32} }}",
        "Environment": "", "EnvironmentFiles": "", "DropInPaths": "",
        "FragmentPath": f"/etc/systemd/system/dincharya-l2-{role}@.service",
    }
    state.update(overrides)
    return "\n".join(f"{k}={v}" for k, v in state.items() if v is not None) + "\n"


class BoundaryReadback(unittest.TestCase):
    def test_matching_systemctl_show_passes_for_both_roles(self):
        cfg = config()
        for role in ROLES:
            provision.verify_unit_readback(role, show_for(role, cfg), cfg.endpoint_pins())

    def test_every_boundary_property_failure_is_refused(self):
        cfg = config()
        changes = {
            "TasksMax": "65", "MemoryMax": "infinity", "MemorySwapMax": "infinity", "LimitNOFILE": "1024",
            "LimitNPROC": "4096", "IPAddressDeny": "", "IPAddressAllow": "8.8.8.8", "NoNewPrivileges": "no",
            "CapabilityBoundingSet": "cap_net_admin", "ProtectSystem": "full", "PrivateTmp": "no",
            "User": "root", "RestrictAddressFamilies": "AF_UNIX AF_INET AF_INET6", "LimitCORE": "infinity",
            "DevicePolicy": "auto", "ExecStart": "{ path=/bin/sh }",
        }
        for key, value in changes.items():
            with self.assertRaises(Refused, msg=key):
                provision.verify_unit_readback("app", show_for("app", cfg, **{key: value}), cfg.endpoint_pins())
        for key in changes:
            with self.assertRaises(Refused, msg=f"missing {key}"):
                provision.verify_unit_readback("app", show_for("app", cfg, **{key: None}), cfg.endpoint_pins())

    def test_second_allowed_address_duplicate_key_and_cross_role_pin_are_refused(self):
        cfg = config()
        with self.assertRaises(Refused):
            provision.verify_unit_readback("app", show_for("app", cfg, IPAddressAllow=f"{PINS['app']} {PINS['client']}"),
                                           cfg.endpoint_pins())
        with self.assertRaises(Refused):
            provision.verify_unit_readback("app", show_for("app", cfg) + "TasksMax=64\n", cfg.endpoint_pins())
        with self.assertRaises(Refused):
            provision.verify_unit_readback("app", show_for("app", cfg, IPAddressAllow=PINS["client"]),
                                           cfg.endpoint_pins())

    def test_over_limit_plan_covers_every_limit_and_report_must_show_denial(self):
        for role in ROLES:
            spec = provision.over_limit_plan(role)
            self.assertEqual({row["name"] for row in spec["steps"]}, {"tasks", "nofile", "nproc", "memory", "streams"})
            self.assertEqual([r for r in spec["steps"] if r["name"] == "streams"][0]["attempt"], CONNECTOR_LIMIT + 1)
            report = {"role": role, "swap_max": 0, "unit_survived": True,
                      "steps": [{k: row[k] for k in ("name", "attempt", "witness")} | {"outcome": "denied"}
                                for row in spec["steps"]]}
            self.assertTrue(provision.verify_over_limit(role, report))
            bad = deepcopy(report)
            bad["steps"][4]["outcome"] = "allowed"
            with self.assertRaises(Refused):
                provision.verify_over_limit(role, bad)
            bad = deepcopy(report)
            bad["swap_max"] = 1
            with self.assertRaises(Refused):
                provision.verify_over_limit(role, bad)
            bad = deepcopy(report)
            del bad["steps"][0]
            with self.assertRaises(Refused):
                provision.verify_over_limit(role, bad)

    def test_guest_agent_units_carry_boundary_and_two_stream_style_caps(self):
        cfg = config()
        app = {f.path: f for f in provision.guest_files("app", cfg)}
        client = {f.path: f for f in provision.guest_files("client", cfg)}
        unit = "/etc/systemd/system/dincharya-l2-agent.service"
        for files, role in ((app, "app"), (client, "client")):
            text = files[unit].content
            for needle in ("NoNewPrivileges=yes", "CapabilityBoundingSet=\n", "ProtectSystem=strict", "PrivateTmp=yes",
                           "TasksMax=32", "MemorySwapMax=0", "LimitNOFILE=128", "LimitNPROC=32", "IPAddressDeny=any",
                           "MemoryMax=", f"--role {role}"):
                self.assertIn(needle, text)
        self.assertIn(f"IPAddressAllow={plan.VIRTUAL['client']}/32", client[unit].content)
        self.assertIn("PrivateNetwork=yes", app[unit].content)
        self.assertNotIn("IPAddressAllow", app[unit].content)


class GuestInstaller(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=Path.cwd(), prefix=".l2r-install-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.calls = []
        self.owned = []
        self.fs = provision.RealFs(self.root, chown=lambda path, owner, group: self.owned.append((str(path), owner, group)))

    def run_command(self, argv):
        self.calls.append(list(argv))
        return "enabled" if argv[:2] == ["systemctl", "is-enabled"] else ""

    def test_guest_files_are_deterministic_credential_free_and_distinct_per_role(self):
        cfg = config()
        first = [(f.path, f.digest()) for f in provision.guest_files("app", cfg)]
        self.assertEqual(first, [(f.path, f.digest()) for f in provision.guest_files("app", cfg)])
        client_paths = {f.path for f in provision.guest_files("client", cfg)}
        self.assertIn("/etc/dincharya-l2/evidence/readonly-role.sql", {p for p, _ in first})
        self.assertNotIn("/etc/dincharya-l2/evidence/readonly-role.sql", client_paths)
        for role in ROLES:
            for f in provision.guest_files(role, cfg):
                self.assertFalse(provision.scan_for_credentials(f.content), f.path)
        agent = json.loads(next(f for f in provision.guest_files("client", cfg) if f.path == provision.GUEST_CONFIG).content)
        self.assertEqual(agent["api_id"], 123456)
        self.assertNotIn("api_hash", agent)
        app_cfg = json.loads(next(f for f in provision.guest_files("app", cfg) if f.path == provision.GUEST_CONFIG).content)
        self.assertNotIn("test_user_id", app_cfg)

    def test_install_writes_enables_and_returns_json_readback(self):
        files = provision.guest_files("client", config())
        report = provision.Installer(self.fs, self.run_command).install(
            files, enable=["dincharya-l2-agent.service", "dincharya-l2-credential-stage.service"], masks=provision.MASKS)
        text = provision.readback_json(report)
        self.assertEqual(json.loads(text)["complete"], True)
        self.assertEqual(set(report["files"]), {f.path for f in files})
        self.assertTrue(report["credential_free"])
        self.assertIn(["systemctl", "daemon-reload"], self.calls)
        self.assertTrue((self.root / "etc/systemd/system/ssh.service").is_symlink())
        self.assertEqual(oct((self.root / provision.GUEST_ROOT.lstrip("/") / "bin/l2r-agent").stat().st_mode & 0o777), "0o755")

    def test_host_install_renders_and_reads_back_both_launchers(self):
        files = provision.host_files(config())
        report = provision.Installer(self.fs, self.run_command).install(files)
        for path in (plan.LAUNCHER, plan.CONNECTOR):
            self.assertIn(path, report["files"])
            self.assertEqual(report["files"][path]["mode"], "0o755")
            self.assertEqual(report["files"][path]["owner"], "root")
            self.assertEqual(oct((self.root / path.lstrip("/")).stat().st_mode & 0o777), "0o755")
        launcher = (self.root / plan.LAUNCHER.lstrip("/")).read_text()
        self.assertIn("runpy.run_module('tools.uat.isolated.telegram.vmhost', run_name='__main__'", launcher)
        # a launcher that differs from the plan (tampered after install) fails the readback
        (self.root / plan.CONNECTOR.lstrip("/")).write_text("#!/bin/sh\nexec evil\n")
        with self.assertRaises(Refused):
            provision.Installer(self.fs, self.run_command).readback(files)
        with self.assertRaises(Refused):
            provision.host_launcher("a.b; import os")

    def test_probe_subtree_removal_zeroizes_witnesses_and_refuses_anything_unowned(self):
        uid = os.geteuid()

        def tree(extra=None):
            root = self.root / f"role-{len(list(self.root.iterdir()))}"
            (root / "probe" / "control").mkdir(parents=True)
            for name in plan.MEDIA:
                (root / "probe" / name).write_bytes(b"\x07" * 16)
            (root / "probe" / "control" / "binding.json").write_bytes(b"{secret}")
            (root / "probe" / "control" / "launch.json").write_bytes(b"[]")
            if extra:
                extra(root / "probe")
            return root

        root = tree()
        fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
        try:
            row = cleanup.remove_probe(fd, uid, "app")
            self.assertEqual(row, {"role": "app", "present": True, "media": sorted(plan.MEDIA), "credential_zeroized": True,
                                   "binding_zeroized": True, "socket": "absent", "launch": "removed", "removed": True})
            self.assertEqual(os.listdir(root), [])
            self.assertEqual(cleanup.remove_probe(fd, uid, "app")["present"], False)     # idempotent: nothing left
        finally:
            os.close(fd)
        for name, extra in {"unknown file": lambda probe: (probe / "note").write_bytes(b"x"),
                            "unknown control entry": lambda probe: (probe / "control" / "x").write_bytes(b""),
                            "hard linked medium": lambda probe: os.link(probe / plan.MEDIA[0], probe / ".." / "alias"),
                            "symlinked medium": lambda probe: (probe / plan.MEDIA[2]).unlink() or
                            os.symlink("/etc/hostname", probe / plan.MEDIA[2])}.items():
            with self.subTest(name):
                root = tree(extra)
                fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    with self.assertRaises(Refused):
                        cleanup.remove_probe(fd, uid, "app")
                    self.assertTrue((root / "probe").exists())                          # media kept
                finally:
                    os.close(fd)

    def test_failure_rolls_back_every_created_path_and_pre_existing_targets_are_refused(self):
        files = provision.guest_files("client", config())

        def failing(argv):
            self.calls.append(list(argv))
            if argv[:2] == ["systemctl", "enable"]:
                raise OSError("boom")
            return ""

        with self.assertRaises(Refused):
            provision.Installer(self.fs, failing).install(files, enable=["dincharya-l2-agent.service"], masks=provision.MASKS)
        self.assertEqual([p for p in self.root.rglob("*") if p.is_file() or p.is_symlink()], [])
        (self.root / "etc/hosts").parent.mkdir(parents=True, exist_ok=True)
        app_files = provision.guest_files("app", config())
        (self.root / "etc/hosts").write_text("keep\n")
        with self.assertRaises(Refused):
            provision.Installer(self.fs, self.run_command).install(app_files)
        self.assertEqual((self.root / "etc/hosts").read_text(), "keep\n")
        self.assertFalse((self.root / "etc/dincharya-l2").exists() and any((self.root / "etc/dincharya-l2").rglob("*.json")))

    def test_credential_content_and_unenabled_units_are_refused(self):
        leaked = provision.FileSpec("/etc/leak", 0o644, "root", "root", "7000000001:" + "A" * 35)
        with self.assertRaises(Refused):
            provision.Installer(self.fs, self.run_command).install([leaked])
        self.assertFalse((self.root / "etc/leak").exists())
        with self.assertRaises(Refused):
            provision.Installer(self.fs, lambda argv: "disabled").install(
                provision.guest_files("client", config()), enable=["dincharya-l2-agent.service"])

    def test_host_files_are_exactly_the_reviewed_units_and_role_identities(self):
        cfg = config()
        files = {f.path: f for f in provision.host_files(cfg)}
        units = plan.render_units(cfg.endpoint_pins())
        for name, text in units.items():
            self.assertEqual(files[f"/etc/systemd/system/{name}"].content, text)
        for role in ROLES:
            self.assertIn(f"dincharya-l2-{role}", files["/etc/sysusers.d/dincharya-l2-roles.conf"].content)


class EvidenceReader(unittest.TestCase):
    def test_role_and_socket_readback_must_be_read_only_and_separate(self):
        row = dict(provision.EVIDENCE_EXPECTED)
        sock = {"path": provision.EVIDENCE_SOCKET_DIR, "mode": 0o2775, "owner": "postgres", "group": "postgres"}
        self.assertTrue(provision.verify_evidence_readback(row, sock))
        for key, value in (("can_write", True), ("super", True), ("read_only", False), ("bypassrls", True)):
            with self.assertRaises(Refused, msg=key):
                provision.verify_evidence_readback(dict(row, **{key: value}), sock)
        with self.assertRaises(Refused):
            provision.verify_evidence_readback(row, dict(sock, mode=0o777))
        with self.assertRaises(Refused):
            provision.verify_evidence_readback(row, dict(sock, owner="root"))
        with self.assertRaises(Refused):
            provision.verify_evidence_readback(row, sock, {"login": provision.EVIDENCE_LOGIN})

    def test_install_files_grant_only_select_and_map_agent_user_not_worker(self):
        files = {f.path: f.content for f in provision.guest_files("app", config())}
        sql = files["/etc/dincharya-l2/evidence/readonly-role.sql"]
        self.assertIn("default_transaction_read_only = on", sql)
        self.assertNotRegex(sql, r"(?i)INSERT|UPDATE|DELETE|TRUNCATE|SUPERUSER\b(?<!NOSUPERUSER)|GRANT ALL")
        self.assertIn(f"l2evidence {provision.AGENT_USER} {provision.EVIDENCE_LOGIN}",
                      files["/etc/dincharya-l2/evidence/pg_ident.conf.fragment"])
        self.assertNotIn(provision.WORKER_USER, files["/etc/dincharya-l2/evidence/pg_ident.conf.fragment"])


class Storage(unittest.TestCase):
    """Reuse the owner-store fixture without inheriting (and re-running) its tests."""
    setUp = vmtests.OwnerStorage.setUp
    locked = vmtests.OwnerStorage.locked
    media = vmtests.OwnerStorage.media


class RunTreeAndRelay(Storage):
    def tree(self):
        runtime = os.open(self.path / "runtime", admission._DIR)
        self.addCleanup(os.close, runtime)
        ids = dict.fromkeys(ROLES, os.geteuid())
        gids = dict.fromkeys(ROLES, os.getegid())
        return runtime, ids, gids

    def test_provisioned_tree_has_root_owned_fixed_relay_slots_and_role_control(self):
        runtime, uids, gids = self.tree()
        report = provision.provision_run_tree(runtime, NONCE, uids=uids, gids=gids, owner=self.uid,
                                              chown=lambda *a: None)
        for role in ROLES:
            self.assertEqual(report[role]["slots"], [f"stream-{i}" for i in range(CONNECTOR_LIMIT)])
        from tools.uat.isolated.vm import connector
        slot_dir = self.path / "runtime" / NONCE / "app" / "relay"
        with connector.connector_slot(str(slot_dir), owner=self.uid):
            with connector.connector_slot(str(slot_dir), owner=self.uid):
                with self.assertRaises(ValueError):
                    with connector.connector_slot(str(slot_dir), owner=self.uid):
                        pass

    def test_tampered_relay_slot_inventory_or_mode_is_refused(self):
        runtime, uids, gids = self.tree()
        provision.provision_run_tree(runtime, NONCE, uids=uids, gids=gids, owner=self.uid, chown=lambda *a: None)
        relay = self.path / "runtime" / NONCE / "client" / "relay"
        (relay / "stream-2").touch(mode=0o644)
        with self.assertRaises(Refused):
            provision.verify_run_tree(runtime, NONCE, uids=uids, gids=gids, owner=self.uid)
        (relay / "stream-2").unlink()
        (relay / "stream-0").chmod(0o666)
        with self.assertRaises(Refused):
            provision.verify_run_tree(runtime, NONCE, uids=uids, gids=gids, owner=self.uid)

    def test_provisioned_tree_is_removable_by_run_media_cleanup(self):
        runtime, uids, gids = self.tree()
        provision.provision_run_tree(runtime, NONCE, uids=uids, gids=gids, owner=self.uid, chown=lambda *a: None)
        media = cleanup.RunMedia(runtime, NONCE, uid=self.uid)
        media.remove()
        self.assertEqual(media.residue(), [])


class VerifiedCleanup(Storage):
    def witnesses(self, **changes):
        rows = {role: {"role": role, "unit": self.ids[role][0], "invocation": self.ids[role][1],
                       "owned_pid_alive": False, "cgroup_procs": [], "connector_procs": []} for role in ROLES}
        for role, change in changes.items():
            rows[role].update(change)
        return rows

    def prepared(self, store):
        media = self.media()
        for role in ROLES:
            path = self.path / "runtime" / NONCE / role / "credential.raw"
            path.write_bytes(b"S" * 4096)
            path.chmod(0o440)
        recovery = cleanup.Recovery.begin(store, self.item)
        recovery.record_units(self.ids)
        return recovery, media

    def test_clean_record_is_per_role_and_closes_the_fence(self):
        with self.locked() as store:
            recovery, media = self.prepared(store)
            record = cleanup.cleanup_profile(recovery, media, run="main", readback=stopped(self.ids),
                                             process=self.witnesses(), evidence=lambda: True)    # TC03-A2: evidence is mandatory
            self.assertEqual(record["status"], "clean")
            self.assertTrue(record["recovery_closed"])
            for role in ROLES:
                self.assertEqual(record["roles"][role], {"unit_stopped": True, "qemu_exited": True, "connector_gone": True,
                                                         "credential_media": "zeroized-removed", "scratch": "removed"})
            cleanup.require_clear(store)

    def test_uncertain_process_or_connector_keeps_media_and_the_fence(self):
        for change in ({"client": {"owned_pid_alive": True}}, {"app": {"cgroup_procs": [7]}},
                       {"app": {"connector_procs": [9]}}, {"client": {"invocation": "1" * 32}}):
            with self.locked() as store:
                recovery, media = self.prepared(store)
                record = cleanup.cleanup_profile(recovery, media, run="main", readback=stopped(self.ids),
                                                 process=self.witnesses(**change))
                self.assertEqual(record["status"], "uncertain", change)
                self.assertTrue(all((self.path / "runtime" / NONCE / r / "credential.raw").exists() for r in ROLES))
                with self.assertRaises(Refused):
                    cleanup.require_clear(store)
            # reset between iterations
            import shutil
            shutil.rmtree(self.path / "runtime" / NONCE)
            for child in (self.path / "recovery").iterdir():
                child.unlink()

    def test_missing_witness_and_unstopped_unit_are_uncertain(self):
        with self.locked() as store:
            recovery, media = self.prepared(store)
            alive = stopped(self.ids)
            alive["app"]["populated"] = True
            record = cleanup.cleanup_profile(recovery, media, run="main", readback=alive, process={})
            self.assertEqual(record["status"], "uncertain")
            self.assertFalse(record["roles"]["app"]["unit_stopped"])
            self.assertEqual(len(record["reasons"]), 3)

    def test_credential_media_is_zeroized_before_unlink(self):
        media = self.media()
        path = self.path / "runtime" / NONCE / "app" / "credential.raw"
        path.write_bytes(b"S" * 8192)
        path.chmod(0o440)
        directory = os.open(path.parent, admission._DIR)
        try:
            cleanup.zeroize(directory, "credential.raw")
        finally:
            os.close(directory)
        self.assertEqual(path.read_bytes(), b"\0" * 8192)
        with self.assertRaises(FileNotFoundError):
            directory = os.open(path.parent, admission._DIR)
            try:
                cleanup.zeroize(directory, "missing")
            finally:
                os.close(directory)
        media.remove()
        self.assertEqual(media.zeroized, ["app"])

    def test_interrupted_run_residue_blocks_startup_until_owner_confirms(self):
        runtime = os.open(self.path / "runtime", admission._DIR)
        self.addCleanup(os.close, runtime)
        with self.locked() as store:
            self.assertEqual(sum(map(len, cleanup.startup_gate(store, runtime).values())), 0)
            media = self.media()
            with self.assertRaises(Refused):  # orphan media from a crash before any recovery record
                cleanup.startup_gate(store, runtime)
            recovery = cleanup.Recovery.begin(store, self.item)
            recovery.record_units(self.ids)
            found = cleanup.scan_residue(store, runtime)
            self.assertEqual(found["unresolved_recovery"], [NONCE])
            with self.assertRaises(Refused):
                cleanup.startup_gate(store, runtime)
            self.assertEqual(cleanup.owner_confirm_cleanup(store, runtime, NONCE, stopped(self.ids), {},
                                                           uid=self.uid)["status"], "uncertain")
            with self.assertRaises(Refused):
                cleanup.startup_gate(store, runtime)
            record = cleanup.owner_confirm_cleanup(store, runtime, NONCE, stopped(self.ids), self.witnesses(), uid=self.uid)
            # TC03-A2 T-09: an interrupted run has no live guest, so the owner path alone can never close the fence
            self.assertEqual(record["status"], "owner-confirmed-interrupted")
            with self.assertRaises(Refused):
                cleanup.startup_gate(store, runtime)
            record = cleanup.owner_confirm_cleanup(store, runtime, NONCE, stopped(self.ids), self.witnesses(), uid=self.uid,
                                                   evidence=lambda: True)
            self.assertEqual(record["status"], "clean")
            self.assertEqual(sum(map(len, cleanup.startup_gate(store, runtime).values())), 0)
            os.mkdir("junk", dir_fd=runtime)
            self.addCleanup(os.rmdir, "junk", dir_fd=runtime)
            with self.assertRaises(Refused):
                cleanup.startup_gate(store, runtime)


class ChannelAndFactory(unittest.TestCase):
    def test_guest_port_factory_binds_run_nonce_validator_and_role_uids(self):
        item = admitted()
        port = provision.make_guest_port(item, channel_key(), {"app": 1001, "client": 1002}, deadline=100.0,
                                         dial=lambda *a: None)
        self.assertIs(type(port), channel.GuestPort)
        with self.assertRaises(Refused):
            provision.make_guest_port(item, channel_key(), {"app": 1001, "client": 1001}, deadline=100.0)

    def test_request_validator_result_must_be_none_not_merely_truthy(self):
        class Lax:
            def validate_request(self, role, command, args):
                return True

            def validate_result(self, role, command, result):
                return result

        port = channel.GuestPort(nonce=NONCE, key=channel_key(), dial=lambda *a: self.fail("dialed"),
                                 validator=Lax(), deadline=100.0, monotonic=lambda: 1.0)
        with self.assertRaises(Refused):
            port.call("app", "status", {}, 50.0)

    def test_guest_serve_loop_authenticates_and_fences_on_replay(self):
        key = channel_key()
        frames = channel.Frames(channel.role_key(key, NONCE, "app"), NONCE, "app")

        class Handler:
            def handle(self, command, args, *, timeout):
                return {"wall": 1.0, "mono": 2.0}

        first = frames.encode("request", 1, "clock", {"args": {}, "timeout_s": 5})
        replay = frames.encode("request", 1, "clock", {"args": {}, "timeout_s": 5})
        sink = io.BytesIO()
        handled = guest_main.serve("app", NONCE, key, Handler(), io.BytesIO(first + replay), sink)
        self.assertEqual(handled, 1)
        self.assertEqual(sink.getvalue().count(b"\n"), 1)
        self.assertEqual(guest_main.main([]), 64)


def channel_key():
    return bytes(range(32))


if __name__ == "__main__":
    unittest.main()
