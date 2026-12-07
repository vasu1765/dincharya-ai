"""Check that the attended runbook carries the scoped sole-owner procedure."""
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
RUNBOOK = ROOT / "docs/M2_ATTENDED_RELEASE.md"
DECISION_HEADING = "## Sole-owner live rollout decision"


def normalize(text):
    return " ".join(text.split())


class SoleOwnerRolloutProcedureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.runbook = RUNBOOK.read_text(encoding="utf-8")
        _, heading, body = cls.runbook.partition(DECISION_HEADING)
        if not heading:
            raise AssertionError("The attended runbook is missing the sole-owner decision")
        cls.decision = normalize(body.split("\n## ", 1)[0])

    def test_live_approval_is_separate_from_engineering_review(self):
        self.assertIn("Vasu is the sole human authorized to sign off on the live rollout.", self.decision)
        self.assertIn("any REM-01 continuation that uses its release authority", self.decision)
        self.assertIn(
            "AI and automated engineering reviews are engineering evidence only and never authorize live rollout.",
            self.decision,
        )

    def test_owner_authorization_binds_revision_digests_scope_and_window(self):
        self.assertIn("exact source revision, every digest required by that procedure", self.decision)
        self.assertIn("finite window and scope approved for that action", self.decision)
        self.assertIn("If any binding is missing, mismatched or expired, remain at STOP", self.decision)

    def test_backup_and_restore_keep_authorization_and_recovery_checks(self):
        self.assertIn(
            "3. Apply the [exact owner authorization checkpoint](#sole-owner-live-rollout-decision) "
            "before taking the encrypted backup or performing the independent restore.",
            normalize(self.runbook),
        )
        self.assertIn(
            "actual encrypted backup and the independent restore of that backup in an isolated environment "
            "with authority disabled",
            self.decision,
        )
        self.assertIn("independent custody, restore fencing, and the required epoch, watermark and receipt checks", self.decision)
        self.assertIn("A missing or failed recovery check keeps the release at STOP.", self.decision)

    def test_owner_accepts_restore_evidence_after_separate_verification(self):
        _, heading, body = self.runbook.partition("## Single-owner restore verification")
        self.assertTrue(heading)
        procedure = normalize(body)
        self.assertIn("in a separate process", procedure)
        self.assertLess(procedure.index("verifier reads"), procedure.index("Apply `beta.fence_restore()`"))
        self.assertIn("in a separate read-only process", procedure)
        self.assertIn("Vasu reviews the two observations and signs the exact rollback payload", procedure)
        self.assertIn("backup and runtime processes never receive that private key", procedure)
        self.assertIn("historical-key rejection", procedure)

    def test_emergency_stop_does_not_wait_for_rollout_approval(self):
        self.assertIn("Applying emergency STOP never waits for fresh authorization.", self.decision)
        self.assertIn("## Emergency STOP and fenced rollback", self.runbook)
