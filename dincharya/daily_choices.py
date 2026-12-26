"""Answer buttons, schedule lookup by name and schedule lists of the live review. A chosen answer is handled like the
same words typed by the owner; every change still goes through its own preview and confirmation."""
from datetime import timedelta
import re

from dincharya import telegram_ui as ui
from dincharya.attended_gateway import identity, positive, private
from dincharya.feedback_intent import IST

# A typed answer to an open question holds only times, dates and repeat words. Anything else is a new request.
ANSWER = re.compile(
    r"(?:(?:at|on|by|from|to|until|and|every|other|day|days|daily|weekly|weekdays?|week|month|year|today|tomorrow|after|the|next|noon|midnight|am|pm|"
    r"(?:mon|tues|wednes|thurs|fri|satur|sun)day|january|february|march|april|may|june|july|august|september|october|november|december|"
    r"\d{1,4}(?:[:/.-]\d{1,2}){0,2}(?:am|pm|st|nd|rd|th)?)(?:[\s,]+|$))+", re.I)
NAMED = re.compile(r"(?:please\s+)?(cancel|delete|remove|stop|modify|change|edit|pause|resume)\s+"
                   r"(?!(?:my\s+|the\s+)?(?:it|that|this|them|default|usual)\b)(?:my\s+|the\s+)?[\"“]?(.{1,80}?)[\"”]?"
                   r"(?:\s+(?:schedule|rule|reminders?|series|appointments?))?\s*[.!]?", re.I)
OPERATION = {"delete": "cancel", "remove": "cancel", "stop": "cancel", "change": "modify", "edit": "modify"}
KINDS = ("once", "daily", "weekly", "monthly", "yearly", "lunar")
RULE_PAGES = 17                 # the most pages the calendar serves
PAGE = 6


class AnswerButtons:
    """Mixed into the live review, which supplies the connection, the transport and the message handler."""

    # -- asking ----------------------------------------------------------------------------------------------------
    def ask(self, request, question, rows, now, templates=()):
        """Reply with a question. `rows` hold (label, answer); see telegram_ui.Choices for answers and templates."""
        choices = getattr(self, "choices", None)
        if choices is None or not rows:
            return self.reply(request, question)
        return self.reply(request, question, choices.open(rows, now.timestamp(), templates))

    def clarify(self, u, text, reason, now):
        """Offer known answers when `text` can be completed, else give the reason."""
        found = None
        if getattr(self, "choices", None) is not None and self.daily:
            from dincharya.clarify_options import Options
            found = Options(now, getattr(self, "gregorian_recurrence", False)).find(
                text + ("; point" if u.get("explicit_point") and not re.search(r";\s*point\s*$", text, re.I) else ""))
        if not found:
            return self.reply(u["update_id"], reason)
        question, options, templates = found
        prefix = ""
        if "change_revision" in u:              # the replacement stays open for the completed request
            prefix, self.rule_edit = "Replace with ", (now.timestamp() + 300, u["change_target"], u["change_revision"])
        elif "change_target" in u:
            prefix = f"/modify {u['change_target']} "
        width = 3 if all(len(name) <= 8 for name, _ in options) else 1
        return self.ask(u["update_id"], question, ui.rows_of([(name, prefix + answer) for name, answer in options], width), now,
                        [(prefix + first, last) for first, last in templates])

    # -- answering -------------------------------------------------------------------------------------------------
    def typed_answer(self, text, now):
        """The answer that `text` gives to the open question, or None when it is something else."""
        choices = getattr(self, "choices", None)
        study = getattr(self, "study", None)
        if choices is None or not isinstance(text, str) or study is not None and study._waiting(now):
            return None
        from dincharya.clarify_options import Options
        options = None
        for answer in choices.typed(text, now.timestamp()):
            if not isinstance(answer, str) or answer.startswith("/") or any(answer == value for _, value in choices.answers):
                return answer
            options = options or Options(now, getattr(self, "gregorian_recurrence", False))
            body = re.sub(r"^(?:replace with |/modify \S+ )", "", answer, flags=re.I)
            if ANSWER.fullmatch(text.strip(" .")) and options.usable(body, 0):
                return answer
        return None

    def answer_button(self, request, q, now):
        """A pressed answer. Old, repeated and unknown buttons only say so."""
        m = q.get("message")
        if (not isinstance(m, dict) or not identity(q.get("from"), self.owner, False) or not private(m.get("chat"), self.owner)
                or not identity(m.get("from"), self.bot, True) or not positive(m.get("message_id"))):
            return "denied"
        choices = getattr(self, "choices", None)
        answer, problem = choices.press(q["data"], now.timestamp()) if choices is not None else (None, ui.EXPIRED)
        if problem:
            return self.notice(q, problem)
        return self.act(request, answer, dict(message_id=m["message_id"], date=int(now.timestamp()), chat=m["chat"], **{"from": q["from"]}), now)

    def act(self, request, answer, m, now):
        """Do what an answer stands for: a request text, or a tuple naming the open conversation or a schedule action."""
        if isinstance(answer, tuple):
            kind, *rest = answer
            if kind == "rule":
                return self.rule_choice(request, *rest, now)
            if kind == "lunar":
                self.pending_lunar_natural, answer = (now.timestamp() + 900, rest[0]), rest[1]
            else:                                                       # the time of a lunar follow-up
                if self.model_context(now) is None:
                    return self.reply(request, ui.EXPIRED)
                self.pending_intent, answer = (now.timestamp() + 900, ("clock", rest[0])), rest[1]
        m = {**m, "text": answer}
        return self.message({"update_id": request, "message": m}, m, now)

    def notice(self, q, text):
        """A short notice on the pressed button. It changes nothing and needs no stored receipt."""
        if isinstance(q.get("id"), str) and 0 < len(q["id"]) <= 128:
            self.acknowledge_replay(dict(callback_query_id=q["id"], text=text[:190]))
        return text

    # -- schedules by name -----------------------------------------------------------------------------------------
    def active_rules(self):
        """Every active schedule row, as beta.ui_rule_page_v2 returns them."""
        found = []
        for page in range(1, RULE_PAGES + 1):
            rows = self.conn.execute("SELECT * FROM beta.ui_rule_page_v2(%s,%s,%s)", (self.owner, self.bot, page)).fetchall()
            found += rows
            if not rows or len(found) >= rows[0][-1]:
                break
        return found

    def paused_rules(self):
        found = []
        for page in range(1, RULE_PAGES + 1):
            rows = self.conn.execute("SELECT * FROM beta.ui_paused_conflict_rules(%s,%s,%s)", (self.owner, self.bot, page)).fetchall()
            found += rows
            if len(rows) < PAGE:
                break
        return found

    def named_schedule(self, request, text, now):
        """"Cancel Yoga": the preview for the one schedule with that name, or buttons when several match."""
        m = NAMED.fullmatch(text)
        if not m:
            return None
        verb = m[1].casefold()
        operation = OPERATION.get(verb, verb)
        if operation in ("pause", "resume") and getattr(self, "conflict_router", None) is None:
            return None
        if operation == "resume":
            rows = [(title, title, rule, revision) for rule, revision, title in self.paused_rules()]
        else:
            rows = [(row[2], f"{row[2]}, {self.repeat_text(row)}", row[0], row[1]) for row in self.active_rules() if named(row[2], m[2])]
        rows = [row for row in rows if named(row[0], m[2])]
        exact = [row for row in rows if row[0].casefold() == m[2].casefold()]
        rows = exact or rows
        if not rows:
            if operation in ("cancel", "modify"):
                return None                     # the ordinary guidance also covers dates, reminders and rule ids
            return self.reply(request, f"I can’t find {'a paused' if operation == 'resume' else 'an active'} schedule called {m[2]}. "
                              + ("See /rules paused." if operation == "resume" else "See /rules."))
        if len(rows) == 1:
            return self.rule_choice(request, operation, *rows[0][2:], now)
        more = "" if len(rows) <= 10 else f" Showing 10 of {len(rows)}; /rules {m[2]} lists all."
        return self.ask(request, f"Which one do you want to {operation}?{more}",
                        [[(name, ("rule", operation, rule, revision))] for _, name, rule, revision in rows[:10]], now)

    def rule_choice(self, request, operation, rule, revision, now):
        """Start changing one schedule. Nothing changes before its preview is confirmed."""
        if operation == "modify":
            if self.conn.execute("SELECT beta.ui_is_lunar(%s,%s,%s)", (self.owner, self.bot, rule)).fetchone() == (True,):
                return self.reply(request, "A lunar schedule can’t be changed. Cancel it in /rules, then send the new one.")
            self.pending_lunar_natural = self.pending_intent = None
            result = self.reply(request, "Send the new version in full, starting with Replace with. For example: "
                                "Replace with Schedule Yoga every day at 7 AM. You see a preview first.")
            self.rule_edit = (now.timestamp() + 300, rule, revision)
            return result
        return self.rule_operation(request, operation, rule, revision)

    # -- schedule lists --------------------------------------------------------------------------------------------
    def repeat_text(self, row):
        """How one listed schedule repeats, with its time."""
        rule, _, _, freq, day, clock, *_ = row
        if freq == "gregorian" and getattr(self, "gregorian_recurrence", False):
            return self.gregorian_summary(rule, clock)
        if freq == "once":
            return f"{ui.day(day)} at {ui.clock(clock)}"
        words = {"daily": "Every day", "weekly": f"Every {day:%A}", "yearly": f"Every year on {day.day} {day:%b}", "lunar once": "One lunar date",
                 "lunar monthly": "Every lunar month", "lunar annual": "Every lunar year"}.get(freq, freq.capitalize())
        return f"{words} at {ui.clock(clock)}"

    def kinds(self, row):
        """The filter words that fit one listed schedule."""
        freq = row[3]
        if freq == "gregorian":
            rule = self.gregorian_rule(row[0]) if getattr(self, "gregorian_recurrence", False) else None
            daily = rule is not None and rule.unit == "week" and rule.interval == 1 and len(rule.weekdays or ()) == 7
            return {{"day": "daily", "week": "weekly", "month": "monthly", "year": "yearly"}[rule.unit]} | ({"daily"} if daily else set()) if rule else set()
        return {{"annual": "yearly"}.get(word, word) for word in freq.split()}

    def rules_command(self, request, words, page, now):
        """/rules, or only the schedules of one kind or with a matching name."""
        if not words:
            rows = self.conn.execute("SELECT * FROM beta.ui_rule_page_v2(%s,%s,%s)", (self.owner, self.bot, page)).fetchall()
            total = rows[0][-1] if rows else 0
        else:
            rows = [row for row in self.active_rules() if (words in self.kinds(row) if words in KINDS else named(row[2], words))]
            total, rows = len(rows), rows[(page - 1) * PAGE:page * PAGE]
        if not rows:
            return self.reply(request, "No schedules on this page. Open /rules." if page > 1 else
                              f"No active schedule matches {words}. See /rules or /rules paused." if words else
                              "You have no active schedules. For example: Schedule Walk every day at 6:30 AM")
        return self.rule_page(request, rows, total, page, words, now)

    def week_rows(self, first):
        """(rows, whether some day has more) for seven days. The calendar limits one answer, so each day is asked for."""
        found, more = [], False
        for n in range(7):
            day = first + timedelta(days=n)
            rows = self.conn.execute("SELECT * FROM beta.ui_agenda_v2(%s,%s,%s,%s,%s)", (self.owner, self.bot, day, day, False)).fetchall()
            more = more or len(rows) > 15
            found += [row for row in rows[:15] if row not in found]     # something overnight is returned for both days
        return found, more

    def without_replaced(self, clashes, rule):
        """The overlaps without the schedule being replaced (one row with its title and time), and whether it is known."""
        old = next((row for row in self.active_rules() if row[0] == rule), None)
        mine = next((n for n, c in enumerate(clashes) if old and c[0] == old[2] and c[1].astimezone(IST).time() == old[5]), None)
        return [c for n, c in enumerate(clashes) if n != mine], old is not None


def named(title, words):
    """Whether every word of `words` occurs in `title`."""
    have = set(re.findall(r"[\w\u0900-\u097f]+", title.casefold()))
    want = set(re.findall(r"[\w\u0900-\u097f]+", words.casefold()))
    return bool(want) and want <= have
