"""Owner-authored recall cards, with the real study router and a synthetic store."""
from unittest import TestCase
from unittest.mock import Mock
from uuid import uuid4
from test_language_corpus import report

TITLE = "Cases / Accusative"
CARD = f"/card {TITLE} | Which case? | द्वितीया २"
ANSWER = "द्वितीया २"


class World(report.World):
    def __init__(self):
        super().__init__(goals={"Cases": ["Accusative"]})
        self.review.study.cards = True
        self.saved = []
        self.attempt = uuid4()
        self.review.study.provider = Mock(side_effect=AssertionError("provider called for an owner card"))

    def sql(self, statement, args=()):
        if "adhyayan.save_card" in statement:
            self.saved.append(args[2:])
            return Mock(fetchone=lambda: ("saved",))
        if "adhyayan.draw_card" in statement:
            return Mock(fetchone=lambda: (self.attempt, "Which case?") if self.attempt else None)
        if "adhyayan.turn_card" in statement:
            action = args[-1]
            return Mock(fetchone=lambda: ("answer", ANSWER) if action == "reveal" else ("rated", action))
        return super().sql(statement, args)


class Cards(TestCase):
    def test_preview_before_save_and_repeated_press(self):
        w = World()
        entry = w.say(CARD)
        self.assertIn("Which case?", entry["reply"])
        self.assertIn(ANSWER, entry["reply"])
        self.assertFalse(w.saved)
        mid, _, data = entry["buttons"][0]
        self.assertIn("Card saved.", w.press(mid, data)["reply"])
        w.press(mid, data)
        self.assertEqual(len(w.saved), 1)
        self.assertEqual(w.saved[0][-2:], ("Which case?", ANSWER))

    def test_cancel_bad_input_and_ambiguous_topic(self):
        w = World()
        mid, _, data = w.say(CARD)["buttons"][1]
        w.press(mid, data)
        for command in ("/card", "/card Accusative | Why?", "/card Accusative | | A", "/card Accusative | Q | ",
                        "/card Nope | Q | A", "/card Accusative | Q | " + "x"*501):
            self.assertFalse(w.say(command)["buttons"])
        w.goals["Grammar"] = ["Accusative"]
        self.assertIn("Which one", w.say("/card Accusative | Q | A")["reply"])
        self.assertFalse(w.saved)

    def test_hidden_then_revealed_then_explicitly_rated(self):
        w = World()
        front = w.say("/recall " + TITLE)
        self.assertIn("Which case?", front["shown"])
        self.assertNotIn(ANSWER, str(front))
        self.assertEqual([name for _, name, _ in front["buttons"]], ["Reveal"])
        mid, _, token = front["buttons"][0]
        reveal = w.press(mid, token)
        self.assertIn(ANSWER, reveal["shown"])
        self.assertEqual([name for _, name, _ in reveal["buttons"]], ["Recalled", "Again"])
        mid, _, token = reveal["buttons"][0]
        self.assertIn("Recalled", w.press(mid, token)["reply"])
        w.review.study.provider.assert_not_called()

    def test_no_reveal_for_stale_or_unauthorized_button_and_no_false_second_rating(self):
        w = World()
        mid, _, reveal = w.say("/recall " + TITLE)["buttons"][0]
        action = Mock(return_value=None)
        w.review.study.sql = action
        self.assertIn("closed", w.press(mid, reveal)["reply"])
        self.assertEqual(action.call_count, 1)
        for raw in ("ad/reveal/oops", f"ad/reveal/{w.attempt}/again", f"ad/forged/{w.attempt}"):
            w.press(mid, raw)
        self.assertEqual(action.call_count, 1)
        action.return_value = ("repeat", "again")
        self.assertIn("Already rated: Again", w.press(mid, f"ad/recalled/{w.attempt}")["reply"])

    def test_a_repeated_reveal_shows_what_is_known_and_the_same_update_the_answer(self):
        w = World()
        mid, _, reveal = w.say("/recall " + TITLE)["buttons"][0]
        action = Mock()
        w.review.study.sql = action
        for status, value, text in (("shown", None, "Already revealed"), ("shown", "again", "Already rated: Again"),
                                    ("unconfirmed", None, "confirm delivery")):
            action.return_value = (status, value)
            self.assertIn(text, w.press(mid, reveal)["reply"])
        # The same update after a crash gets the answer again; the reply ticket prevents a second message (L2-AD-CARDS-EXPORT).
        sql = (report.ROOT / "database/experimental/m10/e0045_01_reveal_receipts.sql").read_text()
        again = sql[sql.index("IF attempt.back=req THEN"):].partition("END IF;")[0]
        self.assertIn("SELECT 'answer'::text,c.answer FROM adhyayan.card c WHERE c.id=attempt.card;", again)

    def test_hindi_digits_in_the_topic_and_joiners_in_the_text(self):
        w = World()
        w.goals["Cases"] = ["Chapter 2"]
        entry = w.say("/card Chapter २ | अध्याय २ में क्\u200dष? | र\u200cय २")
        mid, _, data = entry["buttons"][0]
        w.press(mid, data)
        self.assertEqual(w.saved[0][-2:], ("अध्याय २ में क्\u200dष?", "र\u200cय २"))
        self.assertFalse(w.say("/card Chapter 2 | \u200d | A")["buttons"])

    def test_off_before_save_and_no_deck_fallback(self):
        w = World()
        w.attempt = None
        self.assertIn("No cards yet", w.say("/recall " + TITLE)["reply"])
        w.review.study.provider.assert_not_called()
        self.assertIn("/card", w.say("/help")["reply"])
        w.settings["enabled_domains"] = []
        self.assertNotIn("/card", w.say("/help")["reply"])

    def test_disabled_commands_and_stale_buttons(self):
        w = World()
        front = w.say("/recall Accusative")
        mid, _, reveal = front["buttons"][0]
        entry = w.say(CARD)
        w.settings["enabled_domains"] = []
        for mid, _, data in [*entry["buttons"][:1], (mid, None, reveal)]:
            self.assertIn("Learning is off", w.press(mid, data)["reply"])
        for command in (CARD, "/recall Accusative"):
            self.assertIn("Learning is off", w.say(command)["reply"])
        self.assertFalse(w.saved)

    def test_existing_quiz_still_reaches_local_fixture_with_cards_installed(self):
        w = World()
        mock = w.review.study.provider
        mock.side_effect = None
        mock.return_value.quiz.return_value = None
        self.assertIn("No practice questions", w.say("/quiz " + TITLE)["reply"])
        mock.return_value.quiz.assert_called_once()
        self.assertFalse(w.saved)
