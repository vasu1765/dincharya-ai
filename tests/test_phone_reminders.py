"""What the phone may say about reminders, and what Telegram shows afterwards. The database's part is in l2test --suite notify."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from uuid import UUID

from dincharya import daily_notice
from dincharya.actions import Invalid, Refused, kinds, notify
from dincharya.api import notify as api

PHONE = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
ACTION = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
AT = "2027-02-09T07:15:02+05:30"
STARTS = datetime(2027, 2, 9, 2, 0, tzinfo=timezone.utc)
TEXT = daily_notice.reminder_text("Yoga", STARTS)


class Checks(unittest.TestCase):
    def check(self, kind, **fields):
        return kinds()[f"reminder.{kind}"].check(fields)

    def test_what_is_good(self):
        self.assertEqual(self.check("channel", channel="both", phone=PHONE), {"channel": "both", "phone": PHONE})
        self.assertEqual(self.check("armed", phone=PHONE.upper(), reminders=["12", "3", "12"]), {"phone": PHONE, "reminders": [3, 12]})
        self.assertEqual(self.check("later", phone=PHONE, reminder="5", at=AT, minutes=10), {"phone": PHONE, "reminder": 5, "at": AT, "minutes": 10})
        self.assertEqual(self.check("shown", phone=PHONE, reminder="5", at=AT, repeat=ACTION)["repeat"], ACTION)

    def test_what_is_not(self):
        receipt = dict(phone=PHONE, reminder="5", at=AT)
        for kind, fields in (("channel", dict(channel="mail", phone=PHONE)), ("channel", dict(channel="both")), ("channel", dict(channel=["both"], phone=PHONE)),
                             ("armed", dict(phone=PHONE, reminders="5")), ("armed", dict(phone=PHONE, reminders=[5])), ("armed", dict(phone=PHONE, reminders=["1"] * 201)),
                             ("done", {**receipt, "reminder": "٣"}), ("done", {**receipt, "reminder": "9" * 19}), ("done", {**receipt, "at": "2027-02-09T07:15:02"}),
                             ("done", {**receipt, "at": 5}), ("done", {**receipt, "minutes": 10}), ("later", receipt), ("later", {**receipt, "minutes": True}),
                             ("later", {**receipt, "minutes": 15}), ("shown", {**receipt, "repeat": "x"}), ("shown", {**receipt, "phone": 7})):
            with self.subTest(kind=kind, fields=fields), self.assertRaises(Invalid):
                self.check(kind, **fields)

    def test_a_receipt_may_come_a_week_later_but_a_choice_may_not(self):
        self.assertEqual({name: kind.lifetime for name, kind in notify.KINDS.items()},
                         {"reminder.channel": 60, "reminder.armed": 60, "reminder.shown": 604800, "reminder.done": 604800, "reminder.later": 604800})


class Runs(unittest.TestCase):
    def run_kind(self, kind, row, **fields):
        conn = Mock()
        conn.execute.return_value.fetchone.return_value = row
        do = SimpleNamespace(conn=conn, owner=101, bot=102, action=ACTION, request=1, review=Mock())
        with patch.object(daily_notice, "_edit") as edit:
            clean = notify.KINDS[f"reminder.{kind}"].check({"phone": PHONE, **fields})
            return notify.KINDS[f"reminder.{kind}"].run(do, clean), [call.args[1:] for call in edit.call_args_list]

    def press(self, what, outcome, again=None, messages=None, replaced=None, **more):
        return self.run_kind(what, (outcome, "Yoga", STARTS, again, messages, replaced), reminder="5", at=AT, **more)

    def test_telegram_shows_what_was_pressed_on_the_phone(self):
        again = datetime(2027, 2, 9, 2, 10, tzinfo=timezone.utc)
        self.assertEqual(self.press("done", "stored", messages=[70], replaced=[70, 60])[1],
                         [(70, f"{TEXT}\nDone on the phone.", []), (60, f"{TEXT}\nDone on the phone.", [])])
        self.assertEqual(self.press("later", "stored", again, [70], [60], minutes=10)[1],
                         [(70, f"{TEXT}\nAgain at 7:40 AM on the phone.", [[daily_notice.DONE]]), (60, f"{TEXT}\n{daily_notice.REPLACED}", [])])

    def test_a_later_that_is_over_changes_no_message(self):
        self.assertEqual(self.press("later", "stored", None, [70], minutes=10), ({"type": "reminder", "outcome": "stored"}, []))

    def test_shown_and_what_came_too_late_change_no_message(self):
        for what, outcome, more in (("shown", "stored", {}), ("done", "closed", {}), ("later", "gone", {"minutes": 10}), ("done", "unknown", {})):
            self.assertEqual(self.press(what, outcome, messages=[70], **more), ({"type": "reminder", "outcome": outcome}, []))

    def test_only_the_chosen_phone_can_confirm_alarms(self):
        self.assertEqual(self.run_kind("armed", (True,), reminders=["5"])[0]["outcome"], "stored")
        with self.assertRaises(Refused) as refused:
            self.run_kind("armed", (False,), reminders=["5"])
        self.assertEqual(refused.exception.code, "changed")


class Feed(unittest.TestCase):
    def test_ids_are_text_and_a_cut_list_says_so(self):
        row = dict(id=9123, event=812, title="Yoga", starts=STARTS.isoformat(), due=STARTS.isoformat(), study=False)
        raw = dict(channel="both", mine=True, armed_at=None, armed=0, wait=90, until=(STARTS + timedelta(days=14)).isoformat(),
                   reminders=[row] * 201, settled=[9101])
        source = Mock(**{"value.return_value": raw})
        found = api.VIEWS["reminders"](source, STARTS, UUID(PHONE))
        self.assertEqual((len(found["reminders"]), found["more"], found["settled"], found["armed_at"], found["wait_seconds"]), (200, True, ["9101"], None, 90))
        self.assertEqual((found["reminders"][0]["id"], found["reminders"][0]["event_id"]), ("9123", "812"))
        self.assertEqual(found["until"], found["reminders"][0]["due"])


if __name__ == "__main__":
    unittest.main()
