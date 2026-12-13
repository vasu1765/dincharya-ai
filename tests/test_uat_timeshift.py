"""Offline checks for the Package B disposable-VM Adhika time-shift boundary."""
from datetime import date, datetime, timedelta, timezone
import unittest

from tools.uat.isolated import target, timeshift as ts

READY = ts.Provisioning(qemu_binary="/usr/bin/qemu-system-x86_64", qemu_version="8.2.2", kvm_access=True,
                        guest_image="/srv/dincharya-timeshift/guest.qcow2",
                        guest_image_sha256="a" * 64, input_image_sha256="b" * 64)
CANDIDATE = "c" * 40
IN, OUT = ts.PHASE_BY_NAME["in-horizon"], ts.PHASE_BY_NAME["out-of-horizon"]


class PhaseWindows(unittest.TestCase):
    def test_horizon_arithmetic_is_unchanged(self):
        self.assertEqual(ts.HORIZON_DAYS, 400)
        last_out = OUT.window[1] - timedelta(days=1)
        self.assertGreater((ts.TARGET_DAY - last_out).days, 400)
        self.assertLessEqual((ts.TARGET_DAY - IN.window[0]).days, 400)
        self.assertGreaterEqual(IN.window[0], date(2031, 8, 1))
        self.assertLess(IN.window[1], ts.TARGET_DAY)

    def test_positive_case_runs_after_profile_publication(self):
        cases = IN.cases
        self.assertEqual(cases[0], "ADH-TS-BIND")
        self.assertLess(cases.index("ADH-TS-ORDINARY-MISMATCH"), cases.index("ADH-TS-POSITIVE"))
        self.assertEqual(set(ts.CASES), {c for p in ts.PHASES for c in p.cases})

    def test_phase_specific_clock_window_replaces_fixture_window(self):
        cls = ts.TimeShiftAdhika.for_phase(IN)
        self.assertTrue(cls.allow_clock(datetime(2031, 8, 3, 9, tzinfo=ts.IST)))
        self.assertFalse(cls.allow_clock(datetime(2026, 12, 15, 9, tzinfo=ts.IST)))
        self.assertFalse(ts.TimeShiftAdhika.for_phase(OUT).allow_clock(datetime(2031, 8, 3, tzinfo=ts.IST)))


class GuestCommand(unittest.TestCase):
    def argv(self, phase=IN):
        return ts.qemu_argv(READY, phase, input_image="/tmp/in.raw", evidence_image="/tmp/ev.raw")

    def test_guest_has_own_clock_and_no_network(self):
        argv = self.argv()
        ts.validate_argv(argv, READY, IN)
        self.assertIn("base=2031-08-03T03:30:00,clock=vm,driftfix=none", argv)
        self.assertEqual(argv[argv.index("-nic") + 1], "none")
        self.assertIn("-snapshot", argv)

    def test_refuses_network_host_clock_and_channels(self):
        for mutate in (
            lambda a: a + ["-netdev", "user,id=n0"],
            lambda a: a + ["-virtfs", "local,path=/,mount_tag=h"],
            lambda a: a + ["-qmp", "tcp:127.0.0.1:4444"],
            lambda a: [x.replace("clock=vm", "clock=host") for x in a],
            lambda a: [x for x in a if x != "-snapshot"],
            lambda a: [x.replace("readonly=on,", "") for x in a],
            lambda a: [x if x != "none" else "user" for x in a],
        ):
            with self.subTest(mutate=mutate), self.assertRaises(target.TargetRefused):
                ts.validate_argv(mutate(self.argv()), READY, IN)

    def test_phase_clock_must_match(self):
        with self.assertRaises(target.TargetRefused):
            ts.validate_argv(self.argv(OUT), READY, IN)


class Plan(unittest.TestCase):
    def test_unprovisioned_plan_is_blocked_and_cannot_be_approved(self):
        plan, digest = ts.render_plan(CANDIDATE, ts.Provisioning())
        self.assertEqual(plan["status"], "blocked")
        self.assertTrue(any("kvm" in b for b in plan["blockers"]))
        with self.assertRaises(target.TargetRefused):
            ts.approve(plan, digest, digest)

    def test_ready_plan_is_deterministic_and_digest_bound(self):
        first, digest = ts.render_plan(CANDIDATE, READY)
        again, digest2 = ts.render_plan(CANDIDATE, READY)
        self.assertEqual((first, digest), (again, digest2))
        self.assertEqual(first["status"], "ready")
        self.assertEqual(first["limits"]["retries"], 0)
        self.assertEqual(ts.approve(first, digest, digest), digest)
        with self.assertRaises(target.TargetRefused):
            ts.approve(first, digest, "0" * 64)
        _, other = ts.render_plan("d" * 40, READY)
        self.assertNotEqual(digest, other)

    def test_candidate_must_be_exact(self):
        with self.assertRaises(target.TargetRefused):
            ts.render_plan("main", READY)


class Clocks(unittest.TestCase):
    host = datetime(2026, 12, 13, 10, tzinfo=timezone.utc)

    def samples(self, base=datetime(2031, 8, 3, 3, 30, tzinfo=timezone.utc), skew=0.5):
        return {"guest_realtime": base, "postgres": base + timedelta(seconds=skew),
                "application": base + timedelta(seconds=skew / 2), "signer": base}

    def test_agreeing_guest_clocks_inside_phase(self):
        proof = ts.check_clock_agreement(IN, self.samples(), self.host)
        self.assertEqual(proof["ist_date"], "2031-08-03")
        self.assertGreater(proof["host_separation_days"], 300)

    def test_refusals(self):
        bad = (
            (self.samples(skew=5), self.host),
            ({k: v for k, v in self.samples().items() if k != "signer"}, self.host),
            (self.samples(base=datetime(2031, 8, 25, tzinfo=timezone.utc)), self.host),
            (self.samples(), datetime(2031, 8, 1, tzinfo=timezone.utc)),
            ({**self.samples(), "postgres": datetime(2031, 8, 3, 3, 30)}, self.host),
        )
        for samples, host in bad:
            with self.subTest(samples=samples), self.assertRaises(target.TargetRefused):
                ts.check_clock_agreement(IN, samples, host)

    def test_host_clock_integrity(self):
        self.assertEqual(ts.check_host_clock_integrity((1000.0, 50.0), (1100.5, 150.0)), 0.5)
        with self.assertRaises(target.TargetRefused):
            ts.check_host_clock_integrity((1000.0, 50.0), (99999.0, 150.0))




class Manifest(unittest.TestCase):
    def test_manifest_matches_cases(self):
        import json
        from pathlib import Path
        manifest = json.loads((Path(ts.__file__).parent / "timeshift-adhika-manifest.json").read_text())
        self.assertEqual(manifest["mode"], ts.PROFILE)
        self.assertEqual([c["id"] for c in manifest["cases"]], list(ts.CASES))
        self.assertTrue(all(c["expect"] == "pass" for c in manifest["cases"]))


if __name__ == "__main__":
    unittest.main()
