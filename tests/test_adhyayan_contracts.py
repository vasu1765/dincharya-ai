"""Mock study content contracts and accounting."""
import json
import os
import socket
import unittest
from unittest.mock import patch

from dincharya.adhyayan.contracts import (
    Explanation, InvalidContent, MockLearningProvider, Quiz, QuizItem, Usage,
    fixture_key, parse_explanation, parse_quiz,
)


ITEM = dict(question="What is 1 + 2?", choices=["2", "3"], answer=1, rationale="Count two more than one.")
EXPLANATION = dict(text="A short explanation.", generated=True, sources=[])


class LearningContractTests(unittest.TestCase):
    def test_explanation(self):
        self.assertEqual(parse_explanation(json.dumps(EXPLANATION)), Explanation("A short explanation."))
        for data in (dict(EXPLANATION, generated=1), dict(EXPLANATION, generated=False),
                     dict(EXPLANATION, sources=["ref"]), dict(EXPLANATION, sources=None),
                     dict(EXPLANATION, extra=True), dict(text="a"), dict(EXPLANATION, text=1),
                     dict(EXPLANATION, text="  "), dict(EXPLANATION, text="x"*2001)):
            with self.subTest(data=str(data)[:80]), self.assertRaises(InvalidContent):
                parse_explanation(json.dumps(data))

    def test_json(self):
        for raw in ("{", "null", None, b"{}", "[]", " "*40000,
                    '{"generated":true,"text":"a","text":"b","sources":[]}',
                    '{"generated":true,"items":[],"items":[]}', "["*1500 + "]"*1500):
            with self.subTest(raw=str(raw)[:80]):
                with self.assertRaises(InvalidContent):
                    parse_explanation(raw)
                with self.assertRaises(InvalidContent):
                    parse_quiz(raw, 1)
        duplicate = json.dumps(dict(items=[ITEM], generated=True)).replace('"answer": 1', '"answer": 0, "answer": 1')
        with self.assertRaises(InvalidContent):
            parse_quiz(duplicate, 1)

    def test_quiz(self):
        raw = json.dumps(dict(items=[ITEM], generated=True))
        self.assertEqual(parse_quiz(raw, 1), Quiz((QuizItem(ITEM["question"], ("2", "3"), 1, ITEM["rationale"]),)))
        for count in (0, 2, 11, True, 1.0, "1"):
            with self.assertRaises(InvalidContent):
                parse_quiz(raw, count)
        for data in (dict(items=[ITEM]), dict(items=[ITEM], generated=1),
                     dict(items=[ITEM], generated=True, extra=1), dict(items="a", generated=True)):
            with self.assertRaises(InvalidContent):
                parse_quiz(json.dumps(data), 1)

    def test_items(self):
        for update in (dict(answer=True), dict(answer=2), dict(answer=-1), dict(answer=1.0), dict(answer="1"),
                       dict(choices=["A", " a "]), dict(choices=["a"]), dict(choices=["a"]*6),
                       dict(choices=["a", 1]), dict(choices=["a", ""]), dict(choices="ab"),
                       dict(question=7), dict(rationale=""), dict(rationale="r"*501), dict(extra=1)):
            with self.subTest(update=update), self.assertRaises(InvalidContent):
                parse_quiz(json.dumps(dict(items=[dict(ITEM, **update)], generated=True)), 1)

    def test_minimal_inputs(self):
        self.assertEqual(fixture_key("quiz.v1", topic="Matrices", level="unspecified", count=3),
                         fixture_key("quiz.v1", topic="Matrices", level=None, count=3))
        self.assertEqual(fixture_key("explain.v1", topic="  Risk   ANALYSIS ", level="Beginner", question=None),
                         fixture_key("explain.v1", topic="Risk analysis", level="beginner", question=None))
        provider = MockLearningProvider(self.fail)
        with self.assertRaises(TypeError):
            provider.explain("Vectors", "beginner", note="extra")
        with self.assertRaises(TypeError):
            provider.quiz("Vectors", "beginner", 3, resource="extra")
        with self.assertRaises(InvalidContent):
            fixture_key("quiz.v1", topic="Vectors", level=None, count=3, history=[])
        with self.assertRaises(InvalidContent):
            provider.explain("Vectors", None, "x"*301)
        self.assertIsNone(provider.explain("Missing"))
        self.assertIsNone(provider.explain("Vectors", "beginner", "Why?"))
        self.assertIsNone(provider.quiz("Vectors", "beginner", 4))

    def test_live_mode_is_offline(self):
        calls = []
        with (patch.dict(os.environ, DINCHARYA_MODEL_MODE="live"),
              patch.object(socket, "socket", side_effect=AssertionError("network")),
              patch.object(os, "getenv", side_effect=AssertionError("environment"))):
            provider = MockLearningProvider(calls.append)
            for topic in ("Vectors", "Matrices", "Risk analysis", "Chapter 1"):
                for level in ("beginner", None):
                    explanation = provider.explain(topic, level)
                    self.assertIsInstance(explanation, Explanation)
                    self.assertEqual(explanation.sources, ())
                    for count in (3, 5):
                        quiz = provider.quiz(topic, level, count)
                        self.assertEqual(len(quiz.items), count)
                        self.assertEqual(len({item.question for item in quiz.items}), count)
                        self.assertEqual(calls[-1], Usage("mock", "quiz.v1",
                            fixture_key("quiz.v1", topic=topic, level=level, count=count), 0))
            self.assertEqual(provider.explain(" vectors ", "BEGINNER"), provider.explain("Vectors", "beginner"))
            self.assertIsNone(provider.explain("unavailable"))
            self.assertEqual(len(calls), 26)
            self.assertEqual(calls[0], calls[-1])
