import json
import unittest

from dincharya.preferences import (Capabilities, InvalidPreference,
                                   PreferenceSnapshot, resolve)


class PreferenceTests(unittest.TestCase):
    def snapshot(self, settings=None, **kwargs):
        return PreferenceSnapshot(owner_scope="synthetic_owner", revision=2,
                                  settings={} if settings is None else settings, **kwargs)

    def resolved(self, snapshot, explicit=None, **kwargs):
        return resolve(snapshot, {} if explicit is None else explicit,
                       owner_scope="synthetic_owner", capabilities=Capabilities(), **kwargs)

    def test_defaults_and_explicit_unset(self):
        result = self.resolved(self.snapshot({"default_duration": 60, "reminder_offsets": [0, 30]}),
                               {"default_duration": None, "reminder_offsets": []})
        self.assertIsNone(result.settings["default_duration"])
        self.assertEqual(result.settings["reminder_offsets"], ())
        self.assertEqual(result.sources["default_duration"], "explicit")
        self.assertEqual(result.settings["language"], "en")
        self.assertFalse(result.clarifications)

    def test_precedence_and_snapshot_immutability(self):
        incoming = {"language": "hi", "reminder_offsets": [30, 0],
                    "observance_preferences": {"ekadashi": "smarta"}}
        snapshot = self.snapshot(incoming)
        digest = snapshot.digest()
        incoming["reminder_offsets"].append(50)
        incoming["observance_preferences"]["ekadashi"] = "other"
        result = self.resolved(snapshot, {"language": "hinglish"})
        self.assertEqual(result.settings["language"], "hinglish")
        self.assertEqual(result.sources["language"], "explicit")
        self.assertEqual(result.settings["reminder_offsets"], (0, 30))
        self.assertEqual(snapshot.digest(), digest)
        with self.assertRaises(TypeError):
            snapshot.settings["language"] = "en"
        with self.assertRaises(TypeError):
            snapshot.settings["observance_preferences"]["ekadashi"] = "other"

    def test_canonical_order_digest_and_owner_binding(self):
        a = self.snapshot({"reminder_offsets": [30, 0], "language": "hi"})
        b = self.snapshot({"language": "hi", "reminder_offsets": [0, 30]})
        self.assertEqual(a.canonical_bytes(), b.canonical_bytes())
        self.assertEqual(a.digest(), b.digest())
        self.assertNotEqual(a.digest(), PreferenceSnapshot(owner_scope="different", revision=2,
                             settings={"language": "hi", "reminder_offsets": [0, 30]}).digest())
        with self.assertRaises(InvalidPreference):
            resolve(a, {}, owner_scope="different", capabilities=Capabilities())

    def test_duplicate_json_owner_injection_and_limits(self):
        for raw in ('{"schema_version":1,"revision":0,"settings":{"language":"en","language":"hi"}}',
                    '{"schema_version":1,"revision":0,"settings":{},"owner_scope":"attacker"}',
                    '{"schema_version":1,"revision":0,"settings":{},"revision":1}',
                    " " * 8193):
            with self.subTest(raw=raw[:100]), self.assertRaises(InvalidPreference):
                PreferenceSnapshot.from_json(raw, owner_scope="synthetic_owner")
        snapshot = PreferenceSnapshot.from_json(
            '{"schema_version":1,"revision":3,"settings":{"language":"hi"}}', owner_scope="synthetic_owner")
        self.assertEqual(snapshot.owner_scope, "synthetic_owner")
        self.assertEqual(snapshot.revision, 3)

    def test_bad_types_and_values(self):
        for settings in ({"unknown": 1}, {"default_duration": True}, {"default_duration": 0},
                         {"default_duration": 1441}, {"default_duration": "30"},
                         {"reminder_offsets": [True]}, {"reminder_offsets": [2, 2]},
                         {"reminder_offsets": [-1]}, {"reminder_offsets": [10081]},
                         {"reminder_offsets": list(range(10))}, {"language": "fr"},
                         {"birth_basis": "guess"}, {"location": "New Delhi"},
                         {"timezone": "UTC"}, {"observance_preferences": {"a": ["b"]}}):
            with self.subTest(settings=settings), self.assertRaises(InvalidPreference):
                self.snapshot(settings)
        for kwargs in ({"schema_version": True}, {"schema_version": 2}):
            with self.subTest(kwargs=kwargs), self.assertRaises(InvalidPreference):
                self.snapshot(**kwargs)
        with self.assertRaises(InvalidPreference):
            PreferenceSnapshot(owner_scope="synthetic_owner", revision=True, settings={})

    def test_unsupported_explicit_values_are_withheld(self):
        snapshot = self.snapshot({"location": "delhi"})
        result = self.resolved(snapshot, {"location": "mumbai", "timezone": "Europe/London"})
        self.assertEqual(result.settings["location"], "mumbai")
        self.assertEqual({c.reason for c in result.clarifications},
                         {"unqualified_location", "unqualified_timezone"})
        with self.assertRaises(InvalidPreference):
            Capabilities(locations=frozenset({"mumbai"}))

    def test_lunar_selection_and_observance_profile(self):
        result = self.resolved(self.snapshot({"observance_preferences": {"ekadashi": "smarta"}}), lunar=True, event_derived=True, observance="ekadashi")
        self.assertEqual({c.reason for c in result.clarifications},
                         {"selection_required", "unqualified_observance:ekadashi"})
        self.assertEqual({c.field for c in result.clarifications if c.reason == "selection_required"},
                         {"lunar_convention", "intercalation", "birth_basis"})
        snapshot = self.snapshot({"lunar_convention": "purnimanta", "intercalation": "ordinary",
                                  "birth_basis": "instant", "repeat_policy": "review"})
        self.assertFalse(self.resolved(snapshot, lunar=True).clarifications)

    def test_explicit_null_for_required_field_is_not_defaulted(self):
        snapshot = self.snapshot({"location": "delhi", "lunar_convention": "amanta"})
        result = self.resolved(snapshot, {"location": None, "lunar_convention": None}, lunar=True)
        self.assertIn("unqualified_location", {c.reason for c in result.clarifications})
        self.assertIn("lunar_convention", {c.field for c in result.clarifications})

    def test_wire_round_trip_and_action_specific_clarifications(self):
        source = self.snapshot({"observance_preferences":{"ekadashi":"smarta"},
                                "lunar_convention":"amanta","intercalation":"ordinary"})
        restored = PreferenceSnapshot.from_json(source.wire_bytes(),owner_scope=source.owner_scope)
        self.assertEqual(restored.digest(),source.digest())
        self.assertFalse(self.resolved(restored).clarifications)
        self.assertFalse(self.resolved(restored,lunar=True).clarifications)
        self.assertEqual([item.field for item in self.resolved(restored,lunar=True,event_derived=True).clarifications],
                         ["birth_basis"])

    def test_qualified_observance_still_does_not_grant_scheduling(self):
        snapshot = self.snapshot({"observance_preferences": {"ekadashi": "smarta"}})
        result = resolve(snapshot, {}, owner_scope="synthetic_owner",
                         capabilities=Capabilities(observances=frozenset({"ekadashi/smarta@"+"a"*64})),
                         observance="ekadashi")
        self.assertEqual(result.clarifications, ())
        self.assertFalse(hasattr(result, "authorize"))
