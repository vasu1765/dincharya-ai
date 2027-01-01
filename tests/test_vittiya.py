"""Offline payment routing, exact amounts and date selection."""
from datetime import timedelta
import unittest
from unittest.mock import Mock
from uuid import uuid4

from test_arogya import World, TODAY, NOW, report_draft
from dincharya import arogya, vittiya as v


class Bills(World):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.review.vittiya = v.Vittiya(self.review)
        self.settings["enabled_domains"].append("vittiya")
        self.bill = uuid4()
        self.sql_bills = [(self.bill, "Electricity", [])]
        self.dues = []
        self.paid = []

    def sql(self, statement, args=()):
        if "beta.bills(" in statement:
            return Mock(fetchall=lambda: self.sql_bills)
        if "beta.bill_dues(" in statement:
            return Mock(fetchall=lambda: [(self.bill, i, NOW + timedelta(days=n, hours=i), None, "Power") for i, n in enumerate(self.dues)])
        if "beta.pay_bill(" in statement:
            self.paid.append(args[3:-1])
            return Mock(fetchone=lambda: (uuid4(),))
        if "beta.undo_bill_payment(" in statement:
            return Mock(fetchone=lambda: ("Electricity", TODAY, 124000))
        if "beta.bill_dates(" in statement:
            return Mock(fetchall=lambda: [(TODAY,)])
        if "beta.bill_totals(" in statement:
            return Mock(fetchall=lambda: [(self.bill, "Electricity", 3, 124050)])
        return super().sql(statement, args)


class SwitchedOff(unittest.TestCase):
    """31 December 2026: with routines on and bills off, "Track the electricity bill" was offered as a weekly routine."""
    TRACK = ("Track the electricity bill", "track my water bill", "Please track the rent bill.", "Bijli ka bill track karo", "बिजली का बिल ट्रैक करो")

    def world(self, *domains):
        world = Bills(routines=[])
        world.settings["enabled_domains"][:] = domains
        world.dues = [0]
        return world

    def test_a_bill_is_never_a_routine(self):
        for domains in ((), ("arogya",), ("vittiya",), ("arogya", "vittiya")):
            for text in (*self.TRACK, "Track the electricity bill daily", "Track electricity bill 2 times a week", "Bijli ka bill hafte mein 2 baar track karo"):
                with self.subTest(domains=domains, text=text):
                    world = self.world(*domains)
                    seen = world.say(text)
                    self.assertFalse([d for d in world.did if d["kind"] == "routine"])
                    self.assertNotIn("days a week", seen["reply"])
                    self.assertNotIn("Routine", seen["reply"])

    MANY = ("Track my bills", "Track electricity bills", "Bills track karo", "Track the electricity bill payment", "Track electricity bill please", "बिजली के बिलों को ट्रैक करो")

    def test_bills_in_other_words_are_no_routine_either(self):
        for domains, reply in ((("arogya",), v.ASK_ON), (("arogya", "vittiya"), v.WHICH)):
            for text in self.MANY:
                with self.subTest(domains=domains, text=text):
                    world = self.world(*domains)
                    self.assertEqual(world.say(text)["reply"], reply)
                    self.assertFalse(world.did)
        for domains in (("arogya",), ("arogya", "vittiya")):
            self.assertNotIn("days a week", self.world(*domains).say("Track my water bill monthly")["reply"])

    def test_bills_that_are_off_say_how_to_switch_them_on(self):
        for domains in ((), ("arogya",)):
            for text in (*self.TRACK, "Paid electricity bill 1240", "Bijli ka bill bhar diya 1240", "Which bills are open?"):
                with self.subTest(domains=domains, text=text):
                    world = self.world(*domains)
                    self.assertEqual(world.say(text)["reply"], v.ASK_ON)
                    self.assertFalse(world.paid)

    def test_what_is_no_bill_stays_as_it_was(self):
        world = self.world("arogya")
        self.assertIn("days a week", world.say("Track yoga")["reply"])
        for text in ("Paid leave tomorrow at 10 AM", "Pay electricity bill tomorrow at 10 AM", "Call Bill tomorrow at 5 PM", "Bill paid workshop Friday evening"):
            self.assertNotEqual(self.world("arogya").say(text)["reply"], v.ASK_ON, text)

    def test_a_routine_saved_by_mistake_can_be_stopped(self):
        for domains in (("arogya",), ("arogya", "vittiya")):
            world = Bills(routines=[("The electricity bill", 7)])
            world.settings["enabled_domains"][:] = domains
            world.sql_bills = []
            self.assertIn("no longer tracked", world.say("Stop tracking the electricity bill")["reply"])
            self.assertFalse(world.routines)

    def test_routines_that_are_off_say_so_too(self):
        world = self.world()
        for text in ("Track yoga, 5 times a week", "Yoga track karo, hafte mein 5 baar"):
            self.assertEqual(world.say(text)["reply"], arogya.ASK_ON, text)
        self.assertFalse(world.did)


class Payments(unittest.TestCase):
    def test_confirm_frequent_early_payments_and_show_same_day_times(self):
        world = Bills()
        world.dues = [0, 1, 2]
        world.say("Paid electricity bill 500")
        world.dues = [1, 2]
        self.assertIn("next date", world.say("Paid electricity bill 500")["reply"])
        self.assertEqual(len(world.paid), 1)
        world = Bills()
        world.dues = [0, 0, 1]
        seen = world.say("Paid electricity bill 500")
        labels = [row[1] for row in seen["buttons"][:2]]
        self.assertEqual(len(set(labels)), 2)
        self.assertTrue(all(":" in label for label in labels))
        self.assertFalse(world.paid)
        world.press(seen["buttons"][1][0], seen["buttons"][1][2])
        self.assertEqual(world.paid, [(world.bill, 1, TODAY, 50000)])

    def test_amounts(self):
        for text, paise in (("1240", 124000), ("₹1,240.50", 124050), ("Rs 1,24,000", 12400000),
                            ("१० रुपये", 1000), ("1,00,00,000", 10**9), ("0", 0), ("12.01 rupees", 1201)):
            self.assertEqual(v.amount(text), paise, text)
        self.assertEqual(v.money(123456789), "₹12,34,567.89")
        for text in ("1.2k", "12 hundred", "1240.5", "1240 50", "half 100", "-100", "10000000.01", "12,34", "1,234,567"):
            self.assertIsNone(v.amount(text), text)

    def test_sentences_and_undo_leave_preview(self):
        for text in ("Paid electricity bill 1240", "Bijli ka bill bhar diya ₹1,240.00", "बिजली का बिल भर दिया १२४०", "Electricity bill paid 1240"):
            world = Bills(routines=[("Electricity", 3)])
            world.dues = [0]
            world.review.draft = preview = report_draft(world)
            seen = world.say(text)
            self.assertEqual(world.paid, [(world.bill, 0, TODAY, 124000)], seen)
            self.assertIs(world.review.draft, preview)
            world.button(seen, "Undo")
            self.assertIn("Removed:", world.edits[-1])
            self.assertIs(world.review.draft, preview)

    def test_due_choices(self):
        for days, ask in (([0], False), ([14], False), ([15], True), ([-3, 2], True), ([-2, 2], False),
                          ([-31, -1, 28], True), ([-1, 7], False), ([-50], False)):
            world = Bills()
            world.dues = days
            seen = world.say("Paid electricity bill 0 yesterday")
            self.assertEqual(bool(seen["buttons"] and seen["buttons"][0][1] != "Undo"), ask, seen)
            if ask:
                self.assertFalse(world.paid)
                world.press(seen["buttons"][0][0], seen["buttons"][0][2])
            self.assertEqual(world.paid, [(world.bill, 0, TODAY - timedelta(days=1), 0)], days)

    def test_unrelated_messages(self):
        world = Bills()
        for text in ("Track yoga", "Track rent", "Pay electricity bill tomorrow at 9 AM", "Paid leave tomorrow at 10 AM",
                     "Paid the bill?", "Bill nahi bhara", "Electricity bill ho gaya", "Paid gas bill 10", "Paid electricity bill?",
                     "Paid electricity bill tomorrow", "Paid electricity bill at 10 AM", "Paid electricity bill nahi", "Paid electricity bill 12:30",
                     "Remind me to pay electricity bill", "Paid for the movie tickets", "Should I buy gold?", "not paid electricity bill",
                     "Paid rent 100", "Paid electricity bill next week", "Did yoga", "Electricity done", "Stop tracking yoga",
                     "Track electricity bill tomorrow", "Paid electricity bill yesterday?", "Track yoga bill at 8 AM"):
            self.assertFalse(world.review.vittiya.claims(text, NOW), text)

    def test_invalid_payment_and_total(self):
        world = Bills()
        world.dues = [0]
        for text, expected in (("Electricity bill paid", "How much"), ("Paid electricity bill 123456789123", "account"),
                               ("Paid electricity bill 1200.5", "one number"), ("Paid electricity bill 500 300", "one number")):
            self.assertIn(expected, world.say(text)["reply"])
        self.assertFalse(world.paid)
        self.assertIn("₹1,240.50", world.say("Is saal bijli ka kitna bill aaya?")["reply"])
        self.assertIn("Paid in 2025", world.say("/bills 2025")["reply"])
        self.assertIn("Electricity", world.review.vittiya.morning_line(NOW))

    def test_done_needs_the_matching_schedule_and_a_payment_waits_for_an_open_question(self):
        world = Bills()
        world.dues = [0]
        self.assertIn("still open", world.review.vittiya.done_note("Power", NOW))
        self.assertFalse(world.review.vittiya.done_note("Other", NOW))
        world.say("Schedule tea tomorrow at 6")
        world.say("Paid electricity bill 123")
        self.assertFalse(world.paid)

    def test_a_longer_name_wins_over_an_invalid_amount(self):
        world = Bills()
        office = uuid4()
        world.review.vittiya.bills = lambda: [(world.bill, "Electricity", []), (office, "Electricity office", [])]
        self.assertEqual(world.review.vittiya.meant("Paid electricity office bill 40", NOW)[1:4], (office, "Electricity office", 4000))

    def test_more_dates(self):
        world = Bills()
        world.dues = list(range(-8, 1))
        seen = world.button(world.say("Paid electricity bill 50"), "More dates")
        world.press(seen["buttons"][0][0], seen["buttons"][0][2])
        self.assertEqual(world.paid, [(world.bill, 8, TODAY, 5000)])

    def test_a_payment_is_not_a_model_candidate_or_an_answer_to_a_pending_date(self):
        world = Bills()
        text = "Paid electricity bill 120"
        update = {"message": {"text": text, "date": int(NOW.timestamp())}}
        self.assertIsNone(world.review.candidate(update, NOW))
        world.review.pending_intent = (NOW.timestamp() + 900, ("clock", "today"))
        self.assertFalse(world.review.vittiya.claims(text, NOW))

    def test_preference_combinations(self):
        from itertools import combinations
        from dincharya.preferences import PreferenceSnapshot
        domains = ["adhyayan", "arogya", "vittiya"]
        for size in range(4):
            for group in combinations(domains, size):
                snapshot = PreferenceSnapshot(owner_scope="x", revision=1, settings={"enabled_domains": list(group)})
                self.assertEqual(tuple(snapshot.settings["enabled_domains"]), group)

    def test_switch_and_track(self):
        world = Bills({"pay electricity bill": {"title": "pay electricity bill", "repeat": "daily", "time": "06:00", "offsets": [15]}})
        self.assertIn("Bill: Electricity", world.say("Track the electricity bill")["reply"])
        self.assertIn("Bills: on → off", world.say("/settings vittiya off")["shown"])
        world.settings["enabled_domains"] = []
        self.assertIn("Bills are off", world.say("/bills")["reply"])
        self.assertFalse(world.review.vittiya.claims("Paid electricity bill 20", NOW))
