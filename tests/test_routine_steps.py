"""Explicit owner instructions, using the offline M7 gateway fixture."""
from unittest import TestCase
from unittest.mock import Mock

from test_arogya import World, OFF


class Steps(World):
    def __init__(self, on=True):
        super().__init__(on=on, routines=[("Yoga", 3)])
        self.review.arogya.steps_available = True
        self.saved = []
        self.version = 0

    def sql(self, statement, args=()):
        if "beta.routine_steps(" in statement:
            return Mock(fetchone=lambda: (self.version, self.saved))
        if "beta.set_routine_steps(" in statement:
            if args[3] != self.version or args[2] not in self.routines:
                return Mock(fetchone=lambda: (False,))
            self.version += 1
            self.saved = args[4]
            return Mock(fetchone=lambda: (True,))
        return super().sql(statement, args)


class RoutineSteps(TestCase):
    def test_owner_preview_and_recall(self):
        w = Steps()
        preview = w.say("/steps yoga | Take mat | पानी २")
        self.assertIn("2. पानी २", preview["reply"])
        self.assertFalse(w.saved)
        w.button(preview, "Save")
        self.assertEqual(w.saved, ["Take mat", "पानी २"])
        self.assertIn("1. Take mat", w.say("/steps योग")["reply"])
        self.assertFalse(w.records)

    def test_discard_replace_recheck_and_clear(self):
        w = Steps()
        w.button(w.say("/steps Yoga | Mat"), "Cancel")
        self.assertFalse(w.saved)
        w.button(w.say("/steps Yoga | Mat"), "Save")
        preview = w.say("/steps Yoga | Shoes")
        self.assertIn("Mat", preview["reply"])
        w.version += 1
        w.button(preview, "Save")
        self.assertEqual(w.saved, ["Mat"])
        w.button(w.say("/steps Yoga | -"), "Clear")
        self.assertFalse(w.saved)
        self.assertIn("No steps", w.say("/steps Yoga")["reply"])

    def test_looking_at_steps_leaves_an_open_question_and_joiners_are_text(self):
        from test_arogya import NOW
        w = Steps()
        self.assertTrue(w.review.arogya.beside("/steps Yoga", NOW))
        self.assertFalse(w.review.arogya.beside("/steps Yoga | Mat", NOW))
        w.button(w.say("/steps Yoga | क्\u200dष र\u200cय"), "Save")
        self.assertEqual(w.saved, ["क्\u200dष र\u200cय"])

    def test_invalid_disabled_and_no_schema(self):
        w = Steps()
        for text in ("/steps", "/steps Run", "/steps Yoga | | A", "/steps Yoga | \u200d", "/steps Yoga | " + "X"*121):
            self.assertFalse(w.say(text)["buttons"])
        cmd = "/steps Yoga | Take mat"
        self.assertEqual(Steps(False).say(cmd)["reply"], OFF)
        preview = w.say(cmd)
        w.settings["enabled_domains"] = []
        self.assertEqual(w.button(preview, "Save")["reply"], OFF)
        self.assertFalse(w.saved)
        w.review.arogya.steps_available = False
        self.assertFalse(w.say(cmd)["buttons"])
