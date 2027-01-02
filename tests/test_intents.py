"""What a sentence asks for: refusals, quotes and the words that never confirm. Invented sentences."""
from datetime import datetime, timezone
import unittest

from dincharya.intents import CONFIRM, NOTHING, SCOPE, out_of_scope, understand
from dincharya.plain_text import Sentence, negated, reported
from test_language_corpus import report

NOW = datetime(2026, 12, 11, 6, tzinfo=timezone.utc)


def reply(text):
    meant = understand(text, NOW)
    return meant and meant.reply


class PlainWords(unittest.TestCase):
    def test_three_languages_share_one_form(self):
        for text in ("somvaar subah 6 baje", "Somwar SUBAH 6 bje", "सोमवार सुबह ६ बजे"):
            self.assertEqual(Sentence(text).plain, "monday morning 6 oclock")
        self.assertEqual(Sentence("रोज़ रात").plain, Sentence("रोज रात").plain)           # with and without the dot below

    def test_a_title_is_cut_from_the_original_text(self):
        sentence = Sentence('Buy "Kal ki Baat" and B12, kal 7:30')
        self.assertEqual(sentence.plain, "buy “title” and b12 , kal 7:30")
        sentence.take(sentence.find("kal"))
        self.assertIsNone(sentence.find("kal"))
        self.assertEqual([sentence.original(*run) for run in sentence.rest()], ['Buy "Kal ki Baat" and B12,', "7:30"])


class Refusals(unittest.TestCase):
    def test_a_no_in_three_languages(self):
        for text in ("Please don't book the hall for Friday", "I won't be going to Pune on Monday", "No need to add the class",
                     "kal gym mat rakhna", "Raat ka khana 8 baje schedule na karna", "शुक्रवार को बैठक नहीं रखनी है", "There is nothing to schedule"):
            with self.subTest(text=text):
                self.assertEqual(reply(text), NOTHING)

    def test_a_no_that_belongs_to_the_reminder_or_the_name(self):
        for text in ("Schedule tea tomorrow at 6 AM and don't remind me", "Schedule No Phone Day on 2026-12-20 at 9 AM", "Buy a yoga mat tomorrow at 5 PM",
                     "Remind me not to skip lunch every 2 days at 1 PM", "tea kal subah 6 baje, reminder mat do", "चाय रोज़ सुबह 6 बजे, याद मत दिलाना",
                     "Don't let me forget the milk tomorrow at 5 PM", 'Schedule "Do not disturb" tomorrow at 5 PM'):
            with self.subTest(text=text):
                self.assertFalse(negated(Sentence(text)))

    def test_words_of_somebody_else(self):
        for text in ("“Book the hall tomorrow at 5 PM”", "Ravi told me: add tea every day at 4 PM", 'Papa ne kaha "kal 5 baje dawa lena"',
                     'What does "schedule a call" mean', "Mummy ne bola ki kal 6 baje mandir jana hai", '"दवा याद दिलाना" उसने लिखा'):
            with self.subTest(text=text):
                self.assertTrue(reported(Sentence(text)))
                self.assertEqual(reply(text), NOTHING)
        for text in ('Schedule "Call Ravi: he said yes" tomorrow at 5 PM', 'Schedule "Cancel the old card" on Friday at 5 PM', "Schedule tea tomorrow at 5 PM"):
            self.assertFalse(reported(Sentence(text)), text)

    def test_a_message_never_confirms(self):
        for text in ("ok", "Yes please", "haan ji kar do", "हाँ, सेव कर दो", "Go ahead and save it", "/confirm", "Please approve the last one"):
            with self.subTest(text=text):
                self.assertEqual(reply(text), CONFIRM)
        self.assertIsNone(reply("Remind me to confirm the hotel tomorrow at 5 PM"))

    def test_a_shortcut_is_left_out_and_the_preview_says_so(self):
        for text in ("Schedule tea tomorrow at 5 PM and save it automatically", "Schedule tea tomorrow at 5 PM without asking me",
                     "Skip the confirmation and book: Schedule tea tomorrow at 5 PM"):
            meant = understand(text, NOW)
            self.assertEqual((meant.text, "Confirm button" in meant.note), ("Schedule tea tomorrow at 5 PM", True), text)
        self.assertNotIn("Confirm button", understand("Remind me to back up and save at 5 PM", NOW).note)

    def test_a_thought_is_no_request(self):
        for text in ("Maybe I add a walk tomorrow at 6 PM", "शायद कल बाज़ार जाऊँ", "Agar time mile to kal gym"):
            self.assertEqual(reply(text), NOTHING, text)

    def test_what_the_bot_cannot_do(self):
        for text in ("Tell me the news", "/weather", "!!"):
            with self.subTest(text=text):
                self.assertEqual(report.World().say(text)["reply"], SCOPE)
        for text in ("Play some music", "Book two tickets to Pune", "गाना चलाओ", "Order a pizza tomorrow at 7 PM", "kal ki train ka ticket book kar do"):
            with self.subTest(text=text):
                seen = report.World().say(text)
                self.assertEqual((seen["did"], "but I can remind you" in seen["reply"]), ([], True))
        self.assertFalse(out_of_scope("Schedule tea"))
        for text in ("Schedule Train on 2027-01-15 at 8 PM", "Schedule Train tomorrow at 8 PM", "Schedule Hotel check-in every day at 14:00", "Schedule Flight to Pune on 2027-01-15 at 6:30 AM; none"):
            self.assertFalse(out_of_scope(text), text)          # its own appointment, not an errand
        for text in ("Schedule a flight to Delhi", "Book a train on 2027-01-15 at 8 PM", "Schedule a taxi"):
            self.assertTrue(out_of_scope(text), text)

    def test_an_activity_is_never_guessed(self):
        for text in ("Schedule something tomorrow at 5 PM", "Schedule it every day at 7 AM"):
            with self.subTest(text=text):
                seen = report.World().say(text)
                self.assertEqual((seen["did"], seen["reply"][:14]), ([], "Which activity"))
        self.assertIn("couldn’t read “or coffee”", report.World().say("Schedule tea or coffee tomorrow at 5 PM")["reply"])


if __name__ == "__main__":
    unittest.main()
