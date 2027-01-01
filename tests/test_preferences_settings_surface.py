import unittest
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

from dincharya.lunar_intent import Clarify
from dincharya.preference_review import LABELS, change_value, settings_callback, settings_message
from dincharya.preferences import ENUMS, FIELDS, PreferenceSnapshot, resolve, Capabilities

OWNER, BOT = 901, 902


class FakeReview:
    owner, bot = OWNER, BOT

    def __init__(self, settings=None, outcome="applied"):
        self.settings, self.outcome, self.calls, self.replies = settings or {}, outcome, [], []
        self.conn = Mock()
        self.conn.execute.side_effect = self.execute

    def execute(self, sql, params=None):
        self.calls.append(sql)
        result = Mock()
        if "ui_preferences" in sql:
            result.fetchone.return_value = (1, 3, self.settings)
        elif "ui_decide_preference" in sql:
            result.fetchone.return_value = (self.outcome,)
        else:
            raise AssertionError("unexpected write: " + sql)
        return result

    def reply(self, request, text):
        self.replies.append(text)
        return text

    def answer(self, request, text, about=None):
        return self.reply(request, text)


class ChangeValueTest(unittest.TestCase):
    def test_unsupported_field_is_bounded_clarify(self):
        with self.assertRaises(Clarify) as caught:
            change_value({}, "colour", "red")
        self.assertIn("/settings", str(caught.exception))

    def test_unsupported_value_for_each_enum_field(self):
        for field in ENUMS:
            with self.subTest(field=field), self.assertRaises(Clarify):
                change_value({}, field, "bogus")

    def test_unsupported_other_values(self):
        for field, value in (("location", "mumbai"), ("timezone", "UTC"), ("default_duration", "0"),
                             ("default_duration", "1441"), ("default_duration", "abc")):
            with self.subTest(field=field, value=value), self.assertRaises(Clarify):
                change_value({}, field, value)

    def test_unset_removes_override_and_effective_value_is_default(self):
        stored = {"language": "hi", "repeat_policy": "first"}
        updated = change_value(stored, "language", "unset")
        self.assertNotIn("language", updated)
        self.assertEqual(stored["language"], "hi")  # input not mutated
        snap = PreferenceSnapshot(owner_scope="o", revision=2, settings=updated)
        result = resolve(snap, {}, owner_scope="o", capabilities=Capabilities())
        self.assertEqual(result.settings["language"], "en")
        self.assertEqual(updated["repeat_policy"], "first")

    def test_reminder_offsets_none_stores_explicit_empty_list(self):
        updated = change_value({"reminder_offsets": [0, 30]}, "reminder_offsets", "none")
        self.assertIn("reminder_offsets", updated)
        self.assertEqual(updated["reminder_offsets"], [])

    def test_default_duration_point_stores_none(self):
        updated = change_value({"default_duration": 60}, "default_duration", "point")
        self.assertIn("default_duration", updated)
        self.assertIsNone(updated["default_duration"])


class SettingsScreenTest(unittest.TestCase):
    # This is the settings screen as implemented: field names (language, location, ...) are
    # rendered in English by design in every language; only heading, 'Unset', footer are localised.
    def render(self, lang):
        review = FakeReview({"language": lang, "repeat_policy": "first", "default_duration": 45,
                             "reminder_offsets": [0, 30]})
        return settings_message(review, 7, "/settings")

    def test_each_language(self):
        for lang in ("en", "hi", "hinglish"):
            with self.subTest(lang=lang):
                heading, unset, effect, _, _ = LABELS[lang]
                text = self.render(lang)
                self.assertTrue(text.startswith(heading))
                self.assertIn("(language) · " + lang, text)
                self.assertIn("(repeat_policy) · first", text)
                self.assertIn("(default_duration) · 45 min", text)
                self.assertIn("(birth_basis) · " + unset, text)
                self.assertIn("(lunar_convention) · " + unset, text)
                self.assertNotIn("(repeat_policy) · " + unset, text)
                self.assertIn(effect, text)
                self.assertIn("/settings set FIELD VALUE", text)
                for field in FIELDS - {"observance_preferences"}:      # reserved, cannot be set yet
                    self.assertIn(f"({field}) · ", text)  # English field names by design

    def test_labels_non_empty_and_translation_status(self):
        for lang in ("hi", "hinglish"):
            for i, label in enumerate(LABELS[lang]):
                self.assertTrue(label.strip())
        # Known limitation, recorded: these hi/hinglish labels are identical to English.
        same = {(lang, i) for lang in ("hi", "hinglish") for i, l in enumerate(LABELS[lang]) if l == LABELS["en"][i]}
        self.assertEqual(same, {("hinglish", 0), ("hinglish", 3), ("hinglish", 4)})
        for i in (1, 2):
            self.assertNotEqual(LABELS["hinglish"][i], LABELS["en"][i])
        for i in range(5):
            self.assertNotEqual(LABELS["hi"][i], LABELS["en"][i])


class CallbackOutcomeTest(unittest.TestCase):
    def run_outcome(self, outcome):
        review = FakeReview(outcome=outcome)
        token = uuid4()
        query = {"from": {"id": OWNER, "is_bot": False}, "data": f"pref/yes/{token}",
                 "message": {"message_id": 5, "chat": {"id": OWNER, "type": "private"},
                             "from": {"id": BOT, "is_bot": True}}}
        return review, settings_callback(review, 1, query)

    def test_distinct_messages_and_no_extra_writes(self):
        messages = {}
        for outcome in ("applied", "stale", "expired", "rejected"):
            review, text = self.run_outcome(outcome)
            messages[outcome] = text
            decides = [c for c in review.calls if "ui_decide_preference" in c]
            self.assertEqual(len(decides), 1)
            # An applied change reads the saved settings back; nothing else is written.
            self.assertEqual(review.calls[1:], ["SELECT * FROM beta.ui_preferences(%s,%s,%s)"] if outcome == "applied" else [])
        self.assertEqual(len(set(messages.values())), 4)
        self.assertIn("approved", messages["applied"])
        self.assertIn("changed", messages["stale"])
        self.assertIn("expired", messages["expired"])
        self.assertIn("rejected", messages["rejected"])

    def test_unknown_outcome_is_denied_not_applied(self):
        review = FakeReview(outcome=None)
        _, text = self.run_outcome(None)
        self.assertEqual(text, "denied")


if __name__ == "__main__":
    unittest.main()
