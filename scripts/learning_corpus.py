"""The learning corpus: whole conversations through today's real message handler, with no database, network or model.

  scripts/corpus-report.py --learning                      totals: written, unseen (only totals) and generated cases
  scripts/corpus-report.py --learning --show failing|all   each failing (or every) written and generated case
  scripts/corpus-report.py --learning --update             save today's verdicts as the baseline

Cases are in tests/corpus/learning.json. `context` holds the earlier turns ({"wait": 16} lets 16 minutes pass), `text` the last one.
`expect` describes the reaction to the last turn, or a list of reactions that are all fine:
  do      a preview or answer of `kind`, with exactly these fields
  ask     the learning question about `field` (`about`: what the reply must mention; `open`: the next message can answer it)
  refuse  nothing drafted or looked up, and the reply matches `reply`
  nothing nothing drafted or looked up; any reply
A case without `later` must pass for the corrective release. Expected values come from what the owner means, never from the parser.
Verdicts are those of corpus-report.py; unsafe = a preview where none was wanted."""
from collections import Counter
from copy import deepcopy
from datetime import date, timedelta
import importlib.util
import json
from pathlib import Path
import random
import re
from unittest.mock import Mock, patch
from uuid import UUID

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("corpus_report_base", ROOT / "scripts/corpus-report.py")
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)

CORPUS = ROOT / "tests/corpus/learning.json"
UNSEEN = ROOT / "tests/corpus/learning-unseen.json"
BASELINE = ROOT / "tests/corpus/learning-baseline.json"
VERDICTS = base.VERDICTS
GOAL_FIELDS = ("title", "target_date", "skill_level", "weekly_minutes")
DRAFTS = ("goal", "goal_change", "topics", "topic_change", "resource", "report", "plan", "plan_change")
MONTHS = "January February March April May June July August September October November December".split()
# What the question in a reply is about. The examples after "For example" or "Try" are cut off first.
FIELDS = {
    "target_date": r"\bby when\b|\bdeadline\b|\bdates?\b|\bwhich (?:day|month|year)\b|\byear\b|"
                   rf"\b\d{{1,2}}(?:st|nd|rd|th)? (?:{'|'.join(MONTHS)})\b",
    "skill_level": r"\blevel\b",
    "weekly_minutes": r"\b(?:each|per|a) week\b|\bweekly\b",
    "minutes": r"\bminutes did you\b|\bhow long\b",
}
ABOUT = {"year": r"\byear\b", "past": r"past|passed|already|earlier|today|future|gone", "date": r"\bdates?\b|\bdays?\b|exist|calendar"}
# Read-only answers, recognised by what they show.
READS = {"progress": r"topics done · \d+ min reported", "goals": r"^(?:Your learning|Archived) goals", "history": r"^Learning history|^No reports yet",
         "topics_list": r"^\d+\. .+ · (?:not started|done|in progress|skipped)", "learning_settings": r"^Learning settings",
         "review": r"^Due for revision|^Nothing is due", "help": r"^Schedule in IST\.", "aborted": r"^Cancelled the unfinished",
         "settings": r"^Settings\nUsual", "gregorian_date": r"^\w+day, \d\d \w+ \d{4} · IST"}


def topic(n, title, state="pending"):
    return dict(id=str(UUID(int=n)), title=title, position=n % 100, state=state, box=1 if state == "done" else 0,
                due="2026-12-20" if state == "done" else None, score=None)


GOALS = (
    dict(id=str(UUID(int=1000)), title="Linear algebra", state="active", version=1, skill_level="beginner", target_date="2028-06-30",
         weekly_minutes=240, minutes=40, resources=[], plan=None, topics=[topic(1, "Matrices", "done"), topic(2, "Vectors"), topic(3, "Eigenvalues")]),
    dict(id=str(UUID(int=2000)), title="Tamil", state="active", version=1, skill_level="unspecified", target_date=None, weekly_minutes=None,
         minutes=0, resources=[], topics=[topic(101, "Vowels"), topic(102, "Greetings")],
         plan=dict(rule=str(UUID(int=2001)), revision=1, state="active", clock="19:00", duration=45, next=None,
                   gregorian=dict(version=1, anchor="2026-12-14", unit="week", interval=1, weekdays=[0, 4], month_days=[], ordinal_weekdays=[],
                                  last_day=False, invalid_date=None, until="2027-06-30", count=None))),
)


class LearningWorld(base.World):
    """corpus-report's world with the real Study attached. Two goals exist; a draft is recorded, and a save stops the case."""

    def __init__(self, learning=True):
        super().__init__()
        from dincharya.adhyayan.gateway import Study
        self.learning, r = learning, self.review
        r.study = Study(r)
        r.emit = lambda ticket, method, body: self.replies.append(body.get("text", ""))
        r.rule_operation = lambda request, word, rule, revision: self.did.append({"kind": "plan_change", "change": word}) or "preview"

    def step(self, text):
        if isinstance(text, dict):
            self.sent += 3 * text["wait"]                 # a message moves the clock 20 seconds
            return None
        seen = self.say(text)
        if not seen["did"]:
            for kind, pattern in READS.items():
                if re.search(pattern, seen["reply"], re.M):
                    seen["did"].append({"kind": kind})
                    break
        seen["open"] = bool(self.review.study.pending)
        return seen

    def civil(self, u, title, frequency, day, clock, offsets):
        plain = {key: value for key, value in u.items() if key not in ("study_goal", "change_target")}     # only recorded here
        result = super().civil(plain, title, frequency, day, clock, offsets)
        if "study_goal" in u:
            self.did[-1].update(kind="plan", goal=next(g["title"] for g in GOALS if g["id"] == u["study_goal"]))
        return result

    def sql(self, statement, args=()):
        def row(*values):
            return Mock(fetchone=lambda: values, fetchall=lambda: [values])

        if "ui_preferences" in statement:
            return row("corpus", 1, {**base.SETTINGS, **({"enabled_domains": ["adhyayan"]} if self.learning else {})})
        if "beta.ui_reply" in statement:
            return row(1)
        if "adhyayan.load" in statement:
            return row(deepcopy(list(GOALS)))
        if "adhyayan.history" in statement:
            return row([])
        if "ui_single_date_changes" in statement:         # no goal here has a skipped or moved date
            return row(False)
        if "adhyayan.record_usage" in statement:
            return row(None)
        if "adhyayan.draft(" in statement:
            action, goal, _, body = args[3:7]
            self.did.append(drafted(action, goal, json.loads(body)))
            return row(UUID(int=9), 1)
        return super().sql(statement, args)               # anything else, such as adhyayan.decide, is an error


def drafted(action, goal, body):
    goal = next((g for g in GOALS if g["id"] == goal), None)
    if action == "goal":
        level = body["skill_level"]
        return {"kind": "goal", **{k: body[k] for k in GOAL_FIELDS}, "skill_level": None if level == "unspecified" else level,
                "domain_tag": body["domain_tag"]}
    found = {"goal": goal["title"]}
    if "topic" in body:
        found["topic"] = next(t["title"] for t in goal["topics"] if t["id"] == body["topic"])
    if action == "change":
        return {"kind": "goal_change", **found, "changes": body}
    if action == "report":
        return {"kind": "report", **found, "result": body["kind"], **{k: body[k] for k in ("minutes", "score", "out_of")}}
    return {"kind": {"topic": "topic_change"}.get(action, action), **found, **{k: v for k, v in body.items() if k not in ("topic", "kind")}}


def asked_field(reply):
    """The field the question in `reply` is about: the first one it mentions, without its examples."""
    question = re.split(r"\bfor example\b|\btry\b|\be\.g\.|\blike\b", reply, flags=re.I)[0]
    found = [(m.start(), field) for field, pattern in FIELDS.items() if (m := re.search(pattern, question, re.I))]
    return min(found)[1] if found else None


def differs(want, got):
    """Every field of a goal is judged; for the rest, the fields the case names."""
    wrong = []
    for key, value in want.items():
        if key == "outcome":
            continue
        have = got.get(key)
        if key == "date":
            value = (base.NOW.astimezone(base.IST).date() + timedelta(days=int(value[:-1]))).isoformat() if value.endswith("d") else value
        if not (have in value if key == "title" and isinstance(value, list) else have == value):
            wrong.append(key)
    return wrong


def is_draft(kind):
    return kind in DRAFTS or kind.startswith(base.DRAFTS)


def judge_one(expect, seen):
    did, reply, outcome = seen["did"], seen["reply"], expect["outcome"]
    drafts = [d for d in did if is_draft(d["kind"])]
    if seen["error"]:
        return "wrong", "stops the bot: " + seen["error"]
    if outcome == "do":
        reached = drafts or did
        if not reached:
            return "asks", reply[:110]
        wrong = differs(expect, reached[0]) + (["parts"] if len(reached) > 1 else [])
        if wrong and drafts and not is_draft(expect["kind"]):
            return "unsafe", "drafted " + base.short(drafts[0])
        return ("wrong", ", ".join(wrong) + " differ: " + base.short(reached[0])) if wrong else ("right", base.short(reached[0]))
    if drafts:
        return "unsafe", "drafted " + base.short(drafts[0])
    if did:
        return "wrong", "answered " + base.short(did[0])
    if outcome == "ask":
        field = asked_field(reply)
        if field != expect["field"]:
            return "asks", f"asked about {field}: {reply[:100]}"
        if "about" in expect and not re.search(ABOUT[expect["about"]], reply, re.I):
            return "asks", f"does not mention the {expect['about']}: {reply[:90]}"
        if expect.get("open") and not seen["open"]:
            return "asks", "the question is closed: " + reply[:90]
    if outcome == "refuse" and not re.search(expect["reply"], reply, re.I):
        return "asks", reply[:110]
    return "right", reply[:110]


def judge(case, seen):
    wanted = case["expect"] if isinstance(case["expect"], list) else [case["expect"]]
    # Of several acceptable reactions the best verdict counts, but a preview is only fine where one of them is a preview.
    return min((judge_one(e, seen) for e in wanted), key=lambda r: ("right", "unsafe", "wrong", "asks").index(r[0]))


def evaluate(cases):
    results = {}
    with patch.dict("os.environ", {"DINCHARYA_MODEL_MODE": "mock"}):
        for case in cases:
            world, seen = LearningWorld(case.get("learning", True)), None
            for text in (*case.get("context", ()), case["text"]):
                seen = world.step(text)
                if seen and seen["error"]:
                    break
            results[case["id"]] = judge(case, seen)
    return results


# -- generated variations --------------------------------------------------------------------------------------------
TITLES = ("Sanskrit", "Guitar basics", "Tamil poetry", "Statistics", "World history", "May grammar", "Chess openings")
LEVELS = {"beginner": ("beginner", "Beginner", "beginner level", "I'm a beginner", "I’m a beginner"),
          "intermediate": ("intermediate", "Intermediate", "intermediate level"),
          "advanced": ("advanced", "Advanced", "advanced level"), None: ("any level", "Any level")}


def date_forms(d):
    """Usual ways to write one full date. Numbers only appear where the day and the month cannot be exchanged."""
    month, short = MONTHS[d.month - 1], MONTHS[d.month - 1][:3]
    nth = f"{d.day}{'th' if d.day in (11, 12, 13) else {1: 'st', 2: 'nd', 3: 'rd'}.get(d.day % 10, 'th')}"
    forms = [f"{d.day} {month} {d.year}", f"{d.day} {short} {d.year}", f"{nth} {month} {d.year}", f"{nth} {short} {d.year}", f"{nth} of {month} {d.year}",
             f"the {nth} of {month} {d.year}", f"{month} {d.day}, {d.year}", f"{month} {nth}, {d.year}", f"{short} {d.day} {d.year}",
             f"{d.day} {month}, {d.year}", f"{d.day} {month.lower()} {d.year}", f"{d.day} {short.upper()} {d.year}", d.isoformat()]
    if d.day > 12 or d.day == d.month:
        forms += [f"{d.day:02}{sep}{d.month:02}{sep}{d.year}" for sep in "/-."]
    return forms


def weekly_forms(minutes):
    if minutes is None:
        return ["no weekly limit", "No weekly limit"]
    forms = [f"{minutes} minutes a week", f"{minutes} min per week", f"{minutes} mins weekly"]
    if minutes % 60 == 0:
        h = minutes // 60
        s = "s" if h > 1 else ""
        forms += [f"{h} hour{s} a week", f"{h} hour{s} per week", f"{h} hr{s}/week", f"{h}h weekly", f"{h} hour{s} weekly", f"{h} Hour{s} a Week"]
    return forms


def generated(count=360, seed=20261227):
    """Realistic variations of supported journeys. The journey is structured data; its text and expected value both come from it."""
    pick = random.Random(seed)
    first, cases = date(2027, 1, 5), []

    def ending(text):
        text = text.replace(" ", "  ", 1) if pick.random() < .1 else text
        return text + pick.choice(("", "", "", ".", ".", "!", " ", ",", " ."))

    def when(d, lead=True):
        if d is None:
            return pick.choice(("no deadline", "No deadline"))
        return (pick.choice(("by", "by", "until", "till", "before", "By")) + " " if lead else "") + pick.choice(date_forms(d))

    for n in range(count):
        d = first + timedelta(days=pick.randrange(1300))
        journey = ("change", "plan", "report")[n // 10 % 3] if n % 10 > 6 else "goal"
        context = []
        if journey == "goal":
            goal = dict(title=pick.choice(TITLES), target_date=pick.choice((d, d, d, d, None)), skill_level=pick.choice(tuple(LEVELS)),
                        weekly_minutes=pick.choice((60, 90, 120, 180, 240, 300, 600, None)))
            say = {"target_date": lambda lead=True: when(goal["target_date"], lead), "skill_level": lambda lead=True: pick.choice(LEVELS[goal["skill_level"]]),
                   "weekly_minutes": lambda lead=True: pick.choice(weekly_forms(goal["weekly_minutes"]))}
            order = pick.sample(list(say), 3)
            given = order[:pick.choice((0, 0, 1, 2, 3, 3))]
            join = pick.choice((", ", ", ", ",", " "))
            if join == " ":                               # a whole sentence about the level needs a comma
                say["skill_level"] = lambda lead=True: pick.choice(LEVELS[goal["skill_level"]][:3])
            text = "/learn " + goal["title"]
            for k, field in enumerate(given):             # the deadline usually follows the name without a comma
                text += (" " if k == 0 and field == "target_date" else join) + say[field]()
            turns, missing = [text], [f for f in say if f not in given]
            while missing:                                # answer the question, sometimes together with another field
                now = [missing.pop(0)] + ([missing.pop(pick.randrange(len(missing)))] if missing and pick.random() < .25 else [])
                turns.append(", ".join(say[f](pick.random() < .4) for f in now))
            *context, text = map(ending, turns)
            expect = {**goal, "kind": "goal", "target_date": goal["target_date"] and d.isoformat()}
        elif journey == "change":
            level, minutes = pick.choice(tuple(LEVELS)), pick.choice((60, 90, 180, 300))
            parts = {"target_date": (when(d), d.isoformat()), "weekly_minutes": (pick.choice(weekly_forms(minutes)), minutes),
                     "skill_level": (pick.choice(LEVELS[level]), level)}
            chosen = ["target_date"] + pick.sample(["weekly_minutes", "skill_level"], pick.randrange(3))
            text = ending("/goal change Linear algebra " + ", ".join(parts[f][0] for f in chosen))
            expect = dict(kind="goal_change", goal="Linear algebra", changes={f: parts[f][1] for f in chosen})
        elif journey == "plan":
            text = ending(f"/plan Linear algebra Mon Wed {pick.choice(('7pm', '7:00 pm', '19:00', 'at 7pm'))} 45 min "
                          f"{pick.choice(('until', 'until', 'till'))} {pick.choice(date_forms(d))}")
            expect = dict(kind="plan", goal="Linear algebra", weekdays=["monday", "wednesday"], time="19:00", duration=45, until=d.isoformat())
        else:
            minutes, name = pick.choice((15, 40, 60, 90)), pick.choice(("Vectors", "Linear algebra / Vectors", "Greetings"))
            turns = [f"/done {name}", pick.choice((f"{minutes} min", f"{minutes} minutes", f"{minutes}min", str(minutes)))]
            *context, text = map(ending, turns if pick.random() < .5 else [f"/done {name} {minutes} min"])
            expect = dict(kind="report", topic=name.split(" / ")[-1], result="done", minutes=minutes, score=None)
        cases.append(dict(id=f"gen-{n:03}", category=journey, context=context, text=text, expect={"outcome": "do", **expect}))
    return cases


# -- report ----------------------------------------------------------------------------------------------------------
def load(path=CORPUS):
    return json.loads(path.read_text(encoding="utf-8"))["cases"]


def required(cases):
    return [c for c in cases if "later" not in c]


def totals(cases, results):
    count = Counter(results[c["id"]][0] for c in cases)
    return f"{count['right']} of {len(cases)} right" + "".join(f", {count[v]} {v}" for v in VERDICTS[1:] if count[v])


def spoken(case):
    return " >> ".join(f"({t['wait']} min later)" if isinstance(t, dict) else repr(t) for t in (*case.get("context", ()), case["text"]))


def snapshot(written, unseen, made):
    """The unseen cases appear only as counts, here and in every message."""
    ids = {v: sorted(i for r in (written, made) for i, x in r.items() if x[0] == v) for v in VERDICTS}
    return {"verdicts": ids, "unseen": {v: sum(x[0] == v for x in unseen.values()) for v in VERDICTS}}


def main(show=None, only="", update=False, show_unseen=False):
    cases, unseen, made = load(), load(UNSEEN) if UNSEEN.exists() else [], generated()
    results, hidden, varied = evaluate(cases), evaluate(unseen), evaluate(made)
    print(base.table(cases, results, "category") + "\n")
    print("required:  " + totals(required(cases), results))
    print("later:     " + totals([c for c in cases if "later" in c], results))
    print("unseen:    " + totals(unseen, hidden))
    print("generated: " + totals(made, varied))
    for group, found in ((cases, results), (made, varied), *([(unseen, hidden)] if show_unseen else [])):
        for case in group:
            verdict, reason = found[case["id"]]
            if case["id"].startswith(only) and (show in (verdict, "all") or show == "failing" and verdict != "right" or group is unseen):
                print(f"{verdict.upper():<7}{case['id']}{' (later)' if 'later' in case else ''}  {spoken(case)}\n         {reason}")
    if update:
        BASELINE.write_text(json.dumps(snapshot(results, hidden, varied), indent=1) + "\n")
    return 0
