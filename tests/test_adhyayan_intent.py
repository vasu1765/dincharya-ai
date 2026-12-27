"""Offline study command and routing examples."""
from datetime import date
import unittest

from dincharya.adhyayan.intent import LearningRequest, parse_learning
from dincharya.lunar_intent import Clarify


TODAY = date(2027, 6, 7)


class LearningIntentTests(unittest.TestCase):
    def parse(self, text):
        return parse_learning(text, TODAY)

    def invalid(self, *examples):
        for text in examples:
            with self.subTest(text=text[:100]), self.assertRaises(Clarify):
                self.parse(text)

    def test_routing(self):
        for raw in ("", "/learned", "/settings", "/settings timezone", "/settings studytime",
                    "/today", "/cancel", "/abort", "Schedule matrices tomorrow at 7pm",
                    "I don't want to learn science", "what if I learn X", "I want to learn X?",
                    "I want to learn X if I have time", "I finished nothing?",
                    "I finished matrices and remind me tomorrow", "cancel ho gaya 20 min",
                    "mujhe maths nahi seekhna hai", "मुझे गणित नहीं सीखना है", "क्या गणित पूरा हो गया",
                    "move matrices ho gaya", "what if I finished matrices", "I want to learn X and modify my rule"):
            with self.subTest(raw=raw):
                self.assertIsNone(self.parse(raw))
        self.assertEqual(self.parse("/LeArN"), LearningRequest("goals", dict(archived=False)))
        self.invalid("/learn " + "a" * 994, "/learn a\nb", "/learn a\n", "/learn " + "x"*81, "/quiz")

    def test_goal(self):
        request = self.parse("/learn Linear algebra by 30 June 2028, beginner, 4 hours a week")
        self.assertEqual(request, LearningRequest("goal", dict(
            title="Linear algebra", target_date=date(2028, 6, 30), skill_level="beginner",
            weekly_minutes=240, domain_tag=None, missing=())))
        self.assertEqual(self.parse("/learn Algebra").fields["missing"],
                         ("target_date", "skill_level", "weekly_minutes"))
        explicit = self.parse("/learn Algebra, no deadline, no weekly limit, any level, academic")
        self.assertEqual(explicit.fields, dict(title="Algebra", target_date=None, skill_level=None,
                                               weekly_minutes=None, domain_tag="academic", missing=()))
        self.assertEqual(self.parse("/learn Algebra, ९० min a week").fields["weekly_minutes"], 90)
        self.invalid("/learn A by 2027-06-06", "/learn A by 30 February 2028", "/learn A by tomorrow",
                     "/learn A, beginner, advanced", "/learn A, 0 minutes a week", "/learn A, unknown")
        for raw, example in (("1 June", "1 June 2028"), ("30 June", "30 June 2027"), ("29 February", "29 February 2028")):
            with self.assertRaisesRegex(Clarify, example):
                self.parse("/learn Algebra by " + raw)

    def test_deadline_forms(self):
        want = date(2028, 12, 31)
        for raw in ("31 December 2028", "31st December 2028", "the 31st of December 2028", "31 Dec 2028", "31-Dec-2028", "December 31, 2028",
                    "Dec 31st 2028", "2028-12-31", "31/12/2028", "31.12.2028", "Sunday, 31 December 2028", "end of December 2028", "३१ दिसंबर २०२८"):
            for text in (f"/learn Sanskrit by {raw}", f"/learn Sanskrit by {raw}.", f"/learn Sanskrit, before {raw}", f"I want to learn Sanskrit by {raw}."):
                with self.subTest(text=text):
                    fields = self.parse(text).fields
                    self.assertEqual((fields["title"], fields["target_date"]), ("Sanskrit", want))
        for raw, answer in (("31 December", "Which year"), ("31/12/28", "Which year"), ("05/06/2028", "write the month as a word"),
                            ("31 June 2028", "not in the calendar"), ("1 June 2020", "in the past"), ("December 2028", "Which day"), ("summer", "Which full date")):
            with self.subTest(raw=raw), self.assertRaisesRegex(Clarify, answer):
                self.parse(f"/learn Sanskrit by {raw}")
        self.assertEqual(self.parse("/plan G Mon 7pm 45 min until 31st December 2027.").fields["until"], date(2027, 12, 31))

    def test_goal_phrasing(self):
        want = self.parse("/learn Sanskrit by 31 December 2028, beginner, 4 hours a week")
        for raw in ("by 31 December 2028, beginner, 4 hours a week.", "by 31 December 2028 , beginner , 4 hours a week !", "by 31 December 2028 beginner 4 hours a week",
                    "by 31 December 2028, beginner level, 4 hrs/week", ", 4h per week, I'm a beginner, till 31 December 2028",
                    "by 31 December 2028; Beginner; 240 minutes weekly"):
            with self.subTest(raw=raw):
                self.assertEqual(self.parse("/learn Sanskrit " + raw), want)
        for title in ("Learn by heart", "May grammar", "Ph.D.", "Advanced calculus", "Plan B"):
            self.assertEqual(self.parse("/learn " + title).fields["title"], title)
        self.assertEqual(self.parse("/learn Learn by heart by 3 May 2028").fields["title"], "Learn by heart")
        with self.assertRaisesRegex(Clarify, "could not read “begginer”"):
            self.parse("/learn Sanskrit by 31 December 2028, begginer")

    def test_topics(self):
        self.assertEqual(self.parse("/topics Linear algebra: vectors; matrices; determinants").fields,
                         dict(goal="Linear algebra", titles=("vectors", "matrices", "determinants")))
        self.assertEqual(self.parse("/topics Linear algebra").fields["titles"], ())
        self.invalid("/topics G:", "/topics : A", "/topics G: A;a", "/topics G: A;;B",
                     "/topics G: " + ";".join(map(str, range(51))))

    def test_resources_and_reads(self):
        self.assertEqual(self.parse("/resource Algebra / matrices https://example.org/x").fields,
                         dict(goal="Algebra", topic="matrices", kind="link", title=None, locator="https://example.org/x"))
        self.assertEqual(self.parse("/resource matrices book Strang, chapter 2").fields["title"], "Strang, chapter 2")
        self.assertEqual(self.parse("/quiz G / T"), LearningRequest("quiz", dict(goal="G", topic="T")))
        self.assertEqual(self.parse("/explain matrices").fields["question"], None)
        for delimiter in ("?", ":"):
            self.assertEqual(self.parse("/explain G / T" + delimiter + " Why?").fields["question"], "Why?")
        self.assertEqual(self.parse("/review"), LearningRequest("review", {}))
        self.assertEqual(self.parse("/progress G"), LearningRequest("progress", dict(goal="G")))
        self.invalid("/resource T ftp://example.org", "/resource T https://", "/resource T javascript:alert(1)",
                     "/resource T link https://x y", "/quiz G / T / X", "/review G", "/explain T:" + "x"*301)

    def test_plan(self):
        self.assertEqual(self.parse("/plan Linear algebra Mon Wed Fri 7pm 45 min until 30 June 2027"),
                         LearningRequest("plan", dict(goal="Linear algebra", weekdays=(0, 2, 4), clock="19:00",
                                                      duration=45, start=None, until=date(2027, 6, 30), count=None)))
        plan = self.parse("/plan Work weekends 09:05 from 12 June 2027 for 12 sessions")
        self.assertEqual(plan.fields, dict(goal="Work", weekdays=(5, 6), clock="09:05", duration=None,
                                           start=date(2027, 6, 12), until=None, count=12))
        for days, expected in (("daily", tuple(range(7))), ("weekdays", tuple(range(5))), ("Fri Mon Mon", (0, 4))):
            self.assertEqual(self.parse(f"/plan G {days} 12am").fields["weekdays"], expected)
        self.invalid("/plan G", "/plan G daily 25:00", "/plan G Mon 7pm 4 min", "/plan G Mon 7pm 481 min",
                     "/plan G Mon 7pm for 0 sessions", "/plan G Mon 7pm until 2027-06-09 for 2 sessions",
                     "/plan G Mon 7pm from 2027-06-10 until 2027-06-09", "/plan G daily 7pm lunar")

    def test_plan_edits(self):
        for verb in ("pause", "resume", "cancel"):
            self.assertEqual(self.parse("/plan " + verb), LearningRequest("plan_" + verb, dict(goal=None)))
            self.assertEqual(self.parse("/plan " + verb + " G").fields["goal"], "G")
        self.assertEqual(self.parse("/plan G move Fri to Sat"), LearningRequest("plan_move", dict(goal="G", moves=(4, 5))))
        self.assertIsNone(self.parse("/plan move Fri to Sat").fields["goal"])
        self.assertEqual(self.parse("/plan move to 8pm"), LearningRequest("plan_time", dict(goal=None, clock="20:00")))
        self.invalid("/plan move", "/plan move Sun to Sun", "/plan move to 13pm")

    def test_reports(self):
        for verb, result in (("done", "done"), ("partial", "partial"), ("skip", "skipped")):
            self.assertEqual(self.parse(f"/{verb} G / T ४० min"), LearningRequest(
                "report", dict(goal="G", topic="T", result=result, minutes=40, score=None, out_of=None,
                               longer=(("T 40 min", ""),), tail=" 40 min")))
        self.assertEqual(self.parse("/done matrices 4/5").fields,
                         dict(goal=None, topic="matrices", result="done", minutes=None, score=4, out_of=5,
                              longer=(("matrices 4/5", ""),), tail=" 4/5"))
        self.assertEqual(self.parse("/skip matrices").fields["minutes"], None)
        self.invalid("/done", "/done T 6/5", "/done T 0/0", "/done T -1 min", "/partial T 1441 min")

    def test_settings(self):
        self.assertEqual(self.parse("/settings study"), LearningRequest("settings", dict(changes={}, enabled=None)))
        self.assertIs(self.parse("/settings study off").fields["enabled"], False)
        self.assertEqual(self.parse("/settings study on, 45 min, revision on, revision 1 3 7 14 30 60, "
                                    "pass 80, reset 50, quiz 5, limit 2 a day, window Mon-Fri 18:00-21:00").fields,
                         dict(enabled=True, changes=dict(session_minutes=45, revision_enabled=True,
                              revision_intervals=(1, 3, 7, 14, 30, 60), up_percent=80, reset_percent=50,
                              quiz_length=5, max_sessions_per_day=2,
                              study_windows=(((0, 1, 2, 3, 4), "18:00", "21:00"),))))
        for value in ("off, on", "quiz 0", "quiz 11", "pass 0", "reset 100", "reset 60, pass 50",
                      "revision 3 1", "revision 1 1", "revision 0", "revision 3651", "revision 1 2 3 4 5 6 7 8 9 10 11",
                      "limit 7 a day", "window Mon 18:00-17:00", "45 min, 50 min", "unknown"):
            self.invalid("/settings study " + value)

    def test_natural(self):
        for raw in ("I finished matrices or did I", "I finished matrices, maybe", "I finished matrices at 7pm",
                    "mujhe maths shayad seekhna hai", "मुझे गणित ना सीखना है", "/today ho gaya",
                    "I finished matrices and cancel my meeting", "did matrices ho gaya"):
            with self.subTest(raw=raw):
                self.assertIsNone(self.parse(raw))
        self.assertEqual(self.parse("I want to learn Algebra by 30 June 2028"),
                         self.parse("/learn Algebra by 30 June 2028"))
        for raw in ("I want to learn गणित", "mujhe गणित seekhna hai", "मुझे गणित सीखना है"):
            self.assertEqual(self.parse(raw), self.parse("/learn गणित"))
        for raw in ("I finished matrices, 40 minutes", "matrices ho gaya 40 min", "matrices पूरा हो गया ४० मिनट"):
            got, want = self.parse(raw), self.parse("/done matrices 40 min")
            for key in ("goal", "topic", "result", "minutes", "score", "out_of"):
                self.assertEqual(got.fields[key], want.fields[key])
        for raw in ("show my progress", "meri progress dikhao", "मेरी प्रगति दिखाओ"):
            self.assertEqual(self.parse(raw), self.parse("/progress"))
        for raw in ("what should I review?", "aaj kya revise karu", "आज क्या दोहराऊँ?"):
            self.assertEqual(self.parse(raw), self.parse("/review"))
