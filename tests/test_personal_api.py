"""The owner's command for the app's service, with a recorded Docker: what it builds, mounts, keeps and refuses."""
import contextlib
import io
import json
import os
from pathlib import Path
import runpy
import tempfile
import types
import unittest
from hashlib import sha256
from unittest import mock

from dincharya.api import reader

REPO = Path(__file__).resolve().parents[1]
M = runpy.run_path(str(REPO / "scripts/personal-api.py"), run_name="personal_api_test")
G = M["main"].__globals__
COMPOSE = (REPO / "ops/api-compose.yaml").read_text()


class Service(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.state = self.home / ".local/state/dincharya-personal"
        self.root = self.state / "operator"
        self.root.mkdir(parents=True)
        for name in ("de440s.bsp", M["WHEEL"]):
            (self.root / name).touch()
        source, settings = self.home / "source", self.home / "compose.env"
        source.mkdir()
        settings.write_text(f"OPERATOR_ROOT={self.root}\nREVIEWED_SOURCE={source}\n")
        self.it = types.SimpleNamespace(release=REPO, root=self.root, db="db-1", publish=mock.Mock(), db_up=lambda: True,
                                        config=dict(env_file=str(settings), revision="a" * 40))
        self.calls, self.images, self.running = [], True, "c1"
        patches = [mock.patch.dict(os.environ, HOME=str(self.home)), mock.patch.dict(G, docker=self.docker, answers=lambda port: True)]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.folder = self.state / "api"

    def docker(self, *command, what, seconds=60, quiet=False, **options):
        self.calls.append((command, options))
        if command[:2] == ("image", "ls"):
            return "i1" if self.images else ""
        return self.running if command[0] == "ps" else "ok"

    def run_it(self, *argv):
        """(exit text or None, what was printed)."""
        out, personal = io.StringIO(), G["Personal"]
        with contextlib.redirect_stdout(out), mock.patch.object(personal, "installation", lambda _self: self.it):
            try:
                M["main"](list(argv))
            except SystemExit as exc:
                return str(exc.code), out.getvalue()
        return None, out.getvalue()

    def first(self, *words):
        return next(call for call in self.calls if call[0][:len(words)] == words)

    def test_setup_builds_once_and_keeps_only_a_digest_of_the_token(self):
        self.images = False
        failed, said = self.run_it("setup")
        self.assertIsNone(failed)
        self.assertIn("--require-hashes", self.first("build")[1]["input"])
        token = said.strip().splitlines()[-1]
        self.assertEqual((self.folder / "token.sha256").read_text(), sha256(token.encode()).hexdigest())
        key = (self.folder / "db.key").read_text()
        command, options = self.first("exec")
        self.assertIn(key, options["input"])
        self.assertNotIn(key, str([c for c, _ in self.calls]) + said)           # not in a process list, not on the screen
        self.assertEqual(command[2], "db-1")
        self.assertEqual({p.name: p.stat().st_mode & 0o777 for p in self.folder.iterdir()}, {"db.key": 0o600, "token.sha256": 0o600})
        self.assertEqual(self.folder.stat().st_mode & 0o777, 0o700)
        self.images, self.calls = True, []
        self.assertNotIn("Token", self.run_it("setup")[1])                      # again: the phone keeps its token
        self.assertEqual((self.folder / "token.sha256").read_text(), sha256(token.encode()).hexdigest())
        self.assertNotIn("build", [c[0] for c, _ in self.calls])

    def test_a_new_token_replaces_the_former_one(self):
        self.assertIn("setup first", self.run_it("token")[0])
        self.run_it("setup")
        before = (self.folder / "token.sha256").read_text()
        self.run_it("token")
        self.assertNotEqual((self.folder / "token.sha256").read_text(), before)

    def test_start_and_stop_are_the_owners_choice_and_auto_keeps_it(self):
        self.run_it("setup")
        self.calls = []
        self.assertEqual(self.run_it("start", "--auto"), (None, ""))            # not switched on: nothing at all
        self.assertEqual(self.calls, [])
        self.assertIsNone(self.run_it("start")[0])
        self.it.publish.assert_called_once()
        values = self.first("compose")[1]["env"]
        self.assertEqual((values["API_SOURCE"], values["API_STATE"], values["API_NETWORK"], values["API_RELEASE"], values["API_PORT"]),
                         (str(self.home / "source"), str(self.folder), "dincharya-personal_private", "a" * 12, "8787"))
        self.assertNotIn(str(self.root), [v for k, v in values.items() if k.startswith("API_")])    # the bot's token is there
        self.assertIsNone(self.run_it("stop", "--auto")[0])
        self.assertTrue((self.folder / "enabled").exists())
        self.assertIsNone(self.run_it("start", "--auto")[0])
        self.assertIsNone(self.run_it("stop")[0])
        self.assertFalse((self.folder / "enabled").exists())

    def test_stop_without_a_container_asks_docker_nothing_more(self):
        self.running = ""
        self.run_it("stop")
        self.assertEqual([c[0] for c, _ in self.calls], ["ps"])

    def test_what_is_missing_is_named_and_nothing_starts(self):
        self.assertIn("setup first", self.run_it("start")[0])
        self.run_it("setup")
        self.images = False
        self.assertIn("image for this release is missing", self.run_it("start")[0])
        self.images = True
        (self.root / "de440s.bsp").unlink()
        self.assertIn("API_KERNEL", self.run_it("start")[0])
        self.assertFalse((self.folder / "enabled").exists())
        self.it.db_up = lambda: False
        self.assertIn("database is not running", self.run_it("setup")[0])

    def test_nothing_starts_beside_an_upgrade_or_a_renewal(self):
        self.run_it("setup")
        operate = runpy.run_path(str(REPO / "scripts/personal-operate.py"), run_name="lock")
        lock = operate["take_lock"](0)
        self.addCleanup(lock.close)
        self.assertIn("upgrade, renewal", self.run_it("start")[0])
        (self.state / "operation-status.json").write_text(json.dumps(dict(state="running")))
        self.assertIsNone(self.run_it("start")[0])                              # the running bot holds the same lock

    def test_a_failure_says_why_but_never_shows_the_key(self):
        refused = M["subprocess"].CalledProcessError(1, ["docker"], stderr="Creating\nport is already allocated\n")
        with mock.patch.object(M["subprocess"], "run", side_effect=refused):
            with self.assertRaisesRegex(M["Problem"], r"^Starting failed \(port is already allocated\)$"):
                M["docker"]("compose", what="Starting")
            with self.assertRaisesRegex(M["Problem"], r"failed \(CalledProcessError\)$"), mock.patch.dict(G, docker=M["docker"]):
                M["database_key"]("db-1", self.home)
        self.assertFalse((self.home / "db.key").exists())
        with mock.patch.dict(G, docker=M["docker"]), mock.patch.object(M["subprocess"], "run",
                                                                       side_effect=OSError("secret")):
            self.assertEqual(self.run_it("stop")[0], "The service for the app, stop: Looking for the service failed (OSError).")
        with mock.patch.dict(G, down=mock.Mock(side_effect=ValueError("secret"))):
            self.assertNotIn("secret", self.run_it("stop")[0])

    def test_pairing_changes_the_token_only_when_the_address_answers(self):
        address, asked = "https://home-one.invented.ts.net", []
        self.assertIn("setup first", self.run_it("pair", address)[0])
        self.run_it("setup")
        before = (self.folder / "token.sha256").read_text()
        for wrong in ("", "http://home-one.invented.ts.net", "https://x", address + "/v1", "https://a@b.example", address + "?x=1"):
            self.assertIn("give the address", self.run_it("pair", wrong)[0])
        answer = {"now": False}
        with mock.patch.dict(G, reached=lambda to: asked.append(to) or answer["now"]):
            self.assertIn("nothing was changed", self.run_it("pair", address)[0])
            self.assertEqual((self.folder / "token.sha256").read_text(), before)
            self.assertFalse((self.folder / "address").exists())
            answer["now"] = True
            with mock.patch.dict(G, show=mock.Mock()) as patched:
                self.assertEqual(self.run_it("pair", address + "/"), (None, ""))
                self.assertIsNone(self.run_it("pair")[0])                       # the address is remembered
                calls = patched["show"].call_args_list
            self.assertEqual([call.args[0] for call in calls], [address] * 2)
            self.assertEqual((self.folder / "token.sha256").read_text(), sha256(calls[-1].args[1].encode()).hexdigest())
            said = self.run_it("pair")[1]
        self.assertEqual(asked, [address] * 4)
        self.assertIn("\u2588", said)
        self.assertNotIn("token=", said)
        self.assertEqual((self.folder / "address").stat().st_mode & 0o777, 0o600)

    def test_the_development_service_refuses_a_real_database(self):
        for name in ("dincharya-personal-db-1", "dincharya-ai-postgres-1", "other"):
            self.assertIn("only a disposable test database", self.run_it("dev", name)[0])
        self.assertEqual(self.calls, [])
        self.assertIn("usage", self.run_it("dev", "dincharya-l2test-1", "x")[0])

    def test_the_development_service_cleans_up_also_after_a_fault(self):
        seen = {}
        with self.assertRaises(KeyError), M["development"]("dincharya-l2test-1", assets=self.assets()) as service:
            seen.update(service)
            values = self.first("compose", "-p", "dincharya-api-test-8788", "-f")[1]["env"]
            folder = Path(values["API_STATE"])
            self.assertEqual((folder / "token.sha256").read_text(), sha256(service["token"].encode()).hexdigest())
            self.calls = []
            raise KeyError
        self.assertTrue(seen["release"].startswith("test-"))
        self.assertFalse(folder.exists())
        self.assertEqual([c[:2] for c, _ in self.calls], [("ps", "-aq"), ("compose", "-p"), ("network", "disconnect"), ("network", "rm")])

    def assets(self):
        folder = self.home / "assets"
        (folder / "wheels").mkdir(parents=True)
        (folder / "de440s.bsp").touch()
        (folder / "wheels" / M["WHEEL"]).touch()
        return folder

    def test_the_container_is_reachable_from_this_laptop_only_and_cannot_write(self):
        self.assertIn('ports: ["127.0.0.1:${API_PORT:-8787}:8787"]', COMPOSE)
        mounts = [line.strip() for line in COMPOSE.splitlines() if line.strip().startswith("- ${")]
        self.assertEqual(len(mounts), 4)
        self.assertTrue(all(line.endswith(":ro") for line in mounts))
        targets = [line.removesuffix(":ro").rsplit(":", 1)[1] for line in mounts]
        self.assertEqual(targets, ["/repo", str(reader.FOLDER), str(reader.ASTRO / "de440s.bsp"), str(reader.ASTRO / M["WHEEL"])])
        for setting in ("read_only: true", "cap_drop: [ALL]", "--no-access-log", '"--workers", "1"', "pull_policy: never", 'restart: "no"'):
            self.assertIn(setting, COMPOSE)

    def test_every_package_is_pinned_with_a_hash(self):
        lines = [line for line in (REPO / "ops/api-requirements.txt").read_text().splitlines() if not line.startswith("#")]
        self.assertEqual(len(lines) % 2, 0)
        for package, digest in zip(lines[::2], lines[1::2]):
            self.assertRegex(package, r"^[a-z0-9-]+==[0-9.]+ \\$")
            self.assertRegex(digest, r"^    --hash=sha256:[0-9a-f]{64}$")


if __name__ == "__main__":
    unittest.main()
