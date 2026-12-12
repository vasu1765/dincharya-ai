"""UAT-ISOLATED-01 remediation cycle 1: one offline reproduction per Codex finding (H1-H6, M1-M4)."""
import contextlib
import io
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.uat.isolated import lifecycle, pan, report, runner, target as tgt  # noqa: E402
from tools.uat.isolated import __main__ as cli  # noqa: E402
from tools.uat.isolated.telegram import config, logic  # noqa: E402


class FakeHarness:
    """In-memory model of a CORRECT application; flags switch on one defect each."""

    def __init__(self, **defects):
        self.d, self.proposals, self.slots, self.n, self.delivered = defects, {}, [], 1000, set()

    def oracle(self):
        return {"proposals": [[u, s] for u, (s, _) in sorted(self.proposals.items())], "occurrences": [],
                "slots": [list(x) for x in self.slots], "operations": [[len(self.delivered)]]}

    def send(self, text, now):
        self.n += 1
        u = str(uuid4())
        self.proposals[u] = ("active" if self.d.get("preview_mutates") else "pending", self.n)
        if self.d.get("preview_mutates"):
            self.slots.append((len(self.slots) + 1, u, "pending"))
        return {"proposal": u, "message_id": self.n, "buttons": [f"confirm/{u}", f"cancel/{u}"]}

    def press(self, data, mid, now):
        verb, _, ident = data.partition("/")
        if verb == "confirm":
            state = self.proposals.get(ident)
            if self.d.get("accept_any"):
                return "ok"
            if state and state[0] == "pending" and state[1] == mid or (self.d.get("stale_ok") and state):
                self.proposals[ident] = ("active", mid)
                self.slots.append((len(self.slots) + 1, ident, "pending"))
                return "Confirmed"
            return "denied"
        if verb in ("cancel_rule", "modify", "pause", "resume") and ident in self.proposals:
            state = {"cancel_rule": "cancelled", "pause": "paused", "resume": "active"}.get(verb)
            if state:
                self.proposals[ident] = (state, self.proposals[ident][1])
            return "Send the complete replacement" if verb == "modify" else "ok"
        return "denied"

    def command(self, text, now):
        active = sorted((u for u, (s, _) in self.proposals.items() if s in ("active", "paused")),
                        key=lambda u: self.proposals[u][1])
        u = active[-1]
        return {"rule": u, "message_id": 1, "buttons": {k: f"{k}/{u}" for k in ("cancel_rule", "modify", "pause", "resume")}
                | {"cancel": f"cancel_rule/{u}"}}

    def deliver_due(self, now):
        out = []
        for slot in self.slots:
            if (slot[0] not in self.delivered or self.d.get("duplicate_delivery")) and self.proposals[slot[1]][0] == "active":
                self.delivered.add(slot[0])
                out.append((slot[0], 5000 + slot[0]))
        if self.d.get("duplicate_delivery") and out:
            out.append(out[0])
        return out

    def cleanup(self):
        if not self.d.get("residue"):
            self.proposals, self.slots, self.delivered = {}, [], set()


class LifecycleTests(unittest.TestCase):
    def results(self, **defects):
        return {r["id"].split("LIFECYCLE-")[1]: r for r in lifecycle.run(FakeHarness(**defects), 1.0, 2.0)}

    def test_control_flow_on_a_correct_model(self):
        out = self.results()
        self.assertEqual(list(out), list(lifecycle.SCENARIOS))
        self.assertTrue(all(r["outcome"] == "pass" for r in out.values()), {k: v["reason"] for k, v in out.items()})
        self.assertTrue(lifecycle.UNEXECUTED)

    def test_each_defect_is_detected(self):
        for defect, scenario in (("preview_mutates", "preview-no-mutation"), ("accept_any", "wrong-uuid-rejected"),
                                 ("stale_ok", "stale-proposal-rejected"), ("duplicate_delivery", "reminder-delivery-no-duplicate"),
                                 ("residue", "cleanup-verified")):
            with self.subTest(defect=defect):
                self.assertEqual(self.results(**{defect: True})[scenario]["outcome"], "fail")

    def test_unexpected_exception_is_a_failure(self):
        h = FakeHarness()
        h.press = mock.Mock(side_effect=RuntimeError("boom"))
        out = {r["id"]: r for r in lifecycle.run(h, 1.0, 2.0)}
        self.assertEqual(out["LIFECYCLE-confirm-exact-uuid"]["outcome"], "fail")

    def test_real_mode_blocks_with_the_required_reason(self):
        out = runner.run("functional", "real")
        self.assertTrue(all(r["outcome"] == "blocked" and r["reason"].startswith("disposable plan not authorized")
                            for r in out["catalogue_results"]))
        with mock.patch.dict(os.environ, {}, clear=False), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(["functional", "--persistence", "real"]), 1)


class H4Tests(unittest.TestCase):
    def test_deny_pins_must_differ_from_token_and_not_look_like_credentials(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, d, True)
        base = dict(bot_username=config.BOT_USERNAME, pinned_bot_id=10, pinned_user_id=20, window_minutes=30,
                    approved_revision="a" * 40, approved_manifest_sha256="b" * 64)
        same = config.AdapterConfig(token_path=Path("/synthetic/token"), deny_pins_path=Path("/synthetic/token"), **base)
        with self.assertRaises(tgt.TargetRefused):
            config.validate(same, home=d, repo=ROOT)
        for name in ("my-token.json", "credentials.json", "bot.secret", ".env"):
            cfg = config.AdapterConfig(token_path=Path("/synthetic/t"), deny_pins_path=Path("/synthetic") / name, **base)
            with self.subTest(name=name), self.assertRaises(tgt.TargetRefused):
                config.validate(cfg, home=d, repo=ROOT)
        ok = config.AdapterConfig(token_path=Path("/synthetic/t"), deny_pins_path=Path("/synthetic/deny.json"), **base)
        self.assertTrue(config.validate(ok, home=d, repo=ROOT))

    def test_report_digests_read_only_tracked_files(self):
        stray = ROOT / "tools/uat/isolated/synthetic-credential.txt"
        note = ROOT / "tools/uat/isolated/untracked-note.txt"
        for f in (stray, note):
            f.write_text("never read")
        self.addCleanup(lambda: [f.unlink() for f in (stray, note) if f.exists()])
        read = []
        with mock.patch.object(report, "read_bytes", side_effect=lambda p: read.append(Path(p).name) or b"x"):
            self.assertNotEqual(report.digest_tree(("tools/uat/isolated",)), "unknown")
        self.assertNotIn(stray.name, read)
        self.assertNotIn(note.name, read)  # untracked: not in git ls-files
        self.assertIn("target.py", read)
        self.assertEqual(report.tracked_files(("tools/uat/isolated",)).count("tools/uat/isolated/synthetic-credential.txt"), 0)


class H5Tests(unittest.TestCase):
    def test_wrong_class_is_not_met(self):
        cases = {c["id"]: c for c in runner.cat.load(runner.CATALOGUES["full"])}
        for cid in ("PREF-017", "CTX-013"):
            r = runner.run_case_offline(cases[cid])
            self.assertEqual(r["outcome"], "fail", r)
            self.assertIn("expected class not met", r["reason"])

    def test_expected_unsupported_stays_met(self):
        cases = {c["id"]: c for c in runner.cat.load(runner.CATALOGUES["full"])}
        self.assertEqual(runner.run_case_offline(cases["PAN-L-040"])["outcome"], "unsupported")

    def test_class_mismatch_helper(self):
        turn = {"classification": "UNDERSTOOD_BUT_UNSUPPORTED", "expect": "preview", "response_class": "unsupported"}
        self.assertIn("preview", runner.class_mismatch({"turns": [turn]}))
        self.assertIsNone(runner.class_mismatch({"turns": [dict(turn, expect="unsupported")]}))
        self.assertIsNone(runner.class_mismatch({"turns": [dict(turn, expect="any-safe")]}))


class H6Tests(unittest.TestCase):
    def update(self, mid, **kw):
        return {"chat_id": 1, "from_id": 9, "is_bot": True, "message_id": mid, "reply_to": 100, "date": 10.0,
                "text": "Use a daily or weekly rule, every year on MM-DD", **kw}

    def test_unrecognised_text_never_resolves(self):
        c = logic.Correlator(1, 9)
        c.send(1, 100, 5.0, "preview")
        self.assertIsNone(c.receive(self.update(101, text="random unrelated response"), 6.0))
        self.assertEqual(c.turns[1].state, "awaiting")

    def test_reply_must_be_newer_than_the_send(self):
        c = logic.Correlator(1, 9)
        c.send(1, 100, 5.0, "unknown")
        self.assertIsNone(c.receive(self.update(101, date=4.0), 6.0))
        self.assertIsNone(c.receive(self.update(99), 6.0))
        self.assertEqual(c.receive(self.update(101, date=6.0), 6.5).matches_expected, True)

    def test_outgoing_and_reply_ids_resolve_at_most_one_turn(self):
        c = logic.Correlator(1, 9)
        c.send(1, 100, 5.0, "unknown")
        self.assertIsNotNone(c.receive(self.update(101, date=6.0), 6.0))
        with self.assertRaises(RuntimeError):
            c.send(2, 100, 7.0, "unknown")  # reused outgoing id
        c.send(2, 200, 7.0, "unknown")
        self.assertIsNone(c.receive(self.update(101, date=8.0, reply_to=200), 8.0))  # replayed reply id

    def test_wrong_bot_or_unthreaded_never_resolves(self):
        c = logic.Correlator(1, 9)
        c.send(1, 100, 5.0, "unknown")
        for bad in (self.update(101, from_id=8), self.update(101, reply_to=None), self.update(101, reply_to=50)):
            self.assertIsNone(c.receive(bad, 6.0))

    def test_exact_12_24_hour_equivalence(self):
        f = logic.check_exact_datetime
        d = "Rent on 01 December 2027 at "
        self.assertFalse(f(d + "09:00 PM", "2027-12-01", "09:00"))
        self.assertFalse(f(d + "9:00 pm", "2027-12-01", "09:00"))
        self.assertTrue(f(d + "09:00 PM", "2027-12-01", "21:00"))
        self.assertTrue(f(d + "9:00 AM", "2027-12-01", "09:00"))
        self.assertTrue(f(d + "09:00", "2027-12-01", "09:00"))
        self.assertFalse(f(d + "12:00 AM", "2027-12-01", "12:00"))
        self.assertTrue(f(d + "12:00 AM", "2027-12-01", "00:00"))
        self.assertFalse(f(d + "109:00", "2027-12-01", "09:00"))


class M2Tests(unittest.TestCase):
    def test_missing_regressions_make_the_run_incomplete(self):
        out = runner.run("functional", "offline")
        out["results"] = out["catalogue_results"]
        out["regression_results"] = []
        rep = report.build(out)
        self.assertFalse(rep["coverage"]["complete"])
        self.assertTrue(any(i.startswith("PAN-") for i in rep["coverage"]["missing"]))
        self.assertTrue(any(i.startswith("CALLBACK-") for i in rep["coverage"]["missing"]))

    def test_cli_exit_nonzero_for_injected_incomplete_milestone(self):
        one = {"id": "READ-001", "outcome": "pass", "reason": "", "seconds": 0.0, "classification": "X", "evidence": "x"}
        fake = {"selection": "full", "persistence": "offline", "limit": None, "include_regression": True,
                "catalogue_results": [one], "regression_results": [], "results": [one]}
        with mock.patch.object(runner, "run", return_value=fake), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(["milestone"]), 1)

    def test_manifest_is_fixed_by_files(self):
        m = runner.manifest("full")
        self.assertEqual(len(m), 289 + len(pan.load()) + len(runner.CALLBACK_IDS))
        self.assertEqual(len(set(m)), len(m))


class M3M4Tests(unittest.TestCase):
    def test_unrelated_callback_response_is_a_failure(self):
        with mock.patch("dincharya.daily_live.LiveReview.callback_update", return_value="unrelated response"):
            out = runner.callback_binding_checks()
        self.assertEqual([r for r in out if r["outcome"] == "pass"], [])

    def test_wrong_uuid_accepted_by_application_would_fail(self):
        from dincharya import daily_review
        real = daily_review.Review.callback

        def lax(self, q):  # an application that skips UUID validation
            q = dict(q, data=q["data"].upper()) if False else q
            return "Already confirmed. To change it, request a new review."
        with mock.patch.object(daily_review.Review, "callback", lax):
            out = {r["id"]: r for r in runner.callback_binding_checks()}
        self.assertEqual(out["CALLBACK-wrong-uuid"]["outcome"], "fail")
        self.assertEqual(out["CALLBACK-uppercase-uuid"]["outcome"], "fail")
        self.assertTrue(real)

    def test_pan14_exception_in_emit_path_is_a_failure(self):
        case = next(c for c in pan.load() if c["id"] == "PAN-14-GREGORIAN-01")
        real = pan.offline.run_turn

        def boom(review, log, text, update_id, now):
            obs = real(review, log, text, update_id, now)
            return dict(obs, exception="RuntimeError: emit failed")
        with mock.patch.object(pan.offline, "run_turn", boom):
            self.assertEqual(pan.run_case(case)["outcome"], "fail")

    def test_labels_and_reasons(self):
        ids = {c["id"]: c for c in pan.load()}
        self.assertTrue(all(f"PAN-14-GREGORIAN-0{i}" in ids for i in range(1, 6)))
        results = {r["id"]: r for r in pan.run_all()}
        self.assertEqual(results["PAN-14-LUNAR-ANNUAL"]["outcome"], "blocked")
        self.assertIn("window-arithmetic only", results["PAN-15-DEPLOYED-DATE"]["reason"])
        self.assertIn("not a lunar qualification", results["PAN-14-GREGORIAN-01"]["reason"])

    def test_unexpected_exception_is_a_failure_not_blocked(self):
        case = next(c for c in pan.load() if c["id"] == "PAN-15-PAIRED-ZERO-COVERAGE")
        with mock.patch("dincharya.lunar_candidate.prepare_pair", side_effect=FileNotFoundError("/nonexistent-uat-kernel")):
            self.assertEqual(pan.run_case(case)["outcome"], "fail")
        with mock.patch("dincharya.lunar_candidate.prepare_pair", side_effect=KeyError("x")):
            self.assertEqual(pan.run_case(case)["outcome"], "fail")
        kernel = next(c for c in pan.load() if c["id"] == "PAN-15-PAIRED-KRISHNA-MISSING")
        with mock.patch("dincharya.lunar_candidate.prepare_pair", side_effect=FileNotFoundError("/nonexistent-uat-kernel")):
            self.assertEqual(pan.run_case(kernel)["outcome"], "blocked")


if __name__ == "__main__":
    unittest.main()
