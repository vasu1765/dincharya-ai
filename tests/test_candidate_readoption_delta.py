"""Bind working-tree changes to the exact pending owner re-adoption delta. The three files unlocked by D31 may change."""
import hashlib
import json
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory
import unittest

from test_release_readoption import ADOPTION, ROOT


DISPOSITION = "docs/evidence/m2-source-disposition.json"
ADOPTED_RECORD = "docs/m2-release-readoption.json"
DELTA = "docs/evidence/l1l2/candidate-readoption-delta.json"
CANDIDATE_READOPTION_DELTA_SHA256 = "01bdba251a85c056e52828bbe450ab532952d04db53b33017a183d1b38d6c054"


def sha256(body):
    return hashlib.sha256(body).hexdigest()


class CandidateReadoptionDeltaTests(unittest.TestCase):
    def adopted_digests(self, root):
        disposition = (root / DISPOSITION).read_bytes()
        self.assertEqual(sha256(disposition), ADOPTION["OWNER_PACKAGE_SHA256"])
        artifacts = json.loads(disposition)["artifacts"]
        adopted = {row["path"]: row["current_sha256"] for row in artifacts}
        self.assertEqual(len(artifacts), 72)
        self.assertEqual(len(adopted), 72)

        record = (root / ADOPTED_RECORD).read_bytes()
        self.assertEqual(sha256(record), ADOPTION["RELEASE_READOPTION_SHA256"])
        for row in json.loads(record)["readoptions"]:
            self.assertEqual(adopted[row["path"]], row["prior_sha256"])
            adopted[row["path"]] = row["sha256"]
        return adopted

    def verify_delta(self, root):
        body = (root / DELTA).read_bytes()
        self.assertEqual(sha256(body), CANDIDATE_READOPTION_DELTA_SHA256)
        rows = []
        for name, prior_digest in sorted(self.adopted_digests(root).items()):
            path = root / name
            self.assertTrue(path.is_relative_to(root) and path.resolve() == path and path.is_file(), name)
            candidate_digest = sha256(path.read_bytes())
            if name in ADOPTION["UNLOCKED"]:
                continue
            if candidate_digest != prior_digest:
                rows.append({"path": name, "prior_adopted_sha256": prior_digest, "candidate_sha256": candidate_digest})

        self.assertEqual(json.loads(body), {
            "status": "pending-owner-readoption",
            "base_adopted_record_sha256": ADOPTION["RELEASE_READOPTION_SHA256"],
            "rows": rows,
        }, "Working-tree changes differ from the pinned candidate delta")

    def test_working_tree_matches_the_pinned_delta(self):
        self.verify_delta(ROOT)

    def test_unlisted_change_or_listed_hash_mismatch_fails(self):
        with TemporaryDirectory() as temp:
            worktree = Path(temp).resolve()
            for name in (*self.adopted_digests(ROOT), DISPOSITION, ADOPTED_RECORD, DELTA):
                target = worktree / name
                target.parent.mkdir(parents=True, exist_ok=True)
                copyfile(ROOT / name, target)
            self.verify_delta(worktree)
            listed = {row["path"] for row in json.loads((ROOT / DELTA).read_bytes())["rows"]}
            unlisted = next(name for name in sorted(self.adopted_digests(ROOT)) if name not in listed
                            and name.endswith(".py"))
            for name in (unlisted, "dincharya/attended_runtime.py"):     # a reviewed and a re-adopted file
                with self.subTest(path=name):
                    target = worktree / name
                    original = target.read_bytes()
                    target.write_bytes(original + b"\n# synthetic working-tree mutation\n")
                    with self.assertRaisesRegex(AssertionError, "Working-tree changes differ"):
                        self.verify_delta(worktree)
                    target.write_bytes(original)
            for name in ADOPTION["UNLOCKED"]:
                (worktree / name).write_bytes(b"# changed like other code\n")
            self.verify_delta(worktree)
