"""The /help text must name every routed command, and its natural examples must parse offline."""
import unittest
from unittest.mock import Mock

from dincharya.vittiya import HELP as BILLS
from dincharya.arogya import HELP as ROUTINES
from dincharya.chintan import HELP as REFLECTION
from dincharya.daily_live import READ_ONLY_COMMANDS
from dincharya.daily_queries import EXAMPLES
from test_m2_context_safe import NOW, make_review, say

# /abort has its own handler in LiveReview.message; /modify and /lunar-rule are generated internally by
# the rule-action buttons and lunar previews, not typed by the user from /help. /arogya is named only while routines are on.
ROUTED_COMMANDS = frozenset(READ_ONLY_COMMANDS) | {"/abort"}
NATURAL_PREFIXES = ("Once:", "Daily:", "Weekly:", "Yearly:", "Multiple:")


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
        self.assertEqual(say(review, "/help"), EXAMPLES)
        review.reserve_preview.assert_not_called()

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
