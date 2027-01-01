"""Telegram study journeys on the existing gateway. Every write is previewed and confirmed; calendar time stays in the
existing schedule, conflict and approval path. Attached only when the learning schema is installed."""
from datetime import date, datetime
import json
import re
from uuid import UUID

from dincharya.adhyayan import plan as planner
from dincharya.adhyayan.contracts import InvalidContent, MockLearningProvider
from dincharya.adhyayan.goal_text import SPENT, DateQuestion, read_details, spent, tidy
from dincharya.adhyayan.intent import LearningRequest, check_plan, goal_request, parse_learning
from dincharya.adhyayan.revision import ALGORITHM, RevisionPolicy, next_item
from dincharya.attended_gateway import identity, positive, private
from dincharya.feedback_intent import IST
from dincharya.gregorian import GregorianRecurrence, WEEKDAYS
from dincharya.lunar_intent import Clarify, DIGITS
from dincharya.plain_text import Sentence
from dincharya.read_fields import WEEKDAY, clock, read_fields, weekday_numbers

DEFAULTS = {"session_minutes": None, "study_windows": (), "max_sessions_per_day": 2, "revision_enabled": True,
            "quiz_length": 5, "revision_intervals": RevisionPolicy().intervals, "up_percent": 80, "reset_percent": 50}
QUESTIONS = {
    "target_date": "By when? For example, by 30 June 2028, or no deadline.",
    "skill_level": "What is your level? Beginner, intermediate, advanced or any level.",
    "weekly_minutes": "How much time each week? For example, 4 hours a week, or no weekly limit.",
}
MARKS = {"done": "done", "skipped": "skipped", "in_progress": "in progress", "pending": "not started"}
KINDS = {"done": "Done", "partial": "Partly done", "skipped": "Skipped", "quiz_result": "Practice quiz"}
# Words of a request that has nothing to do with the open question. Anything else is answered with the question again.
OTHER = re.compile(r"\?|\d\s*[ap]\.?m\b|\d:\d\d|\b(?:schedule|book|remind(?:er|ers)?|cancel|delete|remove|pause|resume|skip|move|change|show|today|tomorrow|"
                   r"yesterday|every|daily|tithi|panchang|paksha|sunrise|sunset|what|when|which|how|why|who|kya|kab|kal|aaj|dikhao|batao)\b|"
                   r"तिथि|पंचांग|क्या|कब|कल|आज|याद|रद्द|दिखाओ|बताओ", re.I)
STOP = re.compile(r"(?:cancel|stop|abort|quit|never\s*mind|forget it|leave it|rehne do|रहने दो)(?: (?:it|this|that))?", re.I)
YEAR = re.compile(r"(?:in |the year )?(\d{4})(?=$|[\s,])", re.I)
# "How is my algebra going?" and "Study algebra every Tuesday at 6 PM": only for a goal that exists.
PROGRESS = tuple(re.compile(p, re.I) for p in (
    r"how(?:'s|’s| is| are) (?:my )?(.+?)(?: (?:study|studies|learning|course|goal))? (?:going|coming along|progressing|doing)\s*\??",
    r"how (?:far|much) (?:am i|have i (?:got|done|finished|completed))(?: (?:with|in|of))? (?:my )?(.+?)\s*\??", r"(?:show )?(?:my )?(.+?) progress\s*\??",
    r"how much of (?:my )?(.+?) (?:have i (?:got |)(?:done|finished|completed|covered)|is (?:done|left))\s*\??", r"how am i (?:doing|getting on|progressing) (?:with|in|at) (?:my )?(.+?)\s*\??",
    r"what(?:'s|’s| is) (?:next|left|the next topic) (?:in|for|of) (?:my )?(.+?)\s*\??",
    r"(?:meri |mera |मेरी |मेरा )?(.+?) (?:kais[aie]|कैस[ाीे]) (?:chal|ja|चल|जा) (?:rah[aie]|रह[ाीे]) (?:hai|है)\s*[?।]?", r"(?:meri |mera )?(.+?) (?:mein|me|में) (?:kitna|कितना) (?:hua|हुआ)(?: (?:hai|है))?\s*[?।]?"))
TO_STUDY = r"(?<!\S)(?:padhna|padhni|padhunga|padhungi|पढ़ना|पढ़नी|पढ़ूँगा|पढ़ूँगी)(?:\s+(?:hai|है))?(?!\S)"
PLANNED = re.compile(rf"^(?:please |i want to |let me )?(?:plan|study|revise|practi[sc]e|learn)\s|{TO_STUDY}", re.I)
TODAY = re.compile(r"what (?:should|do|can) i (?:study|learn)(?: (?:today|now|next))?\s*\??|(?:aaj|आज) (?:kya|क्या) (?:padhna|padhu|padhun|padhoon|पढ़ना|पढ़ूँ|पढ़ूं)(?: (?:hai|है))?\s*[?।]?", re.I)
CHANGED = "Something changed since this preview. Please send your request again."
OFF = "Learning is off. Send /settings study on to turn it on."
HELP = ("\n\nLearning: /learn Linear algebra by 30 June 2028, beginner, 4 hours a week"
        "\n/goal finish, archive, reopen, rename or change · /history"
        "\n/topics · /resource (with only a topic it lists what you saved) · /plan · /done · /quiz · /explain · /review · /progress · /settings study")
CARDS_HELP = "\n/card Topic | Question | Answer · /recall Topic to practise your cards"


def fit(text, limit=3900):
    """Replies have a hard length limit. Long lists are cut at a line and say so."""
    if len(text.encode("utf-16-le")) // 2 <= limit:
        return text
    lines = text.split("\n")
    while len(lines) > 1 and len("\n".join(lines).encode("utf-16-le")) // 2 > limit:
        lines.pop()
    lines[0] = lines[0][:limit // 2]
    return "\n".join(lines) + "\n… more not shown."


def day_text(value):
    value = date.fromisoformat(value) if isinstance(value, str) else value
    return f"{value:%d %b %Y}"


def study_plan(text, titles, local):
    """The weekly plan in "Study algebra every Tuesday and Thursday at 6 PM for 1 hour", or None. One date is a calendar entry."""
    s = Sentence(text)
    if m := s.find(rf"(?<!every )(?<!and )(?<!, )(?:{WEEKDAY})(?: (?:,|and))+ (?:{WEEKDAY})(?:(?: (?:,|and))+ (?:{WEEKDAY}))*"):
        text = f"{s.text[:s.words[s.at.index(m.start())].start()]}every {s.text[s.words[s.at.index(m.start())].start():]}"      # "Monday and Wednesday"
    try:
        f = read_fields(re.sub(r"^(?:please |i want to |let me )?(?:plan|study|revise|practi[sc]e|learn)\s+", "Schedule ", re.sub(TO_STUDY, "", text, flags=re.I), flags=re.I), local)
    except Clarify:
        return None
    title = (f.title or "").casefold()
    repeat = (f.repeat or "").casefold()
    days = {"every day": range(7), "weekdays": range(5), "weekends": (5, 6)}.get(repeat) or (repeat.startswith("every ") and not re.search(r"\d|month|year|week", repeat) and weekday_numbers(repeat))
    if title not in titles or not days or f.unread or f.problem or f.offsets is not None or len(f.clocks) != 1:
        return None
    limits = dict(limit.split(" ", 1) for limit in f.limits)
    count = limits.get("for", "").split(" ")[0]
    return LearningRequest("plan", dict(goal=titles[title], weekdays=tuple(days), clock=clock(f.clocks[0]), duration=f.minutes,
                                        start=limits.get("starting") and date.fromisoformat(limits["starting"]), until=limits.get("until") and date.fromisoformat(limits["until"]),
                                        count=int(count) if count else None))


def reading(learning):
    """Whether a request only shows what is saved."""
    return learning.action in ("history", "goals", "references", "review", "progress") or learning.action == "topics" and not learning.fields["titles"]


HISTORY = 100                   # the most rows that adhyayan.history returns


class Study:
    cards = False                 # older installed study schemas keep their original journeys

    def __init__(self, review):
        self.review, self.pending = review, None
        self.args = (review.owner, review.bot)

    @staticmethod
    def installed(conn):
        return conn.execute("SELECT to_regprocedure('adhyayan.load(bigint,bigint)') IS NOT NULL").fetchone() == (True,)

    # -- state ---------------------------------------------------------------------------------------------------
    def sql(self, statement, *values):
        return self.review.conn.execute(statement, (*self.args, *values)).fetchone()

    def goals(self, archived=False):
        """Active and finished goals; with `archived`, every goal."""
        return [g for g in self.sql("SELECT adhyayan.load(%s,%s)")[0] if archived or g["state"] != "archived"]

    def preferences(self, request=None):
        from dincharya.preference_review import load_preferences
        return load_preferences(self.review, request)

    def settings(self):
        return {**DEFAULTS, **self.preferences().settings.get("learning", {})}

    def enabled(self):
        return "adhyayan" in self.preferences().settings.get("enabled_domains", ())

    # -- routing -------------------------------------------------------------------------------------------------
    def _waiting(self, now):
        if self.pending and self.pending[0] <= now.timestamp():
            self.pending = None
        return self.pending

    def _answer(self, text, today):
        """The open question completed by `text`, or None when `text` does not answer it. An answer that needs one more
        word (a year, a possible date) is a Clarify, and the question stays open."""
        expires, kind, prior = self.pending
        text = tidy(text.translate(DIGITS))
        if kind == "date":
            request, field, partial = prior
            if partial and (year := YEAR.match(text)):
                text = f"{partial} {year[1]}{text[year.end():]}"
            try:
                found = read_details(text, today, "target_date")
                changing = request.action == "goal_change"
                if not found or set(found[0]) - ({"target_date", "skill_level", "weekly_minutes"} if changing else {"target_date"}):
                    return None
                if not found[1] and ("target_date" not in found[0] or not (changing or found[0]["target_date"])):
                    return None                                 # a plan needs the date it asked about
                if found[1]:
                    raise found[1]
            except DateQuestion as error:
                self.pending = (expires, kind, (request, field, error.partial))
                raise
            if changing:
                return LearningRequest(request.action, {**request.fields, "changes": {**request.fields["changes"], **found[0]}})
            return check_plan(LearningRequest(request.action, {**request.fields, field: found[0]["target_date"]}))
        if kind != "goal":
            minutes = None if text.casefold() == "no minutes" else _minutes(text.casefold())
            return None if minutes == -1 else LearningRequest(prior.action, {**prior.fields, "minutes": minutes, "asked": True})
        goal, partial = prior
        fields = goal.fields
        if partial and (year := YEAR.match(text)):
            text = f"{partial} {year[1]}{text[year.end():]}"
        found = read_details(text, today, fields["missing"][0])
        if not found:
            return None
        known = {key: value for key, value in fields.items() if key not in ("title", "missing", *fields["missing"])}
        goal = goal_request(fields["title"], {**known, **found[0]})
        if found[1]:
            self.pending = (expires, kind, (goal, found[1].partial))
            raise found[1]
        return goal

    def _other(self, text, now):
        """True when `text` is a request of its own while a question is open."""
        from dincharya.daily_queries import read_command
        from dincharya.feedback_intent import panchang_question
        try:
            if re.fullmatch(r"(?:(?:by|on|before) )?(?:tomorrow|kal|parso|कल|परसों)(?: (?:tak|तक))?[.!]?", text, re.I):
                return False                                    # an answer, though no deadline
            return bool(len(text) > 80 or OTHER.search(text) or read_command(text) or parse_learning(text, now.astimezone(IST).date())
                        or panchang_question(text, now))
        except Clarify:
            return True

    def _question(self):
        _, kind, prior = self.pending
        if kind == "date":
            return "Which full date did you mean? For example, 30 June 2028."
        return QUESTIONS[prior[0].fields["missing"][0]] if kind == "goal" else "How many minutes did you study? For example, 40 min, or no minutes."

    def claims(self, text, now):
        """True when local learning rules own this text, so it never reaches a model fallback."""
        if self._waiting(now):
            return True
        try:
            found = parse_learning(text, now.astimezone(IST).date()) is not None
        except Clarify:
            found = True
        return found and (text.startswith("/") or self.enabled())

    def message(self, u, m, text, now):
        """The reply for a learning request, or None when this is not one."""
        request, today = u["update_id"], now.astimezone(IST).date()
        waiting, answered = self._waiting(now), None
        if text.casefold() == "/abort":
            self.pending = None
            return None
        if waiting and not text.startswith("/"):
            if STOP.fullmatch(tidy(text)):
                self.pending = None
                return self.review.reply(request, "Stopped. Nothing was saved.")
            try:
                answered = self._answer(text, today)
            except Clarify as error:
                return self.review.reply(request, str(error))
            if not answered and not self._other(text, now):
                return self.review.reply(request, f"I did not understand that answer. {self._question()} To stop, send /abort.")
        self.pending = learning = None
        busy = any(p and p[0] > now.timestamp() for p in (self.review.pending_intent, self.review.pending_lunar_natural))
        try:
            if answered:
                learning = answered
            elif text.startswith("/") or not busy:
                learning = parse_learning(text, today)
            else:
                return None
            if not text.startswith("/") and not answered and self.enabled():
                learning = self.spoken(learning, text, now)
            if learning is None:
                return None
            if learning.action not in ("settings", "plan_pause", "plan_resume", "plan_cancel", "session") and not self.enabled():
                if not text.startswith("/"):
                    return None
                return self.review.answer(request, OFF, screen()) if reading(learning) else self.review.reply(request, OFF)
            self.review.pending_lunar_natural = self.review.pending_intent = self.review.rule_edit = None
            if learning.action == "goal":
                return self.goal(request, learning, now)
            if learning.action == "report":
                return self.report(request, learning, now)
            if learning.action == "session":
                return self.session_report(request, now, **learning.fields)
            if learning.action.startswith("plan"):
                return self.plan(u, m, learning, now)
            if learning.action in ("goal_change", "topic_change"):
                return getattr(self, learning.action)(request, learning.fields, now)
            handler = {"history": self.history, "goals": self.goals_command, "topics": self.topics, "resource": self.resource, "references": self.references, "review": self.review_command,
                       "progress": self.progress, "explain": self.explain, "card": self.card, "recall": self.recall, "quiz": self.quiz, "settings": self.settings_command}
            return handler[learning.action](request, learning.fields, now)
        except Clarify as error:
            if not text.startswith("/") and not answered and not self.enabled():
                return None
            if isinstance(error, DateQuestion) and error.request:       # the rest of the goal waits for its date
                if not self.enabled():
                    return self.review.reply(request, OFF)
                self.review.pending_lunar_natural = self.review.pending_intent = self.review.rule_edit = None
                self.pending = (now.timestamp() + 900, *(("goal", (error.request, error.partial)) if error.request.action == "goal" else
                                                         ("date", (error.request, error.field, error.partial))))
            if learning is not None and reading(learning):
                return self.review.answer(request, fit(str(error)), screen())
            return self.review.reply(request, fit(str(error)))

    def spoken(self, learning, text, now):
        """`learning`, or what a sentence about an existing goal asks for. A report of an unknown topic is no report."""
        if learning is not None:
            known = {t["title"].casefold() for g in self.goals() for t in g["topics"]} if learning.fields.get("if_known") else set()
            if learning.action == "references":
                known |= {g["title"].casefold() for g in self.goals()}
            return learning if not learning.fields.get("if_known") or learning.fields["topic"].casefold() in known else None
        if TODAY.fullmatch(text.strip()):
            return LearningRequest("progress", dict(goal=None)) if self.goals() else None
        asked = next((m for pattern in PROGRESS if (m := pattern.fullmatch(text.strip()))), None)
        wanted = asked or PLANNED.search(text)
        if not wanted:
            return None
        titles = {g["title"].casefold(): g["title"] for g in self.goals()}
        if asked:
            return LearningRequest("progress", dict(goal=titles[asked[1].casefold()])) if asked[1].casefold() in titles else None
        return study_plan(text, titles, now.astimezone(IST))

    # -- goals, topics, resources --------------------------------------------------------------------------------
    def goal(self, request, learning, now):
        f = learning.fields
        if any(g["title"].casefold() == f["title"].casefold() for g in self.goals()):
            raise Clarify(f"You already have a goal called {f['title']}. See /progress {f['title']}.")
        if f["missing"]:
            self.pending = (now.timestamp() + 900, "goal", (learning, None))
            until = f" · by {day_text(f['target_date'])}" if f["target_date"] else ""       # a counted deadline can be checked here
            return self.review.reply(request, f"{f['title']}{until}\n{QUESTIONS[f['missing'][0]]}")
        body = {k: f[k] for k in ("title", "skill_level", "weekly_minutes", "domain_tag")}
        body["target_date"] = f["target_date"].isoformat() if f["target_date"] else None
        text = (f"New goal: {f['title']}\n{_goal_text(f['skill_level'], f['target_date'], f['weekly_minutes'])}\n"
                "Only the goal is saved. Nothing is added to your calendar.")
        return self.draft(request, "goal", None, body, text)

    def goals_list(self, goals):
        return [f"{g['title']} · {_done(g)} of {len(g['topics'])} topics done" + {"completed": " · finished", "archived": " · archived"}.get(g["state"], "")
                for g in goals]

    def find_goal(self, name, goals=None, *, having_plan=False):
        goals = self.goals() if goals is None else goals
        found = [g for g in goals if name is None or g["title"].casefold() == name.casefold()]
        if having_plan and name is None:
            found = [g for g in found if g["plan"]]
        if len(found) == 1:
            return found[0]
        if not goals:
            if self.goals(archived=True):
                raise Clarify("All your goals are archived. See them with /goal archived, or start one with /learn.")
            raise Clarify("You have no learning goals yet. Try /learn Linear algebra by 30 June 2028, beginner, 4 hours a week.")
        if name is None and not found:
            raise Clarify("You have no study plan yet. Try /plan " + goals[0]["title"] + " Mon Wed Fri 7pm 45 min.")
        if name is not None:
            raise Clarify(f"I can't find a goal called {name}. Your goals:\n" + "\n".join(g["title"] for g in goals))
        raise Clarify("Which goal is this for?\n" + "\n".join(g["title"] for g in found))

    def open_goal(self, goal):
        if goal["state"] != "active":
            raise Clarify(f"{goal['title']} is finished. To continue it, send /goal reopen {goal['title']} first.")
        return goal

    def goal_change(self, request, f, now):
        """Finish, archive, reopen, rename, or change the deadline, level or weekly time."""
        goals = self.goals(archived=True)
        titles = {g["title"].casefold() for g in goals if g["state"] != "archived"}
        f = next((r for r in reversed(f.get("readings", ())) if r["goal"].casefold() in titles), f)
        changes = f["changes"]
        state = changes.get("state")
        named = [g for g in goals if g["title"].casefold() == f["goal"].casefold()]
        pool = [g for g in named if (g["state"] != "active") == (state == "active")] or named        # an archived goal can share a title
        if state != "active":
            pool = [g for g in pool if g["state"] != "archived"]
        goal = _current(pool) if pool else self.find_goal(f["goal"], [g for g in goals if g["state"] != "archived"])
        title, wanted = goal["title"], changes.get("title", goal["title"])
        if state == goal["state"]:
            raise Clarify(f"{title} is already {'active' if state == 'active' else 'finished'}.")
        if state in ("completed", "archived") and goal["plan"] and goal["plan"]["state"] in ("active", "paused"):
            raise Clarify(f"{title} still has a study plan in your calendar. Send /plan cancel {title} first.")
        if goal["state"] == "archived" or "title" in changes:
            if any(g["id"] != goal["id"] and g["state"] != "archived" and g["title"].casefold() == wanted.casefold() for g in goals):
                raise Clarify(f"You already have a goal called {wanted}. Rename that one first.")
        if state:
            left = sum(t["state"] in ("pending", "in_progress") for t in goal["topics"])
            text = {"completed": f"Finish {title}? " + (f"{left} of {len(goal['topics'])} topics are still open. " if left else "")
                                 + "Its history stays, and its topics still come up in /review.",
                    "archived": f"Archive {title}? It leaves your lists and /review. Its history stays, and /goal reopen {title} brings it back.",
                    "active": f"Reopen {title}?"}[state]
        elif "title" in changes:
            text = f"Rename {title} to {wanted}?" + (" Its calendar title stays the same until you change the plan." if goal["plan"] else "")
        else:
            level, date_, weekly = (changes.get(k, goal[k]) for k in ("skill_level", "target_date", "weekly_minutes"))
            text = f"Change {title}\n" + _goal_text(level, date_, weekly) + ("\nYour study plan does not change." if goal["plan"] else "")
        body = {k: v.isoformat() if isinstance(v, date) else v for k, v in changes.items()}
        return self.draft(request, "change", goal, body, text)

    def topic_change(self, request, f, now):
        titles = {t["title"].casefold() for g in self.goals() for t in g["topics"]}
        f = next((r for r in reversed(f.get("readings", ())) if r["topic"].casefold() in titles), f)
        goal, topic = self.find_topic(f)
        self.open_goal(goal)
        changes = f["changes"]
        if "title" in changes:
            if any(t["id"] != topic["id"] and t["title"].casefold() == changes["title"].casefold() for t in goal["topics"]):
                raise Clarify(f"{goal['title']} already has a topic called {changes['title']}.")
            text = f"Rename {goal['title']} / {topic['title']} to {changes['title']}?"
        else:
            if topic["state"] in ("pending", "in_progress"):
                raise Clarify(f"{topic['title']} is still open.")
            text = f"Reopen {goal['title']} / {topic['title']}? Earlier reports stay in your history."
        return self.draft(request, "topic", goal, dict(topic=topic["id"], **changes), text)

    def history(self, request, f, now):
        goal = None
        if f["goal"]:
            goals = self.goals(archived=True)
            goal = _current([g for g in goals if g["title"].casefold() == f["goal"].casefold()]) or self.find_goal(f["goal"], goals)
        rows, = self.sql("SELECT adhyayan.history(%s,%s,%s,%s)", goal["id"] if goal else None, 30)
        if not rows:
            return self.review.answer(request, "No reports yet. After studying, send /done with the topic, for example /done Matrices 40 min.", screen(goal))
        lines = [f"{day_text(r['day'])} · " + (r["topic"] if goal else f"{r['goal']} / {r['topic']}") + " · " + KINDS[r["kind"]]
                 + (f" · {r['minutes']} min" if r["minutes"] is not None else "") + (f" · {r['score']}/{r['out_of']}" if r["score"] is not None else "")
                 for r in rows]
        return self.review.answer(request, fit("\n".join([f"Learning history{' · ' + goal['title'] if goal else ''}, newest first", *lines])), screen(goal))

    def find_topic(self, f):
        goals = self.goals()
        if f["goal"]:
            goals = [self.find_goal(f["goal"], goals)]
        found = [(g, t) for g in goals for t in g["topics"] if t["title"].casefold() == f["topic"].casefold()]
        if len(found) == 1:
            return found[0]
        if found:
            raise Clarify("Which one?\n" + "\n".join(f"{g['title']} / {t['title']}" for g, t in found))
        if not f["goal"] and any(g["title"].casefold() == f["topic"].casefold() for g in goals):
            raise Clarify(f"{f['topic']} is a goal, not a topic. Name one of its topics, or send /goal to see how to change the whole goal.")
        parts = [p.casefold() for p in re.split(r",? (?:and|aur|और|&) |, ", f["topic"])]
        if len(parts) > 1 and all(any(t["title"].casefold() == p for g in goals for t in g["topics"]) for p in parts):
            raise Clarify("Which one? Give one topic at a time, each with its own minutes. For example: /done " + f["topic"][:len(parts[0])] + " 40 min")
        raise Clarify(f"I can't find a topic called {f['topic']}. Send /topics with a goal name to list its topics.")

    def topics(self, request, f, now):
        goal = self.find_goal(f["goal"])
        if not f["titles"]:
            lines = [f"{t['position']}. {t['title']} · {MARKS[t['state']]}" for t in goal["topics"]]
            return self.review.answer(request, fit("\n".join([goal["title"], *(lines or [
                f"No topics yet. Try /topics {goal['title']}: first topic; second topic."])])), screen(goal))
        self.open_goal(goal)
        have = {t["title"].casefold() for t in goal["topics"]}
        again = [t for t in f["titles"] if t.casefold() in have]
        if again:
            raise Clarify(f"{goal['title']} already has {', '.join(again)}. Send only the new topics.")
        first = len(goal["topics"]) + 1
        text = "\n".join([f"Add topics to {goal['title']}, in this order:", *(f"{n}. {t}" for n, t in enumerate(f["titles"], first))])
        return self.draft(request, "topics", goal, {"titles": list(f["titles"])}, text)

    def resource(self, request, f, now):
        goal, topic = self.find_topic(f)
        title = f["title"] or f["locator"][:200]
        text = (f"Save a reference for {goal['title']} / {topic['title']}:\n{f['kind']}: {title}"
                + (f"\n{f['locator']}" if f["locator"] and f["locator"] != title else "") + "\nIt is stored as text and is not opened.")
        return self.draft(request, "resource", goal, dict(topic=topic["id"], kind=f["kind"], title=title, locator=f["locator"]), text)

    def references(self, request, f, now):
        """What /resource saved for one topic, for a goal, or for everything."""
        goals = self.goals()
        named = [g for g in goals if f["topic"] and not f["goal"] and g["title"].casefold() == f["topic"].casefold()]
        topics = [(g, t) for g in named or goals for t in g["topics"]] if named or not f["topic"] else [self.find_topic(f)]
        about = f"{topics[0][0]['title']} / {topics[0][1]['title']}" if f["topic"] and not named else named[0]["title"] if named else ""
        blocks = []
        for g, t in topics:
            found = [f"{r['kind']} · {r['title']}" + (f" · {r['locator']}" if r["locator"] not in (None, r["title"]) else "") for r in g["resources"] if r["topic"] == t["id"]]
            if found:
                blocks.append("\n".join([f"{g['title']} / {t['title']}", *found]))
        return self.review.answer(request, fit("Your saved references\n\n" + "\n\n".join(blocks)) if blocks else
                                  f"No references are saved{' for ' + about if about else ''}. To add one: /resource {topics[0][1]['title'] if topics else 'Matrices'} book Chapter 2.", screen(topics[0][0] if about else None))

    # -- plans ---------------------------------------------------------------------------------------------------
    def plan(self, u, m, learning, now):
        f, request, action = learning.fields, u["update_id"], learning.action
        goals = self.goals()
        goal = self.find_goal(f["goal"], goals, having_plan=action != "plan")
        current = goal["plan"]
        if action != "plan":
            if not current:
                raise Clarify(f"{goal['title']} has no study plan.")
            if action in ("plan_pause", "plan_resume", "plan_cancel"):
                word = action[5:]
                if word == "pause" and current["state"] == "paused":
                    raise Clarify("This plan is already paused.")
                if word == "resume" and current["state"] == "active":
                    raise Clarify("This plan is already active.")
                return self.review.rule_operation(request, word, UUID(current["rule"]), current["revision"])
        if current and current["state"] == "paused":
            raise Clarify(f"The current plan for {goal['title']} is paused. Send /plan resume {goal['title']} first.")
        self.open_goal(goal)
        settings, local = self.settings(), now.astimezone(IST)
        if action == "plan":
            weekdays, clock, start, until, count = (f[k] for k in ("weekdays", "clock", "start", "until", "count"))
            duration = f["duration"] or settings["session_minutes"]
            if duration is None:
                raise Clarify("How long is each session? Add a length, for example 45 min.")
            if until is None and count is None and goal["target_date"]:
                until = date.fromisoformat(goal["target_date"])
        else:
            rule = GregorianRecurrence.from_payload(current["gregorian"]) if current["gregorian"] else None
            if rule is None or rule.unit != "week" or rule.interval != 1 or not current["clock"] or not current["duration"]:
                raise Clarify("This plan was changed in /rules. Use /rules to modify it again.")
            weekdays, start, until, count = planner.moved(rule, current["clock"], local, swap=f.get("moves"))
            clock, duration = f.get("clock") or current["clock"], current["duration"]
        draft = planner.build(goal["title"], weekdays, clock, duration, local, start=start, until=until, count=count)
        # Without a reminder preference a session still gets one reminder, at its start: it carries the report buttons.
        offsets = None if "reminder_offsets" in self.preferences(request).settings else [0]
        u = {**u, "study_goal": goal["id"], "schedule": draft.schedule(offsets),
             "preview_note": self.plan_note(goal, goals, draft, settings, bool(current))}
        if current:
            u.update(change_target=UUID(current["rule"]), change_revision=current["revision"])
        from dincharya.daily_review import Review
        return Review.message(self.review, {**u, "message": m}, m, now)

    def plan_note(self, goal, goals, draft, settings, replacing):
        budget = goal["weekly_minutes"]
        lines = [f"Study plan for {goal['title']}" + (" · replaces the current plan" if replacing else ""),
                 f"{draft.weekly_minutes}{f' of {budget}' if budget else ''} min a week · first week {draft.first_week_minutes} min"
                 + (" · over your weekly time" if budget and draft.weekly_minutes > budget else ""),
                 "First sessions: " + ", ".join(f"{d:%a %d %b}" for d in draft.first_dates)
                 + (f" · {draft.sessions} sessions, last {day_text(draft.last)}" if draft.sessions else "")]
        order = [t["title"] for t in goal["topics"] if t["state"] in ("pending", "in_progress")]
        lines.append("Topics: " + ("  →  ".join(order[:5]) + (f" and {len(order) - 5} more" if len(order) > 5 else "")
                                  if order else "none yet, so reminders will not name one"))
        if goal["target_date"] and draft.last and draft.last > date.fromisoformat(goal["target_date"]):
            lines.append(f"This runs past your target date, {day_text(goal['target_date'])}.")
        out = planner.outside_windows(draft.rule.weekdays, draft.clock, draft.duration, settings["study_windows"])
        if out:
            lines.append("Outside your study windows on " + ", ".join(WEEKDAYS[n] for n in out) + ".")
        others = [set(g["plan"]["gregorian"].get("weekdays") or ()) for g in goals
                  if g["id"] != goal["id"] and g["plan"] and g["plan"]["state"] == "active" and g["plan"]["gregorian"]]
        busy = [WEEKDAYS[n] for n in draft.rule.weekdays if 1 + sum(n in days for days in others) > settings["max_sessions_per_day"]]
        if busy:
            lines.append(f"More than {settings['max_sessions_per_day']} study sessions on " + ", ".join(busy) + ".")
        if planner.label(goal["title"])[1]:
            lines.append("The calendar title is shortened.")
        return "\n" + "\n".join(lines)

    # -- progress and revision -----------------------------------------------------------------------------------
    def report(self, request, learning, now):
        f = learning.fields
        if f.get("impossible"):
            raise Clarify(f["impossible"])
        if f.get("whole_name") or f.get("or_ask"):          # the day, or a topic called "Yesterday"
            titles = {t["title"].casefold() for g in self.goals() for t in g["topics"]}
            if f.get("or_ask") and f["topic"].casefold() not in titles:
                raise Clarify(f["or_ask"])
            if f.get("whole_name") and f["whole_name"].fields["topic"].casefold() in titles:
                learning = f["whole_name"]
                f = learning.fields
        day = f.get("day")
        if f["longer"]:                             # "Chapter 1/2" can be a topic, or a score for Chapter
            scope = [g for g in self.goals() if not f["goal"] or g["title"].casefold() == f["goal"].casefold()]
            titles = {t["title"].casefold() for g in scope for t in g["topics"]}
            verb = {"done": "/done ", "partial": "/partial ", "skipped": "/skip "}[f["result"]] + (f"{f['goal']} / " if f["goal"] else "")
            readings = [f'{verb}"{name}"{tail}' for name, tail in (*f["longer"], (f["topic"], f["tail"])) if name.casefold() in titles]
            if len(readings) > 1:
                raise Clarify("Are the numbers part of the topic's name? Send the one you mean:\n" + "\n".join(readings))
            if readings:
                learning = parse_learning(readings[0], now.astimezone(IST).date())
                f = learning.fields
        goal, topic = self.find_topic(f)
        if f["minutes"] is None and f["score"] is None and f["result"] != "skipped" and not f.get("asked"):
            self.pending = (now.timestamp() + 900, "report", learning)
            return self.review.reply(request, f"How many minutes did you study {topic['title']}? For example, 40 min, or no minutes.")
        return self.draft_report(request, goal, topic, f["result"], now, minutes=f["minutes"], score=f["score"], out_of=f["out_of"], day=day)

    def draft_report(self, request, goal, topic, kind, now, *, minutes=None, score=None, out_of=None, session=None, attempt=None, intro="", day=None):
        """`day`: the day that it counts for, today when none is said."""
        settings, today = self.settings(), now.astimezone(IST).date()
        day = min(day or today, today)
        lines = [f"{goal['title']} / {topic['title']}",
                 KINDS[kind]
                 + (f" · {minutes} min" if minutes is not None else "") + (f" · score {score}/{out_of}" if score is not None else "")
                 + (f" · on {day_text(day)}" if day < today else "")]
        revision = None
        rows = self.sql("SELECT adhyayan.history(%s,%s,%s,%s)", goal["id"], HISTORY)[0] if day < today else ()
        newer = any(r["topic"] == topic["title"] and r["day"] > day.isoformat() for r in rows)
        # Newest report first. A later report can be missing only if 100 were made since; then the oldest
        # row is normally after this day too (not if it was itself reported late: accepted).
        short = len(rows) >= HISTORY and rows[-1]["day"] > day.isoformat()
        if not newer and short and topic["box"] and settings["revision_enabled"]:
            lines.append(f"Next revision stays as it is: {day_text(topic['due'])}, because I can’t check all your reports.")
        elif newer:
            lines.append("Next revision stays as it is" + (f": {day_text(topic['due'])}" if topic["due"] else "") + ", because there is a newer report.")
        elif settings["revision_enabled"]:
            policy = RevisionPolicy.from_settings(settings)
            box, due = next_item(topic["box"], kind, day, policy, score, out_of)
            revision = dict(algorithm=ALGORITHM, box=box, due=due.isoformat())
            lines.append(f"Next revision: {day_text(due)} · step {box} of {len(policy.intervals)}")
        if topic["state"] != "done" and kind in ("done", "skipped"):
            left = [t["title"] for t in goal["topics"] if t["state"] in ("pending", "in_progress") and t["id"] != topic["id"]]
            lines.append(f"Next topic: {left[0]}" if left else "That was the last open topic.")
        body = dict(topic=topic["id"], kind=kind, minutes=minutes, score=score, out_of=out_of, session=session, attempt=attempt,
                    day=day.isoformat(), revision=revision)
        return self.draft(request, "report", goal, body, intro + "\n".join(lines))

    def progress(self, request, f, now):
        goals, today = self.goals(), now.astimezone(IST).date()
        if f["goal"]:
            goals = [self.find_goal(f["goal"], goals)]
        elif not goals:
            self.find_goal(None, goals)
        blocks = []
        for g in goals:
            upcoming = next_topic(g)
            plan = g["plan"]
            when = (f"{datetime.fromisoformat(plan['next']).astimezone(IST):%a %d %b %Y, %H:%M}" if plan and plan["next"] else None)
            blocks.append("\n".join([
                g["title"] + (" · finished" if g["state"] == "completed" else f" · by {day_text(g['target_date'])}" if g["target_date"] else ""),
                f"{_done(g)} of {len(g['topics'])} topics done · {g['minutes']} min reported",
                f"Next topic: {upcoming['title'] if upcoming else 'none'}",
                "Next session: " + (when or ("plan paused" if plan and plan["state"] == "paused" else "none planned")),
                f"Revision due: {len(_due([g], today))}"]))
        if f["goal"] and goals[0]["topics"]:
            blocks.append("\n".join(f"{t['position']}. {t['title']} · {MARKS[t['state']]}" + (f" · last score {t['score']}" if t["score"] else "")
                                    + (f" · revise {day_text(t['due'])}" if t["due"] else "") for t in goals[0]["topics"]))
        return self.review.answer(request, fit("\n\n".join(blocks)), screen(goals[0] if f["goal"] else None))

    def goals_command(self, request, f, now):
        every = self.goals(archived=True)
        goals = [g for g in every if (g["state"] == "archived") == f["archived"]]
        if not goals:
            if f["archived"]:
                raise Clarify("You have no archived goals.")
            self.find_goal(None, goals)
        return self.review.answer(request, fit(("Archived goals\n" if f["archived"] else "Your learning goals\n") + "\n".join(self.goals_list(goals))), screen())

    def review_command(self, request, f, now):
        today = now.astimezone(IST).date()
        goals = self.goals()
        due = _due(goals, today)
        if due:
            lines = [f"Due for revision · {day_text(today)}", *(f"{n}. {g['title']} / {t['title']} · since {day_text(t['due'])}"
                                                               for n, (g, t) in enumerate(due, 1)),
                     "Report one with /done TOPIC 20 min, or try /quiz TOPIC."]
        else:
            later = sorted((t["due"], t["title"]) for g in goals for t in g["topics"] if t["due"])
            lines = ["Nothing is due for revision today." + (f" Next: {later[0][1]} on {day_text(later[0][0])}." if later else "")]
        return self.review.answer(request, fit("\n".join(lines)), screen())

    def today(self, now):
        """([(goal, its next topic)] of the goals with an active plan, [(goal, topic)] due for revision)."""
        goals = self.goals()
        return ([(g, t) for g in goals if g["state"] == "active" and g["plan"] and g["plan"]["state"] == "active" for t in [next_topic(g)] if t],
                _due(goals, now.astimezone(IST).date()))

    def agenda_note(self, now):
        """One line for /today. Reading never records progress."""
        if not self.enabled():
            return ""
        following, due = self.today(now)
        lines = [f"{g['title']}: next topic {t['title']}" for g, t in following]
        if due:
            lines.append(f"Revision due: {len(due)} · /review")
        return "\n\nStudy\n" + "\n".join(lines[:10]) if lines else ""

    # -- generated practice (mock only) --------------------------------------------------------------------------
    def provider(self, request):
        return MockLearningProvider(lambda use: self.sql("SELECT adhyayan.record_usage(%s,%s,%s,%s,%s)", request, use.contract, use.input_digest))

    def explain(self, request, f, now):
        try:
            goal, topic = self.find_topic(f)
        except Clarify:
            if f["goal"]:
                raise
            goal, topic = None, None
        level = goal["skill_level"] if goal and goal["skill_level"] != "unspecified" else None
        try:
            found = self.provider(request).explain(f["topic"], level, f["question"])
        except InvalidContent:
            found = None
        if found is None:
            return self.review.reply(request, f"No explanation of {f['topic']} is available yet.")
        related = [r for r in goal["resources"] if r["topic"] == topic["id"]] if topic else []
        text = f"{f['topic']} · generated explanation, no sources\n\n{found.text}"
        if related:
            text += "\n\nYour saved references:\n" + "\n".join(f"{r['title']}" + (f" · {r['locator']}" if r["locator"] not in (None, r["title"]) else "")
                                                               for r in related[:5])
        return self.review.reply(request, fit(text))

    def card(self, request, f, now):
        if not self.cards:
            return self.review.reply(request, "Question cards are unavailable on this release.")
        goal, topic = self.find_topic(f)
        action = ("card", topic["id"], goal["version"], f["question"], f["answer"])
        return self.review.ask(request, f"Save a card for {goal['title']} / {topic['title']}?\n"
                              f"Question: {f['question']}\nAnswer: {f['answer']}", [[("Save", action), ("Discard", ("card",))]], now)

    def save_card(self, request, *fields):
        if not fields:
            return self.review.reply(request, "Nothing saved.")
        if not self.cards or not self.enabled():
            return self.review.reply(request, OFF)
        status, = self.sql("SELECT adhyayan.save_card(%s,%s,%s,%s::integer,%s,%s)", *fields)
        text = {"off": OFF, "saved": "Card saved. Try /recall with the topic.", "duplicate": "This topic already has that question."}
        return self.review.reply(request, text.get(status, CHANGED))

    def recall(self, request, f, now):
        if not self.cards:
            return self.review.reply(request, "Question cards are unavailable on this release.")
        goal, topic = self.find_topic(f)
        row = self.sql("SELECT * FROM adhyayan.draw_card(%s,%s,%s,%s)", request, topic["id"])
        if not row:
            return self.review.reply(request, f"No cards yet. To add one, send /card {goal['title']} / {topic['title']} | Question | Answer")
        token, question = row
        return self.send(request, f"{goal['title']} / {topic['title']}\n\n{question}", [[("Reveal", f"ad/reveal/{token}")]])

    def quiz(self, request, f, now):
        goal, topic = self.find_topic(f)
        level = goal["skill_level"] if goal["skill_level"] != "unspecified" else None
        try:
            found = self.provider(request).quiz(topic["title"], level, self.settings()["quiz_length"])
        except InvalidContent:
            found = None
        if found is None:
            return self.review.reply(request, f"No practice questions about {topic['title']} are available yet.")
        items = [dict(question=i.question, choices=list(i.choices), answer=i.answer, rationale=i.rationale) for i in found.items]
        attempt, = self.sql("SELECT adhyayan.start_quiz(%s,%s,%s,%s,%s,%s::jsonb)", request, topic["id"], "quiz.v1", json.dumps(items))
        return self.ask(request, attempt, topic["title"], items, 0, "")

    def ask(self, request, attempt, title, items, number, intro):
        item = items[number]
        return self.send(request, f"{intro}{title} · generated practice question {number + 1} of {len(items)}\n{item['question']}",
                         [[(choice[:60], f"ad/q/{attempt}/{number}/{n}")] for n, choice in enumerate(item["choices"])])

    def answer(self, request, attempt, number, choice, now):
        row = self.sql("SELECT * FROM adhyayan.answer_quiz(%s,%s,%s,%s,%s)", attempt, number, choice)
        if row is None:
            return "denied"
        goal_id, topic_id, items, answers, accepted, reported, decided = row
        goal, topic = self.by_id(goal_id, topic_id)
        intro = "That question was already answered.\n\n"
        if accepted:
            item = items[number]
            intro = ("Correct. " if choice == item["answer"] else f"Not quite. Answer: {item['choices'][item['answer']]}. ") + item["rationale"] + "\n\n"
        if len(answers) < len(items):
            return self.ask(request, attempt, topic["title"], items, len(answers), intro)
        if reported:
            return self.review.reply(request, "This quiz result is already saved.")
        if decided and not accepted:
            return self.review.reply(request, f"This quiz is finished. For a new one, send /quiz {topic['title']}.")
        score = sum(a == i["answer"] for a, i in zip(answers, items))
        return self.draft_report(request, goal, topic, "quiz_result", now, score=score, out_of=len(items), attempt=str(attempt), intro=intro)

    def turn_card(self, request, token, origin, action):
        if not self.cards or not self.enabled():
            return self.review.reply(request, OFF)
        row = self.sql("SELECT * FROM adhyayan.turn_card(%s,%s,%s,%s,%s,%s)", request, token, origin, action)
        if row is None:
            return self.review.reply(request, "This card is closed. Start a fresh /recall with its topic.")
        result, value = row
        if result == "unconfirmed":
            return self.review.reply(request, "I couldn't confirm delivery of the answer. Start a fresh /recall with its topic.")
        if result == "shown" and value is None:
            return self.review.reply(request, "Already revealed. Tap Recalled or Again on the answer to rate it.")
        if result == "answer":
            return self.send(request, f"Your answer: {value}\n\nHow did you do?", [[("Recalled", f"ad/recalled/{token}"), ("Again", f"ad/again/{token}")]])
        mark = "Recalled" if value == "recalled" else "Again"
        return self.review.reply(request, f"{'Already rated' if result in ('repeat', 'shown') else 'Rated'}: {mark}. Send /recall with the topic for another card.")

    def by_id(self, goal_id, topic_id):
        goal = next(g for g in self.goals(archived=True) if g["id"] == str(goal_id))
        if goal["state"] == "archived":
            raise Clarify(f"{goal['title']} is archived. Send /goal reopen {goal['title']} first.")
        return goal, next(t for t in goal["topics"] if t["id"] == str(topic_id))

    # -- settings ------------------------------------------------------------------------------------------------
    def settings_command(self, request, f, now):
        from dincharya.preference_review import propose_settings, switched
        from dincharya.preferences import InvalidPreference
        snapshot = self.preferences(request if f["changes"] or f["enabled"] is not None else None)
        prior = dict(snapshot.settings.get("learning", {}))
        learning = {**prior, **f["changes"]}
        enabled = "adhyayan" in snapshot.settings.get("enabled_domains", ()) if f["enabled"] is None else f["enabled"]
        text = _settings_text({**DEFAULTS, **learning}, enabled)
        if not f["changes"] and f["enabled"] is None:
            return self.review.answer(request, text + "\n\nExamples: /settings study on · /settings study 45 min, revision 1 3 7 14, pass 80, reset 50", "settings")
        values = dict(snapshot.settings)
        if learning:
            values["learning"] = learning
        if f["enabled"] is not None:
            values["enabled_domains"] = switched(snapshot.settings, "adhyayan", enabled)
        if f["enabled"] is False:
            active = [g["title"] for g in self.goals() if g["plan"] and g["plan"]["state"] == "active"][:10]
            if active:
                text += "\nThese study plans stay in your calendar and keep reminding you: " + ", ".join(active) + ". Use /plan pause or /plan cancel."
        try:
            return propose_settings(self.review, request, snapshot, values, text)
        except InvalidPreference as error:
            raise Clarify(f"I can't use those settings together. {error}".strip()) from None

    # -- previews and buttons ------------------------------------------------------------------------------------
    def send(self, request, text, rows):
        ticket, = self.review.conn.execute("SELECT beta.ui_reply(%s,%s,%s)", (*self.args, request)).fetchone()
        self.review.emit(ticket, "sendMessage", self.body(text, rows))
        return "preview"

    def body(self, text, rows):
        return dict(chat_id=self.review.owner, text=fit(text),
                    reply_markup={"inline_keyboard": [[{"text": label, "callback_data": data} for label, data in row] for row in rows]})

    def draft(self, request, action, goal, body, text):
        row = self.sql("SELECT * FROM adhyayan.draft(%s,%s,%s,%s,%s,%s,%s::jsonb)", request, action, goal["id"] if goal else None,
                       goal["version"] if goal else None, json.dumps(body))
        if row is None:
            return self.review.reply(request, CHANGED)
        token, ticket = row
        self.review.emit(ticket, "sendMessage", self.body(text, [[("Save", f"ad/yes/{token}"), ("Don't save", f"ad/no/{token}")]]))
        return "preview"

    def callback(self, request, q, now):
        m = q.get("message")
        if (not isinstance(m, dict) or not identity(q.get("from"), self.review.owner, False) or not private(m.get("chat"), self.review.owner)
                or not identity(m.get("from"), self.review.bot, True) or not positive(m.get("message_id"))):
            return "denied"
        try:
            _, action, raw, *rest = q["data"].split("/")
            token = UUID(raw)
            if str(token) != raw or action not in ("yes", "no", "done", "partial", "skipped", "q", "reveal", "recalled", "again") or len(rest) != (2 if action == "q" else 0):
                return "denied"
            if any(n not in tuple("0123456789") for n in rest):
                return "denied"
            rest = [int(n) for n in rest]
        except ValueError:
            return "denied"
        try:
            if action in ("reveal", "recalled", "again"):
                return self.turn_card(request, token, m["message_id"], action)
            if action == "q":
                return self.answer(request, token, *rest, now)
            if action in ("yes", "no"):
                return self.decide(request, token, m["message_id"], action == "yes")
            return self.session_report(request, now, token, action)
        except Clarify as error:
            return self.review.reply(request, fit(str(error)))

    def session_report(self, request, now, token, action, minutes=None, asked=False):
        """A button on a study reminder. Done counts the planned length; for Partly the owner says how long."""
        row = self.sql("SELECT * FROM adhyayan.session_info(%s,%s,%s)", token)
        if row is None:
            return "denied"
        goal_id, topic_id, starts, duration, reported = row
        if reported:
            return self.review.reply(request, "This session is already reported.")
        goal, topic = self.by_id(goal_id, topic_id)
        if action == "partial" and not asked:
            self.pending = (now.timestamp() + 900, "session", LearningRequest("session", dict(token=token, action=action)))
            return self.review.reply(request, f"How many minutes did you study {topic['title']}? For example, 20 min, or no minutes.")
        if action == "done" and duration and duration <= 1440:
            minutes = duration
        return self.draft_report(request, goal, topic, action, now, minutes=minutes, session=str(token), day=starts.astimezone(IST).date(),
                                 intro=f"Session on {starts.astimezone(IST):%a %d %b, %H:%M}\n")

    def decide(self, request, token, origin, accept):
        row = self.sql("SELECT * FROM adhyayan.decide(%s,%s,%s,%s,%s)", token, origin, accept)
        if row is None:
            return "denied"
        outcome, replay, action, goal_id = row
        if outcome == "applied":
            goal = next(g for g in self.goals(archived=True) if g["id"] == str(goal_id))
            title = goal["title"]
            text = "Already saved." if replay else {
                "goal": f"Goal saved: {title}. Next, add topics: /topics {title}: first topic; second topic",
                "topics": f"Topics saved for {title}. To plan sessions: /plan {title} Mon Wed Fri 7pm 45 min",
                "resource": "Reference saved.", "report": f"Report saved for {title}.", "topic": f"Topic changed in {title}.",
                "change": f"{title} is now {dict(completed='finished').get(goal['state'], goal['state'])}. {_goal_text(goal['skill_level'], goal['target_date'], goal['weekly_minutes'])}"}[action]
            if action == "report" and not replay and goal["state"] == "active" and all(t["state"] in ("done", "skipped") for t in goal["topics"]):
                text += f" No topic is open now. To finish the goal, send /goal finish {title}."
        else:
            text = {"rejected": "Not saved.", "expired": "This preview expired. Please send your request again.", "stale": CHANGED}[outcome]
        self.review.reply(request, text)
        return outcome


def _minutes(answer):
    match = re.fullmatch(r"(?:about |around )?(\d+(?:\.\d+)?) ?(m|mins?|minutes?|मिनट|h|hrs?|hours?|घंटे|घंटा)?", answer)
    if not match:
        return re.fullmatch(SPENT, answer) and spent(answer) or -1
    value = float(match[1]) * (60 if match[2] and match[2][0] in "hघ" else 1)
    return int(value) if value == int(value) and value <= 1440 else -1


def _current(goals):
    """Of goals with one title: the one still in use, otherwise the newest archived one."""
    return next((g for g in goals if g["state"] != "archived"), goals[-1] if goals else None)


def _goal_text(level, target, weekly):
    return (f"Level: {level if level and level != 'unspecified' else 'any'} · {'by ' + day_text(target) if target else 'no deadline'} · "
            f"{f'{weekly} min a week' if weekly else 'no weekly limit'}")


def _done(goal):
    return sum(t["state"] == "done" for t in goal["topics"])


def screen(goal=None):
    """The screen of the app for one goal, or for all."""
    return f"area/learning/{goal['id']}" if goal and goal["state"] != "archived" else "area/learning"


def next_topic(goal):
    return next((t for t in goal["topics"] if t["state"] in ("pending", "in_progress")), None)


def _due(goals, today):
    found = [(g, t) for g in goals for t in g["topics"] if t["due"] and date.fromisoformat(t["due"]) <= today]
    return sorted(found, key=lambda pair: (pair[1]["due"], pair[1]["position"], pair[1]["id"]))


def _settings_text(s, enabled):
    windows = "; ".join(f"{', '.join(WEEKDAYS[n][:3] for n in days)} {first}–{last}" for days, first, last in s["study_windows"]) or "any time"
    length = f"{s['session_minutes']} min" if s["session_minutes"] else "asked for each plan"
    return "\n".join([
        f"Learning settings · {'on' if enabled else 'off'}", f"Session length: {length}", f"Study windows: {windows}",
        f"Sessions a day: up to {s['max_sessions_per_day']}",
        f"Revision: {'on' if s['revision_enabled'] else 'off'} · after {', '.join(map(str, s['revision_intervals']))} days",
        f"A score of {s['up_percent']}% moves on, below {s['reset_percent']}% starts again", f"Quiz length: {s['quiz_length']}"])
