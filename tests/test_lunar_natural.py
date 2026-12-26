import unittest
from datetime import datetime, timezone

from dincharya.lunar_natural import missing, parse


class NaturalLunarTest(unittest.TestCase):
    def test_english_and_hindi(self):
        intent = parse("Schedule a yoga session every Ekadashi at 6 AM for one hour")
        self.assertEqual((intent.title,intent.frequency,intent.tithi,intent.paksha,intent.clock,intent.duration),
                         ("yoga session","monthly",11,"both","06:00",60))
        self.assertEqual(parse("Remind me every Krishna Dashami at 7 AM").paksha,"krishna")
        self.assertEqual(parse("Schedule yoga every Dashami in both Pakshas at 6 AM").paksha,"both")
        self.assertEqual(parse("Schedule puja every Shukla Purnima at 6 AM").paksha,"shukla")
        annual=parse("Schedule a yearly appointment on Chaitra Shukla Navami")
        self.assertEqual((annual.frequency,annual.month,annual.tithi),("annual","chaitra",9))
        self.assertEqual(parse("हर एकादशी सुबह 6 बजे योग करना है।").paksha,"both")
        self.assertEqual(parse("Har Ekadashi subah 6 baje yoga schedule karo").clock,"06:00")

    def test_multi_turn_retains_values_and_requires_approval(self):
        original=parse("Schedule yoga every Krishna Dashami at 7 AM for one hour; 15 minutes before")
        self.assertIn("only the first date",missing(original))
        complete=parse("automatic",original)
        self.assertEqual((complete.duration,complete.offsets,complete.approval),(60,(15,),"auto"))
        self.assertIsNone(missing(complete))

    def test_rejects_festivals_and_nonaffirmative(self):
        for text in ("Don't schedule Ekadashi", "Can I schedule Ekadashi at 7 AM?"):
            self.assertIsNone(parse(text))
        with self.assertRaises(ValueError):
            parse("Schedule an Ekadashi fast every month at 7 AM")
        with self.assertRaises(ValueError):
            parse("Schedule yoga every Krishna Dashami at 7 AM in Mumbai")

    def test_followup_does_not_interpret_unrelated_text(self):
        original=parse("Schedule yoga every Krishna Dashami at 7 AM")
        with self.assertRaises(ValueError):
            parse("What is the weather?",original)

    def test_pair_does_not_change_repeat_preference_or_named_full_moon(self):
        original=parse("Schedule yoga every Ekadashi at 7 AM")
        choice=parse("first",original)
        self.assertEqual((choice.approval,choice.repeated,choice.paksha),("first",None,"both"))
        with self.assertRaisesRegex(ValueError,"one Paksha"):
            parse("Schedule yoga every Purnima in both Pakshas at 7 AM")

    def test_same_date_is_explicit(self):
        self.assertTrue(parse("Schedule this on the same lunar date every year").same_date)
