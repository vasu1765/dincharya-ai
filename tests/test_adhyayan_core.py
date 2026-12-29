"""Pure learning rules: revision policy, plan allocator, preference version two and the migration package."""
from datetime import date, datetime
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from dincharya.adhyayan import gateway, plan
from dincharya.adhyayan.intent import parse_learning
from dincharya.adhyayan.revision import RevisionPolicy, move, next_item
from dincharya.feedback_intent import IST
from dincharya.lunar_intent import Clarify
from dincharya.preferences import InvalidPreference, PreferenceSnapshot

NOW = datetime(2027, 6, 7, 18, 55, tzinfo=IST)


class Revision(unittest.TestCase):
    def test_default_schedule(self):
        policy, box = RevisionPolicy(), None
        for day, result, score, want in ((date(2027, 6, 10), "done", None, (1, date(2027, 6, 11))),
                                         (date(2027, 6, 11), "quiz_result", 4, (2, date(2027, 6, 14))),
                                         (date(2027, 6, 14), "quiz_result", 3, (2, date(2027, 6, 17))),
                                         (date(2027, 6, 17), "quiz_result", 2, (1, date(2027, 6, 18)))):
            got = next_item(box, result, day, policy, score, score and 5)
            self.assertEqual(got, want)
            box = got[0]

    def test_edges(self):
        policy = RevisionPolicy()
        self.assertEqual(move("done", 1, 2, policy), 0)                          # exactly 50% keeps the box
        self.assertEqual(move("quiz_result", 79, 100, policy), 0)
        self.assertEqual(next_item(6, "done", date(2027, 1, 1), policy)[0], 6)   # the last box saturates
        self.assertEqual(next_item(3, "skipped", date(2027, 1, 1), policy)[0], 1)
        self.assertEqual(next_item(3, "partial", date(2027, 1, 1), policy), (3, date(2027, 1, 8)))
        self.assertEqual(next_item(None, "skipped", date(2027, 1, 1), policy)[0], 1)
        for bad in (("quiz_result", None, None), ("done", 6, 5), ("done", 1, 0), ("done", 1, None), ("other", None, None)):
            with self.assertRaises(ValueError):
                move(*bad, policy)

    def test_configured_policy(self):
        policy = RevisionPolicy.from_settings({"revision_intervals": (2, 5), "up_percent": 60, "reset_percent": 60, "quiz_length": 3})
        self.assertEqual(next_item(1, "quiz_result", date(2027, 1, 1), policy, 3, 5), (2, date(2027, 1, 6)))
        self.assertEqual(next_item(2, "quiz_result", date(2027, 1, 1), policy, 2, 5), (1, date(2027, 1, 3)))
        self.assertEqual(next_item(6, "partial", date(2027, 1, 1), policy)[0], 2)   # a shorter list keeps old items valid
        for bad in (dict(intervals=()), dict(intervals=(3, 1)), dict(intervals=(1, 1)), dict(up_percent=40), dict(up_percent=0, reset_percent=0)):
            with self.assertRaises(ValueError):
                RevisionPolicy(**bad)


class Plan(unittest.TestCase):
    def test_persona_calendars(self):
        student = plan.build("Linear algebra", (4, 0, 2), "19:00", 45, NOW, until=date(2027, 6, 30))
        self.assertEqual((student.sessions, student.weekly_minutes, student.first_week_minutes, student.last),
                         (11, 135, 135, date(2027, 6, 30)))
        self.assertEqual(student.rule.anchor, date(2027, 6, 7))
        work = plan.build("Certificate", (5, 6), "09:00", 60, NOW, count=12)
        self.assertEqual((work.rule.anchor, work.last), (date(2027, 6, 12), date(2027, 7, 18)))
        text = plan.build("Text", (6,), "07:00", 30, NOW, count=10)
        self.assertEqual((text.rule.anchor, text.last), (date(2027, 6, 13), date(2027, 8, 15)))

    def test_start_already_passed_and_long_plans(self):
        self.assertEqual(plan.build("X", (0,), "18:55", 45, NOW, count=2).rule.anchor, date(2027, 6, 14))
        long = plan.build("X", (0,), "19:00", 45, NOW, until=date(2029, 6, 30))
        self.assertEqual((long.sessions, long.last), (None, date(2029, 6, 30)))
        for bad in (dict(), dict(until=date(2027, 6, 30), count=2), dict(until=date(2027, 6, 6)), dict(until=date(2027, 6, 9), start=date(2027, 6, 8))):
            with self.assertRaises(Clarify):
                plan.build("X", (4,), "19:00", 45, NOW, **bad)

    def test_move_keeps_the_remaining_sessions(self):
        rule = plan.build("X", (0, 2, 4), "19:00", 45, NOW, count=11).rule
        monday = datetime(2027, 6, 14, 9, 0, tzinfo=IST)
        self.assertEqual(plan.moved(rule, "19:00", monday, swap=(4, 5)), ((0, 2, 5), monday.date(), None, 8))
        self.assertEqual(plan.moved(rule, "19:00", NOW), ((0, 2, 4), NOW.date(), None, 11))
        self.assertEqual(plan.moved(rule, "19:00", monday.replace(hour=19)), ((0, 2, 4), date(2027, 6, 15), None, 7))   # started today
        early = datetime(2027, 6, 1, 23, 0, tzinfo=IST)
        self.assertEqual(plan.moved(rule, "19:00", early), ((0, 2, 4), rule.anchor, None, 11))                          # not begun
        with self.assertRaises(Clarify):
            plan.moved(rule, "19:00", monday.replace(year=2028))
        for swap in ((1, 5), (4, 2)):
            with self.assertRaises(Clarify):
                plan.moved(rule, "19:00", monday, swap=swap)

    def test_dates_near_the_end_of_the_calendar(self):
        for start in (date(9999, 12, 31), date(2040, 1, 1)):
            with self.assertRaisesRegex(Clarify, "ten years"):
                plan.build("X", (0,), "19:00", 45, NOW, start=start, count=1)
        self.assertIsNone(plan.build("X", (0,), "19:00", 45, NOW, until=date(9999, 12, 31)).sessions)

    def test_label_and_windows(self):
        self.assertEqual(plan.label("Algebra"), ("Study: Algebra", False))
        short, cut = plan.label("a" * 80)
        self.assertTrue(cut and len(short) == 80 and short.endswith("…"))
        windows = (((0, 1, 2, 3, 4), "18:00", "20:00"),)
        self.assertEqual(plan.outside_windows((0, 5), "19:00", 60, windows), (5,))
        self.assertEqual(plan.outside_windows((0,), "19:30", 45, windows), (0,))
        self.assertEqual(plan.outside_windows((0,), "19:30", 45, ()), ())


class Text(unittest.TestCase):
    def test_keywords_with_other_letters_that_match_without_case(self):
        today = NOW.date()
        self.assertEqual(parse_learning("/quız Matrices", today).action, "quiz")
        self.assertEqual(parse_learning("/plan reſume", today).action, "plan_resume")
        self.assertEqual(parse_learning("/resource Matrices lınk https://example.org/x", today).fields["kind"], "link")

    def test_scores(self):
        today = NOW.date()
        with self.assertRaises(Clarify):
            parse_learning("/done Matrices 1/2147483648", today)
        got = parse_learning("/done Algebra / Chapter 20 min 1/2", today).fields
        self.assertEqual((got["topic"], got["minutes"], got["score"]), ("Chapter", 20, 1))
        self.assertEqual((got["longer"], got["tail"]), ((("Chapter 20 min 1/2", ""), ("Chapter 20 min", " 1/2")), " 20 min 1/2"))
        for text, want in (('/done "Chapter 1/2" 20 min', (None, "Chapter 1/2", 20, None)), ('/skip Algebra / "Run 5 min"', ("Algebra", "Run 5 min", None, None)),
                           ('/done "Chapter 1/2", 20 min 4/5', (None, "Chapter 1/2", 20, 4)), ('/done "Chapter 1/2"', (None, "Chapter 1/2", None, None))):
            got = parse_learning(text, today).fields
            self.assertEqual((got["goal"], got["topic"], got["minutes"], got["score"], got["longer"]), (*want, ()))
        with self.assertRaises(Clarify):
            parse_learning('/done "Chapter" and more', today)
        got = parse_learning("I finished Chapter 20 minutes", today).fields
        self.assertEqual((got["topic"], got["minutes"], got["longer"]), ("Chapter", 20, (("Chapter 20 minutes", ""),)))

    def test_a_goal_sentence_with_a_clock_time_asks(self):
        for text in ("I want to learn yoga tomorrow at 6 AM", "I want to learn yoga at 18:30"):
            with self.assertRaisesRegex(Clarify, "calendar", msg=text):
                parse_learning(text, NOW.date())
        for text in ("mujhe yoga kal 6 baje seekhna hai", "मुझे योग सुबह ६ बजे सीखना है"):     # left to the calendar
            self.assertIsNone(parse_learning(text, NOW.date()), text)
        self.assertEqual(parse_learning("I want to learn Python 3 by 30 June 2028, any level, no weekly limit", NOW.date()).action, "goal")

    def test_lifecycle_commands(self):
        today = NOW.date()
        for text, action, fields in (
                ("/goal", "goals", dict(archived=False)), ("/goals", "goals", dict(archived=False)), ("/goal archived", "goals", dict(archived=True)),
                ("/goal finish Algebra", "goal_change", dict(goal="Algebra", changes=dict(state="completed"))),
                ("/goal reopen Algebra", "goal_change", dict(goal="Algebra", changes=dict(state="active"))),
                ("/goal rename Algebra to Linear algebra", "goal_change", dict(goal="Algebra", changes=dict(title="Linear algebra"))),
                ("/goal change Algebra by 30 July 2028, any level", "goal_change",
                 dict(goal="Algebra", changes=dict(target_date=date(2028, 7, 30), skill_level=None))),
                ("/topic rename Algebra / Vectors to Vector spaces", "topic_change", dict(goal="Algebra", topic="Vectors", changes=dict(title="Vector spaces"))),
                ("/topic reopen Vectors", "topic_change", dict(goal=None, topic="Vectors", changes=dict(state="pending"))),
                ("/history", "history", dict(goal=None)), ("/history Algebra", "history", dict(goal="Algebra"))):
            got = parse_learning(text, today)
            self.assertEqual((got.action, got.fields), (action, fields), text)
        split = parse_learning("/topic rename Introduction to vectors to Vectors", today).fields["readings"]
        self.assertEqual([(r["topic"], r["changes"]["title"]) for r in split], [("Introduction", "vectors to Vectors"), ("Introduction to vectors", "Vectors")])
        for bad in ("/goal Algebra", "/goal finish", "/goal rename Algebra", "/goal change Algebra", "/goal change Algebra, career", "/topic Vectors"):
            with self.assertRaises(Clarify, msg=bad):
                parse_learning(bad, today)

    def test_minutes_answer_and_long_replies(self):
        self.assertEqual([gateway._minutes(x) for x in ("² min", "40", "40 min", "1441", "", "4 cats", "about 40 minutes", "1.5 hours", "an hour")],
                         [-1, 40, 40, -1, -1, -1, 40, 90, 60])
        for text in ("x" * 9000, "\n".join(["y" * 80] * 60), "z" * 9000 + "\nq"):
            self.assertLess(len(gateway.fit(text)), 3950)


class OpenQuestion(unittest.TestCase):
    """The owner's conversations of 27 December 2026, and what may and may not answer an open question."""

    def setUp(self):
        self.replies, self.drafts = [], []
        review = SimpleNamespace(owner=1, bot=2, pending_intent=None, pending_lunar_natural=None, rule_edit=None,
                                 reply=lambda request, text, *_: self.replies.append(text) or "reply")
        self.study = gateway.Study(review)
        self.study.enabled, self.study.goals = lambda: True, lambda archived=False: []
        self.study.draft = lambda request, kind, goal, body, text: self.drafts.append(body) or "draft"

    def say(self, *texts):
        self.replies.clear(), self.drafts.clear()
        return [self.study.message({"update_id": 1}, {}, text, NOW) for text in texts]

    def test_a_date_answers_the_deadline_question(self):
        want = dict(title="Sanskrit", skill_level="beginner", weekly_minutes=240, domain_tag=None, target_date="2028-12-31")
        for answer in ("31st December 2028", "31 December 2028", "by 31 December 2028.", "2028-12-31", "31/12/2028"):
            with self.subTest(answer=answer):
                self.say("/learn Sanskrit", answer, "beginner.", "4 hours")
                self.assertEqual(self.drafts, [want])
        self.say("/learn Sanskrit by 31 December 2028, beginner, 4 hours a week.")
        self.assertEqual(self.drafts, [want])
        self.say("/learn Sanskrit", "31st December 2028, I am a beginner", "4 hours a week")
        self.assertEqual(self.drafts, [want])

    def test_an_unclear_answer_keeps_the_question_open(self):
        for unclear, said, answer in (("31 December", "Which year", "2028"), ("31 June 2028", "not in the calendar", "31 December 2028"),
                                      ("maybe later", "did not understand", "31 December 2028"), ("1 Jan 2020", "in the past", "31 December 2028")):
            with self.subTest(unclear=unclear):
                self.say("/learn Sanskrit", unclear, answer, "beginner", "4 hours a week")
                self.assertIn(said, self.replies[1])
                self.assertEqual([d["target_date"] for d in self.drafts], ["2028-12-31"])
        self.say("/learn Sanskrit by 31 December, beginner, 4 hours a week", "2028")
        self.assertEqual([(d["title"], d["target_date"]) for d in self.drafts], [("Sanskrit", "2028-12-31")])

    def test_a_plan_date_question_needs_a_date(self):
        fields = gateway.parse_learning("/plan G Mon 7pm 45 min", date(2026, 12, 27)).fields
        for field in ("start", "until"):
            self.study.pending = (NOW.timestamp() + 900, "date", (gateway.LearningRequest("plan", fields), field, "31 December"))
            self.assertIsNone(self.study._answer("no deadline", date(2026, 12, 27)))
            self.assertEqual(self.study._answer("2027", date(2026, 12, 27)).fields[field], date(2027, 12, 31))

    def test_other_requests_leave_the_question(self):
        for other in ("Schedule yoga tomorrow at 6 AM", "What is the tithi today?", "Kal ki tithi batao", "show my rules", "today"):
            with self.subTest(other=other):
                self.assertEqual(self.say("/learn Sanskrit", other)[1], None)
                self.assertIsNone(self.study.pending)
                self.assertIsNone(self.say("31st December 2028")[0])            # with no open question a date is not learning
        self.say("/learn Sanskrit", "never mind")
        self.assertEqual((self.replies[-1], self.study.pending), ("Stopped. Nothing was saved.", None))


class PreferencesVersionTwo(unittest.TestCase):
    def snapshot(self, **settings):
        return PreferenceSnapshot(owner_scope="o", revision=1, settings=settings)

    def test_version_one_is_unchanged_and_two_round_trips(self):
        old = self.snapshot(language="en", reminder_offsets=(0,))
        self.assertEqual(old.wire_bytes(), b'{"revision":1,"schema_version":1,"settings":{"language":"en","reminder_offsets":[0]}}')
        new = self.snapshot(language="en", enabled_domains=["adhyayan"], learning={
            "session_minutes": 45, "revision_intervals": [1, 3], "study_windows": [[[0, 1], "18:00", "21:00"]], "revision_enabled": True})
        self.assertEqual(new.schema_version, 2)
        self.assertEqual(PreferenceSnapshot.from_json(new.wire_bytes(), owner_scope="o").digest(), new.digest())
        with self.assertRaises(InvalidPreference):
            PreferenceSnapshot(owner_scope="o", revision=1, settings={"language": "en"}, schema_version=2)

    def test_invalid_learning_settings(self):
        for bad in ({"unknown": 1}, {"session_minutes": 4}, {"session_minutes": True}, {"revision_intervals": [3, 1]}, {"up_percent": 40},
                    {"study_windows": [[[0], "21:00", "18:00"]]}, {"study_windows": [[[7], "18:00", "19:00"]]}, None, []):
            with self.assertRaises(InvalidPreference, msg=str(bad)):
                self.snapshot(learning=bad)
        with self.assertRaises(InvalidPreference):
            self.snapshot(enabled_domains=["other"])


class Package(unittest.TestCase):
    def test_chain_is_the_accepted_prefix_plus_the_pinned_learning_package(self):
        from tools.l2test import pg
        self.assertEqual(len(pg.Postgres().migration_files()), 56)
        learning = ["e0038_00_learning.sql", "e0038_01_preferences.sql", "e0038_02_approval_length.sql"]
        self.assertEqual([p.name for p in pg.Postgres(learning=True).migration_files()[56:]], learning)
        self.assertEqual([p.name for p in pg.Postgres(learning=True, m4=True).migration_files()[56:]],
                         learning + ["e0039_00_cancel_paused.sql", "e0039_01_lunar_continuity.sql", "e0039_02_skip_plain_rules.sql",
                                     "e0039_03_single_dates.sql"])
        self.assertEqual([p.name for p in pg.Postgres(m5=True).migration_files()[63:]], ["e0040_00_daily_companion.sql"])
        self.assertEqual([p.name for p in pg.Postgres(m6=True).migration_files()[64:]], ["e0041_00_reliability.sql"])
        self.assertEqual([p.name for p in pg.Postgres(m7=True).migration_files()[65:]], ["e0042_00_arogya.sql"])
        self.assertEqual([p.name for p in pg.Postgres(m8=True).migration_files()[66:]], ["e0043_00_vittiya.sql"])
        self.assertEqual([p.name for p in pg.Postgres(m9=True).migration_files()[67:]], ["e0044_00_chintan.sql"])

    def test_fixtures_are_valid_json(self):
        path = Path(__file__).resolve().parents[1] / "dincharya/adhyayan/fixtures.json"
        self.assertTrue(json.loads(path.read_text()))


if __name__ == "__main__":
    unittest.main()
