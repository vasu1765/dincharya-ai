"""TC03-A1 T-05: the live worker invocation, staged token binding, socket-only PostgreSQL and the forwarder TLS trust.

Offline. The TLS tests perform real handshakes on loopback with a synthetic certificate generated in the test (openssl CLI,
only if present); they skip, with the reason, only when the sandbox genuinely refuses socket creation (EPERM/EACCES).
No Telegram, no credential, no PostgreSQL server, no VM.
"""

import ast
import errno
import importlib
from pathlib import Path
import shutil
import socket
import ssl
import tempfile
import threading
import unittest
from unittest.mock import patch

from tools.uat.isolated.vm import botapi_forwarder as fwd
from tools.uat.isolated.vm import custody, guest_adapters, provision
from tests.test_uat_l2r_provisioning import config as identity_config

REPO = Path(__file__).resolve().parents[1]
REVISION = "0123456789abcdef0123456789abcdef01234567"


def require_sockets(test):
    try:
        socket.socket(socket.AF_INET, socket.SOCK_STREAM).close()
        socket.socket(socket.AF_UNIX, socket.SOCK_STREAM).close()
    except OSError as exc:
        if exc.errno in (errno.EPERM, errno.EACCES):
            test.skipTest(f"sandbox refuses socket creation ({errno.errorcode[exc.errno]})")
        raise


def product(name):
    return (REPO / "dincharya" / f"{name}.py").read_text()


class WorkerInvocation(unittest.TestCase):
    def module(self):
        argv = guest_adapters.WORKER_ARGV
        return argv[argv.index("-m") + 1]

    def test_worker_entry_is_the_live_telegram_client_not_the_recorded_replay(self):
        module = self.module()
        self.assertNotEqual(module, "dincharya.personal_service")
        source = product(module.split(".")[1])
        self.assertIn("https://api.telegram.org/bot", source)          # a real Bot API client
        self.assertNotIn("fixture.invalid", source)
        self.assertEqual(module, guest_adapters.WORKER_MARKER)

    def test_complete_argv_is_accepted_by_the_products_own_parser(self):
        daily = importlib.import_module("dincharya.daily_live")
        argv = guest_adapters.worker_argv(REVISION, "guest-host")
        self.assertEqual(argv[:6], ("/usr/bin/python3", "-I", "-B", "-m", "dincharya.daily_live", "--authorized-root"))
        seen = {}
        with patch.object(daily, "run", side_effect=lambda root, revision, host, **k: seen.update(
                root=root, revision=revision, host=host)):
            daily.main(list(argv[argv.index("--authorized-root"):]))
        self.assertEqual(seen, {"root": Path(guest_adapters.WORKER_ROOT), "revision": REVISION, "host": "guest-host"})

    def test_incomplete_or_foreign_invocations_are_refused(self):
        for revision, host in (("abc", "h"), (REVISION, ""), (REVISION, "a b"), (REVISION.upper(), "h")):
            with self.assertRaises(Exception):
                guest_adapters.worker_argv(revision, host)

    def test_unit_dropin_carries_exactly_the_reviewed_exec_and_token_binding(self):
        files = provision.guest_files("app", identity_config(), REVISION)
        text = next(f.content for f in files if f.path.endswith("10-l2-boundary.conf"))
        unit = provision.parse_unit(text)
        self.assertIn("\nExecStart=\nExecStart=/usr/bin/python3 ", text)           # reset, then exactly one command
        self.assertEqual(unit["ExecStart"].strip().split(), list(guest_adapters.worker_argv(REVISION, "%H")))
        self.assertEqual(unit["BindReadOnlyPaths"], f"{provision.STAGE_DIR}/{provision.WORKER_STAGED_FIELD}:{guest_adapters.WORKER_ROOT}/bot.key")
        # the product reads the token from `<root>/bot.key`; the staged field is `bot-token`
        self.assertIn('(root/"bot.key").read_text()', product("daily_live"))
        self.assertEqual([name for name, _ in custody.FIELDS["app"]], [provision.WORKER_STAGED_FIELD])
        base = next(f.content for f in provision.guest_files("app", identity_config())
                    if f.path.endswith("10-l2-boundary.conf"))
        self.assertNotIn("ExecStart", base)                                    # unchanged without a pinned revision

    def test_client_role_has_no_worker_files(self):
        self.assertFalse([f for f in provision.guest_files("client", identity_config(), REVISION) if "worker" in f.path])


class SocketOnlyPostgres(unittest.TestCase):
    CONFIG = guest_adapters.AppConfig("dincharya_l2_evidence_ro", "/var/run/postgresql", "dincharya_personal_candidate",
                                      "api.telegram.org") if hasattr(guest_adapters, "AppConfig") else None

    def test_guest_adapter_dsns_select_the_unix_socket_directory_only(self):
        config = self.CONFIG
        argv = guest_adapters.psql_argv(config)
        self.assertEqual(argv[argv.index("--host") + 1], "/var/run/postgresql")
        self.assertNotIn("--port", argv)
        self.assertNotIn("--hostaddr", " ".join(argv))
        captured = {}
        fake = type("P", (), {"connect": staticmethod(lambda **kw: captured.update(kw))})
        with patch.dict("sys.modules", {"psycopg": fake}):
            guest_adapters.psycopg_worker_connector(config)()
        self.assertTrue(captured["host"].startswith("/"))
        for forbidden in ("port", "hostaddr", "password", "sslmode", "service"):
            self.assertNotIn(forbidden, captured)
        env = guest_adapters.psql_env()
        self.assertFalse([k for k in env if k.startswith("PGHOST") or k in ("PGPORT", "PGPASSWORD")])

    def test_provisioned_postgres_is_local_peer_only_and_the_worker_has_no_name_for_a_tcp_host(self):
        files = {f.path: f.content for f in provision.guest_files("app", identity_config())}
        hba = files["/etc/dincharya-l2/evidence/pg_hba.conf.fragment"]
        self.assertTrue(all(line.split()[0] == "local" for line in hba.splitlines() if line.strip()))
        self.assertEqual(files["/etc/hosts"].split()[:2], ["127.0.0.1", "localhost"])
        self.assertNotIn(" db", files["/etc/hosts"].replace("\n", " "))

    def test_known_product_blocker_the_live_worker_hardcodes_a_tcp_host_and_password_files(self):
        """PRODUCT-CHANGE-REQUIRED (not modified here): `daily_live.run` connects with host='db' and a password file.
        This pins the fact; when the product changes, this test fails and the socket-only contract must be re-reviewed."""
        tree = ast.parse(product("daily_live"))
        hosts, secrets_read = [], []
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "dict":
                for keyword in node.keywords:
                    if keyword.arg == "host" and isinstance(keyword.value, ast.Constant):
                        hosts.append(keyword.value.value)
            if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant) and node.slice.value == "pass" + "word":
                secrets_read.append(node.slice.value)
        self.assertEqual(hosts, ["db"])
        self.assertTrue(secrets_read)


def synthetic_identity(directory, name):
    """A real self-signed certificate for api.telegram.org from the forwarder's own generator, in `directory/name`."""
    if shutil.which("openssl") is None or not Path(fwd.openssl_argv("k", "c")[0]).exists():
        raise unittest.SkipTest("openssl CLI not present")
    fwd.generate_identity(directory, ca_name=name)
    return fwd.server_context(directory, ca_name=name), str(Path(directory, name))


def worker_context(ca_file):
    """A client configured as the worker unit's trust is intended: verify against exactly one certificate file."""
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_verify_locations(cafile=ca_file)
    return ctx


class Endpoint:
    def __init__(self, context):
        self.listener = socket.socket()
        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen(4)
        self.context, self.errors = context, []
        self.thread = threading.Thread(target=self.loop, daemon=True)
        self.thread.start()

    @property
    def address(self):
        return self.listener.getsockname()

    def loop(self):
        while True:
            try:
                raw, _ = self.listener.accept()
            except OSError:
                return
            try:
                tls = self.context.wrap_socket(raw, server_side=True)
                tls.sendall(b"hello")
                tls.close()
            except (OSError, ssl.SSLError) as exc:
                self.errors.append(type(exc).__name__)
                raw.close()

    def close(self):
        self.listener.close()


class ForwarderTls(unittest.TestCase):
    def setUp(self):
        require_sockets(self)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def endpoint(self, name):
        directory = Path(self.tmp.name, name)
        directory.mkdir()
        context, cert = synthetic_identity(str(directory), "ca.pem")
        endpoint = Endpoint(context)
        self.addCleanup(endpoint.close)
        return endpoint, cert

    def handshake(self, endpoint, ctx, hostname="api.telegram.org"):
        with socket.create_connection(endpoint.address, timeout=5) as raw, ctx.wrap_socket(raw, server_hostname=hostname) as tls:
            return tls.recv(5)

    def test_worker_side_trusts_exactly_the_forwarders_per_boot_certificate(self):
        endpoint, cert = self.endpoint("forwarder")
        self.assertEqual(self.handshake(endpoint, worker_context(cert)), b"hello")
        other, other_cert = self.endpoint("other-boot")                     # a different boot's certificate
        with self.assertRaises(ssl.SSLCertVerificationError):
            self.handshake(endpoint, worker_context(other_cert))
        with self.assertRaises(ssl.SSLCertVerificationError):
            self.handshake(endpoint, worker_context(cert), hostname="example.org")

    def test_the_public_certificate_alone_is_published_and_the_key_is_unlinked(self):
        directory = Path(self.tmp.name, "gen")
        directory.mkdir()
        _, cert = synthetic_identity(str(directory), "ca.pem")
        self.assertEqual(sorted(p.name for p in directory.iterdir()), ["ca.pem"])
        self.assertNotIn("PRIVATE KEY", Path(cert).read_text())
        self.assertEqual(Path(cert).stat().st_mode & 0o777, 0o644)

    def test_forwarder_upstream_dials_only_the_pin_and_verifies_api_telegram_org(self):
        good, good_cert = self.endpoint("upstream-good")
        wrong, _ = self.endpoint("upstream-wrong")
        dialed = []

        def connect(address, timeout):
            dialed.append(address)
            return socket.create_connection(good.address, timeout=timeout)

        open_upstream = fwd.upstream_opener("10.0.2.100", worker_context(good_cert), connect=connect)
        with open_upstream() as tls:
            self.assertEqual(tls.recv(5), b"hello")
            self.assertEqual(tls.server_hostname, "api.telegram.org")
        self.assertEqual(dialed, [("10.0.2.100", 443)])
        untrusted = fwd.upstream_opener("10.0.2.100", worker_context(good_cert),
                                        connect=lambda a, timeout: socket.create_connection(wrong.address, timeout=timeout))
        with self.assertRaises(ssl.SSLCertVerificationError):
            untrusted()

    def test_forwarder_server_context_accepts_tls12_minimum_and_loads_no_other_trust(self):
        directory = Path(self.tmp.name, "ctx")
        directory.mkdir()
        context, _ = synthetic_identity(str(directory), "ca.pem")
        self.assertGreaterEqual(context.minimum_version, ssl.TLSVersion.TLSv1_2)
        self.assertEqual(context.verify_mode, ssl.CERT_NONE)                # no client certificate is requested of the worker


class ProductPinnedTrust(unittest.TestCase):
    def test_product_context_ignores_the_environment_so_ssl_cert_file_cannot_make_it_trust_the_forwarder(self):
        """Review counterexample T-05: `telegram_tls()` loads only certifi's cacert.pem from the wheel RECORD (`cadata=`)
        and `daily_live` passes it as `verify=` with `trust_env=False`; `SSL_CERT_FILE` is therefore inert."""
        runtime = product("attended_runtime")
        body = runtime[runtime.index("def telegram_tls"):runtime.index("def verify_wheel")]
        self.assertIn("load_verify_locations(cadata=", body)
        self.assertNotIn("environ", body)
        self.assertNotIn("SSL_CERT", body)
        live = product("daily_live")
        self.assertIn("trust_env=False", live)
        self.assertIn("telegram_transport(tls,", live)
        self.assertIn("verify=tls", product("attended_operator"))

    def test_equivalent_pinned_context_rejects_a_per_boot_forwarder_certificate(self):
        require_sockets(self)
        import certifi
        directory = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, directory, True)
        context, cert = synthetic_identity(directory, "ca.pem")
        pinned = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)           # exactly what telegram_tls builds from the image's bundle
        pinned.minimum_version = ssl.TLSVersion.TLSv1_2
        pinned.load_verify_locations(cadata=Path(certifi.where()).read_text("ascii"))
        endpoint = Endpoint(context)
        self.addCleanup(endpoint.close)
        with self.assertRaises(ssl.SSLCertVerificationError):
            with socket.create_connection(endpoint.address, timeout=5) as raw:
                pinned.wrap_socket(raw, server_hostname="api.telegram.org")


if __name__ == "__main__":
    unittest.main()
