from collections import Counter
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, Mock

from tools.uat.corpus import evaluate
from tools.uat.model import Refused, Target
from tools.uat.preview import MISSING_TIME, PreviewPlan, PreviewRunner, PreviewTelegram, approve_preview
from tools.uat.transport import Message


TARGET = Target(101, 102, "FixtureBot")
PLAN = PreviewPlan(date(2026, 12, 13), "123456abcdef")
RULE = "00000000-0000-4000-8000-000000000001"


class PreviewApprovalTests(unittest.TestCase):
    def test_exact_approval_excludes_confirm_and_overrides(self):
        now = datetime(2026, 12, 11, tzinfo=timezone.utc)
        manifest = PLAN.manifest(TARGET, (now + timedelta(minutes=30)).isoformat())
        original = json.dumps(manifest).encode()
        self.assertEqual(approve_preview(original, sha256(original).hexdigest(), TARGET, now)[0], PLAN)
        manifest["cases"][0]["turns"][1]["action"] = "confirm"
        tampered = json.dumps(manifest).encode()
        with self.assertRaises(Refused):
            approve_preview(tampered, sha256(tampered).hexdigest(), TARGET, now)
        with self.assertRaises(Refused):
            approve_preview(original, sha256(original).hexdigest(), TARGET, now + timedelta(hours=1))

    def test_integrates_all_113_original_cases_as_offline_evidence(self):
        from dincharya.local_intent import recognize

        counts = Counter(item["state"] for item in evaluate(recognize)["results"])
        self.assertEqual(counts, {"PASS": 107, "UNSUPPORTED": 6})


class PreviewTransportTests(unittest.IsolatedAsyncioTestCase):
    class CallbackTimeout(Exception):
        pass

    async def asyncSetUp(self):
        self.client = AsyncMock()
        self.client.send_message.side_effect = [NS(id=i) for i in (10, 20, 30)]
        self.client.get_me.return_value = NS(id=101, bot=False)
        self.client.return_value = NS(users=[NS(id=102, bot=True, username="FixtureBot", access_hash=17)],
                                      peer=NS(user_id=102))
        self.callback_request = Mock(return_value="cancel callback")
        self.adapter = PreviewTelegram(self.client, Mock(), Mock(return_value="pinned"), NS,
                                       ArithmeticError, plan=PLAN, callback_type=NS,
                                       callback_request=self.callback_request, callback_timeout=self.CallbackTimeout)
        self.case = PLAN.cases()[0]
        self.title = PLAN.title(self.case)

    def raw(self, title=None, callback="cancel/" + RULE, edited=False, ident=11, clock="02:10"):
        title = title or self.title
        if edited:
            text = f"Cancelled · {title}\n13 Dec 2026 · {clock} AM IST"
            markup = None
        else:
            text = f"{title}\nOnce · 13 Dec 2026 · {clock} AM IST\nReminders: none"
            markup = NS(rows=[NS(buttons=[NS(text="Confirm", type=NS(data=("confirm/"+RULE).encode(),requires_password=False)),
                                         NS(text="Cancel", type=NS(data=callback.encode(),requires_password=False))])])
        return NS(id=ident,out=False,sender_id=102,reply_to_msg_id=None,edit_date=edited,raw_text=text,
                  reply_markup=markup)

    def message(self, row):
        return Message(row.id,row.raw_text,self.adapter.buttons(row),row.reply_to_msg_id,bool(row.edit_date))

    async def test_reject_validates_same_message_and_sends_only_exact_cancel(self):
        await self.adapter.connect(TARGET)
        await self.adapter.send(self.case.turns[0].text, case=self.case)
        row = self.raw()
        self.client.get_messages.side_effect = [row, [], [], self.raw(edited=True)]
        await self.adapter.reject(self.case, self.message(row), 10, Mock())
        self.callback_request.assert_called_once_with(peer="pinned",msg_id=11,data=("cancel/"+RULE).encode())

    async def test_callback_timeout_reads_edit_without_repeating_callback(self):
        await self.adapter.connect(TARGET)
        await self.adapter.send(self.case.turns[0].text, case=self.case)
        self.client.side_effect = self.CallbackTimeout
        row = self.raw()
        self.client.get_messages.side_effect = [row, [], [], self.raw(edited=True)]
        self.assertFalse(await self.adapter.reject(self.case, self.message(row), 10, Mock()))
        self.callback_request.assert_called_once_with(peer="pinned",msg_id=11,data=("cancel/"+RULE).encode())

    async def test_callback_timeout_cannot_turn_an_inexact_edit_into_success(self):
        await self.adapter.connect(TARGET)
        await self.adapter.send(self.case.turns[0].text, case=self.case)
        self.client.side_effect = self.CallbackTimeout
        row = self.raw()
        self.client.get_messages.side_effect = [row, [], [], self.raw(edited=True,clock="02:30")]
        with self.assertRaisesRegex(Refused, "Unexpected edit"):
            await self.adapter.reject(self.case, self.message(row), 10, Mock())
        self.callback_request.assert_called_once()

    async def test_foreign_title_conflict_and_changed_payload_refused(self):
        row = self.raw(title="Real owner activity")
        with self.assertRaises(Refused):
            self.adapter.draft(self.case,(self.message(row),),10)
        row = self.raw()
        row.raw_text += "\nConflict: overlaps a genuine activity"
        with self.assertRaises(Refused):
            self.adapter.draft(self.case,(self.message(row),),10)
        row = self.raw()
        await self.adapter.connect(TARGET)
        await self.adapter.send(self.case.turns[0].text,case=self.case)
        self.client.get_messages.return_value = self.raw(callback="confirm/"+RULE)
        with self.assertRaises(Refused):
            await self.adapter.reject(self.case,self.message(row),10,Mock())
        self.callback_request.assert_not_called()

    async def test_unexpected_scheduling_input_does_not_send(self):
        await self.adapter.connect(TARGET)
        with self.assertRaises(Refused):
            await self.adapter.send("Cancel my real rule",case=self.case)
        self.client.send_message.assert_not_awaited()

    async def test_complete_runner_keeps_only_redacted_evidence(self):
        await self.adapter.connect(TARGET)
        self.adapter.connect = AsyncMock()
        self.adapter.check_idle = AsyncMock()
        self.adapter.receive = AsyncMock(side_effect=[
            (self.message(self.raw()),),(Message(21,MISSING_TIME),),
            (self.message(self.raw(title=PLAN.title(PLAN.cases()[1]), ident=31, clock="02:20")),),
        ])
        self.client.get_messages.side_effect = [self.raw(), self.raw(edited=True),
            self.raw(title=PLAN.title(PLAN.cases()[1]), ident=31, clock="02:20"),
            self.raw(title=PLAN.title(PLAN.cases()[1]), ident=31, clock="02:20", edited=True)]
        with TemporaryDirectory() as tmp:
            result = await PreviewRunner(self.adapter,TARGET,Path(tmp)/"STOP",spacing=0).run(PLAN.cases())
        self.assertEqual([row["state"] for row in result["results"]],["PASS","PASS"])
        self.assertEqual(self.callback_request.call_count,2)
        self.assertTrue(result["cleanup"]["disconnected"])
        self.assertFalse(result["cleanup"]["unresolved_proposal"])
        self.assertNotIn(RULE,json.dumps(result))
        self.assertIn("Cancelled · [test activity]",json.dumps(result,ensure_ascii=False))
