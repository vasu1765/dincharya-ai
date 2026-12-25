"""BL-16: scripts/daily-restore.sh restores a current-schema archive (offline; stub docker/openssl/findmnt).

The real script runs end to end against stubs that record every SQL statement. It must create every role the reviewed
release restore creates (restore-rem01-rollback.py ROLES) and, for an archive that carries the e0034 validator, fence
only through the validated wrapper bound to the archive digest and one recovery operation. The disposable native
check is the L3 rehearsal case L3-DAILY-RESTORE.
"""
import ast
import hashlib
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/daily-restore.sh"
EXPECTED_ROLES = (
    "personal_backup", "personal_cutover_executor", "personal_cutover_reviewer", "personal_executor",
    "personal_gateway", "personal_journal_attestor", "personal_journal_runtime", "personal_lunar_publisher",
    "personal_lunar_reviewer", "personal_observer", "personal_operator", "personal_worker",
)
OPERATION = "0b9f6a52-3c1d-4e8f-9a7b-2c4d6e8f0a1b"
IMAGE = "sha256:ff87138949ad9a46f32ff23bd6852b52ce024a13dffe9b4087be98292cdd3b4f"

DOCKER = r'''#!/usr/bin/env python3
import json, os, sys
log = os.environ["FAKE_LOG"]
args = sys.argv[1:]
if args[0] == "inspect":
    print(json.dumps([{"Image": "%s", "Config": {"Labels": {"org.dincharya.restore": "daily-isolated"}},
                       "HostConfig": {"NetworkMode": "none", "Tmpfs": {"/var/lib/postgresql/data": ""}}, "Mounts": []}]))
    sys.exit(0)
assert args[:2] == ["exec", "-i"], args
tool = args[3]
if tool == "pg_restore":
    sys.stdin.buffer.read()
    open(log, "a").write("PG_RESTORE " + " ".join(args[4:]) + "\n")
    sys.exit(0)
assert tool == "psql", args
query = args[args.index("-c") + 1]
open(log, "a").write("SQL " + query + "\n")
if "to_regprocedure" in query and os.environ.get("FAKE_PROBE_EXIT"):
    sys.exit(int(os.environ["FAKE_PROBE_EXIT"]))
answers = [("pg_namespace", "0"), ("pg_class", "0"), ("to_regprocedure", os.environ.get("FAKE_VALIDATOR", "t")),
           ("gen_random_uuid", "%s"), ("'pre_fence'", os.environ.get("FAKE_PRE", "0")),
           ("'post_fence'", os.environ.get("FAKE_POST", "0")), ("beta.authority WHERE enabled", "0")]
for needle, answer in answers:
    if needle in query:
        print(answer)
        break
''' % (IMAGE, OPERATION)
OPENSSL = '''#!/bin/sh
while [ $# -gt 0 ]; do [ "$1" = -out ] && { printf dump > "$2"; exit 0; }; shift; done; exit 1
'''
FINDMNT = "#!/bin/sh\necho tmpfs\n"


class DailyRestore(unittest.TestCase):
    def setUp(self):
        self.top = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.top)
        self.bin = self.top / "bin"
        self.bin.mkdir()
        for name, body in (("docker", DOCKER), ("openssl", OPENSSL), ("findmnt", FINDMNT)):
            (self.bin / name).write_text(body)
            (self.bin / name).chmod(0o755)
        self.archive = self.top / "archive.cms"
        self.archive.write_bytes(b"ciphertext")
        self.digest = hashlib.sha256(b"ciphertext").hexdigest()
        self.log = self.top / "log"

    def restore(self, script=SCRIPT, **env):
        self.log.write_text("")
        run = subprocess.run(
            ["bash", str(script), "a" * 64, str(self.archive), self.digest, "/x/recipient.pem", "/x/recovery.pem"],
            env={"PATH": f"{self.bin}:/usr/bin:/bin", "FAKE_LOG": str(self.log), **env},
            capture_output=True, text=True, timeout=60)
        return run, self.log.read_text().splitlines()


    def test_a_failed_or_unclear_validator_probe_runs_no_fence(self):
        """Review of 479f7b2: a failed probe inside [[ ]] reached the historical branch under set -e."""
        for env in (dict(FAKE_PROBE_EXIT="2"), dict(FAKE_VALIDATOR=""), dict(FAKE_VALIDATOR="maybe")):
            with self.subTest(env):
                run, log = self.restore(**env)
                self.assertNotEqual(run.returncode, 0)
                self.assertFalse([line for line in log if "fence_restore" in line or "fence_with_validation(" in line
                                  and "to_regprocedure" not in line or "record_validation" in line], log)
    def test_roles_are_the_reviewed_release_restore_roles(self):
        tree = ast.parse((ROOT / "scripts/restore-rem01-rollback.py").read_text())
        reviewed, = [ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
                     and [getattr(t, "id", None) for t in n.targets] == ["ROLES"]]
        self.assertEqual(reviewed, EXPECTED_ROLES)
        run, log = self.restore()
        self.assertEqual(run.returncode, 0, run.stderr)
        create = [line for line in log if "CREATE ROLE" in line]
        self.assertEqual(len(create), 1)
        self.assertEqual(create[0], "SQL BEGIN; " + " ".join(f"CREATE ROLE {r} NOLOGIN;" for r in EXPECTED_ROLES)
                         + " COMMIT")
        # Roles exist before the archive is restored.
        self.assertLess(log.index(create[0]), [i for i, l in enumerate(log) if l.startswith("PG_RESTORE -e -1")][0])

    def test_current_archive_is_fenced_only_through_validation_bound_to_its_digest(self):
        run, log = self.restore()
        self.assertEqual(run.returncode, 0, run.stderr)
        sql = [line[4:] for line in log if line.startswith("SQL ")]
        steps = [q for q in sql if ("record_validation" in q or "fence" in q) and "to_regprocedure" not in q]
        self.assertEqual(steps, [
            f"SELECT e0034_restore.record_validation('beta','pre_fence','{self.digest}','{OPERATION}',current_database())",
            "BEGIN; REVOKE ALL ON DATABASE dincharya_personal_candidate FROM PUBLIC; "
            f"SELECT e0034_restore.fence_with_validation('beta','{self.digest}','{OPERATION}',current_database()); COMMIT",
            f"SELECT e0034_restore.record_validation('beta','post_fence','{self.digest}','{OPERATION}',current_database())",
        ])
        self.assertNotIn("SELECT beta.fence_restore()", " ".join(sql))
        self.assertIn("beta.authority WHERE enabled", sql[-1])

    def test_an_archive_without_the_validator_keeps_the_historical_fence(self):
        run, log = self.restore(FAKE_VALIDATOR="f")
        self.assertEqual(run.returncode, 0, run.stderr)
        sql = " ".join(log)
        self.assertIn("SELECT beta.fence_restore(); COMMIT", sql)
        self.assertNotIn("record_validation", sql)

    def test_violations_refuse_before_or_after_the_fence(self):
        run, log = self.restore(FAKE_PRE="2")
        self.assertNotEqual(run.returncode, 0)
        self.assertFalse(any("fence_with_validation('beta'" in line or "fence_restore()" in line for line in log))
        run, log = self.restore(FAKE_POST="1")
        self.assertNotEqual(run.returncode, 0)
        self.assertFalse(any("beta.authority WHERE enabled" in line for line in log))

    def test_a_tampered_role_list_is_refused_before_any_restore(self):
        scripts = self.top / "scripts"
        scripts.mkdir()
        shutil.copy(SCRIPT, scripts / "daily-restore.sh")
        (scripts / "restore-rem01-rollback.py").write_text('ROLES = ("personal_x; DROP ROLE postgres",)\n')
        run, log = self.restore(script=scripts / "daily-restore.sh")
        self.assertNotEqual(run.returncode, 0)
        self.assertFalse(any("CREATE ROLE" in line or "PG_RESTORE -e" in line for line in log))


if __name__ == "__main__":
    unittest.main()
