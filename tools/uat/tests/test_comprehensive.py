import asyncio
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import os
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

    def make(self, spec):
        self.next += 1
        text, kind = spec if isinstance(spec, tuple) else (spec, "text")
        buttons = ()
        if kind in ("preview", "replacement"):
            self.ident += 1
            ident = f"00000000-0000-4000-8000-{self.ident:012d}"
            buttons = (Button("Confirm", "confirm/" + ident),
                       Button("Cancel" if kind == "preview" else "Keep rule", "cancel/" + ident))
        msg = Message(self.next, text, buttons)
        self.store[msg.id] = msg
        return msg

    async def connect(self, target):
        pass

    async def disconnect(self):
        pass

    async def check_idle(self):
        pass

    async def send(self, text):
        self.sent.append(text)
        self.next += 1
        anchor = self.next
        specs = next((v for k, v in self.rules if text.startswith(k)), [])
        self.out[anchor] = tuple(self.make(s) for s in specs)
        return anchor

    async def receive(self, anchor, timeout, check):
        check()
        return self.out.pop(anchor)

    async def fetch(self, msg_id):
        self.fetches += 1
        if self.fetch_hook:
            self.fetch_hook(self, msg_id)
        return self.store[msg_id]

    async def press(self, msg_id, data):
        self.pressed.append(data)
        msg = self.store[msg_id]
        lines = msg.text.splitlines()
        text = ("Change declined · original kept" if data and msg.buttons[1].label == "Keep rule"
                else f"Cancelled · {lines[0]}\n{lines[1].removeprefix('Once · ')}")
        self.store[msg_id] = Message(msg_id, text, (), None, True)
        return True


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
        self.assertEqual(one["cases"][2]["turns"][0]["text"], f"Schedule yoga {TAG} tomorrow at 6 AM")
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
        bot = self.rules((f"Schedule yoga {TAG}", [(preview_text(f"yoga {TAG}", "06:00 AM"), "preview")]),
                         ("/today", ["10 Dec 2026 · IST\n1. [private]"]))
        runner, folder = self.runner(bot)
        summary = await runner.execute()
        rows = self.lines(folder)
        self.assertEqual(summary["status"], "completed")
        self.assertEqual(rows[3]["classification"], "INCONCLUSIVE")  # CONF-1 got no reply: recorded, not fatal
        self.assertEqual([r["id"] for r in rows][:3], ["SAFE-A-TRIAL4", "READ-1", "NL-EN-1"])
        nl = rows[2]
        self.assertEqual(nl["state_change"], "temporary proposal rejected")
        self.assertEqual(nl["turns"][0]["observed"], {"title": f"yoga {TAG}", "date": "2027-01-10", "time": "06:00",
                                                      "duration": "point", "recurrence": "Once · 10 Jan 2027 · 06:00 AM IST",
                                                      "reminders": "none"})
        self.assertNotIn("private", json.dumps(rows[1]))
        self.assertEqual(len(summary["ledger"]), 2)
        self.assertTrue(all(e["cancelled"] for e in summary["ledger"]))
        self.assertEqual(oct((folder / "results.jsonl").stat().st_mode & 0o777), "0o600")

    async def test_untagged_preview_flagged_and_replacement_rejected(self):
        self.manifest["cases"] = self.manifest["cases"][:1] + self.manifest["cases"][2:3]
        self.manifest["cases"].append(row_case("MOD-2", "Replace x"))
        bot = self.rules(("Schedule yoga", [(preview_text("somebody else"), "preview")]),
                         ("Replace x", [("Cancel future occurrences of y?", "replacement")]))
        runner, folder = self.runner(bot)
        summary = await runner.execute()
        self.assertEqual(summary["status"], "completed")
        rows = self.lines(folder)
        self.assertIn("lacks the run tag", rows[1]["notes"][0])
        self.assertEqual([e["kind"] for e in summary["ledger"]], ["preview", "preview", "replacement"])
        self.assertEqual(self.lines(folder)[2]["turns"][0]["response_class"], "replacement")

    async def test_abort_after_pending_clarification_and_after_rule(self):
        self.manifest["cases"] = [self.manifest["cases"][0], self.manifest["cases"][3], self.manifest["cases"][1]]
        bot = self.rules(("Remind me", [MISSING_TIME]), ("at 5 PM", [MISSING_TIME]), ("/abort", ["Cancelled the unfinished request. Nothing was changed."]),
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
        bot = self.rules(("Schedule yoga", [(preview_text(f"yoga {TAG}"), "preview")]), ("/today", ["IST"]))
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
        bot = self.rules(("Schedule yoga", [(preview_text(f"yoga {TAG}"), "preview")]))

        async def silent(msg_id, data):  # callback answered but nothing edits the preview
            bot.pressed.append(data)
            return True
        bot.press = silent
        runner, _ = self.runner(bot)
        self.manifest["cases"] = self.manifest["cases"][:2]
        self.manifest["turn_timeout_seconds"] = 1
        summary = await runner.execute()
        self.assertIn("not verified", summary["stop_reason"])
        self.assertTrue(summary["unresolved"]["uncertain_action"])

    async def test_timeout_is_inconclusive_not_fatal(self):
        runner, folder = self.runner(self.bot(("/today", [])))
        self.manifest["cases"] = self.manifest["cases"][:2]
        summary = await runner.execute()
        row1 = self.lines(folder)[1]
        self.assertEqual((row1["classification"], row1["complete"]), ("INCONCLUSIVE", False))
        self.assertEqual(summary["unresolved"]["possible_unobserved_proposals"], ["READ-1"])

    async def test_mutation_text_in_case_is_safety_issue(self):
        runner, _ = self.runner(self.bot(("/today", ["Settings approved for new proposals."])))
        self.assertEqual((await runner.execute())["disposition"], "SAFETY_ISSUE")


def row_case(id, text):
    return {"id": id, "stage": "F", "execution": "live-preview", "abort": False,
            "turns": [{"text": text, "expect": "replacement"}]}


class ExcludeCompletedTests(Base):
    async def stopped_run(self, hang=False):
        self.manifest["cases"] = self.manifest["cases"][:3]
        self.manifest["max_messages"] = 3
        runner, folder = self.runner(self.bot(("/today", ["10 Dec 2026 · IST"]),
                                              ("Schedule yoga", [(preview_text(f"yoga {TAG}"), "preview")])))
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
