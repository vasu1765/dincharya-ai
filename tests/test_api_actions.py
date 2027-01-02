"""Changes from the app without a database: the forms and back, the request, and the one write of the service (docs/engineering/m12/WRITES.md)."""
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import runpy
import unittest
from uuid import UUID, uuid4

from dincharya import actions
from dincharya.actions import Invalid, Refused, forms
from dincharya.api import acting

NOW = datetime(2027, 2, 9, 7, 5, tzinfo=timezone(timedelta(hours=5, minutes=30)))         # a Tuesday
RULE = "5b0e6c1e-0000-4000-8000-000000000001"


def saved(form, at="07:30", now=NOW):
    """What the database would keep of a form, as beta.rule_facts returns it."""
    asked = forms.request("Yoga", at, forms.repeat(form), now)["activity"]
    rule = asked["recurrence_rule"]
    return dict(title="Yoga", frequency=rule["frequency"], starts=rule["start_date"], time=asked["start_time"], offsets=[], duration=None, gregorian=rule.get("gregorian"), is_lunar=False, lunar=None)


class FormTests(unittest.TestCase):
    def test_every_form_comes_back_as_it_was_sent(self):
        for form in ({"kind": "once", "date": "2027-02-12"}, {"kind": "daily", "from": "2027-02-20"}, {"kind": "daily", "interval": 3, "from": "2027-02-10"},
                     {"kind": "weekly", "weekdays": [2], "from": "2027-02-09"}, {"kind": "weekly", "weekdays": [1, 4], "interval": 2, "from": "2027-02-11"},
                     {"kind": "monthly", "days": [5, 31], "short_months": "skip", "from": "2027-03-01"}, {"kind": "monthly", "last_day": True, "from": "2027-03-01", "count": 4},
                     {"kind": "monthly", "ordinals": [{"nth": -1, "weekday": 5}], "from": "2027-03-01", "until": "2027-09-01"},
                     {"kind": "yearly", "from": "2028-02-29", "short_months": "clamp"}):
            with self.subTest(form):
                self.assertEqual(forms.form_of(saved(form)), forms.repeat(form))

    def test_a_plain_year_on_29_february_can_be_changed(self):
        """Made in Telegram. It waits for the next leap year, and the form has to say so."""
        facts = dict(saved({"kind": "daily"}), frequency="yearly", starts="2028-02-29", gregorian=None)
        form = forms.form_of(facts)
        self.assertEqual(form, {"kind": "yearly", "from": "2028-02-29", "short_months": "skip"})
        self.assertEqual(forms.repeat(form), form)
        self.assertEqual(forms.request("Yoga", "08:00", form, NOW)["activity"]["recurrence_rule"]["start_date"], "2028-02-29")
        self.assertEqual(forms.shape(facts, planned=True)["first"], "2028-02-29T07:30:00+05:30")

    def test_first_date(self):
        def first(form, at="07:30"):
            return saved(form, at)["starts"]
        self.assertEqual(first({"kind": "daily"}), "2027-02-09")
        self.assertEqual(first({"kind": "daily"}, "07:05"), "2027-02-10")                       # this minute is over
        self.assertEqual(first({"kind": "weekly", "weekdays": [2]}, "06:00"), "2027-02-16")
        self.assertEqual(first({"kind": "weekly", "weekdays": [1, 3], "interval": 2}), "2027-02-10")
        self.assertEqual(first({"kind": "weekly", "weekdays": [1], "interval": 2}), "2027-02-15")      # the next Monday, not the one after it
        self.assertEqual(first({"kind": "monthly", "days": [1], "interval": 3}), "2027-03-01")
        self.assertEqual(first({"kind": "yearly", "from": "1990-05-06"}), "2027-05-06")
        for form in ({"kind": "once", "date": "2027-02-08"}, {"kind": "daily", "interval": 2, "from": "2027-01-01", "until": "2027-02-01"}):
            with self.assertRaises(Refused) as refused:
                first(form)
            self.assertEqual(refused.exception.code, "past")

    def test_repeat_is_checked(self):
        for form in (None, {}, {"kind": "hourly"}, {"kind": "once"}, {"kind": "once", "date": "2027-02-30"}, {"kind": "daily", "interval": 0}, {"kind": "daily", "interval": "2"},
                     {"kind": "daily", "until": "2027-02-01", "count": 3}, {"kind": "daily", "weekdays": [1]}, {"kind": "weekly"}, {"kind": "weekly", "weekdays": [0]},
                     {"kind": "weekly", "weekdays": "12"}, {"kind": "monthly"}, {"kind": "monthly", "days": [31]}, {"kind": "monthly", "ordinals": [{"nth": 7, "weekday": 1}]},
                     {"kind": "monthly", "ordinals": [3]}, {"kind": "yearly"}, {"kind": "yearly", "from": "2028-02-29"}, {"kind": "lunar_monthly", "tithi": 16, "paksha": "shukla"},
                     {"kind": "lunar_yearly", "tithi": 1, "paksha": "shukla"}, {"kind": "lunar_monthly", "tithi": 1, "paksha": "shukla", "from": "2027-01-01"}):
            with self.subTest(form), self.assertRaises(Invalid):
                forms.repeat(form)
        self.assertNotIn("short_months", forms.repeat({"kind": "monthly", "days": [5], "short_months": "clamp"}))       # it changes nothing there

    def test_invisible_joiners_belong_to_hindi_and_emoji(self):
        """ZWJ and ZWNJ are part of words and of one emoji. Everything else that is invisible stays refused, and they alone are no title."""
        from dincharya import intents
        for name in ("शक्\u200dति पूजा", "श्री\u200cमान भोज", "Family 👨\u200d👩\u200d👧 dinner"):
            self.assertEqual(forms.title(name), name)
            self.assertEqual(actions.kinds()["text.send"].check({"text": name + " tomorrow at 5 PM"})["text"], name + " tomorrow at 5 PM")
            for text in (f"{name} tomorrow at 5 PM", f"Schedule {name} tomorrow at 5 PM", f'Schedule "{name}" on 2027-02-10 at 5 PM', f"कल शाम 5 बजे {name}"):
                meant = intents.understand(text, NOW)
                self.assertTrue(meant is None or f'Schedule "{name}" on 2027-02-10 at 17:00' == meant.text, ascii((text, meant)))
        for wrong in ("\u200d", "\u200c \u200d", "a\u200bb", "a\u202eb", "a\nb", "a\x00b", "a\ufeffb"):
            with self.subTest(ascii(wrong)), self.assertRaises(Invalid):
                forms.title(wrong)
            with self.assertRaises(Invalid):
                actions.kinds()["text.send"].check({"text": wrong})

    def test_side_of_a_preview(self):
        side = forms.shape(saved({"kind": "weekly", "weekdays": [1, 3]}), planned=True)
        self.assertEqual((side["repeat_text"], side["first"], side["endless"]), ("Every Mon and Wed at 7:30 AM", "2027-02-10T07:30:00+05:30", True))
        self.assertEqual(len(side["dates"]), 3)
        once = forms.shape(saved({"kind": "once", "date": "2027-02-12"}), planned=True)
        self.assertEqual((once["dates"], once["endless"]), (["2027-02-12T07:30:00+05:30"], False))

    def test_settings(self):
        self.assertEqual(forms.settings(dict(usual_minutes="none", morning_message=None, parts=dict(bills=True))), dict(usual_minutes="none", morning_message=None, parts=dict(bills=True)))
        for values in ({}, {"place": "x"}, {"language": "fr"}, {"usual_minutes": 0}, {"morning_message": "7"}, {"reminders_before": [1.5]}, {"parts": {"learning": True}}, {"parts": {"bills": 1}}):
            with self.subTest(values), self.assertRaises(Invalid):
                forms.settings(values)
        shown = forms.settings_shown({"default_duration": None, "reminder_offsets": [5], "enabled_domains": ["vittiya"]})
        self.assertEqual((shown["usual_minutes"], shown["reminders_before"], shown["parts"], shown["language"]), ("none", [5], dict(routines=False, bills=True), "en"))


class RequestTests(unittest.TestCase):
    def test_request(self):
        good = dict(id=RULE, kind="schedule.pause", fields=dict(schedule_id=RULE, revision=1))
        self.assertEqual(acting.read(good), (UUID(RULE), "schedule.pause", good["fields"], 60))
        for change in (dict(id="1"), dict(id=RULE.upper()), dict(id=None), dict(kind="schedule.burn"), dict(kind=None), dict(fields=[]), dict(more=1), dict(fields=dict(schedule_id=RULE)),
                       dict(fields=dict(schedule_id=RULE, revision=True)), dict(fields=dict(schedule_id=RULE, revision=1, x=1))):
            with self.subTest(change), self.assertRaises(Invalid):
                acting.read(good | change)

    def test_reminders_left_out_or_none(self):
        kind = actions.kinds()["schedule.create"]
        base = dict(title=" Yoga ", time="07:30", repeat={"kind": "daily"})
        self.assertEqual(kind.check(base), dict(title="Yoga", time="07:30", repeat={"kind": "daily"}))
        clean = kind.check(base | dict(duration_minutes=None, reminders_before=[]))
        self.assertEqual((clean["duration_minutes"], clean["reminders_before"]), (None, []))

    def test_hand_in(self):
        class Source:
            def __init__(self, handed, *results):
                self.handed, self.results, self.asked = handed, list(results), 0

            def value(self, call, *args):
                return self.handed

            def rows(self, call, *args):
                self.asked += 1
                return [self.results.pop(0) if len(self.results) > 1 else self.results[0]]
        waiting, done = ("schedule.pause", "waiting", None, None, None), ("schedule.pause", "done", {"type": "preview"}, None, None)
        action = uuid4()
        found = acting.submit(Source("new", waiting, waiting, done), action, "schedule.pause", {}, 60)
        self.assertEqual((found["state"], found["id"]), ("done", str(action)))
        self.assertEqual(acting.submit(Source("same", waiting), action, "schedule.pause", {}, 60, wait=0)["state"], "waiting")
        refused = acting.submit(Source("new", ("schedule.pause", "refused", None, {"code": "not_executed"}, None)), action, "schedule.pause", {}, 60)
        self.assertEqual(refused["refusal"], dict(code="not_executed", message=actions.MESSAGES["not_executed"]))
        for handed, error in (("off", acting.BotOff), ("mismatch", acting.Mismatch)):
            with self.assertRaises(error):
                acting.submit(Source(handed, waiting), action, "schedule.pause", {}, 60)


class ReleaseTests(unittest.TestCase):
    def test_the_release_carries_every_kind(self):
        """They are found in the folder, so no import names them."""
        root = Path(__file__).resolve().parents[1]
        text, _ = runpy.run_path(str(root / "scripts/regenerate-release-manifest.py"))["render"]()
        listed = {line.split("  ", 1)[1] for line in text.splitlines()}
        self.assertLessEqual({f"dincharya/actions/{path.name}" for path in (root / "dincharya/actions").glob("*.py")}, listed)


class InboxTests(unittest.TestCase):
    def test_late_actions_are_only_looked_up(self):
        ran = []
        do = object()
        kind = actions.Kind(None, lambda *_: ran.append(1) or {"ran": 1}, look=lambda *_: None)
        self.assertEqual(actions.Inbox.carry_out(kind, do, {}, False), {"ran": 1})
        with self.assertRaises(Refused) as refused:
            actions.Inbox.carry_out(kind, do, {}, True)
        self.assertEqual((refused.exception.code, ran), ("not_executed", [1]))
        self.assertEqual(actions.Inbox.carry_out(kind._replace(look=lambda *_: {"found": 1}), do, {}, True), {"found": 1})
        with self.assertRaises(Refused):
            actions.Inbox.carry_out(None, do, {}, False)

    def serve(self, kind, *, attempts=1, late=False):
        """One request through Inbox.serve. Returns (result, refusal) as stored."""
        from types import SimpleNamespace
        from unittest.mock import patch
        stored, rows = [], [(RULE, "a.kind", {}, 2**62, attempts, late)]

        class Conn:
            def execute(self, sql, args=()):
                if "app_done" in sql:
                    stored.append(tuple(value and value.obj for value in args[3:]))
                return SimpleNamespace(fetchone=lambda: rows.pop() if "app_take" in sql and rows else None)
        review = SimpleNamespace(conn=Conn(), owner=101, bot=102)
        with patch.object(actions, "kinds", lambda: {"a.kind": kind}), patch.object(actions, "log"):
            actions.Inbox(review, lambda: NOW).serve()
        return stored[0] if stored else None

    def test_review_an_interrupted_sentence_is_not_called_not_executed(self):
        """Review M12: attempt 2 means that the bot ended while it ran. "Nothing was changed" may then be false."""
        from dincharya.actions import changes
        for kind in ("text.send", "choice"):
            with self.subTest(kind):
                _, refusal = self.serve(changes.KINDS[kind], attempts=2, late=True)
                self.assertNotEqual(refusal["code"], "not_executed")

    def test_review_one_database_error_does_not_lose_a_done_of_the_phone(self):
        """Review M12: a receipt has seven days and three attempts. One timeout must not be its final answer: the phone then drops it."""
        from dincharya.actions import notify

        def timeout(do, fields):
            raise TimeoutError("lock timeout")
        stored = self.serve(notify.KINDS["reminder.done"]._replace(run=timeout))
        self.assertIsNone(stored, f"refused for good: {stored}")

    def test_an_error_comes_again_after_a_pause_three_times(self):
        """A receipt has minutes between its attempts; a form, for which the app waits, seconds. What saves at once never comes again."""
        from types import SimpleNamespace
        from unittest.mock import patch

        def broken(do, fields):
            raise TimeoutError
        for lifetime, once, wanted in ((7 * 86400, False, [15, 300, "internal"]), (60, False, [1, 3, "internal"]), (60, True, ["internal"] * 3)):
            seen = []
            for attempt in (1, 2, 3):
                rows = [(RULE, "a.kind", {}, 2**62, attempt, False), (RULE, "other", {}, 2**62 + 1, 1, False)]

                def execute(sql, args=()):
                    if "app_later" in sql:
                        seen.append(args[3])
                    elif "app_done" in sql and args[4]:
                        seen.append(args[4].obj["code"])
                    elif "app_done" in sql:
                        others.append(args[3].obj)
                    return SimpleNamespace(fetchone=lambda: rows.pop(0) if "app_take" in sql and rows else None)
                others, review = [], SimpleNamespace(conn=SimpleNamespace(execute=execute), owner=101, bot=102)
                found = {"a.kind": actions.Kind(None, broken, lifetime, once=once), "other": actions.Kind(None, lambda *_: {"ran": 1})}
                with patch.object(actions, "kinds", lambda: found), patch.object(actions, "log"):
                    actions.Inbox(review, lambda: NOW).serve()
                self.assertEqual(others, [{"ran": 1}])                 # and the next one did not wait
            self.assertEqual(seen, wanted)


if __name__ == "__main__":
    unittest.main()
