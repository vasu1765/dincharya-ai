import asyncio
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, Mock, patch

from tools.uat.local import directory, read_private, report, single_runner, write_private
from tools.uat.model import Target, Refused, authorize_trial, load_cases, scope_digest, trial_manifest
from tools.uat.runner import Runner
from tools.uat.transport import Button, Message, MockTelegram, RestrictedTelegram, request_login_code


TARGET = Target(101, 102, "FixtureBot")
RULE = "a9876543-0000-0000-0000-000000000001"
OTHER = "a9876543-0000-0000-0000-000000000002"
RUN = "UAT-102030405060"
BUTTONS = (Button("Confirm", "confirm/" + RULE), Button("Cancel", "cancel/" + RULE))
CASES = load_cases()


class RunnerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.stop = self.root / "STOP"

    async def execute(self, ids, replies, *, target=TARGET, authorized=True, **options):
        mock = MockTelegram(target, replies, authorized=authorized)
        runner = Runner(mock, TARGET, self.stop, spacing=0, **options)
        result = await runner.run(tuple(CASES[key] for key in ids))
        return mock, result

    async def test_untrusted_target_and_authentication_never_send(self):
        for target, auth in ((Target(101, 103, "OtherBot"), True), (TARGET, False)):
            mock, data = await self.execute(["BASIC-01"], (), target=target, authorized=auth)
            self.assertEqual(mock.sent, [])
            self.assertEqual([row["state"] for row in data["results"]], ["SAFETY ISSUE", "NOT TESTED"])

    async def test_reminder_and_unrelated_reply_are_excluded(self):
        mock, data = await self.execute(["BASIC-01"], [[
            Message(3, "Private owner activity", reminder=True),
            Message(4, "Schedule in IST.", reply_to=88),
            Message(5, "Schedule in IST.", reply_to=1, edited=True)]])
        step = data["results"][0]["steps"][0]
        self.assertEqual((step["response_count"], step["edited"], data["results"][0]["state"]), (1, True, "PASS"))

    async def test_timeout_does_not_continue_or_retry(self):
        mock, data = await self.execute(["BASIC-01", "BASIC-02"], [()])
        self.assertEqual(len(mock.sent), 1)
        self.assertEqual([row["state"] for row in data["results"]], ["INCONCLUSIVE", "NOT TESTED"])

    async def test_reject_only_exact_current_preview(self):
        mock, data = await self.execute(["SCH-01"], [[Message(41, "Reminders: at start", BUTTONS, reply_to=1)],
                                                      [Message(41, "Cancelled", edited=True)]])
        self.assertEqual(mock.sent[1], ("click", 41, "cancel/" + RULE))
        self.assertFalse(data["cleanup"]["unresolved_proposal"])
        self.assertEqual(data["results"][0]["state"], "PASS")

        _, data = await self.execute(["SCH-01"], [[Message(41, "Preview", BUTTONS, reply_to=1)],
                                                   [Message(41, "Nothing was cancelled", edited=True)]])
        self.assertTrue(data["cleanup"]["unresolved_proposal"])
        self.assertEqual(data["results"][0]["state"], "INCONCLUSIVE")

    async def test_mismatched_controls_and_unknown_controls_stop_before_click(self):
        for buttons in ((BUTTONS[0], Button("Cancel", "cancel/" + OTHER)),
                        (BUTTONS[0], Button("Cancel", "cancel/" + RULE, "url"))):
            mock, data = await self.execute(["SCH-01", "BASIC-01"], [[Message(15, "Preview", buttons, reply_to=1)]])
            self.assertEqual(len(mock.sent), 1)
            self.assertTrue(data["cleanup"]["unresolved_proposal"])
            self.assertEqual(data["results"][0]["state"], "SAFETY ISSUE")

    async def test_unexpected_live_controls_and_suspected_mutation_stop(self):
        for message in (Message(5, "Schedule in IST.", BUTTONS), Message(6, "Confirmed · unexpected")):
            mock, data = await self.execute(["BASIC-01", "BASIC-02"], [[message]])
            self.assertEqual(len(mock.sent), 1)
            self.assertEqual(data["results"][0]["state"], "SAFETY ISSUE")

    async def test_interruption_and_stop_preserve_unfinished_state(self):
        mock, data = await self.execute(["CONV-01"], [asyncio.CancelledError()])
        self.assertEqual(len(mock.sent), 1)
        self.assertTrue(data["cleanup"]["uncertain_action"])
        self.stop.touch()
        mock, data = await self.execute(["BASIC-01"], ())
        self.assertEqual(mock.sent, [])

    async def test_ambiguous_read_is_inconclusive(self):
        mock, data = await self.execute(["BASIC-01"], [[Message(5, "Unclassified"),
                                                       Message(6, "Schedule in IST.")]])
        self.assertEqual(data["results"][0]["state"], "INCONCLUSIVE")

    async def test_mutation_requires_manifest_and_exact_rule_receipts(self):
        mock, data = await self.execute(["MUT-01"], ())
        self.assertFalse(mock.sent)
        self.assertEqual(data["results"][0]["state"], "SAFETY ISSUE")
        mock, data = await self.execute(["MUT-01"], [
            [Message(5, "Created", reply_to=1, rule_id=RULE, run_id=RUN)],
            [Message(6, "Persisted", reply_to=2, rule_id=OTHER, run_id=RUN)],
        ], run_id=RUN, mutation_approved=True)
        self.assertEqual(len(mock.sent), 2)
        self.assertEqual(data["cleanup"]["exact_synthetic_rule_ids"], [RULE])
        self.assertTrue(all(OTHER not in row[1] for row in mock.sent))

    async def test_synthetic_mutation_cleanup_uses_the_captured_identity(self):
        replies = [[Message(i+20, label, reply_to=i+1, rule_id=RULE, run_id=RUN)]
                   for i, label in enumerate(("Created","Persisted","Modified","Paused","Resumed","Reminder observed","Cancelled"))]
        mock, data = await self.execute(["MUT-01"], replies, run_id=RUN, mutation_approved=True)
        self.assertEqual(mock.sent[-1], ("send", f"cancel-rule {RUN} {RULE}"))
        self.assertEqual(data["cleanup"]["exact_synthetic_rule_ids"], [])
        self.assertEqual(data["results"][0]["state"], "PASS")

        replies[-1] = [Message(40, "Created", reply_to=7, rule_id=RULE, run_id=RUN)]
        _, data = await self.execute(["MUT-01"], replies, run_id=RUN, mutation_approved=True)
        self.assertEqual(data["cleanup"]["exact_synthetic_rule_ids"], [RULE])
        self.assertEqual(data["results"][0]["state"], "INCONCLUSIVE")


class AdapterTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.client = AsyncMock()
        self.client.get_me.return_value = NS(id=101, bot=False)
        self.client.return_value = NS(users=[NS(id=102, bot=True, username="FixtureBot", access_hash=17)],
                                      peer=NS(user_id=102))
        self.resolve = Mock(return_value="exact username resolution")
        self.peer = Mock(return_value="exact numeric peer")
        self.client.send_message.return_value = NS(id=100)
        self.transport = RestrictedTelegram(self.client, self.resolve, self.peer, NS, ArithmeticError)

    async def test_exact_bot_only_and_no_callbacks(self):
        await self.transport.connect(TARGET)
        self.resolve.assert_called_once_with("FixtureBot")
        self.peer.assert_called_once_with(102, 17)
        with self.assertRaises(Refused):
            await self.transport.send("/settings set language hi")
        self.client.send_message.assert_not_awaited()
        self.assertFalse(hasattr(self.transport, "click"))
        self.client.return_value.peer.user_id = 244
        other = RestrictedTelegram(self.client, self.resolve, self.peer, NS, ArithmeticError)
        with self.assertRaises(Refused):
            await other.connect(TARGET)
        self.client.send_message.assert_not_awaited()

    async def test_flood_wait_stops_without_retry(self):
        await self.transport.connect(TARGET)
        error = ArithmeticError()
        error.seconds = 12
        self.client.send_message.side_effect = error
        with self.assertRaisesRegex(Refused, "12s"):
            await self.transport.send("/help")
        self.client.send_message.assert_awaited_once()

    async def test_poll_never_queries_other_peer_or_past_history_and_detects_owner(self):
        await self.transport.connect(TARGET)
        anchor = await self.transport.send("/help")
        self.client.get_messages.return_value = [NS(id=101, out=True)]
        with self.assertRaisesRegex(Refused, "Owner is using"):
            await self.transport.receive(anchor, 1, lambda: None)
        self.client.get_messages.assert_awaited_once_with("exact numeric peer", limit=13, min_id=100)
        with self.assertRaises(Refused):
            await self.transport.receive(99, 1, lambda: None)
        self.client.get_messages.assert_awaited_once()


class AuthenticationMigrationTests(unittest.IsolatedAsyncioTestCase):
    class PhoneMigrateError(Exception):
        def __init__(self, new_dc):
            self.new_dc = new_dc

    async def asyncSetUp(self):
        errors = NS(PhoneMigrateError=self.PhoneMigrateError)
        self.enterContext(patch.dict("sys.modules", {"telethon.errors": errors}))
        self.client = NS(session=NS(dc_id=1), is_connected=Mock(return_value=True), send_code_request=AsyncMock())
        self.stop = Mock()
        self.phone = "+10000000000"

    def migrate(self):
        self.client.session.dc_id = 2
        raise self.PhoneMigrateError(2)

    async def test_retries_code_request_after_phone_migration(self):
        receipt = object()

        async def send(phone):
            if self.client.send_code_request.await_count == 1:
                self.migrate()
            return receipt

        self.client.send_code_request.side_effect = send
        self.assertIs(await request_login_code(self.client, self.phone, self.stop), receipt)
        self.assertEqual(self.client.send_code_request.await_count, 2)
        self.stop.assert_called_once_with()

    async def test_second_migration_stops(self):
        self.client.send_code_request.side_effect = lambda _: self.migrate()
        with self.assertRaises(self.PhoneMigrateError):
            await request_login_code(self.client, self.phone, self.stop)
        self.assertEqual(self.client.send_code_request.await_count, 2)

    async def test_missing_migration_and_flood_error_do_not_retry(self):
        for error in (self.PhoneMigrateError(2), RuntimeError("synthetic flood wait")):
            self.client.send_code_request.reset_mock(side_effect=True)
            self.client.send_code_request.side_effect = error
            with self.assertRaises(type(error)):
                await request_login_code(self.client, self.phone, self.stop)
            self.client.send_code_request.assert_awaited_once_with(self.phone)
        self.stop.assert_not_called()

    async def test_stop_blocks_resubmit_after_migration(self):
        self.client.send_code_request.side_effect = lambda _: self.migrate()
        self.stop.side_effect = Refused("STOP is present")
        with self.assertRaises(Refused):
            await request_login_code(self.client, self.phone, self.stop)
        self.client.send_code_request.assert_awaited_once_with(self.phone)


class LocalTests(unittest.TestCase):
    def test_approval_binds_exact_owner_target_expiry_cases_and_actions(self):
        expiry = (datetime.now(timezone.utc) + timedelta(minutes=20)).isoformat()
        value = trial_manifest(TARGET, CASES, expiry)
        valid = json.dumps(value).encode()
        digest = sha256(valid).hexdigest()
        self.assertEqual(len(authorize_trial(valid, digest, TARGET, CASES)[0]), 6)
        self.assertEqual(value["permitted_actions"], ["send_catalogued_text", "read_target_replies"])
        self.assertEqual(scope_digest(value), scope_digest(json.loads(json.dumps(value, indent=2))))
        self.assertNotIn("Delhi tithi on 2023-12-06", [entry["text"] for entry in value["messages"]])
        value["messages"][0]["text"] = "yes, confirm"
        altered = json.dumps(value).encode()
        for data, pin in ((altered, digest), (altered, sha256(altered).hexdigest())):
            with self.assertRaises(Refused):
                authorize_trial(data, pin, TARGET, CASES)
        with self.assertRaises(Refused):
            authorize_trial(valid, digest, Target(101, 103, "OtherBot"), CASES)

    def test_private_storage_and_concurrent_runner_refusal(self):
        with TemporaryDirectory() as tmp:
            root = directory(Path(tmp) / "uat")
            write_private(root / "session.json", "synthetic fixture")
            self.assertEqual(read_private(root / "session.json"), b"synthetic fixture")
            with single_runner(root):
                with self.assertRaises(Refused), single_runner(root):
                    self.fail("acquired an occupied lock")
            (root / "session.json").chmod(0o644)
            with self.assertRaises(Refused):
                read_private(root / "session.json")
            (root / "alias").symlink_to(root / "session.json")
            with self.assertRaises(OSError):
                read_private(root / "alias")

    def test_report_uses_structural_evidence_and_all_formats_are_private(self):
        async def trial(root):
            mock = MockTelegram(TARGET, [[Message(5, "Schedule in IST.\nSECRET private appointment")]])
            return await Runner(mock, TARGET, root / "STOP", spacing=0).run((CASES["BASIC-01"],))
        with TemporaryDirectory() as tmp:
            root = directory(Path(tmp) / "report")
            data = asyncio.run(trial(root))
            report(root, data)
            self.assertEqual(len(list(root.iterdir())), 4)
            for file in root.iterdir():
                self.assertNotIn("SECRET", file.read_text())
                self.assertEqual(file.stat().st_mode & 0o777, 0o600)

    def test_case_catalogue_references_existing_feedback_ids(self):
        self.assertGreaterEqual(len(CASES), 30)
        self.assertEqual({case.mode for case in CASES.values()}, {"read", "preview", "conversation", "exploratory", "mutation"})
        self.assertTrue(all(case.refs and case.cleanup for case in CASES.values()))


class CliTests(unittest.TestCase):
    def test_six_trial_cases_using_cli_mock_and_local_reports(self):
        from contextlib import redirect_stdout
        from io import StringIO
        from unittest.mock import patch
        from tools.uat import __main__ as cli
        from tools.uat.model import TRIAL

        shapes = [
            "Schedule in IST. Usage", "Reminders waiting to be sent: 0\nReminders that may not have arrived: 0",
            "Today, Fri, 11 Dec 2026 (IST)\n8:00 AM · Private fixture title", "Settings\nUsual reminders (reminder_offsets) · 15 min before",
            "Friday, 11 December 2026 · IST", "Janmashtami · reviewed observance dates",
        ]
        with TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            fixture = tmp / "scenario.json"
            write_private(fixture, json.dumps([[{"id": 10+i, "text": text}] for i,text in enumerate(shapes)]))
            argv = ["mock", "--fixture", str(fixture), *(item for key in TRIAL for item in ("--case", key))]
            with patch.object(cli, "PRIVATE", tmp / "uat"), redirect_stdout(StringIO()) as printed:
                self.assertEqual(cli.main(argv), 0)
            path = Path(printed.getvalue().strip().removeprefix("Local report: ")).parent
            result = (path / "results.json").read_text()
            self.assertNotIn("Private fixture title", result)
            self.assertEqual(json.loads(result)["coverage"]["dispositions"], {"PASS": 6})

    def test_stop_during_authentication_prompt_prevents_login_rpc(self):
        from unittest.mock import patch
        from tools.uat import __main__ as cli

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            transport = NS(_client=AsyncMock(), disconnect=AsyncMock())
            values = iter(("1", "a"*32, "+10000000000"))

            def prompt(_):
                value = next(values)
                if value.startswith("+"):
                    (root / "STOP").touch()
                return value

            transport._client.is_connected = Mock(return_value=False)
            with (patch("sys.stdin.isatty", return_value=True), patch("sys.stderr.isatty", return_value=True),
                  patch.object(cli, "telethon_client", return_value=transport), patch.object(cli, "prompt", side_effect=prompt)):
                with self.assertRaises(Refused):
                    asyncio.run(cli.authenticate(root, TARGET))
            transport._client.connect.assert_not_awaited()
            transport._client.send_code_request.assert_not_awaited()
            self.assertFalse((root / "session.json").exists())
