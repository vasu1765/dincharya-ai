"""Stage 1 lunar regression: EXISTING QUALIFICATION AND AUTHORITY BOUNDARIES (offline, gateway/application layer).

LAYER: gateway and application (Python). The approval authority lives in three places, all above PostgreSQL:
  * telegram-gateway/lunar_handlers.py   authorized(): owner id, private chat, not a bot, not an edited message;
  * dincharya/lunar_service.py            signed command envelope (command key vs tick key), review tokens, opaque handles;
  * dincharya/lunar_runtime.py            validate_test_bot / build_service owner pin (gateway owner must equal the database owner).
No artificial database test is written for these. (The database-side boundary, a forged owner or origin being refused by
beta.ui_decide / beta.ui_owner, is exercised by the existing native tests/lunar_acceptance.sql and is not duplicated.)

Only the Telegram network is simulated (the real python-telegram-bot SDK processes real Update objects through the real
handlers). Tests that need the SDK skip, and say so, if the SDK is missing.
"""
import importlib.util
from pathlib import Path
import sys
import unittest
from unittest.mock import MagicMock, Mock, patch

from dincharya.lunar_service import LunarService, ReviewTokens, envelope
import test_lunar_development as base

ROOT = Path(__file__).resolve().parents[4]
SDK = importlib.util.find_spec("telegram") is not None
OWNER = 101
REVIEW = "R" * 24


def service_without_storage():
    blocked = Mock(side_effect=AssertionError("storage must not be reached by an unauthorized command"))
    service = LunarService(blocked, blocked, blocked,
                           {"synthetic": True, "astronomy_enabled": False, "fixtures": {}},
                           "a" * 64, "b" * 64, "c" * 64)
    return service, blocked


class SignedCommandBoundaryTests(unittest.TestCase):
    """LABEL AB-1x: the signed envelope decides who may approve, before any storage or calendar work."""

    APPROVALS = (
        {"operation": "approve_rule", "token": "x"}, {"operation": "approve", "token": "x"},
        {"operation": "reject", "token": "x"},
        {"operation": "confirm_lunar_draft", "review": REVIEW}, {"operation": "cancel_lunar_draft", "review": REVIEW},
    )

    def test_AB_10_worker_tick_key_cannot_approve_any_decision_operation(self):
        service, blocked = service_without_storage()
        for command in self.APPROVALS:
            with self.subTest(operation=command["operation"]):
                value, signature = envelope("b" * 64, command, "ab10")
                self.assertEqual(service.handle(value, signature), {"status": "denied"})
        blocked.assert_not_called()

    def test_AB_11_unsigned_forged_and_stale_envelopes_cannot_approve(self):
        service, blocked = service_without_storage()
        command = self.APPROVALS[0]
        value, _ = envelope("a" * 64, command, "ab11")
        self.assertEqual(service.handle(value, "0" * 64), {"status": "denied"})
        self.assertEqual(service.handle(value, None), {"status": "denied"})
        stale, signature = envelope("a" * 64, command, "ab11b", clock=lambda: 1)
        self.assertEqual(service.handle(stale, signature), {"status": "denied"})
        value["command"] = {**command, "token": "y"}
        self.assertEqual(service.handle(value, envelope("a" * 64, command, "ab11")[1]), {"status": "denied"})
        blocked.assert_not_called()

    def test_AB_12_body_identity_fields_never_become_authority(self):
        service, blocked = service_without_storage()
        for extra in ({"user_id": OWNER}, {"owner_id": OWNER}, {"bot_id": 7}, {"force": True}):
            command = {"operation": "approve", "token": "x", **extra}
            value, signature = envelope("a" * 64, command, "ab12")
            result = service.handle(value, signature)
            self.assertEqual(result["status"], "unavailable")
            self.assertNotIn("approved", str(result))
        blocked.assert_not_called()

    def test_AB_13_review_token_from_another_key_or_tampered_is_unreadable(self):
        issuer = ReviewTokens("c" * 64)
        token = issuer.issue({"request": 1, "fingerprint": "f", "stage": "rule"})
        self.assertEqual(issuer.read(token)["request"], 1)
        with self.assertRaises(Exception):
            ReviewTokens("d" * 64).read(token)
        with self.assertRaises(Exception):
            issuer.read(token + "x")
        service, blocked = service_without_storage()
        value, signature = envelope("a" * 64, {"operation": "approve", "token": token + "x"}, "ab13")
        self.assertEqual(service.handle(value, signature)["status"], "unavailable")
        blocked.assert_not_called()

    def test_AB_14_distinct_strong_keys_are_required(self):
        with self.assertRaises(ValueError):
            LunarService(None, None, None, {}, "a" * 64, "a" * 64, "c" * 64)
        with self.assertRaises(ValueError):
            LunarService(None, None, None, {}, "a" * 64, "b" * 64, "short")


@unittest.skipUnless(base.AVAILABLE, "optional pinned astronomy dependencies")
class DevelopmentApprovalBoundaryTests(unittest.TestCase):
    """LABEL AB-2x: an opaque review handle is the only way to approve, and only once decided one way."""

    def setUp(self):
        base.ReviewTests.setUp(self)

    def test_AB_20_unknown_foreign_or_malformed_handle_cannot_approve(self):
        base.draft(self.service)
        for handle in ("Z" * 24, "", "../x", 7, None):
            with self.subTest(handle=handle):
                result = base.call(self.service, {"operation": "confirm_lunar_draft", "review": handle}, "ab20")
                self.assertEqual(result["status"], "withheld")
        self.owner.decide.assert_not_called()
        self.assertEqual(self.owner.mock_calls, [])

    def test_AB_21_approve_after_cancel_is_refused_and_cancel_after_approve_is_refused(self):
        review = base.draft(self.service)["review"]
        self.assertEqual(base.call(self.service, {"operation": "cancel_lunar_draft", "review": review}, "ab21a")["status"],
                         "rejected")
        again = base.confirm(self.service, review, "ab21b")
        self.assertEqual(again["status"], "withheld")
        self.assertIn("already_decided", again["reply"])
        self.assertEqual(self.owner.mock_calls, [])

    def test_AB_22_extra_fields_in_an_approval_command_are_refused(self):
        review = base.draft(self.service)["review"]
        result = base.call(self.service, {"operation": "confirm_lunar_draft", "review": review, "user_id": OWNER}, "ab22")
        self.assertEqual(result["status"], "withheld")
        self.assertIn("invalid_review", result["reply"])
        self.assertEqual(self.owner.mock_calls, [])

    def test_AB_23_development_mode_refuses_the_acceptance_only_operations(self):
        value, signature = envelope("a" * 64, {"operation": "approve", "token": "x"}, "ab23")
        self.assertEqual(self.service.handle(value, signature), {"status": "denied"})
        self.assertEqual(self.owner.mock_calls, [])


class RuntimeOwnerPinTests(unittest.TestCase):
    """LABEL AB-3x: the gateway owner and bot pins must equal the database owner before a service is built."""

    def config(self, owner_id=OWNER):
        return {"owner_id": owner_id, "connections": {k: {"user": "u_" + k} for k in ("owner", "calculator", "worker")},
                "catalog": {"synthetic": True, "astronomy_enabled": False, "fixtures": {}},
                "command_key": "a" * 64, "tick_key": "b" * 64, "review_key": "c" * 64}

    def test_AB_30_gateway_owner_differing_from_database_owner_is_rejected(self):
        from dincharya.lunar_runtime import build_service
        connection = MagicMock()
        connection.__enter__.return_value.execute.return_value.fetchone.return_value = (999,)
        with patch("dincharya.lunar_runtime.connection_factory", return_value=lambda: connection):
            with self.assertRaises(ValueError):
                build_service(self.config())

    def test_AB_31_malformed_owner_or_shared_database_login_is_rejected_before_connecting(self):
        from dincharya.lunar_runtime import build_service
        with patch("dincharya.lunar_runtime.connection_factory") as factory:
            for config in (self.config(owner_id=True), self.config(owner_id=0), self.config(owner_id="101")):
                with self.subTest(owner=config["owner_id"]), self.assertRaises(ValueError):
                    build_service(config)
            shared = self.config()
            shared["connections"] = {k: {"user": "same"} for k in ("owner", "calculator", "worker")}
            with self.assertRaises(ValueError):
                build_service(shared)
            factory.assert_not_called()

    def test_AB_32_test_bot_pin_rejects_wrong_owner_wrong_token_and_bad_types(self):
        from dincharya.lunar_runtime import validate_test_bot
        info = {"token": "123456:" + "x" * 24, "owner_id": OWNER, "bot_id": 123456}
        validate_test_bot(info, OWNER)
        for changed in (dict(info, owner_id=202), dict(info, token="different"), dict(info, owner_id=True),
                        dict(info, bot_id=654321), dict(info, extra=1)):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                validate_test_bot(changed, OWNER)

    def test_AB_33_live_delivery_needs_explicit_approval_even_for_the_owner(self):
        from dincharya.lunar_runtime import build_service
        with patch("dincharya.lunar_runtime.connection_factory") as factory:
            with self.assertRaises(ValueError):
                build_service(dict(self.config(), delivery_enabled=True))
            factory.assert_not_called()


@unittest.skipUnless(SDK, "optional Telegram SDK")
class GatewayApprovalButtonTests(unittest.IsolatedAsyncioTestCase):
    """LABEL AB-4x: a non-owner, bot, group, other-chat or edited update never reaches the approval service."""

    async def asyncSetUp(self):
        sys.path.insert(0, str(ROOT / "tests/integration"))
        try:
            from m2g_bot import OfflineBotAPI
            from lunar_handlers import register_lunar_previews
            from telegram.ext import Application
        finally:
            sys.path.pop(0)

        class Wire(OfflineBotAPI):
            async def do_request(self, url, method, request_data=None, **kwargs):
                if url.endswith("/answerCallbackQuery"):
                    return 200, b'{"ok":true,"result":true}'
                return await super().do_request(url, method, request_data, **kwargs)

        self.commands = Mock()
        self.commands.call.return_value = dict(status="approved", reply="Recorded")
        self.app = Application.builder().token("123456:offline").request(Wire()).get_updates_request(Wire()).build()
        register_lunar_previews(self.app, OWNER, self.commands)
        await self.app.initialize()

    async def asyncTearDown(self):
        await self.app.shutdown()

    async def press(self, update_id, *, user=OWNER, is_bot=False, chat=OWNER, chat_type="private", data=None):
        from telegram import Update
        sender = {"id": user, "first_name": "Fixture", "is_bot": is_bot}
        message = {"message_id": 1, "date": 1, "chat": {"id": chat, "type": chat_type}, "text": "preview",
                   "from": {"id": 123456, "first_name": "Bot", "is_bot": True}}
        callback = {"id": str(update_id), "from": sender, "message": message, "chat_instance": "synthetic",
                    "data": data or ("lunar:confirm:" + REVIEW)}
        await self.app.process_update(Update.de_json({"update_id": update_id, "callback_query": callback}, self.app.bot))

    async def test_AB_40_only_the_owner_in_the_owner_private_chat_can_press_confirm(self):
        await self.press(1, user=202)
        await self.press(2, is_bot=True)
        await self.press(3, chat_type="group", chat=-5)
        await self.press(4, chat=202)
        self.commands.call.assert_not_called()
        await self.press(5)
        self.commands.call.assert_called_once_with({"operation": "confirm_lunar_draft", "review": REVIEW}, "5")

    async def test_AB_41_malformed_callback_data_never_reaches_the_service(self):
        for data in ("lunar:confirm:short", "lunar:approve:" + REVIEW, "lunar:confirm:" + "!" * 24, "x" * 80):
            await self.press(10, data=data)
        self.commands.call.assert_not_called()

    async def test_AB_42_non_owner_preview_commands_never_reach_the_service(self):
        from telegram import Update
        for update_id, who in enumerate(({"id": 202, "is_bot": False}, {"id": OWNER, "is_bot": True}), 20):
            message = {"message_id": update_id, "date": 1, "chat": {"id": OWNER, "type": "private"},
                       "from": {**who, "first_name": "Fixture"}, "text": "/lunar_preview approve now",
                       "entities": [{"type": "bot_command", "offset": 0, "length": len("/lunar_preview")}]}
            await self.app.process_update(Update.de_json({"update_id": update_id, "message": message}, self.app.bot))
        self.commands.call.assert_not_called()


@unittest.skipUnless(SDK, "optional Telegram SDK")
class AcceptanceGatewayCommandTests(unittest.IsolatedAsyncioTestCase):
    """LABEL AB-5x: the acceptance command set (/approve_lunar) is owner-only as well."""

    async def asyncSetUp(self):
        sys.path.insert(0, str(ROOT / "tests/integration"))
        try:
            from m2g_bot import build
        finally:
            sys.path.pop(0)
        self.commands, self.ticks = Mock(), Mock()
        self.commands.call.return_value = {"reply": "synthetic"}
        self.app, self.wire = build(self.commands, self.ticks, interval=60)
        await self.app.initialize()

    async def asyncTearDown(self):
        await self.app.shutdown()

    async def test_AB_50_non_owner_bot_group_and_edited_approvals_are_ignored(self):
        sys.path.insert(0, str(ROOT / "tests/integration"))
        try:
            from m2g_bot import update
        finally:
            sys.path.pop(0)
        for number, who in enumerate((dict(user=202), dict(chat=202), dict(chat_type="group"),
                                      dict(edited=True), dict(is_bot=True)), 30):
            await self.app.process_update(update(self.app, "/approve_lunar token", number, **who))
        self.commands.call.assert_not_called()
        self.assertEqual(self.wire.messages, [])
        await self.app.process_update(update(self.app, "/approve_lunar token", 40))
        self.commands.call.assert_called_once_with({"operation": "approve", "token": "token"}, "40")


if __name__ == "__main__":
    unittest.main()
