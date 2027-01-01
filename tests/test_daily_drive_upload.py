"""Exercise the backup transfer boundary using real CMS and a fake Drive client."""
import contextlib
import hashlib
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from dincharya.beta_archive import seal

UPLOAD = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/daily-drive-upload.py"))["upload"]


@unittest.skipUnless(shutil.which("openssl"), "OpenSSL required for synthetic CMS")
class DailyDriveUploadTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        certificate = self.root / "recipient.pem"
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                        "-subj", "/CN=Synthetic", "-out", str(certificate), "-keyout", str(self.root / "test.key")],
                       check=True, capture_output=True)
        data = self.root / "invented"
        data.write_bytes(b"synthetic backup fixture")
        self.folder = "SyntheticFolder123"
        self.config = self.root / "drive.conf"
        self.config.write_text("[dincharya-drive]\ntype=drive\nscope=drive.file\n"
                               "root_folder_id=SyntheticFolder123\ntoken=invented\n")
        self.config.chmod(0o600)
        with data.open("rb") as source:
            self.digest = seal(source, self.root, certificate, hashlib.sha256(certificate.read_bytes()).hexdigest())
        self.archive = self.root / (self.digest + ".cms")
        self.rclone = self.root / "rclone"
        self.rclone.write_text("""#!/usr/bin/env python3
import os
from pathlib import Path
import shutil
import sys

args = sys.argv[1:]
remote = Path(__file__).with_name("remote")
assert not any(k.startswith("RCLONE_") for k in os.environ)
assert "dincharya-drive:" in " ".join(args)
if "copyto" in args:
    if os.getenv("SYNTHETIC_UPLOAD_FAILURE"):
        sys.exit(1)
    assert "--immutable" in args
    shutil.copyfile(args[-2], remote)
elif "cat" in args:
    assert "--count" in args
    sys.stdout.buffer.write(remote.read_bytes() + (b"z" if os.getenv("SYNTHETIC_CORRUPTION") else b""))
else:
    raise AssertionError("unexpected Drive operation")
""")
        self.rclone.chmod(0o700)

    def test_upload_and_bounded_readback(self):
        with patch.dict(os.environ, {"RCLONE_DRIVE_SCOPE": "drive"}):
            self.assertEqual(UPLOAD(self.archive, self.config, self.folder, self.rclone), self.digest)

    def test_refuses_different_destination_or_scope_before_transfer(self):
        with self.assertRaises(ValueError):
            UPLOAD(self.archive, self.config, "OtherFolder123", self.rclone)
        self.config.write_text(self.config.read_text().replace("scope=drive.file", "scope=drive"))
        with self.assertRaises(ValueError):
            UPLOAD(self.archive, self.config, self.folder, self.rclone)
        self.assertFalse((self.root / "remote").exists())

    def test_refuses_plaintext_and_symlinks_before_transfer(self):
        path = self.root / (hashlib.sha256(b"plain").hexdigest() + ".cms")
        path.write_bytes(b"plain")
        path.chmod(0o600)
        with self.assertRaises(ValueError):
            UPLOAD(path, self.config, self.folder, self.rclone)
        path.unlink()
        path.symlink_to(self.archive)
        with self.assertRaises(OSError):
            UPLOAD(path, self.config, self.folder, self.rclone)
        self.assertFalse((self.root / "remote").exists())

    def test_one_notice_across_upload_and_readback_failures_then_recovery(self):
        scripts = Path(__file__).resolve().parents[1] / "scripts"
        operation = runpy.run_path(str(scripts / "personal-operate.py"), run_name="copy_fixture")
        copy = operation["Installation"].copy_backup
        notices, publications = [], []
        fixture = SimpleNamespace(
            work=self.root,
            root=self.root,
            notify=lambda key, message: operation["notify"](self.root, key, message),
            publish=lambda: publications.append(operation["read_json"]("backup-copy-status.json")),
        )
        folder = self.root / "daily-backups"
        folder.mkdir(mode=0o700)
        (self.root / "approval.json").write_text(json.dumps({"owner": 101}))
        (self.root / "bot.key").write_text("invented")
        certificate = self.root / "recipient.pem"
        fingerprint = hashlib.sha256(certificate.read_bytes()).hexdigest()
        def capture_notice(token, owner, message):
            notices.append(message)
            return True

        with patch.dict(copy.__globals__, STATE=self.root, say=lambda line: None, telegram=capture_notice), contextlib.chdir(scripts.parent):
            operation["write_json"]("backup-copy.json", dict(folder=self.folder, config=str(self.config), rclone=str(self.rclone)))
            for night, fault in enumerate(("SYNTHETIC_UPLOAD_FAILURE", "SYNTHETIC_CORRUPTION", None)):
                with (self.root / "invented").open("rb") as source:
                    digest = seal(source, folder, certificate, fingerprint)
                archive = folder / (digest + ".cms")
                os.utime(archive, (1000 + night, 1000 + night))
                with patch.dict(os.environ, {fault: "1"} if fault else {}):
                    copy(fixture)
                    copy(fixture)
                self.assertEqual(len(publications), night + 1)
                self.assertEqual(publications[-1]["archive"], archive.name)
                self.assertEqual(len(notices), 1)
                self.assertIn("copy of your backup outside the laptop failed", notices[0])
                self.assertEqual("passed" in publications[-1], fault is None)
                self.assertEqual((self.root / "remote").exists(), night > 0)
        self.assertEqual(publications[-1]["passed"], publications[-1]["at"])
        self.assertEqual((self.root / "remote").read_bytes(), archive.read_bytes())

    def test_remote_corruption_is_a_failure(self):
        with patch.dict(os.environ, {"SYNTHETIC_CORRUPTION": "1"}), self.assertRaises(ValueError):
            UPLOAD(self.archive, self.config, self.folder, self.rclone)
