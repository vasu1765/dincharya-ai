"""Offline tests of the Package B plan, evidence protocol and signed journey."""
from contextlib import nullcontext
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from dincharya.daily_live import LiveReview
from dincharya.lunar_service import sign
from dincharya.preference_review import PreferenceSnapshot
from tools.uat.isolated import lunar_fixture, target, timeshift as ts

from test_m2_context_safe import make_review
from qmp_fake import stub_witness

CANDIDATE = "c" * 40
IN, OUT = ts.PHASE_BY_NAME["in-horizon"], ts.PHASE_BY_NAME["out-of-horizon"]
HOST = datetime(2026, 12, 13, 10, tzinfo=timezone.utc).timestamp()
NONCE = "a" * 24
SYSID = "1234567890123456789"


def clocks(phase=IN, skew=0.5):
    at = phase.rtc_base.timestamp()
    return {"guest_realtime": at + 0.3, "postgres": at + skew,
            "application": at + 0.4, "guest_rtc": int(at)}


class PhaseWindows(TestCase):
    def test_horizon_arithmetic_is_unchanged(self):
        self.assertEqual(ts.HORIZON_DAYS, 400)
        self.assertGreater((ts.TARGET_DAY - (OUT.window[1] - timedelta(days=1))).days, 400)
        self.assertLessEqual((ts.TARGET_DAY - IN.window[0]).days, 400)
        self.assertGreaterEqual(IN.window[0], date(2031, 8, 1))
        self.assertLess(IN.window[1], ts.TARGET_DAY)

    def test_phase_clock_windows_and_dependency_order(self):
        self.assertTrue(ts.TimeShiftAdhika.for_phase(IN).allow_clock(IN.rtc_base))
        self.assertFalse(ts.TimeShiftAdhika.for_phase(IN).allow_clock(OUT.rtc_base))
        self.assertFalse(ts.TimeShiftAdhika.for_phase(OUT).allow_clock(IN.rtc_base))
        self.assertEqual(IN.cases, ("ADH-TS-BIND", "ADH-TS-ORDINARY-MISMATCH", "ADH-TS-POSITIVE"))
        self.assertEqual(set(ts.CASES), {c for p in ts.PHASES for c in p.cases})


class PlanAndMedia(TestCase):
    def setUp(self):
        directory = Path(self.enterContext(TemporaryDirectory()))
        qemu, img, base, inputs, scratch, bios = (directory / s for s in ("qemu", "qemu-img", "base", "input.raw", "run", "bios.bin"))
        for path in (qemu, img, base, inputs, bios):
            path.write_bytes(path.name.encode())
            path.chmod(0o700)
        scratch.mkdir(mode=0o700)
        self.pins = dict(qemu_binary=str(qemu), qemu_img=str(img), qemu_version="8.2.2",
                         bios=str(bios), bios_sha256=ts.file_digest(bios),
                         guest_image=str(base), guest_image_sha256=ts.file_digest(base),
                         input_image=str(inputs), input_image_sha256=ts.file_digest(inputs), run_root=str(scratch))
        self.provisioning = ts.Provisioning(**self.pins)
        self.kvm = self.enterContext(patch.object(ts, "_check_kvm"))
        self.enterContext(patch.object(ts, "_check_host_boundary"))
        self.enterContext(patch.object(ts, "protected_artifact"))
        self.tool = self.enterContext(patch.object(ts, "_tool", side_effect=self.fake_tool))

    def fake_tool(self, argv):
        if argv[1:] == ["--version"]:
            label = "QEMU emulator" if argv[0] == self.pins["qemu_binary"] else "qemu-img"
            return f"{label} version 8.2.2 (test build)\n"
        if argv[1] == "create":
            self.assertEqual(argv[2:-1], ["-f", "qcow2", "-F", "qcow2", "-b", self.pins["guest_image"]])
            Path(argv[-1]).write_bytes(b"synthetic overlay")
            return ""
        base = self.pins["guest_image"]
        chain = [{"filename": base, "format": "qcow2"}]
        if argv[-1] != base:
            chain.insert(0, {"filename": argv[-1], "format": "qcow2", "backing-filename": base,
                             "full-backing-filename": base, "backing-filename-format": "qcow2"})
        return json.dumps(chain)

    def test_canonical_command_only(self):
        command = ts.qemu_argv(self.provisioning, IN)
        self.assertEqual(ts.validate_argv(command, self.provisioning, IN), command)
        self.assertIn("base=2031-08-03T03:30:00,clock=vm,driftfix=none", command)
        for arg, value in (("-monitor", "none"), ("-serial", "none"), ("-accel", "kvm"), ("-nic", "none")):
            self.assertEqual(command[command.index(arg) + 1], value)
        self.assertNotIn("-snapshot", command)
        drives = [command[i+1] for i, value in enumerate(command) if value == "-drive"]
        self.assertEqual(len(drives), 3)
        self.assertIn("readonly=on", drives[1])
        self.assertNotIn("readonly=on", drives[2])
        self.assertNotIn(self.pins["guest_image"], "".join(drives))

    def test_refuses_noncanonical_argv(self):
        original = ts.qemu_argv(self.provisioning, IN)
        for command in (
            original[:1] + ["-nic", "user"] + original[1:],
            original + ["-nic", "none"],
            original + ["-drive", "file=/tmp/extra"],
            original + ["-device", "virtio-net-pci"],
            original + ["-blockdev", "driver=file,filename=/tmp/extra"],
            original + ["-qmp", "tcp:127.0.0.1:4444"],
            original + ["-snapshot"],
            [v if v != "-nic" else "--nic" for v in original],
            [v if v != "kvm" else "kvm:tcg" for v in original],
            [v if v != "-nodefaults" else "-enable-kvm" for v in original],
            [v.replace("clock=vm", "clock=host") for v in original],
            [v.replace("readonly=on,", "") for v in original],
            [v for v in original if v != "-no-user-config"],
            ts.qemu_argv(self.provisioning, OUT),
            [],
        ):
            with self.subTest(command=command), self.assertRaises(target.TargetRefused):
                ts.validate_argv(command, self.provisioning, IN)

    def test_drive_paths_refuse_delimiters_escapes_and_aliases(self):
        for path in ("/tmp/in,readonly=off", "/tmp/in=raw", "/tmp/a:b", "/tmp/\nin", "/tmp/a\\b",
                     "/tmp/a/../b", "/tmp//b", "input.raw", self.pins["guest_image"]):
            with self.subTest(path=path), self.assertRaises(target.TargetRefused):
                ts.qemu_argv(ts.Provisioning(**(self.pins | {"input_image": path})), IN)
        link = Path(self.pins["input_image"]).with_name("alias")
        link.symlink_to(self.pins["input_image"])
        with self.assertRaises(target.TargetRefused):
            ts.qemu_argv(ts.Provisioning(**(self.pins | {"input_image": str(link)})), IN)

    def test_only_actual_probe_can_ready_and_approve_exact_plan(self):
        blocked, digest = ts.render_plan(CANDIDATE, self.provisioning)
        self.assertEqual(blocked["status"], "blocked")
        with self.assertRaises(target.TargetRefused):
            ts.approve(blocked, digest, self.provisioning)
        checked = ts.probe(self.provisioning)
        plan, digest = ts.render_plan(CANDIDATE, checked)
        self.assertEqual((plan, digest), ts.render_plan(CANDIDATE, checked))
        self.assertEqual(plan["status"], "ready")
        self.assertEqual(len(plan["migrations"]), 56)
        self.assertEqual(ts.approve(plan, digest, self.provisioning), digest)
        self.assertEqual(self.kvm.call_count, 2)
        with self.assertRaises(target.TargetRefused):
            ts.approve(plan, "0" * 64, self.provisioning)
        for change in ({"sunrise_guard_seconds": 1}, {"phases": plan["phases"][:1]}, {"status": "blocked"}):
            altered = plan | change
            with self.assertRaises(target.TargetRefused):
                ts.approve(altered, ts.plan_digest(altered), self.provisioning)
        self.assertNotEqual(ts.render_plan("d" * 40, checked)[1], digest)
        with self.assertRaises(target.TargetRefused):
            ts.render_plan("main", checked)
        self.kvm.side_effect = PermissionError
        with self.assertRaises(PermissionError):
            ts.approve(plan, digest, self.provisioning)

    def test_probe_refuses_wrong_version_and_modified_media(self):
        with self.assertRaises(target.TargetRefused):
            ts.probe(ts.Provisioning(**(self.pins | {"qemu_version": "1.2.3"})))
        qemu = Path(self.pins["qemu_binary"])
        qemu.chmod(0o600)
        with self.assertRaises(target.TargetRefused):
            ts.probe(self.provisioning)
        qemu.chmod(0o700)
        for name in ("guest_image", "input_image"):
            path = Path(self.pins[name])
            original = path.read_bytes()
            path.write_bytes(b"changed")
            with self.subTest(name=name), self.assertRaises(target.TargetRefused):
                ts.probe(self.provisioning)
            path.write_bytes(original)

    def test_media_is_fresh_per_phase_and_backing_chain_is_exact(self):
        paths = {}
        for phase in ts.PHASES:
            overlay, evidence = ts._phase_paths(self.provisioning, phase)
            overlay.parent.mkdir(mode=0o700)
            self.assertEqual(ts.prepare_media(self.provisioning, phase), evidence)
            self.assertEqual(evidence.read_bytes(), bytes(ts.EVIDENCE_BYTES))
            with self.assertRaises(target.TargetRefused):
                ts.prepare_media(self.provisioning, phase)
            paths[phase.name] = (overlay, evidence)
        self.assertFalse(paths[IN.name][0].samefile(paths[OUT.name][0]))
        self.assertFalse(paths[IN.name][1].samefile(paths[OUT.name][1]))
        overlay, _ = paths[IN.name]
        args = [self.pins["qemu_img"], "info", "--output=json", "--backing-chain", str(overlay)]
        expected = json.loads(self.fake_tool(args))
        for field, bad in (("backing-filename", "/tmp/wrong"), ("format", "raw"),
                           ("format-specific", {"data": {"data-file": "/tmp/external"}})):
            altered = [expected[0] | {field: bad}, expected[1]]
            with patch.object(ts, "_tool", return_value=json.dumps(altered)), self.assertRaises(target.TargetRefused):
                ts._check_chain(self.provisioning, overlay, overlay=True)
        with patch.object(ts, "_tool", return_value=json.dumps(expected + [expected[1]])):
            with self.assertRaises(target.TargetRefused):
                ts._check_chain(self.provisioning, overlay, overlay=True)

    def test_runner_reaps_on_timeout_cleans_owned_media_and_does_not_retry(self):
        plan, digest = ts.render_plan(CANDIDATE, ts.probe(self.provisioning))
        process = Mock()
        process.poll.side_effect = [None, -9]
        process.wait.side_effect = [subprocess.TimeoutExpired("mock-qemu", 1), -9]

        with (patch.object(ts, "_check_host_boundary") as boundary,
              patch.object(ts.qmp_witness, "QmpWitness", side_effect=stub_witness()),
              patch.object(ts.subprocess, "Popen", return_value=process) as popen,
              patch.object(ts, "read_phase_evidence") as read):
            with self.assertRaises(subprocess.TimeoutExpired):
                ts.run_guests(plan, digest, self.provisioning)
        self.assertEqual(boundary.call_count, 2)
        popen.assert_called_once()
        self.assertEqual(popen.call_args.args[0], ts.qemu_argv(self.provisioning, OUT))
        self.assertEqual(popen.call_args.kwargs["stdin"], subprocess.DEVNULL)
        process.terminate.assert_called_once()
        self.assertEqual(process.wait.call_count, 2)
        read.assert_not_called()
        self.assertEqual(list(Path(self.pins["run_root"]).iterdir()), [])

    def test_runner_never_reads_or_removes_media_when_reaping_fails(self):
        plan, digest = ts.render_plan(CANDIDATE, ts.probe(self.provisioning))
        process = Mock()
        process.poll.return_value = None
        process.wait.side_effect = subprocess.TimeoutExpired("mock-qemu", 1)
        with (patch.object(ts, "_check_host_boundary"),
              patch.object(ts.qmp_witness, "QmpWitness", side_effect=stub_witness()),
              patch.object(ts.subprocess, "Popen", return_value=process),
              patch.object(ts, "read_phase_evidence") as read):
            with self.assertRaises(target.TargetRefused):
                ts.run_guests(plan, digest, self.provisioning)
        read.assert_not_called()
        overlay, evidence = ts._phase_paths(self.provisioning, OUT)
        self.assertTrue(overlay.is_file() and evidence.is_file())
        self.assertFalse(ts._phase_paths(self.provisioning, IN)[0].exists())


class EvidenceAndClocks(TestCase):
    def setUp(self):
        self.plan, _ = ts.render_plan(CANDIDATE)
        self.request = ts.launch_request(self.plan, IN, NONCE, HOST, 'd' * 64)
        self.proof = ts.check_clock_agreement(IN, clocks(), HOST)
        self.report = {"profile": ts.PROFILE, "phase": IN.name, "nonce": NONCE, "system_identifier": SYSID,
                       "child_cleanup": "closed", "evidence": "real-persistence-guest-clock",
                       **{key: self.request[key] for key in ts.INPUT_PINS}, "results": [
                           {"id": case, "outcome": "pass", "proof": {"sql": True}} for case in IN.cases]}
        self.report["results"][0]["proof"] = {"epoch": "synthetic", "clocks": self.proof}

    def test_agreement_measures_exact_seconds_and_rejects_incomplete_samples(self):
        self.assertEqual(self.proof["ist_date"], "2031-08-03")
        self.assertAlmostEqual(self.proof["host_separation_seconds"], clocks()["guest_realtime"] - HOST, places=5)
        near = clocks()["guest_realtime"] + 300 * 86400 - 1
        incomplete = clocks()
        del incomplete["guest_rtc"]
        for samples, host in ((clocks(skew=5), HOST), (incomplete, HOST), (clocks(OUT), HOST),
                              (clocks(), near), (clocks(), float("nan")), (clocks(), float("inf")),
                              (clocks() | {"application": float("-inf")}, HOST)):
            with self.subTest(samples=samples, host=host), self.assertRaises(target.TargetRefused):
                ts.check_clock_agreement(IN, samples, host)

    def test_host_clock_integrity_rejects_non_finite_pairs_and_jumps(self):
        self.assertEqual(ts.check_host_clock_integrity((1000.0, 50.0), (1100.5, 150.0)), 0.5)
        for after in ((99999.0, 150.0), (float("nan"), 150.0), (1010.0, float("inf")), (999.0, 49.0)):
            with self.subTest(after=after), self.assertRaises(target.TargetRefused):
                ts.check_host_clock_integrity((1000.0, 50.0), after)

    def test_report_refuses_missing_clock_proof_wrong_binding_and_mutated_derived_values(self):
        self.assertEqual(ts.validate_report(self.report, self.request, SYSID), self.report)
        for change in ({"phase": OUT.name}, {"nonce": "b" * 24}, {"system_identifier": "9" * 19},
                       {"fixture_index_sha256": "a" * 64}, {"child_cleanup": "failed"}):
            with self.subTest(change=change), self.assertRaises(target.TargetRefused):
                ts.validate_report(self.report | change, self.request, SYSID)
        row = self.report["results"][0]
        for proof in ({"epoch": "synthetic"}, {"clocks": self.proof | {"spread_seconds": 0}},
                      {"clocks": self.proof | {"host_epoch": HOST + 1}}):
            with patch.dict(row, {"proof": proof}), self.assertRaises(target.TargetRefused):
                ts.validate_report(self.report, self.request, SYSID)

    def test_raw_protocol_round_trip_requires_verified_exit_size_and_witness(self):
        with TemporaryDirectory() as tmp:
            evidence = Path(tmp) / "evidence.raw"
            evidence.write_bytes(bytes(ts.EVIDENCE_BYTES))
            with evidence.open("r+b") as handle:
                ts._write_frame(handle, 0, ts.CONTROL_BYTES, self.request)
            self.assertEqual(ts.read_launch_request(evidence), self.request)
            ts.record_cluster(evidence, self.request, SYSID)
            ts.record_report(evidence, self.report)
            ts.record_seal(evidence, self.request, SYSID, self.report)
            process = Mock()
            for code in (None, -9, 1):
                process.poll.return_value = code
                with patch.object(ts, "regular_file") as path, self.assertRaises(target.TargetRefused):
                    ts.read_phase_evidence(process, evidence, self.request)
                path.assert_not_called()
            process.poll.return_value = 0
            self.assertEqual(ts.read_phase_evidence(process, evidence, self.request), self.report)
            ts.record_cluster(evidence, self.request, "9" * 19)
            with self.assertRaises(target.TargetRefused):
                ts.read_phase_evidence(process, evidence, self.request)
            ts.record_cluster(evidence, self.request, SYSID)
            with evidence.open("r+b") as handle:
                handle.seek(2 * ts.CONTROL_BYTES)
                handle.write((ts.EVIDENCE_BYTES + 1).to_bytes(4, "big"))
            with self.assertRaises(target.TargetRefused):
                ts.read_phase_evidence(process, evidence, self.request)
            with evidence.open("ab") as handle:
                handle.write(b"x")
            with self.assertRaises(target.TargetRefused):
                ts.read_phase_evidence(process, evidence, self.request)

    def test_run_phase_cannot_pass_bind_without_proof_and_refuses_fixture_pin_before_connection(self):
        with (patch.object(ts, "version", return_value="3.2.13"),
              patch.object(ts.pgharness, "PgHarness") as harness,
              patch.object(ts.TimeShiftAdhika, "for_phase") as suite_factory):
            suite = SimpleNamespace(today=date(2031, 8, 3), text=lambda _: "Sunday, 03 August 2031 · IST")
            suite_factory.return_value.return_value = suite
            bad = self.request | {"fixture_index_sha256": "0" * 64}
            blocked = ts.run_phase(bad, SYSID)
            self.assertEqual(blocked["results"][0]["outcome"], "blocked")
            harness.assert_not_called()
            failed = ts.run_phase(self.request, SYSID)
            self.assertEqual([row["outcome"] for row in failed["results"]], ["fail", "not-run", "not-run"])
            self.assertEqual(failed["child_cleanup"], "closed")

    def test_independent_samples_are_taken_in_dispatching_process_and_use_postgres_at(self):
        suite = object.__new__(ts.TimeShiftAdhika.for_phase(IN))
        suite.host_epoch, suite.today = HOST, date(2031, 8, 3)
        suite.h = Mock()
        pg = datetime.fromtimestamp(clocks()["postgres"], timezone.utc)
        suite.h.admin.execute.return_value.fetchone.return_value = (pg,)
        with (patch.object(ts, "RTC") as rtc, patch.object(ts, "datetime", wraps=datetime) as now,
              patch.object(ts.time, "clock_gettime", return_value=clocks()["guest_realtime"]) as realtime,
              patch.object(ts.LunarFunctional, "exchange") as dispatcher):
            rtc.read_text.return_value = str(clocks()["guest_rtc"])
            now.now.return_value = datetime.fromtimestamp(clocks()["application"], timezone.utc)
            suite.exchange(("sendMessage",), text="/date")
            dispatcher.assert_called_once_with(("sendMessage",), at=pg, text="/date")
            realtime.assert_called_once_with(ts.time.CLOCK_REALTIME)
            rtc.read_text.assert_called_once_with(encoding="ascii")
            now.now.assert_called_once_with(timezone.utc)
        suite.h.admin.execute.assert_called_once_with("SELECT clock_timestamp()")
        self.assertEqual(suite.clocks, self.proof)


class SignedJourney(TestCase):
    def setUp(self):
        _, self.index, self.files = lunar_fixture.load(ts.REPO)
        self.pin = self.index["files"]["annual/adhika.profile"]

    def test_exact_request_and_followup_use_real_signed_dispatcher_and_render_canonical_preview(self):
        review = make_review()
        review.key = "s" * 32
        review.natural_lunar_preview = LiveReview.natural_lunar_preview.__get__(review)
        review.conn.transaction.side_effect = nullcontext
        review.conn.execute.return_value.fetchall.return_value = [(self.pin,)]
        review.conn.execute.return_value.fetchone.return_value = ("algorithm",)
        review.algorithm_provenance = True
        review.preference_draft = Mock(return_value=("proposal", "ticket", ts.TARGET_DAY, ts.PROFILE_WINDOW[1],
                                                      "Reviewed Adhika fixture", 0))
        transport = SimpleNamespace(approval=SimpleNamespace(owner=101, bot=102, start=0, profile="daily"))
        interpret = SimpleNamespace(offer=Mock(side_effect=AssertionError("unexpected model call")))

        def send(text, number):
            from dincharya.daily_live import dispatch

            update = {"update_id": number, "message": {"text": text, "date": int(IN.rtc_base.timestamp()),
                      "from": {"id": 101, "is_bot": False}, "chat": {"type": "private", "id": 101}}}
            relay = Mock()
            dispatch(review, transport, update, IN.rtc_base, relay, interpret)
            (body, signature), _ = relay.call_args
            self.assertEqual(relay.call_count, 1)
            self.assertEqual(body["command"]["update"], update)
            self.assertEqual(signature, sign(review.key, "command", body))

        prefs = PreferenceSnapshot(owner_scope="101", revision=0, settings={})
        with patch("dincharya.preference_review.load_preferences", return_value=prefs):
            send(ts.REQUEST.format("UAT Adhika", "Adhika"), 41001)
            review.reply.assert_called_once()
            self.assertEqual(review.reply.call_args.args[1], ts.CLARIFICATION)
            review.preference_draft.assert_not_called()
            send(ts.AUTOMATIC, 41002)
        self.assertEqual(review.reply.call_count, 1)
        args = review.preference_draft.call_args.args[-1]
        self.assertEqual(args, (101, 102, 41002, "UAT Adhika", self.pin, True,
                                ts.wall_time(9), [15], None))
        self.assertEqual(ts.TITLE, args[3])
        text = review.emit.call_args.args[2]["text"]
        self.assertEqual(text, "UAT Adhika\nLunar schedule at 9:00 AM\nReviewed Adhika fixture\n"
                               "First date: Mon, 25 Aug 2031, 9:00 AM (IST)\nReminders: 15 min before\n"
                               "Later dates are scheduled automatically until 14 October 2031, when the checked dates end.\n"
                               "Dates come from the reviewed astronomical calculation.")

    def test_exact_published_forecast_is_checked(self):
        suite = object.__new__(ts.TimeShiftAdhika.for_phase(IN))
        suite.publication = Mock(return_value=self.pin)
        forecast = {"profile": self.pin, "cycle": 391, "anchor": "2031-08-25", "selected_day": "2031-08-25",
                    "disposition": "selected", "margin_seconds": 24840, "identity": ts.FORECAST_IDENTITY}
        suite.state = {"lunar_forecast": {1: forecast}}
        self.assertEqual(suite.publish_forecast(), self.pin)
        forecast["selected_day"] = "2031-08-26"
        with self.assertRaises(AssertionError):
            suite.publish_forecast()

    def test_both_refusals_need_their_specific_selection_evidence(self):
        out = object.__new__(ts.TimeShiftAdhika.for_phase(OUT))
        out.h = Mock()
        cursor = out.h.admin.execute.return_value
        cursor.fetchone.side_effect = [(OUT.rtc_base,), (None,)]
        out.publish_forecast, out.ask, out.text = Mock(return_value=self.pin), Mock(), Mock(return_value=ts.SINGLE)
        out.state = {"proposal": {}, "occurrence": {}}
        expected = [(self.pin, *ts.PROFILE_WINDOW, ts.TARGET_DAY)]
        out.eligible_windows = Mock(side_effect=[expected, [(self.pin, *ts.PROFILE_WINDOW, None)]])
        out.out_of_horizon()
        cutoff = datetime.combine(ts.PROFILE_WINDOW[0], ts.wall_time.min, ts.IST)
        self.assertEqual([call.args for call in out.eligible_windows.call_args_list], [(cutoff,), (OUT.rtc_base,)])
        self.assertEqual(out.h.admin.execute.call_args.args[1],
                         (self.pin, *ts.PROFILE_WINDOW, ts.wall_time(9), OUT.rtc_base))
        cursor.fetchone.side_effect = [(OUT.rtc_base,)]
        out.eligible_windows.side_effect = [[]]
        with self.assertRaises(AssertionError):
            out.out_of_horizon()

        inside = object.__new__(ts.TimeShiftAdhika.for_phase(IN))
        inside.publish_forecast, inside.ask, inside.text = out.publish_forecast, Mock(), out.text
        inside.clocks = ts.check_clock_agreement(IN, clocks(), HOST)
        inside.state = {"proposal": {}, "occurrence": {}}
        inside.eligible_windows = Mock(side_effect=[[], expected])
        inside.ordinary_mismatch()
        cutoff = datetime.fromtimestamp(clocks()["postgres"], timezone.utc)
        self.assertEqual([call.args for call in inside.eligible_windows.call_args_list],
                         [(cutoff, "ordinary"), (cutoff,)])
        inside.eligible_windows.side_effect = [[], []]
        with self.assertRaises(AssertionError):
            inside.ordinary_mismatch()

    def test_positive_oracle_checks_exact_slot_and_due(self):
        suite = object.__new__(ts.TimeShiftAdhika.for_phase(IN))
        suite.index, suite.today = self.index, IN.rtc_base.date()
        suite.ask = Mock()
        suite.calendar_draft = Mock(return_value=SimpleNamespace(rule="test-rule"))
        suite.approve = Mock(return_value={"occurrences": ["test-occurrence"], "slots": ["test-slot"]})
        slot = {"occurrence": "test-occurrence", "minutes": 15, "due": "2031-08-25T03:15:00+00:00"}
        suite.state = {"lunar_profile": {self.pin: {}}, "slot": {"test-slot": slot},
                       "lunar_generic_occurrence": {1: {"rule": "test-rule", "profile": self.pin,
                           "occurrence": "test-occurrence", "identity": ts.FORECAST_IDENTITY}}}
        self.assertEqual(suite.positive()["slot_due_ist"], "2031-08-25T08:45:00+05:30")
        self.assertEqual(suite.calendar_draft.call_args.args[1].offsets, (15,))
        self.assertIn("Mon, 25 Aug 2031, 9:00 AM (IST)", suite.calendar_draft.call_args.kwargs["contains"])
        slot["due"] = "2031-08-25T03:30:00+00:00"
        with self.assertRaises(AssertionError):
            suite.positive()


class Manifest(TestCase):
    def test_manifest_matches_cases_and_guard(self):
        manifest = json.loads((ts.REPO / ts.MANIFEST).read_text())
        self.assertEqual(manifest["mode"], ts.PROFILE)
        self.assertEqual([c["id"] for c in manifest["cases"]], list(ts.CASES))
        self.assertTrue(all(c["expect"] == "pass" for c in manifest["cases"]))
        plan, _ = ts.render_plan(CANDIDATE)
        self.assertEqual(plan["sunrise_guard_seconds"], 300)
