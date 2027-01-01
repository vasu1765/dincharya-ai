"""The /help text must name every routed command, and its natural examples must parse offline."""
import unittest
from unittest.mock import Mock

from dincharya.vittiya import HELP as BILLS
from dincharya.arogya import HELP as ROUTINES
from dincharya.chintan import HELP as REFLECTION
from dincharya.daily_live import READ_ONLY_COMMANDS
from dincharya.daily_queries import EXAMPLES, HELP_MORE
from test_m2_context_safe import NOW, make_review, say

# /abort has its own handler in LiveReview.message; /modify and /lunar-rule are generated internally by
# the rule-action buttons and lunar previews, not typed by the user from /help. /arogya is named only while routines are on.
ROUTED_COMMANDS = frozenset(READ_ONLY_COMMANDS) | {"/abort"}
NATURAL_PREFIXES = ("Once:", "Daily:", "Weekly:", "Yearly:", "Multiple:")


def feature_on(installed):
    """A feature that is switched on and takes no message itself. `installed`: cards and routine steps are in the database."""
    nothing = dict(claims=Mock(return_value=False), beside=Mock(return_value=False), message=Mock(return_value=None))
    return Mock(enabled=Mock(return_value=True), cards=installed, steps_available=installed, pending=None, **nothing)


class HelpSurfaceTests(unittest.TestCase):
    def test_help_names_every_routed_command(self):
        missing = sorted(c for c in ROUTED_COMMANDS if c not in EXAMPLES + ROUTINES + BILLS + REFLECTION)
        self.assertEqual(missing, [])

    def test_help_reply_is_the_examples_text(self):
        self.assertEqual(say(make_review(), "/help"), EXAMPLES)

    def test_hindi_help_is_read_only_and_applies_to_one_reply(self):
        review = make_review()
        for command in ("/help हिंदी", "/help हिन्दी", "/help hi", "/help Hindi"):
            self.assertIn("आज", say(review, command))
            self.assertIn("/yesterday", say(review, command))
        self.assertIn("/yesterday", say(review, "/help hinglish"))
        self.assertEqual(say(review, "/help"), EXAMPLES)
        review.reserve_preview.assert_not_called()

    def test_saved_language_and_one_reply_override(self):
        review = make_review()
        review.daily_notices = True
        for language, sample in (("hi", "आज की सूची"), ("hinglish", "Aaj ki list")):
            review.conn.execute.return_value.fetchone.return_value = ("owner", 2, {"language": language})
            self.assertIn(sample, say(review, "/help"))
            self.assertEqual(say(review, "/help en"), EXAMPLES)
            self.assertIn(sample, say(review, "/help"))
            self.assertIn("आज की सूची", say(review, "/help हिंदी"))
        review.reserve_preview.assert_not_called()

    def test_hindi_and_hinglish_help_name_every_feature_that_is_on(self):
        commands = {"study": ("/plan", "/done", "/quiz", "/review", "/progress", "/card", "/recall"), "arogya": ("/arogya", "/steps"),
                    "chintan": ("/chintan",), "vittiya": ("/bills",)}
        for language in ("en", "hi", "hinglish"):
            plain = say(make_review(), f"/help {language}")
            for feature, names in commands.items():
                with self.subTest(language=language, feature=feature):
                    review = make_review()
                    setattr(review, feature, feature_on(True))
                    answer = say(review, f"/help {language}")
                    self.assertTrue(answer.startswith(plain))
                    for name in names:
                        self.assertIn(name, answer[len(plain):])
                        self.assertNotIn(name, plain)
                    for other in set(commands) - {feature}:
                        self.assertNotIn(commands[other][0], answer[len(plain):])

    def test_cards_and_steps_are_named_only_where_they_are_installed(self):
        for language in ("en", "hi", "hinglish"):
            review = make_review()
            review.study = review.arogya = feature_on(False)
            answer = say(review, f"/help {language}")
            self.assertIn("/quiz", answer)
            for name in ("/card", "/recall", "/steps"):
                self.assertNotIn(name, answer)

    def test_hindi_and_hinglish_feature_examples_are_understood(self):
        from dincharya import arogya, vittiya
        for lines in HELP_MORE.values():
            track, did = lines["arogya"].split(": ", 1)[1].split("\n")[0].split(" · ")[:2]
            self.assertEqual(arogya.read(track, NOW)[::2], ("track", 5))
            self.assertEqual(arogya.read(did, NOW)[2:], (0, 40))
            self.assertEqual(vittiya.read(lines["vittiya"].split(" · ")[1], NOW)[0], "payment")

    def test_day_labels_keep_the_same_answer_and_reminder(self):
        from dincharya.clarify_options import Options
        request = "Schedule Walk at 7 pm; 10 minutes before"
        _, original, templates = Options(NOW, False).find(request)
        self.assertEqual(len(original), 3)
        for language, label in (("hi", "कल"), ("hinglish", "Kal")):
            _, choices, typed = Options(NOW, False, lambda: language).find(request)
            self.assertTrue(choices[1][0].startswith(label))
            self.assertEqual([value for _, value in choices], [value for _, value in original])
            self.assertEqual(typed, templates)

    def test_natural_examples_parse_offline(self):
        lines = [l.split(": ", 1)[1] for l in EXAMPLES.splitlines() if l.startswith(NATURAL_PREFIXES)]
        self.assertGreaterEqual(len(lines), 5)
        for number, text in enumerate(lines, 10):
            with self.subTest(text=text):
                review = make_review()
                review.reserve_preview = Mock(return_value=("proposal", "ticket", "heading"))
                say(review, text, update_id=number)
                review.reserve_preview.assert_called_once()
                review.natural_lunar_preview.assert_not_called()


if __name__ == "__main__":
    unittest.main()
