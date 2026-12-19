"""TC03-A1 T-01 (generated executable wrappers) and T-02 (SubprocessRunner lifecycle).

Everything runs real, harmless local processes: the generated wrappers are written with mode 0755 and executed through the
kernel shebang; the real SubprocessRunner drives /bin/true, /bin/cat, a Python child that emits more than 1 MiB and a sleeper.
No network, QEMU, systemd, PostgreSQL or credential is used.
"""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from tools.uat.isolated.vm import provision, supervisor

PYTHON3 = "/usr/bin/python3"

ENTRY = '''\
import argparse, http.client, json, os, ssl, sys
STDLIB_OK = all(m.__file__ and not m.__file__.startswith(SRC) for m in (argparse, json, ssl, http.client))
def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    print(json.dumps({"argv": argv, "isolated": sys.flags.isolated, "bytecode": sys.dont_write_bytecode,
                      "json_file": json.__file__, "stdlib_ok": STDLIB_OK, "name": __name__,
                      "src_index": sys.path.index(SRC), "stdlib_index": sys.path.index(os.path.dirname(os.__file__))}))
    return 0
if __name__ == "__main__":
    raise SystemExit(main())
'''


def run_wrapper(path, *args):
    return subprocess.run([str(path), *args], capture_output=True, text=True, env={}, cwd="/", timeout=30)


@unittest.skipUnless(os.path.exists(PYTHON3), "needs /usr/bin/python3 (the reviewed interpreter path)")
class GeneratedWrappersExecuteThroughTheKernel(unittest.TestCase):
    def fixture(self, package):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        src = Path(tmp.name).resolve() / "source"
        target = src.joinpath(*package)
        target.mkdir(parents=True)
        for directory in [src, *[src.joinpath(*package[:i + 1]) for i in range(len(package))]]:
            (directory / "__init__.py").write_text("")
        (src / "json.py").write_text("raise RuntimeError('source root shadowed the standard library')\n")
        return tmp, src, target

    def write(self, directory, name, text):
        path = Path(directory) / name
        path.write_text(text)
        path.chmod(0o755)
        return path

    def entry(self, src):
        return f"SRC = {str(src)!r}\n" + ENTRY

    def check(self, result, src, args):
        self.assertEqual(result.returncode, 0, result.stderr)
        facts = json.loads(result.stdout)
        self.assertEqual(facts["argv"], list(args))
        self.assertEqual(facts["isolated"], 1)
        self.assertTrue(facts["bytecode"])
        self.assertTrue(facts["stdlib_ok"])
        self.assertFalse(facts["json_file"].startswith(str(src)))
        self.assertGreater(facts["src_index"], facts["stdlib_index"])
        return facts

    def test_host_launcher_runs_through_the_shebang_with_stdlib_intact(self):
        tmp, src, target = self.fixture(("hostpkg",))
        (target / "entry.py").write_text(self.entry(src))
        wrapper = self.write(tmp.name, "vmhost", provision.host_launcher("hostpkg.entry", str(src)))
        args = ("--role", "app", "--run", "x y", "-I")
        facts = self.check(run_wrapper(wrapper, *args), src, args)
        self.assertEqual(facts["name"], "__main__")

    def test_shebang_is_a_single_interpreter_argument(self):
        texts = [provision.host_launcher("a.b", "/opt/x"), provision._launcher(), provision._launcher_for("guest_guard")]
        for text in texts:
            line = text.split("\n", 1)[0]
            self.assertTrue(line.startswith("#!/usr/bin/python3"), line)
            self.assertLessEqual(len(line[2:].split(" ")), 2, f"more than one shebang argument: {line!r}")

    def test_guest_launchers_run_through_the_shebang(self):
        tmp, src, target = self.fixture(("tools", "uat", "isolated", "vm"))
        for module in ("guest_main", "guest_guard", "botapi_forwarder"):
            (target / f"{module}.py").write_text(self.entry(src))
        with patch.object(provision, "GUEST_INPUT", str(src)):
            wrappers = {"l2r-agent": provision._launcher(), "l2r-guard": provision._launcher_for("guest_guard"),
                        "l2r-botapi": provision._launcher_for("botapi_forwarder")}
        for name, text in wrappers.items():
            wrapper = self.write(tmp.name, name, text)
            self.check(run_wrapper(wrapper, "serve", "--role", "app"), src, ("serve", "--role", "app"))

    def test_the_source_root_never_precedes_the_standard_library(self):
        tmp, src, target = self.fixture(("hostpkg",))
        (target / "entry.py").write_text(self.entry(src))
        wrapper = self.write(tmp.name, "vmhost", provision.host_launcher("hostpkg.entry", str(src)))
        self.assertTrue(json.loads(run_wrapper(wrapper).stdout)["stdlib_ok"])

    def test_wrapper_refuses_to_run_without_isolated_mode(self):
        tmp, src, target = self.fixture(("hostpkg",))
        (target / "entry.py").write_text(self.entry(src))
        text = provision.host_launcher("hostpkg.entry", str(src))
        body = text.split("\n", 1)[1]
        wrapper = self.write(tmp.name, "plain", "#!/usr/bin/python3\n" + body)
        result = run_wrapper(wrapper)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")


ENV = {"PATH": "/usr/bin:/bin"}
BIG = [PYTHON3, "-c", "import sys; sys.stdout.write('x' * (2 * 1024 * 1024))"]


class SubprocessRunnerLifecycle(unittest.TestCase):
    def setUp(self):
        self.runner = supervisor.SubprocessRunner()

    def test_true_completes_with_empty_output(self):
        done = self.runner.run(["/bin/true"], timeout=10, env=ENV)
        self.assertEqual((done.returncode, done.stdout), (0, ""))

    def test_nonzero_exit_is_reported(self):
        self.assertEqual(self.runner.run(["/bin/false"], timeout=10, env=ENV).returncode, 1)

    def test_stdin_is_closed_so_cat_ends(self):
        done = self.runner.run(["/bin/cat"], timeout=10, env=ENV)
        self.assertEqual((done.returncode, done.stdout), (0, ""))

    def test_hold_keeps_stdin_open_then_closes_it(self):
        start = time.monotonic()
        done = self.runner.run(["/bin/cat"], timeout=10, env=ENV, hold=0.5)
        elapsed = time.monotonic() - start
        self.assertEqual(done.returncode, 0)
        self.assertTrue(0.45 <= elapsed < 5, elapsed)

    def test_large_output_does_not_deadlock_even_while_stdin_is_held(self):
        exact = [PYTHON3, "-c", "import sys; sys.stdout.write('x' * (1024 * 1024))"]
        for hold in (0.0, 0.5):
            start = time.monotonic()
            done = self.runner.run(exact, timeout=20, env=ENV, hold=hold)
            self.assertEqual((done.returncode, len(done.stdout)), (0, 1024 * 1024))
            over = self.runner.run(BIG, timeout=20, env=ENV, hold=hold)
            self.assertGreater(len(over.stdout), supervisor.OUTPUT_LIMIT)       # the caller's bound then refuses it
            self.assertLess(time.monotonic() - start, 15)

    def test_output_is_bounded_in_memory_and_the_child_is_stopped(self):
        endless = [PYTHON3, "-c", "import sys\nwhile True: sys.stdout.write('x' * 65536); sys.stdout.flush()"]
        start = time.monotonic()
        done = self.runner.run(endless, timeout=20, env=ENV)
        self.assertLess(time.monotonic() - start, 15)
        self.assertGreater(len(done.stdout), supervisor.OUTPUT_LIMIT)
        self.assertLess(len(done.stdout), 8 * supervisor.OUTPUT_LIMIT)

    def test_timeout_kills_reaps_and_raises(self):
        marker = f"tc03a1-{os.getpid()}-{time.monotonic_ns()}"
        child = [PYTHON3, "-c", "import time; time.sleep(60)", marker]
        start = time.monotonic()
        with self.assertRaises(Exception):
            self.runner.run(child, timeout=1, env=ENV)
        self.assertLess(time.monotonic() - start, 10)
        self.assertEqual(subprocess.run(["pgrep", "-f", marker], capture_output=True).returncode, 1)

    def test_timeout_also_stops_grandchildren(self):
        marker = f"tc03a1g-{os.getpid()}-{time.monotonic_ns()}"
        child = ["/bin/sh", "-c", f'{PYTHON3} -c "import time; time.sleep(60)" {marker} & wait']
        with self.assertRaises(Exception):
            self.runner.run(child, timeout=1, env=ENV)
        time.sleep(0.2)
        self.assertEqual(subprocess.run(["pgrep", "-f", marker], capture_output=True).returncode, 1)

    def test_total_deadline_includes_the_hold(self):
        start = time.monotonic()
        with self.assertRaises(Exception):
            self.runner.run(["/bin/cat"], timeout=1, env=ENV, hold=5)
        self.assertLess(time.monotonic() - start, 3)

    def test_environment_is_exactly_the_given_one(self):
        done = self.runner.run(["/usr/bin/env"], timeout=10, env={"PATH": "/usr/bin:/bin", "A": "1"})
        self.assertEqual(sorted(done.stdout.split()), ["A=1", "PATH=/usr/bin:/bin"])

    def test_undecodable_output_is_replaced_not_raised(self):
        done = self.runner.run([PYTHON3, "-c", "import sys; sys.stdout.buffer.write(b'\\xff\\xfeok')"], timeout=10, env=ENV)
        self.assertTrue(done.stdout.endswith("ok"))

    def test_exec_wrapper_uses_the_real_runner_and_bounds_output(self):
        self.assertEqual(supervisor._exec(self.runner, ["/bin/true"], timeout=5), "")
        with self.assertRaises(supervisor.Refused):
            supervisor._exec(self.runner, BIG, timeout=20)


if __name__ == "__main__":
    unittest.main()
