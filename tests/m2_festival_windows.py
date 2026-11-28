"""Apply conservative festival predicates to real Delhi sky and independent dated fixtures."""
from datetime import date, datetime, time, timedelta
import json
from pathlib import Path
import sys
import sysconfig
import unittest

sys.path[:0]=[sys.argv[1],"/repo"]
sys.path.extend([sysconfig.get_path("purelib"),sysconfig.get_path("platlib")])

from skyfield import almanac
from prototypes.panchang.astronomy import Astronomy, DELHI, MODELS, Unsupported, aware
from prototypes.panchang.festivals import (DayWindows, LunarInterval, Observance, RULES,
                                          compare_traditions, daylight_ingress, evaluate)
from prototypes.panchang.investigation import LahiriHypothesis
from prototypes.panchang.recurrence import RecurrenceResearch


FIXTURES=Path("/repo/prototypes/panchang/observance-validation.json")
KERNEL=Path(sys.argv[2])


def local(day, clock=time()):
    return datetime.combine(day,clock,DELHI)


def day_windows(sky,day,model):
    midnight=local(day)
    sunset,found=almanac.find_settings(sky.observer,sky.sun,sky.ts.from_datetime(midnight),
        sky.ts.from_datetime(midnight+timedelta(days=1)),horizon_degrees=MODELS[model])
    if len(sunset)!=1 or not bool(found[0]):
        raise Unsupported("missing_or_ambiguous_sunset")
    return DayWindows(day,sky.sunrise(day,model),aware(sunset[0].utc_datetime()),
                      sky.sunrise(day+timedelta(days=1),model))


def intervals(sky,day):
    labels=RecurrenceResearch(sky)
    roots=sky.transitions(local(day-timedelta(days=3)),local(day+timedelta(days=4)))
    rows=[]
    for start,finish in zip(roots,roots[1:]):
        lower,upper=(datetime.fromisoformat(item["at"]) for item in (start,finish))
        n=start["ordinal"]
        label=labels.label_at(lower+(upper-lower)/2,n,"purnimanta")
        rows.append(LunarInterval(lower,upper,n,label["month"],label["intercalation"]))
    return rows


class FestivalTests(unittest.TestCase):
    def test_published_delhi_cases_under_both_sun_models(self):
        data=json.loads(FIXTURES.read_bytes())
        with Astronomy(KERNEL) as sky:
            for sample in data["cases"]:
                with self.subTest(festival=sample["festival"]):
                    day=date.fromisoformat(sample["day"])
                    rule=RULES[sample["festival"],sample["tradition"]]
                    spans=intervals(sky,day)
                    results=[]
                    for model in MODELS:
                        geometry=[day_windows(sky,day+timedelta(days=n), model) for n in (-1,0,1)]
                        results.append(evaluate(rule,geometry,spans))
                    self.assertEqual(results[0],results[1])
                    self.assertEqual(results[0].day.isoformat() if results[0].day else None,sample["expected"])

    def test_makara_night_ingress_does_not_imply_observance_on_transit_day(self):
        sample=json.loads(FIXTURES.read_bytes())["night_ingress"]
        day=date.fromisoformat(sample["day"])
        self.assertEqual(day+timedelta(days=1),date.fromisoformat(sample["published_observance"]))
        with Astronomy(KERNEL) as sky:
            rows=LahiriHypothesis(sky).solar_ingresses(local(day),local(day+timedelta(days=1)))
            self.assertEqual([row["sign"] for row in rows],[9])
            for model in MODELS:
                d=day_windows(sky,day,model)
                result=daylight_ingress(d,"makara",datetime.fromisoformat(rows[0]["at"]))
                self.assertEqual(result,Observance(None,"night_or_boundary_ingress_requires_review"))

    def test_ekadashi_traditions_test_different_predicates(self):
        d=date(2027,6,1)
        def day(n):
            when=d+timedelta(days=n)
            return DayWindows(when,local(when,time(6)),local(when,time(18)),local(when+timedelta(days=1),time(6)))
        span=LunarInterval(local(d,time(5)),local(d+timedelta(days=1),time(5)),11,"vaishakha","ordinary")
        observations=(day(0),day(1))
        smarta=evaluate(RULES["ekadashi","smarta"],observations,[span])
        iskcon=evaluate(RULES["ekadashi","iskcon"],observations,[span],
                        evidence={d:("mahadvadashi_excluded",)})
        self.assertEqual(smarta.day,d)
        self.assertIsNone(iskcon.day)
        self.assertEqual(compare_traditions(smarta,iskcon),(((d,("Smarta",)),),("ISKCON Vaishnava",)))
        self.assertEqual(compare_traditions(smarta,smarta),(((d,("Smarta","ISKCON Vaishnava")),),()))

    def test_discontinuous_search_and_incomplete_or_tied_authority_are_held(self):
        d=date(2027,10,29)
        def day(n):
            when=d+timedelta(days=n)
            return DayWindows(when,local(when,time(6)),local(when,time(18)),local(when+timedelta(days=1),time(6)))
        first,second=day(0),day(1)
        span=LunarInterval(local(d,time(15)),local(d+timedelta(days=1),time(8)),30,"kartika","ordinary")
        with self.assertRaises(Unsupported):
            evaluate(RULES["diwali","delhi"],(first,day(2)),[span])
        self.assertIsNone(evaluate(RULES["diwali","delhi"],(first,second),[span]).day)
        self.assertEqual(evaluate(RULES["diwali","delhi"],(first,second),[span],
            evidence={d:("lakshmi_puja_policy_reviewed",)}).day,d)
        repeated=LunarInterval(local(d,time(3)),local(d+timedelta(days=1),time(9)),11,"kartika","ordinary")
        self.assertIsNone(evaluate(RULES["ekadashi","smarta"],(first,second),[repeated]).day)


if __name__=="__main__":
    unittest.main(argv=[sys.argv[0]])
