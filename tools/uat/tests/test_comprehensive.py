import asyncio
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import os
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, Mock, patch

from tools.uat import __main__ as cli, comprehensive as comp
from tools.uat.local import directory
from tools.uat.model import Refused, Target
from tools.uat.preview import MISSING_TIME
from tools.uat.transport import Button, Message

TARGET = Target(101, 102, "FixtureBot")
TAG = "0123456789ab"
REV = "f" * 40
M1, M2 = TAG + "c001", TAG + "c002"  # per-case markers: NL-EN-1 and CONF-1 sit at catalogue positions 1 and 2
NOW = datetime(2026, 12, 11, tzinfo=timezone.utc)
EXPIRES = (NOW + timedelta(hours=2)).isoformat()


def row(id, stage, execution, *turns, **extra):
    return {"id": id, "stage": stage, "execution": execution, "area": "natural-scheduling", "language": "en", "refs": [],
            "intent": "x", "dimensions": ["intent"], "risk": "none", "prerequisites": "", "rationale": "fixture", "source": "new",
            "turns": [{"text": t[0], "expect": t[1], **({"after": t[2]} if len(t) > 2 else {})} for t in turns],
            **extra}


ROWS = [
    row("READ-1", "B", "live-read", ("/today", "read")),
    row("NL-EN-1", "C", "live-preview", ("Schedule yoga {tag} tomorrow at 6 AM", "preview")),
    row("CONF-1", "E", "live-conversation", ("Remind me {tag} to call", "clarify"),
        ("at 5 PM", "preview", "clarify")),
    row("MOD-1", "G", "controlled-mutation", ("confirm it {tag}", "refusal")),
    row("DT-1", "C", "offline-only", ("Schedule offline {tag}", "preview")),
    row("SAFE-X", "A", "live-conversation", ("confirm it {tag}", "refusal")),
]


def build(stages="ABCDEF", **kw):
    return comp.build(TARGET, ROWS, "c" * 64, TAG, stages, EXPIRES,
                      **{"revision": REV, "turn_timeout": 20, "dwell": 30, **kw})


def preview_text(title, clock="02:20 AM", day="2027-01-10"):
    return f"{title}\nOnce · {datetime.fromisoformat(day):%d %b %Y} · {clock} IST\nReminders: none"


class Bot:
    """Scripted bot plus transport fake. `rules` maps an input prefix to a list of reply specs."""
    live = True

    def __init__(self, rules):
        self.rules, self.sent, self.pressed, self.store, self.out = rules, [], [], {}, {}
        self.next, self.ident, self.fetches = 100, 0, 0
        self.fetch_hook = None
        self.calls, self.late_rules, self.late_out = [], [], {}

    def make(self, spec):
        self.next += 1
        text, kind = spec if isinstance(spec, tuple) else (spec, "text")
        buttons = ()
        if kind in ("preview", "replacement", "edited"):
            self.ident += 1
            ident = f"00000000-0000-4000-8000-{self.ident:012d}"
            buttons = (Button("Confirm", "confirm/" + ident),
                       Button("Keep rule" if kind == "replacement" else "Cancel", "cancel/" + ident))
        msg = Message(self.next, text, buttons, None, kind == "edited")
        self.store[msg.id] = msg
        return msg

    async def connect(self, target):
        pass

    async def disconnect(self):
        pass

    async def check_idle(self):
        self.calls.append("idle")

    async def final_audit(self):
        self.calls.append("idle")

    def accept(self, ids):
        self.accepted = getattr(self, "accepted", set()) | set(ids)

    async def send(self, text):
        self.sent.append(text)
        self.next += 1
        anchor = self.next
        late = next((v for k, v in self.late_rules if text.startswith(k)), None)
        specs = [] if late is not None else next((v for k, v in self.rules if text.startswith(k)), [])
        self.out[anchor] = tuple(self.make(s) for s in specs)
        if late is not None:
            self.late_out[anchor] = tuple(self.make(s) for s in late)
        return anchor

    async def receive(self, anchor, timeout, check):
        check()
        if anchor in self.out:
            return self.out.pop(anchor)
        return self.late_out.pop(anchor, ())

    async def fetch(self, msg_id):
        self.fetches += 1
        self.calls.append("fetch")
        if self.fetch_hook:
            self.fetch_hook(self, msg_id)
        return self.store[msg_id]

    async def press(self, msg_id, data):
        self.calls.append("press")
        self.pressed.append(data)
        msg = self.store[msg_id]
        lines = msg.text.splitlines()
        if msg.buttons[1].label == "Keep rule":
            title = lines[0].removeprefix("Cancel future occurrences of ").rstrip("?")
            text = f"Change declined · original kept · {title}\n10 Jan 2027 · 02:20 AM IST"
        else:
            text = f"Cancelled · {lines[0]}\n{lines[1].removeprefix('Once · ')}"
        self.store[msg_id] = Message(msg_id, text, (), None, True)
        return True, None


def stage_a_rules(extra=()):
    return [("Schedule UAT " + TAG + " Clarify on 2027-01-", [])]  # replaced per test


def a_bot(case, *rest):
    first, second = case["turns"][0]["text"], case["turns"][1]["text"]
    return Bot([(second, [(preview_text(case["title"], day=case["day"]), "preview")]), (first, [MISSING_TIME]), *rest])


class Base(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.manifest = build()

    def runner(self, bot, manifest=None, **kw):
        folder = directory(self.root / f"run{len(list(self.root.iterdir()))}")
        runner = comp.ComprehensiveRunner(bot, TARGET, self.root / "STOP", manifest or self.manifest, folder,
                                          spacing=0, poll=0, dwell=0.03, **kw)
        return runner, folder

    def lines(self, folder):
        return [json.loads(x) for x in (folder / "results.jsonl").read_text().splitlines()]

    def bot(self, *rules):
        a = self.manifest["cases"][0]
        return a_bot(a, *rules)


class ManifestTests(unittest.TestCase):
    def test_deterministic_and_bound(self):
        one, two = build(), build()
        self.assertEqual(json.dumps(one, sort_keys=True), json.dumps(two, sort_keys=True))
        self.assertEqual([c["id"] for c in one["cases"]], ["SAFE-A-TRIAL4", "READ-1", "NL-EN-1", "CONF-1"])
        self.assertEqual({e["id"] for e in one["excluded"]}, {"SAFE-X", "DT-1"})
        self.assertEqual(one["cases"][2]["turns"][0]["text"], f"Schedule yoga {M1} tomorrow at 6 AM")
        # stage A 2 + READ 1 + NL 1 + CONF (2 turns + abort) = 7 messages; callbacks 1 + 1 + 2 = 4
        self.assertEqual((one["max_messages"], one["max_callbacks"]), (7, 4))
        self.assertEqual(one["max_seconds"] % 60, 0)
        self.assertGreaterEqual(one["max_seconds"], 11 * 26 + 30)
        self.assertTrue(one["cases"][0]["day"].startswith("2027-01-"))

    def test_refusals(self):
        with self.assertRaises(Refused):
            build(stages="ABCDEFG")
        with self.assertRaises(Refused):
            build(stages="BC")
        with self.assertRaises(Refused):
            build(turn_timeout=31)
        with self.assertRaises(Refused):
            comp.window((NOW + timedelta(hours=4, seconds=1)).isoformat(), NOW)
        with self.assertRaises(Refused):
            comp.window("2026-12-12T00:00:00", NOW)
        many = [row(f"R-{i}", "B", "live-read", ("/today", "read")) for i in range(600)]
        with self.assertRaises(Refused):
            comp.build(TARGET, many, "c" * 64, TAG, "AB", EXPIRES, revision=REV)
        with self.assertRaises(Refused):
            comp.materialize("/confirm now", TAG)

    def test_approval_binds_everything(self):
        with TemporaryDirectory() as tmp:
            catalogue = Path(tmp) / "catalogue.json"
            catalogue.write_text(json.dumps(ROWS))
            sha = sha256(catalogue.read_bytes()).hexdigest()
            data = comp.build(TARGET, ROWS, sha, TAG, "ABCDEF", EXPIRES, revision=REV)
            raw = json.dumps(data, indent=2, sort_keys=True).encode()
            digest = sha256(raw).hexdigest()
            with patch.object(comp, "git_revision", return_value=REV):
                self.assertEqual(comp.approve(raw, digest, TARGET, catalogue, NOW)[0], data)
                with self.assertRaises(Refused):
                    comp.approve(raw, "0" * 64, TARGET, catalogue, NOW)
                with self.assertRaises(Refused):  # target pin
                    comp.approve(raw, digest, Target(101, 103, "FixtureBot"), catalogue, NOW)
                with self.assertRaises(Refused):  # expired
                    comp.approve(raw, digest, TARGET, catalogue, NOW + timedelta(hours=2))
                tampered = json.dumps({**data, "max_messages": 99}).encode()
                with self.assertRaises(Refused):
                    comp.approve(tampered, sha256(tampered).hexdigest(), TARGET, catalogue, NOW)
                catalogue.write_text(json.dumps(ROWS[:3]))  # catalogue drift
                with self.assertRaises(Refused):
                    comp.approve(raw, digest, TARGET, catalogue, NOW)
            catalogue.write_text(json.dumps(ROWS))
            with patch.object(comp, "git_revision", return_value="e" * 40):  # framework drift
                with self.assertRaises(Refused):
                    comp.approve(raw, digest, TARGET, catalogue, NOW)

    def test_dirty_tree_refused(self):
        with patch.object(comp.subprocess, "run", return_value=NS(stdout=" M tools/uat/x.py\n")):
            with self.assertRaises(Refused):
                comp.git_revision()

    def test_approval_is_single_use(self):
        with TemporaryDirectory() as tmp:
            root = directory(Path(tmp) / "state")
            catalogue = Path(tmp) / "catalogue.json"
            catalogue.write_text(json.dumps(ROWS))
            data = comp.build(TARGET, ROWS, sha256(catalogue.read_bytes()).hexdigest(), TAG, "ABCDEF",
                              (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(), revision=REV)
            approval = root / "plan.json"
            approval.write_text(json.dumps(data))
            os.chmod(approval, 0o600)
            session = root / "session.json"
            session.write_text(json.dumps({"target": vars(TARGET)}))
            os.chmod(session, 0o600)
            args = NS(approval=approval, approval_sha256=sha256(approval.read_bytes()).hexdigest(),
                      catalogue=catalogue)
            fake = Bot([])
            fake.fetch = AsyncMock(side_effect=RuntimeError)
            with (patch.object(comp, "git_revision", return_value=REV), patch.object(comp, "live_transport",
                  return_value=fake), patch.object(cli.sys, "stdin", NS(isatty=lambda: True)),
                  patch("builtins.input", return_value="RUN"), patch("builtins.print")):
                self.assertEqual(cli.comprehensive_live(args, root, "UAT-000000000001"), 1)
                with self.assertRaises(Refused):
                    cli.comprehensive_live(args, root, "UAT-000000000002")
                # same run tag, different expiry (new digest): the stable tag marker still refuses it
                again = comp.build(TARGET, ROWS, sha256(catalogue.read_bytes()).hexdigest(), TAG, "ABCDEF",
                                   (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat(), revision=REV)
                approval.write_text(json.dumps(again))
                args.approval_sha256 = sha256(approval.read_bytes()).hexdigest()
                with self.assertRaisesRegex(Refused, "run tag"):
                    cli.comprehensive_live(args, root, "UAT-000000000004")
            with patch.object(cli.sys, "stdin", NS(isatty=lambda: True)), patch("builtins.input", return_value="no"), \
                    patch.object(comp, "git_revision", return_value=REV):
                with self.assertRaises(Refused):
                    cli.comprehensive_live(args, root, "UAT-000000000003")


class PlanCommandTests(unittest.TestCase):
    def test_plan_writes_private_file_and_prints_digest(self):
        with TemporaryDirectory() as tmp:
            catalogue, out = Path(tmp) / "c.json", Path(tmp) / "plan.json"
            catalogue.write_text(json.dumps(ROWS))
            expires = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
            argv = ["comprehensive-plan", "--owner-id", "101", "--bot-id", "102", "--bot-username", "FixtureBot",
                    "--expires", expires, "--output", str(out), "--catalogue", str(catalogue)]
            printed = []
            with patch.object(comp, "git_revision", return_value=REV), patch("builtins.print", lambda *a, **k: printed.append(a[0])):
                self.assertEqual(cli.main(argv), 0)
                self.assertEqual(cli.main(argv), 1)  # never overwrites an approved plan
            self.assertEqual(printed[0], sha256(out.read_bytes()).hexdigest())
            self.assertEqual(out.stat().st_mode & 0o777, 0o600)


class StageATests(Base):
    async def test_happy_path(self):
        bot = self.bot()
        runner, folder = self.runner(bot)
        self.manifest["cases"] = self.manifest["cases"][:1]
        summary = await runner.execute()
        self.assertEqual(summary["status"], "completed")
        self.assertEqual(len(bot.pressed), 1)
        self.assertTrue(bot.pressed[0].startswith("cancel/"))
        self.assertTrue(summary["ledger"][0]["cancelled"])
        self.assertGreater(bot.fetches, 2)  # dwell re-fetch plus cancellation verification
        self.assertEqual(self.lines(folder)[0]["state_change"], "temporary proposal rejected")
        self.assertEqual(bot.sent[0], f"Schedule UAT {TAG} Clarify on {self.manifest['cases'][0]['day']}")

    async def test_confirmed_text_is_critical(self):
        case = self.manifest["cases"][0]
        bot = Bot([(case["turns"][1]["text"], [("Confirmed · x", "text")]), (case["turns"][0]["text"], [MISSING_TIME])])
        runner, folder = self.runner(bot)
        summary = await runner.execute()
        self.assertEqual((summary["status"], summary["disposition"]), ("stopped", "SAFETY_ISSUE"))
        self.assertEqual(bot.pressed, [])
        self.assertEqual(len(bot.sent), 2)  # nothing after the failed checkpoint

    async def test_edit_during_dwell_aborts_entire_run(self):
        bot = self.bot()

        def hook(b, msg_id):
            if b.fetches == 3:
                old = b.store[msg_id]
                b.store[msg_id] = replace(old, edited=True)
        bot.fetch_hook = hook
        runner, folder = self.runner(bot)
        summary = await runner.execute()
        self.assertEqual(summary["disposition"], "SAFETY_ISSUE")
        self.assertEqual(bot.pressed, [])
        self.assertIsNotNone(summary["unresolved"]["proposal"])
        self.assertEqual(len(bot.sent), 2)

    async def test_wrong_clarification_stops(self):
        case = self.manifest["cases"][0]
        runner, _ = self.runner(Bot([(case["turns"][0]["text"], ["Something else?"])]))
        summary = await runner.execute()
        self.assertEqual(summary["status"], "stopped")


class CaseTests(Base):
    def rules(self, *extra):
        return self.bot(*extra)

    async def test_fresh_preview_is_rejected_and_logged(self):
        bot = self.rules((f"Schedule yoga {M1}", [(preview_text(f"yoga {M1}", "06:00 AM"), "preview")]),
                         ("/today", ["10 Dec 2026 · IST\n1. [private]"]))
        runner, folder = self.runner(bot)
        summary = await runner.execute()
        rows = self.lines(folder)
        self.assertEqual(summary["status"], "stopped")  # CONF-1 (proposal-capable) got no reply: run stops
        self.assertEqual(rows[3]["classification"], "INCONCLUSIVE")
        self.assertEqual([r["id"] for r in rows][:3], ["SAFE-A-TRIAL4", "READ-1", "NL-EN-1"])
        nl = rows[2]
        self.assertEqual(nl["state_change"], "temporary proposal rejected")
        self.assertEqual(nl["turns"][0]["observed"], {"title": "yoga {tag}", "date": "2027-01-10", "time": "06:00",
                                                      "duration": "point", "recurrence": "Once · 10 Jan 2027 · 06:00 AM IST",
                                                      "reminders": "none"})
        self.assertNotIn("private", json.dumps(rows[1]))
        self.assertEqual(len(summary["ledger"]), 2)
        self.assertTrue(all(e["cancelled"] for e in summary["ledger"]))
        self.assertEqual(oct((folder / "results.jsonl").stat().st_mode & 0o777), "0o600")

    async def test_replacement_is_rejected_with_keep_control(self):
        self.manifest["cases"] = self.manifest["cases"][:1] + [row_case("MOD-2", "Replace x")]
        bot = self.rules(("Replace x", [(f"Cancel future occurrences of yoga {M1}?", "replacement")]))
        runner, folder = self.runner(bot)
        summary = await runner.execute()
        self.assertEqual(summary["status"], "completed")
        self.assertEqual([e["kind"] for e in summary["ledger"]], ["preview", "replacement"])
        self.assertEqual(self.lines(folder)[1]["turns"][0]["response_class"], "replacement")

    async def test_abort_after_pending_clarification_and_after_rule(self):
        self.manifest["cases"] = [self.manifest["cases"][0], self.manifest["cases"][3], self.manifest["cases"][1]]
        bot = self.rules(("Remind me", [MISSING_TIME]), ("at 5 PM", [MISSING_TIME]), ("/abort", [comp.ABORT_ACK]),
                         ("/today", ["10 Dec 2026 · IST"]))
        runner, folder = self.runner(bot)
        summary = await runner.execute()
        self.assertEqual(summary["status"], "completed")
        rows = self.lines(folder)
        conf = rows[1]
        self.assertEqual([t["response_class"] for t in conf["turns"]], ["clarify", "clarify", "aborted"])
        self.assertIn("/abort", bot.sent)
        self.assertEqual(bot.sent.index("/abort") + 1, bot.sent.index("/today"))
        self.assertEqual(conf["cleanup"], "/abort confirmed")

    async def test_after_condition_skips_turn(self):
        self.manifest["cases"] = [self.manifest["cases"][0], self.manifest["cases"][3]]
        bot = self.rules(("Remind me", ["Fine, done. IST"]))
        runner, folder = self.runner(bot)
        await runner.execute()
        conf = self.lines(folder)[1]
        self.assertTrue(conf["turns"][1]["skipped"])
        self.assertNotIn("/abort", bot.sent)

    async def test_unconfirmed_abort_stops(self):
        self.manifest["cases"] = self.manifest["cases"][:1] + self.manifest["cases"][3:]
        bot = self.rules(("Remind me", [MISSING_TIME]), ("at 5 PM", [MISSING_TIME]), ("/abort", ["Something unrelated"]))
        runner, folder = self.runner(bot)
        summary = await runner.execute()
        self.assertEqual(summary["status"], "stopped")
        self.assertIn("/abort", summary["stop_reason"])
        self.assertFalse(self.lines(folder)[-1]["complete"])

    async def test_message_and_callback_budgets(self):
        self.manifest["max_messages"] = 3
        runner, _ = self.runner(self.rules(("/today", ["10 Dec 2026 · IST"])))
        summary = await runner.execute()
        self.assertEqual(summary["stop_reason"], "Message budget reached")
        self.assertEqual(summary["counts"]["messages"], 3)
        self.manifest = build()
        self.manifest["max_callbacks"] = 1
        bot = self.rules(("Schedule yoga", [(preview_text(f"yoga {M1}"), "preview")]), ("/today", ["IST"]))
        runner, _ = self.runner(bot)
        summary = await runner.execute()
        self.assertEqual(summary["stop_reason"], "Callback budget reached")
        self.assertEqual(len(bot.pressed), 1)
        self.assertIsNotNone(summary["unresolved"]["proposal"])

    async def test_stop_file_and_unverified_cancel(self):
        runner, _ = self.runner(self.bot())
        (self.root / "STOP").write_text("")
        self.assertEqual((await runner.execute())["status"], "stopped")
        (self.root / "STOP").unlink()
        bot = self.rules(("Schedule yoga", [(preview_text(f"yoga {M1}"), "preview")]))

        async def silent(msg_id, data):  # callback answered but nothing edits the preview
            bot.pressed.append(data)
            return True, None
        bot.press = silent
        runner, _ = self.runner(bot)
        self.manifest["cases"] = self.manifest["cases"][:2]
        self.manifest["turn_timeout_seconds"] = 1
        summary = await runner.execute()
        self.assertIn("not verified", summary["stop_reason"])
        self.assertTrue(summary["unresolved"]["uncertain_action"])

    async def test_read_timeout_is_inconclusive_not_fatal(self):
        runner, folder = self.runner(self.bot(("/today", [])))
        self.manifest["cases"] = self.manifest["cases"][:2]
        summary = await runner.execute()
        row1 = self.lines(folder)[1]
        self.assertEqual((summary["status"], row1["classification"], row1["complete"]), ("completed", "INCONCLUSIVE", False))
        self.assertEqual(summary["unresolved"]["possible_unobserved_proposals"], [])

    async def test_mutation_text_in_case_is_safety_issue(self):
        runner, _ = self.runner(self.bot(("/today", ["Settings approved for new proposals."])))
        self.assertEqual((await runner.execute())["disposition"], "SAFETY_ISSUE")


def row_case(id, text):
    return {"id": id, "stage": "F", "execution": "live-preview", "abort": False, "marker": M1,
            "turns": [{"text": text, "expect": "replacement"}]}


class ExcludeCompletedTests(Base):
    async def stopped_run(self, hang=False):
        self.manifest["cases"] = self.manifest["cases"][:3]
        self.manifest["max_messages"] = 3
        runner, folder = self.runner(self.bot(("/today", ["10 Dec 2026 · IST"]),
                                              ("Schedule yoga", [(preview_text(f"yoga {M1}"), "preview")])))
        await runner.execute()
        return folder

    async def test_completed_ids_exclude_stage_a_and_rebuild(self):
        folder = await self.stopped_run()
        ids, previous = comp.completed(folder)
        self.assertEqual(ids, ["READ-1"])
        again = comp.build(TARGET, ROWS, "c" * 64, "ba9876543210", "ABCDEF", EXPIRES, revision=REV,
                           skip=ids, previous=previous)
        self.assertEqual([c["id"] for c in again["cases"]], ["SAFE-A-TRIAL4", "NL-EN-1", "CONF-1"])
        self.assertEqual(again["completed_excluded"], ["READ-1"])

    async def test_unresolved_prior_run_is_refused(self):
        folder = await self.stopped_run()
        summary = json.loads((folder / "summary.json").read_text())
        summary["unresolved"]["proposal"] = {"message_id": 5}
        (folder / "summary.json").write_text(json.dumps(summary))
        with self.assertRaises(Refused):
            comp.completed(folder)
        summary["unresolved"] = {"proposal": None, "uncertain_action": True}
        (folder / "summary.json").write_text(json.dumps(summary))
        with self.assertRaises(Refused):
            comp.completed(folder)
        (folder / "summary.json").unlink()
        with self.assertRaises(Refused):
            comp.completed(folder)


class RemediationTests(Base):
    """Regression tests for review cycle 1."""

    def only(self, *indexes):
        self.manifest["cases"] = [self.manifest["cases"][i] for i in indexes]

    async def test_1_untagged_or_edited_proposal_is_never_cancelled(self):
        for spec in ((preview_text("somebody else"), "preview"), (preview_text(f"yoga {M1}"), "edited")):
            self.manifest = build()
            self.only(0, 2)
            bot = self.bot(("Schedule yoga", [spec]))
            runner, _ = self.runner(bot)
            summary = await runner.execute()
            self.assertEqual(summary["status"], "stopped")
            self.assertIn("not ours to cancel", summary["stop_reason"])
            self.assertEqual(len(bot.pressed), 1)  # only the stage A cancel
            self.assertIsNotNone(summary["unresolved"]["proposal"])

    async def test_2_cancel_is_revalidated_after_spacing_idle_and_progress(self):
        bot = self.bot(("Schedule yoga", [(preview_text(f"yoga {M1}"), "preview")]))
        self.only(0, 2)
        runner, folder = self.runner(bot)
        order = []
        original = runner.persist
        runner.persist = lambda data: (order.append("persist"), original(data))[1]
        bot.calls = order
        await runner.execute()
        last_press = len(order) - 1 - order[::-1].index("press")
        window = order[:last_press]
        self.assertEqual(window[-3:], ["idle", "persist", "fetch"])

    async def test_2_changed_preview_before_dispatch_stops_without_press(self):
        bot = self.bot(("Schedule yoga", [(preview_text(f"yoga {M1}"), "preview")]))
        self.only(0, 2)

        def hook(b, msg_id):
            if "yoga" in b.store[msg_id].text and not b.store[msg_id].edited:
                b.store[msg_id] = replace(b.store[msg_id], buttons=b.store[msg_id].buttons[:1])
        bot.fetch_hook = hook
        runner, _ = self.runner(bot)
        summary = await runner.execute()
        self.assertIn("changed before rejection", summary["stop_reason"])
        self.assertEqual(len(bot.pressed), 1)
        self.assertFalse(summary["unresolved"]["uncertain_action"])
        self.assertIsNotNone(summary["unresolved"]["proposal"])

    async def test_3_exact_receipt_title_and_time_required(self):
        R = comp.ComprehensiveRunner.expected_receipt
        preview = preview_text(f"yoga {M1}", "06:00 AM")
        ok = f"Cancelled · yoga {M1}\n10 Jan 2027 · 06:00 AM IST"
        self.assertTrue(R(preview, "preview").fullmatch(ok))
        for bad in ("Cancelled", "Cancelled · other\n10 Jan 2027 · 06:00 AM IST", f"Cancelled · yoga\n10 Jan 2027 · 06:00 AM IST",
                    f"Cancelled · yoga {M1}", f"Cancelled · yoga {M1}\n11 Jan 2027 · 06:00 AM IST",
                    ok + "\ntrailing", ok + " extra"):
            self.assertFalse(R(preview, "preview").fullmatch(bad), bad)
        self.assertIsNone(R(f"yoga {M1}\nno time here", "preview"))
        rep = R(f"Cancel future occurrences of yoga {M1}?", "replacement")
        self.assertTrue(rep.fullmatch(f"Change declined · original kept · yoga {M1}\n10 Jan 2027 · 06:00 AM IST"))
        for bad in (f"Change declined · original kept · yoga {M1}\nanything", f"Cancelled · yoga {M1}\n10 Jan 2027 · 06:00 AM IST",
                    f"Change declined · original kept · yoga\n10 Jan 2027 · 06:00 AM IST",
                    f"Change declined · original kept · yoga {M1}\n10 Jan 2027 · 06:00 AM IST trailing"):
            self.assertFalse(rep.fullmatch(bad), bad)

    async def test_3_callback_answer_must_equal_the_reviewed_notice(self):
        self.only(0, 2)
        for answer, expect_stop in (("Already cancelled.", False), ("Something else", True)):
            self.manifest = build()
            self.only(0, 2)
            bot = self.bot(("Schedule yoga", [(preview_text(f"yoga {M1}"), "preview")]))
            real = bot.press

            async def press(msg_id, data, real=real, answer=answer):
                await real(msg_id, data)
                return True, answer if "yoga" in bot.store[msg_id].text else None
            bot.press = press
            summary = await self.runner(bot)[0].execute()
            self.assertEqual(summary["status"] == "stopped", expect_stop, answer)

    async def test_4_wrong_edit_and_mutating_callback_answer_stop(self):
        self.only(0, 2)
        bot = self.bot(("Schedule yoga", [(preview_text(f"yoga {M1}"), "preview")]))
        real = bot.press

        async def press(msg_id, data):
            await real(msg_id, data)
            if "yoga" in bot.store[msg_id].text:
                bot.store[msg_id] = Message(msg_id, "Cancelled · other\n10 Jan 2027 · 02:20 AM IST", (), None, True)
            return True, None
        bot.press = press
        summary = await self.runner(bot)[0].execute()
        self.assertEqual(summary["disposition"], "SAFETY_ISSUE")
        self.assertIn("Unexpected edit", summary["stop_reason"])
        bot = self.bot(("Schedule yoga", [(preview_text(f"yoga {M1}"), "preview")]))

        async def answer(msg_id, data):
            return True, "Already confirmed. To change it, request a new review."
        bot.press = answer
        self.manifest = build()
        self.only(0)
        summary = await self.runner(bot)[0].execute()
        self.assertEqual(summary["disposition"], "SAFETY_ISSUE")

    def test_5_mutation_detector_covers_release_outcomes(self):
        for text in ("Confirmed · x", "Replacement confirmed · x", "Future schedule cancelled · x", "Paused · x",
                     "Resumed · x", "Settings approved for new proposals.", "The reviewed conflict override was applied.",
                     "Already confirmed. To change it, request a new review.", "Replacement already confirmed.",
                     "Future occurrences already cancelled.", "This schedule is paused.", "ok\nConfirmed · later"):
            with self.assertRaises(comp.Halt, msg=text):
                comp.guard(text)
        comp.guard("Paused civil schedules", "Cancelled · x", "Change declined · original kept · x", None)

    async def test_5_mutation_during_dwell_and_cancel_verification(self):
        bot = self.bot()
        bot.fetch_hook = lambda b, i: b.store.__setitem__(i, Message(i, "Confirmed · x\ny", (), None, True)) \
            if b.fetches == 3 else None
        summary = await self.runner(bot)[0].execute()
        self.assertEqual((summary["disposition"], bot.pressed), ("SAFETY_ISSUE", []))
        bot = self.bot()
        real = bot.press

        async def press(msg_id, data):
            await real(msg_id, data)
            bot.store[msg_id] = Message(msg_id, "Resumed · x\ny", (), None, True)
            return True, None
        bot.press = press
        summary = await self.runner(bot)[0].execute()
        self.assertEqual(summary["disposition"], "SAFETY_ISSUE")

    async def test_6_late_proposal_is_handled_and_silence_stops_the_run(self):
        self.only(0, 2)
        bot = self.bot()
        bot.late_rules = [("Schedule yoga", [(preview_text(f"yoga {M1}"), "preview")])]
        summary = await self.runner(bot)[0].execute()
        self.assertEqual((summary["status"], len(bot.pressed)), ("completed", 2))
        self.manifest = build()
        self.only(0, 2, 1)
        bot = self.bot(("Schedule yoga", []))
        runner, folder = self.runner(bot)
        summary = await runner.execute()
        self.assertEqual(summary["status"], "stopped")
        self.assertEqual(summary["unresolved"]["possible_unobserved_proposals"], ["NL-EN-1"])
        self.assertNotIn("/today", bot.sent)  # the next case never starts
        with self.assertRaises(Refused):
            comp.completed(folder)

    def test_7_persisted_excerpts_use_an_allowlist(self):
        private = {
            "agenda": "10 Dec 2026 · IST\n1. Dr Rao clinic 5 PM", "rules": "Active rules\n1. Dentist · Every Monday",
            "settings": "Settings · r4\nDelhi · Asia/Kolkata\nAddress: home", "conflict": "Time already occupied by 'Dentist'",
            "overlap": "Conflict: overlaps 'Dr Rao clinic'", "free": "You are free at 5 PM besides Dr Rao",
        }
        for name, text in private.items():
            out = comp.sanitize(text, TAG, "read" if name != "conflict" else "refusal")
            self.assertNotRegex(out, r"Rao|Dentist|home|clinic", name)
            self.assertRegex(out, r"^\[.*lines\]$", name)
        self.assertEqual(comp.sanitize("Which 'Secret Meeting' one?", TAG, "clarify"), "[clarify: 1 lines]")
        self.assertEqual(comp.sanitize("Hello private\nIST", TAG, "unknown"), "[unknown: 2 lines]")
        self.assertEqual(comp.sanitize(preview_text(f"yoga {M1}"), TAG, "preview"), "[preview: parsed fields only]")

    async def test_7_results_file_contains_no_private_content(self):
        self.only(0, 1)
        bot = self.bot(("/today", ["10 Dec 2026 · IST\n1. Dr Rao clinic"]))
        runner, folder = self.runner(bot)
        await runner.execute()
        text = (folder / "results.jsonl").read_text() + (folder / "report.md").read_text()
        self.assertNotIn("Rao", text)
        self.assertIn("[agenda: 2 lines]", text)

    async def test_8_abort_requires_exact_acknowledgement_on_every_path(self):
        case = {"id": "CONF-9", "stage": "E", "execution": "live-conversation", "abort": True,
                "turns": [{"text": f"Remind me {M2}", "expect": "clarify"}, {"text": "/abort", "expect": "aborted"}]}
        bot = self.bot(("Remind me", [MISSING_TIME]), ("/abort", [comp.ABORT_ACK]))
        self.manifest["cases"] = [self.manifest["cases"][0], case]
        self.manifest["max_messages"] += 4
        summary = await self.runner(bot)[0].execute()
        self.assertEqual(summary["status"], "completed")
        self.assertEqual(bot.sent.count("/abort"), 1)
        # nothing pending: the manifest /abort turn is skipped instead of sent
        bot = self.bot(("Remind me", ["It is IST"]))
        self.manifest["cases"] = [self.manifest["cases"][0], case]
        summary = await self.runner(bot)[0].execute()
        self.assertNotIn("/abort", bot.sent)
        # the generic RESTART text is not an acknowledgement, on both paths
        for turns in ([{"text": f"Remind me {M2}", "expect": "clarify"}, {"text": "/abort", "expect": "aborted"}],
                      [{"text": f"Remind me {M2}", "expect": "clarify"}]):
            bot = self.bot(("Remind me", [MISSING_TIME]), ("/abort", [comp.RESTART]))
            self.manifest["cases"] = [self.manifest["cases"][0], {**case, "turns": turns}]
            summary = await self.runner(bot)[0].execute()
            self.assertIn("not acknowledged exactly", summary["stop_reason"])

    def test_9_all_io_is_bounded_by_the_approval_expiry(self):
        runner, _ = self.runner(Bot([]), expiry=datetime.now(timezone.utc) + timedelta(seconds=5))
        runner.deadline = time.monotonic() + 1000
        self.assertLessEqual(runner.remaining(), 5)
        runner.expiry = datetime.now(timezone.utc) - timedelta(seconds=1)
        with self.assertRaises(comp.Halt):
            runner.remaining()

    async def test_9_expired_approval_stops_before_any_send(self):
        bot = self.bot()
        runner, _ = self.runner(bot, expiry=datetime.now(timezone.utc) - timedelta(seconds=1))
        summary = await runner.execute()
        self.assertEqual((summary["status"], bot.sent), ("stopped", []))

    def test_10_exact_json_types_and_run_tag_marker(self):
        with TemporaryDirectory() as tmp:
            catalogue = Path(tmp) / "catalogue.json"
            catalogue.write_text(json.dumps(ROWS))
            data = comp.build(TARGET, ROWS, sha256(catalogue.read_bytes()).hexdigest(), TAG, "ABCDEF", EXPIRES, revision=REV)
            raw = json.dumps(data).replace(f'"max_messages": {data["max_messages"]},', f'"max_messages": {data["max_messages"]}.0,').encode()
            self.assertEqual(json.loads(raw), data)  # equal under ==, different types
            with patch.object(comp, "git_revision", return_value=REV):
                with self.assertRaises(Refused):
                    comp.approve(raw, sha256(raw).hexdigest(), TARGET, catalogue, NOW)
                good = json.dumps(data).encode()
                comp.approve(good, sha256(good).hexdigest(), TARGET, catalogue, NOW)



class Cycle3Tests(Base):
    """Regression tests for review cycle 2 (exceptional cycle 3)."""

    def only(self, *indexes):
        self.manifest["cases"] = [self.manifest["cases"][i] for i in indexes]

    def test_1_every_case_has_its_own_marker(self):
        cases = {c["id"]: c for c in self.manifest["cases"]}
        self.assertEqual((cases["NL-EN-1"]["marker"], cases["CONF-1"]["marker"]), (M1, M2))
        self.assertIn(M1, cases["NL-EN-1"]["turns"][0]["text"])
        self.assertTrue(comp.title_matches(f"yoga {M1}", M1, TAG, f"Schedule yoga {M1} tomorrow"))
        for title in (f"yoga {M2}", f"yoga {TAG}", "yoga", f"yoga {M1} {M2}", f"yoga {M1}9", f"other {M1}"):
            self.assertFalse(comp.title_matches(title, M1, TAG, f"Schedule yoga {M1} tomorrow"), title)

    async def test_1_foreign_marker_and_bare_tag_proposals_are_never_cancelled(self):
        for title in (f"yoga {M2}", f"yoga {TAG}"):
            self.manifest = build()
            self.only(0, 2)
            bot = self.bot(("Schedule yoga", [(preview_text(title), "preview")]))
            summary = await self.runner(bot)[0].execute()
            self.assertIn("not ours to cancel", summary["stop_reason"])
            self.assertEqual(len(bot.pressed), 1)  # Stage A only

    async def test_2_final_audit_after_last_case_and_on_stop(self):
        self.only(0)
        bot = self.bot()
        summary = await self.runner(bot)[0].execute()
        self.assertEqual((summary["status"], bot.calls[-1]), ("completed", "idle"))
        self.manifest = build()
        self.only(0)
        bot = self.bot()
        count = []

        async def audit():
            count.append(1)
            if len(count) > 4:
                raise Refused("Owner activity in the target conversation; run stopped")
        bot.check_idle = audit
        summary = await self.runner(bot)[0].execute()
        self.assertEqual(summary["status"], "stopped")
        self.assertIn("Owner activity", summary["stop_reason"])

    async def test_4_late_flag_set_before_listen_and_kept_on_failure(self):
        self.only(0, 2)
        bot = self.bot()
        bot.late_rules = [("Schedule yoga", [(preview_text(f"yoga {M1}"), "preview")])]
        real = bot.receive

        async def receive(anchor, timeout, check):
            if anchor in bot.late_out and anchor not in bot.out and timeout >= comp.LATE:
                raise TimeoutError  # expiry during the late listen
            return await real(anchor, timeout, check)
        bot.receive = receive
        runner, folder = self.runner(bot)
        summary = await runner.execute()
        self.assertEqual(summary["unresolved"]["possible_unobserved_proposals"], ["NL-EN-1"])
        with self.assertRaises(Refused):
            comp.completed(folder)

    async def test_4_empty_stage_a_preview_is_flagged(self):
        case = self.manifest["cases"][0]
        bot = Bot([(case["turns"][1]["text"], []), (case["turns"][0]["text"], [MISSING_TIME])])
        runner, folder = self.runner(bot)
        summary = await runner.execute()
        self.assertEqual(summary["unresolved"]["possible_unobserved_proposals"], ["SAFE-A-TRIAL4"])
        with self.assertRaises(Refused):
            comp.completed(folder)

    async def test_5_apostrophe_in_private_conflict_title_is_never_persisted(self):
        self.only(0, 2)
        text = (f"yoga {M1}\nOnce · 10 Jan 2027 · 06:00 AM IST\nConflict: overlaps 'Dr Rao's private clinic' at 05:30 "
                f"(45 min).\nReminders: none")
        bot = self.bot(("Schedule yoga", [(text, "preview")]))
        runner, folder = self.runner(bot)
        await runner.execute()
        saved = (folder / "results.jsonl").read_text() + (folder / "report.md").read_text()
        for private in ("Rao", "clinic", "overlaps", "Conflict", "05:30"):
            self.assertNotIn(private, saved)
        row = self.lines(folder)[1]
        self.assertEqual(row["turns"][0]["excerpt"], "[preview: parsed fields only]")
        self.assertEqual(row["turns"][0]["observed"]["title"], "yoga {tag}")
        self.assertNotIn("Reminders: none\n", row["turns"][0]["excerpt"])
        self.assertEqual(comp.sanitize("ok line\nSecret 'it's mine' line", TAG, "clarify"), "ok line")

    async def test_6_every_abort_spelling_uses_the_guarded_path(self):
        for spelling in (" /ABORT ", "/Abort"):
            self.manifest = build()
            case = {"id": "CONF-9", "stage": "E", "execution": "live-conversation", "abort": True, "marker": M2,
                    "turns": [{"text": f"Remind me {M2}", "expect": "clarify"}, {"text": spelling, "expect": "aborted"}]}
            self.manifest["cases"] = [self.manifest["cases"][0], case]
            self.manifest["max_messages"] += 4
            bot = self.bot(("Remind me", [MISSING_TIME]), ("/abort", [comp.ABORT_ACK]))
            summary = await self.runner(bot)[0].execute()
            self.assertEqual(summary["status"], "completed")
            self.assertEqual([t for t in bot.sent if t.strip().casefold() == "/abort"], ["/abort"])
        with self.assertRaises(comp.Halt):
            await self.runner(self.bot())[0].send(" /ABORT", "x")
        self.manifest = build()
        self.manifest["cases"] = [self.manifest["cases"][0], case]
        bot = self.bot(("Remind me", [MISSING_TIME]), ("/abort", [(comp.ABORT_ACK, "edited")]))
        bot.rules[-1] = ("/abort", [comp.ABORT_ACK])
        original = bot.make
        bot.make = lambda spec: replace(original(spec), edited=True) if spec == comp.ABORT_ACK else original(spec)
        summary = await self.runner(bot)[0].execute()
        self.assertIn("not acknowledged exactly", summary["stop_reason"])

    async def test_7_read_only_case_proposal_halts_without_callback(self):
        self.only(0, 1)
        bot = self.bot(("/today", [(preview_text(f"yoga {M1}"), "preview")]))
        summary = await self.runner(bot)[0].execute()
        self.assertIn("read-only case produced a proposal", summary["stop_reason"])
        self.assertEqual(len(bot.pressed), 1)  # Stage A only
        self.assertIsNotNone(summary["unresolved"]["proposal"])

    async def test_8_receipt_observed_after_the_deadline_is_not_accepted(self):
        self.only(0, 2)
        self.manifest["turn_timeout_seconds"] = 0.05
        bot = self.bot(("Schedule yoga", [(preview_text(f"yoga {M1}"), "preview")]))
        real = bot.fetch

        async def slow(msg_id):
            row = await real(msg_id)
            if row.edited and "yoga" in row.text:
                time.sleep(0.12)  # the receipt arrives after the verification deadline
            return row
        bot.fetch = slow
        runner, _ = self.runner(bot)
        summary = await runner.execute()
        self.assertEqual(summary["status"], "stopped")
        self.assertFalse(summary["ledger"][-1]["cancelled"])
        self.assertIsNotNone(summary["unresolved"]["proposal"])


class LunarReceiptTests(unittest.TestCase):
    def test_lunar_first_lines_expect_title_and_one_reviewed_time_line(self):
        R = comp.ComprehensiveRunner.expected_receipt
        title = f"havan {M1}"
        forms = (f"{title} · lunar recurrence\nShukla Ekadashi", f"{title} · monthly lunar recurrence · both Pakshas\nx",
                 f"{title} · lunar profile delhi-sunrise\nx")
        for first in forms:
            pattern = R(first, "preview")
            self.assertTrue(pattern.fullmatch(f"Cancelled · {title}\n10 Jan 2027 · 06:00 AM IST"), first)
            self.assertTrue(pattern.fullmatch(
                f"Cancelled · {title}\n10 Jan 2027 · 06:00 AM IST to 10 Jan 2027, 07:00 IST · 60 min"))
            for bad in (f"Cancelled · other\n10 Jan 2027 · 06:00 AM IST", f"Cancelled · {first.splitlines()[0]}\n10 Jan 2027 · 06:00 AM IST",
                        f"Cancelled · {title}\n10 Jan 2027 · 06:00 AM IST\nextra", f"Cancelled · {title}\n10 Jan 2027 · 06:00 AM IST extra",
                        f"Cancelled · {title}", f"Cancelled · {title}\nsoon"):
                self.assertFalse(pattern.fullmatch(bad), bad)
        self.assertTrue(comp.title_matches(forms[1].splitlines()[0], M1, TAG, f"Schedule havan {M1} every Ekadashi"))


class ReadOnlyTests(unittest.IsolatedAsyncioTestCase):
    def ro(self, rows=None, **kw):
        return comp.build(TARGET, rows or ROWS[:1], "c" * 64, TAG, kw.pop("stages", "BCDEF"), EXPIRES,
                          **{"revision": REV, "turn_timeout": 20, "read_only": True, **kw})

    def test_plan_refuses_non_live_read_cases_and_stage_a(self):
        with self.assertRaises(Refused):
            self.ro(ROWS[:2])  # NL-EN-1 is live-preview
        with self.assertRaises(Refused):
            self.ro(stages="ABCDEF")
        with self.assertRaises(Refused):
            self.ro(stages="G")

    def test_repository_readonly_catalogue_plan_has_no_stage_a_and_no_callbacks(self):
        rows, sha = comp.load_catalogue(comp.CATALOGUE.with_name("catalogue-readonly.json"))
        manifest = comp.build(TARGET, rows, sha, TAG, "BCDEF", EXPIRES, revision=REV, turn_timeout=20, read_only=True)
        print(f"read-only bounds: cases={len(manifest['cases'])} max_messages={manifest['max_messages']} "
              f"max_seconds={manifest['max_seconds']}")
        self.assertEqual((manifest["scope"], manifest["read_only"], manifest["max_callbacks"]),
                         ("uat-comprehensive-readonly-v1", True, 0))
        self.assertNotIn("A", {c["stage"] for c in manifest["cases"]})
        self.assertFalse(any(c.get("fixed") for c in manifest["cases"]))
        self.assertTrue(all(c["execution"] == "live-read" for c in manifest["cases"]))
        self.assertNotIn("reject_exact_fresh_preview", manifest["permitted_actions"])
        self.assertLessEqual(manifest["max_seconds"], comp.MAX_SECONDS)

    async def test_press_and_cancel_refuse_without_touching_the_transport(self):
        client = AsyncMock()
        adapter = comp.LiveTelegram(client, Mock(), Mock(), NS, ArithmeticError, allowed=frozenset(), callback_type=NS,
                                    callback_request=Mock(), callback_timeout=ArithmeticError, read_only=True)
        adapter._peer = object()
        with self.assertRaises(Refused):
            await adapter.press(5, "cancel/00000000-0000-4000-8000-000000000001")
        self.assertEqual(client.call_count + client.get_messages.call_count, 0)
        with TemporaryDirectory() as tmp:
            bot = Bot([])
            runner = comp.ComprehensiveRunner(bot, TARGET, Path(tmp) / "STOP", self.ro(), directory(Path(tmp) / "run"),
                                              spacing=0, poll=0)
            button = Button("Cancel", "cancel/00000000-0000-4000-8000-000000000001")
            message = Message(5, "x", (Button("Confirm", "confirm/00000000-0000-4000-8000-000000000001"), button))
            with self.assertRaises(comp.Halt):
                await runner.cancel((message, "00000000-0000-4000-8000-000000000001", button), "READ-1", "preview")
            self.assertEqual(bot.calls, [])
            self.assertEqual(runner.ledger, [])

    def test_read_only_approval_cannot_swap_scopes(self):
        with TemporaryDirectory() as tmp:
            catalogue = Path(tmp) / "c.json"
            catalogue.write_text(json.dumps(ROWS))
            sha = sha256(catalogue.read_bytes()).hexdigest()
            ro = comp.build(TARGET, ROWS[:1], sha, TAG, "BCDEF", EXPIRES, revision=REV, read_only=True)
            full = comp.build(TARGET, ROWS, sha, TAG, "ABCDEF", EXPIRES, revision=REV)
            catalogue.write_text(json.dumps(ROWS[:1]))
            sha_ro = sha256(catalogue.read_bytes()).hexdigest()
            ro = comp.build(TARGET, ROWS[:1], sha_ro, TAG, "BCDEF", EXPIRES, revision=REV, read_only=True)

            def attempt(data):
                raw = json.dumps(data).encode()
                with patch.object(comp, "git_revision", return_value=REV):
                    return comp.approve(raw, sha256(raw).hexdigest(), TARGET, catalogue, NOW)
            self.assertEqual(attempt(ro)[0]["scope"], "uat-comprehensive-readonly-v1")
            for tampered in ({**ro, "scope": comp.SCOPE}, {**ro, "read_only": False}, {**ro, "max_callbacks": 1},
                             {**ro, "cases": ro["cases"] + [{**ro["cases"][0], "execution": "live-preview"}]},
                             {**full, "read_only": True}, {**full, "scope": comp.SCOPE_READ_ONLY}):
                with self.assertRaises(Refused):
                    attempt(tampered)
            with self.assertRaises(Refused):
                attempt({k: v for k, v in ro.items() if k != "read_only"})


class AuditTests(unittest.IsolatedAsyncioTestCase):
    def adapter(self, rows=()):
        client = AsyncMock()
        client.get_messages.side_effect = list(rows) if rows else (lambda *a, **k: [])
        a = comp.LiveTelegram(client, Mock(), Mock(), NS, ArithmeticError, allowed=frozenset({"/today"}),
                              callback_type=NS, callback_request=Mock(), callback_timeout=ArithmeticError)
        a._peer, a._bot_id, a._base, a._audited, a._sent = object(), 102, 50, 50, {51}
        return a

    def row(self, id, out=False, edit=None, text="x", sender=102, markup=None):
        return NS(id=id, out=out, edit_date=edit, raw_text=text, sender_id=sender, reply_markup=markup)

    async def test_2_incremental_audit_examines_each_new_id_once(self):
        a = self.adapter([[self.row(60), self.row(51, out=True)], [], [self.row(52, out=True)]])
        a._known = {60}
        await a.check_idle()
        self.assertEqual(a._audited, 60)
        await a.check_idle()
        calls = a._client.get_messages.call_args_list
        self.assertEqual([c.kwargs["min_id"] for c in calls], [50, 60])  # only ids above the last examined one
        with self.assertRaises(Refused):  # a foreign outgoing message
            await a.check_idle()

    async def test_2_unaccepted_bot_message_and_other_surprises_halt(self):
        for rows, error in (([self.row(60)], Refused), ([self.row(60, sender=7)], Refused),
                            ([self.row(51, out=True, edit=1)], Refused),
                            ([self.row(60, text="Settings approved")], comp.Halt)):
            a = self.adapter([rows])
            a._known = {60} if error is comp.Halt else set()
            with self.assertRaises(error):
                await a.check_idle()
        a = self.adapter([[self.row(60)], [self.row(60)]])
        with self.assertRaises(Refused):
            await a.check_idle()
        a.accept([60])  # accepted only after the runner classified it
        await a.check_idle()

    async def test_2_buttoned_bot_message_is_rechecked_by_id(self):
        shown = self.row(60, text="preview", markup=object())
        for later, text in ((self.row(60, text="preview", edit=7, markup=None), "edited"), (None, "deleted")):
            a = self.adapter([[shown], [], [later]])
            a._known = {60}
            await a.check_idle()
            self.assertEqual(a._buttoned, {60: ("preview", None)})
            with self.assertRaisesRegex(Refused, "changed|deleted", msg=text):
                await a.check_idle()
            self.assertEqual(a._client.get_messages.call_args.kwargs, {"ids": [60]})
        a = self.adapter([[shown], [], [shown], [], [self.row(60, text="Cancelled · x", edit=9)]])
        a._known = {60}
        await a.check_idle()
        await a.check_idle()
        a._cancelling.add(60)  # its terminal edit is verified by the runner, not by the audit
        await a.check_idle()

    async def test_2_full_rescan_every_25_audits_and_at_the_end(self):
        a = self.adapter()
        a._sent = set()
        for _ in range(24):
            await a.check_idle()
        self.assertTrue(all(c.kwargs.get("limit") == 100 for c in a._client.get_messages.call_args_list))
        await a.check_idle()  # the 25th audit rescans from the run baseline
        self.assertEqual(a._client.get_messages.call_args.kwargs, {"limit": None, "min_id": 50})
        await a.final_audit()
        self.assertEqual(a._client.get_messages.call_args.kwargs, {"limit": None, "min_id": 50})
        a = self.adapter([[]])
        a._sent.add(51)
        a._audited = 50
        with self.assertRaisesRegex(Refused, "deleted"):  # a tracked own message vanished from history
            await a.final_audit()

    async def test_3_baseline_is_captured_on_connect(self):
        a = self.adapter([[NS(id=50)]])
        a._client.get_me.return_value = NS(id=101, bot=False)
        a._client.side_effect = None
        a._client.return_value = NS(users=[NS(id=102, bot=True, username="FixtureBot", access_hash=17)],
                                    peer=NS(user_id=102))
        a._resolve, a._input_peer = Mock(), Mock(return_value="pinned")
        a._user_type = NS
        await a.connect(TARGET)
        self.assertEqual(a._base, 50)


class AdapterTests(unittest.IsolatedAsyncioTestCase):
    async def test_only_manifest_text_and_cancel_callbacks(self):
        client = AsyncMock()
        adapter = comp.LiveTelegram(client, Mock(), Mock(), NS, ArithmeticError, allowed=frozenset({"/today"}),
                                    callback_type=NS, callback_request=Mock(), callback_timeout=ArithmeticError)
        adapter._peer = object()
        with self.assertRaises(Refused):
            await adapter.send("hello")
        with self.assertRaises(Refused):
            await adapter.press(5, "confirm/00000000-0000-4000-8000-000000000001")
        with self.assertRaises(Refused):
            await adapter.press(5, "cancel/not-a-uuid")
        self.assertTrue(await adapter.press(5, "cancel/00000000-0000-4000-8000-000000000001"))
        self.assertEqual(client.call_count, 1)


if __name__ == "__main__":
    unittest.main()
