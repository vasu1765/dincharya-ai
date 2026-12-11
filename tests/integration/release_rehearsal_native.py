"""Synthetic native dry run of scripts/rehearse-release-migration.py before it touches a real archive.

Builds a disposable networkless PG17 at schema 0032 with the REM-01 fixture, populates it through the synthetic owner
flows, records its inventory, seals a custom-format dump to a throwaway CMS recipient, writes an exact rehearsal plan in a private temporary
root and runs the committed runner exactly as the owner would (plan digest argument, passphrase on stdin). Requires a
clean checkout, the pinned images and separate Docker authorization (``M2R_DRY_RUN=1``). No personal data or key.
"""
from hashlib import sha256
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rem01_confirmation_native as base  # noqa: E402

from dincharya.authority_journal import canonical  # noqa: E402
from dincharya.beta_archive import seal  # noqa: E402

RUNNER = base.ROOT / "scripts/rehearse-release-migration.py"
sys.path.insert(0, str(base.ROOT / "scripts"))
INVENTORY = __import__("runpy").run_path(str(RUNNER))["inventory"]
LABEL = "org.dincharya.attended-maintenance-restore"


class SyntheticRehearsalTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if os.environ.get("M2R_DRY_RUN") != "1":
            raise unittest.SkipTest("synthetic rehearsal dry run needs M2R_DRY_RUN=1 and Docker authorization")
        blocker = base._blocker()
        if blocker:
            raise unittest.SkipTest(f"UNVERIFIED: {blocker}")
        revision = subprocess.run(["git", "-C", base.ROOT, "rev-parse", "HEAD"], capture_output=True, text=True,
                                  check=True).stdout.strip()
        if subprocess.run(["git", "-C", base.ROOT, "status", "--porcelain"], capture_output=True, text=True).stdout:
            raise RuntimeError("the dry run needs the clean committed checkout")
        os.environ["REM01_SCHEMA"] = "32"
        with TemporaryDirectory(prefix="m2r-", dir="/dev/shm") as temp:
            root = Path(temp)
            os.chmod(root, 0o700)
            for name in ("operator", "archive", "custody", "evidence"):
                (root / name).mkdir(mode=0o700)
            (root / "operator/STOP").touch(mode=0o600)
            phrase = secrets.token_hex(24).encode()
            key, cert = root / "custody/key.pem", root / "custody/cert.pem"
            subprocess.run(["/usr/bin/openssl", "req", "-x509", "-newkey", "rsa:3072", "-days", "1", "-subj",
                            "/CN=M2 rehearsal dry run", "-keyout", key, "-out", cert, "-passout", "stdin"],
                           input=phrase + b"\n", check=True, capture_output=True, timeout=60)
            os.chmod(key, 0o600)
            os.chmod(cert, 0o600)
            with base.DisposablePG17() as pg:
                if pg.migrations != 32:
                    raise RuntimeError("the dry run starts from schema 0032")
                cls.populated = pg.phase()
                # The real capture refuses anything but the pinned personal database container, so the dry run
                # records the same inventory through the runner's own query on the disposable fixture.
                columns, prints, sequences = INVENTORY(lambda statement: pg.psql(statement).stdout.strip())
                dump = root / "dump"
                with dump.open("xb") as sink:
                    subprocess.run(["docker", "exec", pg.container, "pg_dump", "-Fc", "-U", "postgres",
                                    base.DATABASE], stdout=sink, check=True, timeout=120)
            with dump.open("rb") as source:
                digest = seal(source, root / "archive", cert, sha256(cert.read_bytes()).hexdigest())
            dump.unlink()
            capture = canonical(dict(scope="parked schema-0032 capture", revision=revision, container="fixture",
                                     archive_sha256=digest, captured_ns=time.time_ns(), columns=columns,
                                     fingerprints=prints, sequences=sequences))
            (root / "archive" / f"{digest}.capture.json").write_bytes(capture)
            os.chmod(root / "archive" / f"{digest}.capture.json", 0o600)
            now = int(time.time())
            plan = canonical(dict(
                scope="schema-0032 migration rehearsal", revision=revision,
                host=subprocess.run(["docker", "info", "--format", "{{.ID}}"], capture_output=True, text=True,
                                    check=True).stdout.strip(),
                opens=now - 5, expires=now + 1800, operator_root=str(root / "operator"),
                archive_root=str(root / "archive"), archive_sha256=digest, capture_sha256=sha256(capture).hexdigest(),
                recipient_pem=str(cert), recipient_sha256=sha256(cert.read_bytes()).hexdigest(), recovery_key=str(key),
                recovery_key_sha256=sha256(key.read_bytes()).hexdigest(),
                output=str(root / "evidence/rehearsal")))
            (root / "custody/plan.json").write_bytes(plan)
            os.chmod(root / "custody/plan.json", 0o600)
            cls.result = subprocess.run(
                [sys.executable, "-B", RUNNER, "rehearse", root / "custody/plan.json", sha256(plan).hexdigest()],
                input=phrase + b"\n", capture_output=True, timeout=1500, cwd=base.ROOT,
                env={**os.environ, "PYTHONPATH": str(base.ROOT)})
            record = root / "evidence/rehearsal/rehearsal.json"
            cls.evidence = json.loads(record.read_text()) if record.exists() else None
        cls.residue = subprocess.run(["docker", "ps", "-aq", "--filter", f"label={LABEL}"], capture_output=True,
                                     text=True, check=True).stdout.split()
        summary = {k: v for k, v in (cls.evidence or {}).items() if not k.startswith("fingerprints")}
        print("M2R_RESULT " + json.dumps(dict(rc=cls.result.returncode, out=cls.result.stdout.decode()[-400:],
                                              err=cls.result.stderr.decode()[-400:], summary=summary)), file=sys.stderr)

    def test_runner_passes_on_a_populated_schema_0032_archive(self):
        self.assertEqual(self.result.returncode, 0, self.result.stderr[-800:])
        self.assertTrue(self.result.stdout.startswith(b"PASS schema-0032 rehearsal"))

    def test_every_preexisting_row_survives_all_21_release_migrations(self):
        self.assertEqual(len(self.evidence["applied"]), 21)
        self.assertGreater(self.evidence["tables"], 50)
        self.assertGreater(self.evidence["rows"], 0)
        self.assertEqual(self.evidence["changed_tables"], [])
        self.assertGreater(self.evidence["fingerprints_after"]["occurrence"][0], 0)

    def test_defaults_constraints_and_router_interface(self):
        self.assertEqual((self.evidence["defaults_violations"], self.evidence["unvalidated_constraints"]), (0, 0))
        self.assertTrue(self.evidence["router_attaches"])

    def test_scratch_is_removed(self):
        self.assertEqual(self.residue, [])


if __name__ == "__main__":
    unittest.main()
