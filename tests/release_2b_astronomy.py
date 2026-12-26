"""Small offline calendar qualification delta against independently published Delhi days."""
from datetime import date
import json
from pathlib import Path
import sys
import sysconfig

sys.path[:0]=[sys.argv[1],"/repo"]
sys.path.extend([sysconfig.get_path("purelib"),sysconfig.get_path("platlib")])

from dincharya.personal_lunar import assessment, compare_window
from prototypes.panchang.astronomy import Astronomy, Unsupported
from prototypes.panchang.guarded import GuardedCalendar, MODELS, REFERENCE_PATH, guarded_occurrence
from prototypes.panchang.recurrence import LunarRule, RecurrenceResearch

calendar = GuardedCalendar(Path(sys.argv[2]))
refs = json.loads(REFERENCE_PATH.with_name("release-2b-references.json").read_bytes())
with Astronomy(calendar.kernel) as astronomy:
    evaluator = RecurrenceResearch(astronomy)
    matrix = refs["ordinal_matrix"]["rows"]
    assert {r["ordinal"] for r in matrix} == set(range(1,31))
    guarded = []
    for row in matrix:
        day = date.fromisoformat(row["day"])
        for model in MODELS:
            actual = astronomy.at_sunrise(day,model)["ordinal"]
            assert actual == row["ordinal"], (row["day"],row["ordinal"],actual)
        try:
            # Derivation remains fail-closed even when the printed ordinal matches.
            evaluator.from_birth(astronomy.sunrise(day,MODELS[0]),basis="sunrise")
        except Unsupported:
            guarded.append(row["day"])
    print("PASS 30 direct Delhi tithi ordinals in both sunrise models; withheld derivations:",len(guarded))

    for row in refs["civil_dates"]:
        day=date.fromisoformat(row["day"])
        for model in MODELS:
            assert astronomy.at_sunrise(day, model)["ordinal"]==row["ordinal"], row["day"]
        for convention in ("amanta","purnimanta"):
            birth = evaluator.from_birth(astronomy.sunrise(day,MODELS[0]),basis="sunrise",convention=convention)
            assert (birth.month,birth.ordinal,birth.intercalation)==(row[convention],row["ordinal"],row["kind"]), row["day"]
    # Monthly research result crosses independent published dates, but returns no
    # write permit and retains both selected and withheld intervals.
    rule = LunarRule("krishna",12,"ordinary","purnimanta",None,"review")
    assert evaluator.preview(rule,date(2027,7,24),date(2027,8,3))["occurrences"][0]["selected_date"]=="2027-07-30"
    preview=evaluator.preview(rule,date(2027,7,1),date(2027,8,2))
    assert len(preview["occurrences"])==2 and preview["usable_for_scheduling"] is False
    labels = [(LunarRule("krishna",11,"ordinary","purnimanta","shravana","review"),date(2027,7,24),date(2027,8,3),"skipped"),
              (LunarRule("shukla",12,"ordinary","purnimanta","chaitra","review"),date(2023,4,1),date(2023,4,5),"repeated")]
    for rule,start,end,status in labels:
        result=compare_window(lambda *args: guarded_occurrence(astronomy,*args),rule,start,end)
        assert result=={"status":status}
assert assessment(calendar,dict(month="shravana",paksha="krishna",tithi=12,intercalation="ordinary",
    convention="purnimanta",repeated="review",birth_basis="instant"),2027,
    diagnose_unregistered=True)=={"status":"unqualified"}
print("PASS Delhi direct date labels, monthly preview and skipped/repeated withholding; unregistered writes refused")
