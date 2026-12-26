"""Lunar approval-mode contract.

Invariant: automatic approval is selected only when the user answers the approval question with an unambiguous
supported affirmative choice. Ambiguous, contradictory, negated or unsupported answers clarify without a draft, and an
initial request never selects a mode by itself (the approval question follows).
"""
from itertools import product
import unittest

from dincharya.lunar_natural import missing, parse
from test_m2_context_safe import LATER, LUNAR_REQUEST, make_review, say

AUTO = ("auto", "automatic", "automatically", "automatic future occurrences", "Automatic.", "  AUTOMATIC  ")
FIRST = ("first", "first only", "this year only", "first occurrence only", "First only!")
REPEAT = ("review", "repeat first", "repeat last")
# Clauses that make an answer contradictory, negated or unsupported. Each one, beside a supported answer in either
# order, must clarify.
NOISE = ("scratch that", "changed my mind", "hold on", "let me think", "disable it", "disable auto", "stop", "later",
         "manual", "manually", "not sure", "no", "without", "maybe", "yes", "please", "ok", "cancel that",
         "automatic", "first only", "auto off", "nahi", "नहीं")


def approval_question():
    intent = parse(LUNAR_REQUEST)
    assert missing(intent).startswith("Should I schedule only the first date")
    return intent


def outcome(text, prior):
    try:
        return parse(text, prior).approval
    except ValueError:
        return "clarify"


class SupportedAnswers(unittest.TestCase):
    def test_each_supported_answer_selects_exactly_its_mode(self):
        prior = approval_question()
        for answers, mode in ((AUTO, "auto"), (FIRST, "first")):
            for answer in answers:
                with self.subTest(answer=answer):
                    self.assertEqual(parse(answer, prior).approval, mode)

    def test_supported_answer_with_repeat_policy(self):
        prior = approval_question()
        for answer, policy in product(AUTO[:2] + FIRST[1:3], REPEAT):
            for text in (f"{answer}; {policy}", f"{policy}, {answer}"):
                with self.subTest(text=text):
                    intent = parse(text, prior)
                    self.assertIn(intent.approval, ("auto", "first"))
                    self.assertEqual(intent.repeated, policy.split()[-1])

    def test_both_paksha_question_accepts_the_first_occurrence_answers(self):
        prior = parse("Schedule yoga every Ekadashi at 7 AM")
        self.assertIn("each Paksha", missing(prior))
        for answer, mode in (("first", "first"), ("first only", "first"), ("automatic", "auto")):
            with self.subTest(answer=answer):
                self.assertEqual(parse(answer, prior).approval, mode)


class NothingElseSelectsAMode(unittest.TestCase):
    def test_supported_answer_beside_any_noise_clause_clarifies(self):
        prior = approval_question()
        for answer, noise in product(AUTO + FIRST, NOISE):
            if noise.strip(" .!").casefold() == answer.strip(" .!").casefold():
                continue
            for text in (f"{answer}; {noise}", f"{noise}; {answer}", f"{answer}, {noise}", f"{noise}, {answer}"):
                with self.subTest(text=text):
                    self.assertEqual(outcome(text, prior), "clarify")

    def test_embedded_negated_or_qualified_wording_never_selects_automatic(self):
        prior = approval_question()
        for text in ("no automatic", "not automatic", "never automatic", "don't use automatic", "without automatic",
                     "skip automatic", "avoid automatic", "automatic nahi", "yes automatic", "automatic please",
                     "automatic but not yet", "maybe automatic", "automatic or first only", "auto/first",
                     "instead of automatic", "rather not automatic", "disable auto", "auto off", "semi automatic",
                     "automatic for now", "first only automatically"):
            with self.subTest(text=text):
                self.assertNotEqual(outcome(text, prior), "auto")
                self.assertEqual(outcome(text, prior), "clarify")

    def test_approval_reply_never_changes_repeat_policy_unless_it_is_wholly_supported(self):
        # Codex closure verification: "skip repeat first" silently replaced the pending repeat policy.
        prior = parse("Schedule meditation every Krishna Dashami at 7 AM; Purnimanta; ordinary; repeat last")
        self.assertEqual((prior.repeated, prior.approval), ("last", None))
        for text in ("skip repeat first", "repeat first", "review", "last", "repeat first please", "not review",
                     "repeat first; scratch that", "first only; skip repeat first"):
            with self.subTest(text=text):
                self.assertEqual(outcome(text, prior), "clarify")
        self.assertEqual(parse("automatic; repeat first", prior).repeated, "first")
        self.assertEqual(parse("automatic", prior).repeated, "last")

    def test_unrelated_reply_selects_nothing(self):
        prior = approval_question()
        for text in ("review", "repeat first", "maybe later", "What is the weather?"):
            with self.subTest(text=text):
                self.assertIn(outcome(text, prior), (None, "clarify"))

    def test_initial_request_never_selects_a_mode(self):
        for tail in ("; automatic", "; first only", " automatically", "; automatic; scratch that",
                     "; without automatic", "; disable auto", ", automatic"):
            with self.subTest(tail=tail):
                intent = parse(LUNAR_REQUEST + tail)
                self.assertIsNone(intent.approval)
                self.assertTrue(missing(intent).startswith("Should I schedule only the first date"))

    def test_other_questions_never_select_a_mode(self):
        needs_clock = parse("Schedule yoga every Krishna Dashami")
        intent = parse("at 7 AM; automatic", needs_clock)
        self.assertEqual((intent.clock, intent.approval), ("07:00", None))

    def test_supported_request_options_are_preserved(self):
        intent = parse(LUNAR_REQUEST + "; Purnimanta; ordinary; review; 15 minutes before")
        self.assertEqual((intent.convention, intent.intercalation, intent.repeated, intent.offsets, intent.approval),
                         ("purnimanta", "ordinary", "review", (15,), None))
        self.assertEqual(parse(LUNAR_REQUEST + "; no reminder").offsets, ())
        titled = parse("Schedule automatic backup every Purnima at 7 AM")
        self.assertEqual((titled.title, titled.approval), ("automatic backup", None))


class DispatcherClarifiesWithoutDrafting(unittest.TestCase):
    def test_contradictory_answer_drafts_nothing_and_clears_the_question(self):
        for text in ("automatic; scratch that", "automatic; changed my mind", "without automatic", "manual",
                     "automatic; disable it"):
            with self.subTest(text=text):
                review = make_review()
                review.pending_lunar_natural = (LATER, approval_question())
                reply = say(review, text)
                self.assertIn("Reply first only or automatic.", reply)
                review.natural_lunar_preview.assert_not_called()
                self.assertIsNone(review.pending_lunar_natural)

    def test_repeat_only_answer_drafts_nothing(self):
        review = make_review()
        review.pending_lunar_natural = (LATER, parse(LUNAR_REQUEST + "; repeat last"))
        self.assertIn("Reply first only or automatic.", say(review, "skip repeat first"))
        review.natural_lunar_preview.assert_not_called()
        self.assertIsNone(review.pending_lunar_natural)

    def test_supported_answer_drafts_the_selected_mode(self):
        review = make_review()
        review.pending_lunar_natural = (LATER, approval_question())
        self.assertEqual(say(review, "automatic; review"), "preview")
        intent = review.natural_lunar_preview.call_args.args[1]
        self.assertEqual((intent.approval, intent.repeated), ("auto", "review"))

    def test_request_with_inline_mode_asks_the_approval_question(self):
        # natural_lunar_preview asks missing(intent) before drafting; the fake records the intent it received.
        review = make_review()
        say(review, LUNAR_REQUEST + "; automatic")
        intent = review.natural_lunar_preview.call_args.args[1]
        self.assertIsNone(intent.approval)
        self.assertEqual(missing(intent), "Should I schedule only the first date, or later dates automatically too?")


if __name__ == "__main__":
    unittest.main()
