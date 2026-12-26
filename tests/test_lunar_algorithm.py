from datetime import date
import json
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock

from dincharya.lunar_algorithm import GEOGRAPHY, SUNRISE_MODELS, _scope, _VerifiedProjection
from dincharya.lunar_persistence import canonical,digest
from lunar_profile_fixture import ENGINE, artifact
from dincharya.lunar_persistence import engine_digest


TODAY = date(2027,1,1)
END = date(2027,4,1)
EVIDENCE = {"holdout":b"invented dated test observation"}


def encoded(value):
    return canonical(value).encode("ascii")


def synthetic_contract():
    metadata=json.loads((ENGINE/"ephemeris.json").read_text())
    return dict(version=1,kind="algorithm",engine_sha256=engine_digest(ENGINE),kernel_sha256=metadata["sha256"],
                dependency_sha256={item["filename"]:item["sha256"] for item in metadata["wheel_artifacts"]},
                evidence_sha256={label:digest(raw) for label,raw in EVIDENCE.items()},location="delhi",timezone="Asia/Kolkata",
                geography=GEOGRAPHY,sunrise_models=SUNRISE_MODELS,guard_seconds=300,publisher_seconds=90,
                first="1901-01-01",end="2100-01-01",families=[dict(frequency="monthly",convention="purnimanta",intercalation="ordinary")])


def fixture_profile(day, ordinal, *, margin=420.25):
    contract=synthetic_contract()
    raw=encoded(contract)
    pins=(contract["kernel_sha256"],contract["dependency_sha256"])
    reviewed=_scope(raw,digest(raw),EVIDENCE,pins,contract["engine_sha256"])
    rule=dict(artifact(day)["rule"],ordinal=ordinal)
    paksha="shukla" if ordinal<=15 else "krishna"
    rows=[]
    for cycle,offset,reason,seconds in ((1,10,"single_sunrise",margin),(2,39,"single_sunrise",420.75),
                                        (3,69,"skipped_at_sunrise",None)):
        anchor=date.fromordinal(day.toordinal()+offset+(14 if ordinal>15 else 0))
        identity=dict(version=2,convention="purnimanta",month="chaitra",intercalation="ordinary",
                      lunation_cycle=cycle,paksha=paksha,tithi=(ordinal-1)%15+1)
        rows.append(SimpleNamespace(calendar_key=canonical(identity),anchor=anchor,date=anchor if seconds else None,
                                    reason=reason,minimum_margin_seconds=seconds))
    projector=Mock()
    projector.project.return_value=SimpleNamespace(candidates=rows)
    return _VerifiedProjection(raw,digest(raw),pins,contract["engine_sha256"],reviewed,projector), rule


class AlgorithmTests(TestCase):
    def test_reviewed_family_ignores_future_publisher_schedule(self):
        engine,rule=fixture_profile(TODAY,11)
        profile,qualification=engine.prepare(rule,TODAY,END,as_of=TODAY)
        self.assertEqual(engine.prepare(rule,TODAY,END,as_of=TODAY),(profile,qualification))
        decoded=json.loads(qualification)
        self.assertEqual(decoded["evidence"],"algorithm")
        self.assertNotIn("inventory_sha256",decoded)
        self.assertEqual(decoded["profile_sha256"],digest(profile))
        self.assertEqual(digest(decoded["algorithm_contract"].encode()),decoded["source_sha256"])
        self.assertEqual(json.loads(profile)["provenance"]["kind"],"algorithm")
        self.assertEqual([r["status"] for r in json.loads(profile)["forecasts"]],["selected","selected","skipped"])

    def test_policy_and_environment_tamper(self):
        contract=synthetic_contract()
        args=(EVIDENCE,(contract["kernel_sha256"],contract["dependency_sha256"]),contract["engine_sha256"])
        for changes in ({"guard_seconds":299},{"publisher_seconds":91},{"geography":[0,0]},
                        {"dependency_sha256":{}},{"engine_sha256":"9"*64},{"evidence_sha256":{}},
                        {"first":"1700-01-01"},{"families":[*contract["families"],*contract["families"]]}):
            with self.subTest(keys=changes.keys()):
                raw=encoded(dict(contract,**changes))
                with self.assertRaises(ValueError):
                    _scope(raw,digest(raw),*args)
        with self.assertRaises(ValueError):
            _scope(encoded(contract),"9"*64,*args)

    def test_unsupported_adhika_and_expired_forecast_are_denied(self):
        engine,rule=fixture_profile(TODAY,11)
        with self.assertRaisesRegex(ValueError,"outside reviewed scope"):
            engine.prepare(dict(rule,intercalation="adhika"),TODAY,END,as_of=TODAY)
        with self.assertRaisesRegex(ValueError,"expired"):
            engine.prepare(rule,TODAY,END,as_of=END)
        with self.assertRaises(ValueError):
            engine.prepare(rule,TODAY,date(2028,4,1),as_of=TODAY)

    def test_near_sunrise_precision_is_conservatively_withheld(self):
        engine,rule=fixture_profile(TODAY,11,margin=300.95)
        profile,_=engine.prepare(rule,TODAY,END,as_of=TODAY)
        rows=json.loads(profile)["forecasts"]
        self.assertEqual((rows[0]["status"],rows[0]["day"],rows[0]["margin_seconds"]),("guarded",None,None))
        self.assertEqual(rows[1]["margin_seconds"],420)

    def test_pair_uses_same_contract_and_disjoint_dates(self):
        left,rule=fixture_profile(TODAY,11)
        right,other=fixture_profile(TODAY,26)
        a,_=left.prepare(rule,TODAY,END,as_of=TODAY)
        b,_=right.prepare(other,TODAY,END,as_of=TODAY)
        a,b=map(json.loads,(a,b))
        self.assertEqual(a["provenance"],b["provenance"])
        self.assertFalse({r["day"] for r in a["forecasts"] if r["day"]}&{r["day"] for r in b["forecasts"] if r["day"]})
