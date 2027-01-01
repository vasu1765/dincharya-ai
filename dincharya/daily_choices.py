"""Answer buttons, schedule lookup by name and schedule lists of the live review. A chosen answer is handled like the
same words typed by the owner; every change still goes through its own preview and confirmation."""
from collections import Counter
from datetime import date, time, timedelta
import re

from dincharya import conversation, find_schedule, several, telegram_ui as ui
from dincharya.attended_gateway import identity, positive, private
from dincharya.feedback_intent import IST
from dincharya.lunar_intent import TITLE, Clarify
from dincharya.plain_text import whole
from dincharya.read_fields import counted

# A typed answer to an open question holds only times, dates and repeat words. Anything else is a new request.
ANSWER = re.compile(
    r"(?:(?:at|on|by|from|to|until|and|every|other|day|days|daily|weekly|weekdays?|week|month|year|today|tomorrow|after|the|next|noon|midnight|am|pm|"
    r"(?:mon|tues|wednes|thurs|fri|satur|sun)day|january|february|march|april|may|june|july|august|september|october|november|december|"
    r"\d{1,4}(?:[:/.-]\d{1,2}){0,2}(?:am|pm|st|nd|rd|th)?)(?:[\s,]+|$))+", re.I)
# Words in a stored answer that name another day after midnight.
MOVES = re.compile(r"\b(?:today|tonight|tomorrow|this|next|aaj|kal|parso|in\s+\d+|(?:mon|tue|tues|wed|wednes|thu|thur|thurs|fri|sat|satur|sun)(?:days?)?)\b", re.I)
EVERYTHING = "all|everything|sab|sabhi|सब|सभी"
NAMED = re.compile(r"(?:please\s+)?(cancel|delete|remove|stop|modify|change|edit|pause|resume)\s+"
                   r"(?!(?:my\s+|the\s+)?(?:it|that|this|them|default|usual)\b)(.{1,110}?)\s*[.!]?", re.I)
GENERIC = r"(?:schedules?|rules?|reminders?|series|appointments?)"
# "Yoga schedule" and "reminders for Yoga": the name, and the word that may or may not belong to it.
WITH_KIND = (re.compile(rf"(.+?)\s+({GENERIC})", re.I), re.compile(r"(?P<kind>reminders?)\s+(?:for|of|about)\s+(?P<name>.+)", re.I))
OPERATION = {"delete": "cancel", "remove": "cancel", "stop": "cancel", "change": "modify", "edit": "modify"}
KINDS = ("once", "daily", "weekly", "monthly", "yearly", "lunar")
WITHDRAWN = ("Already cancelled.", "This preview expired. Please send the request again.", "Nothing was changed.")
RULE_PAGES = 17                 # the most pages the calendar serves
PAGE = 6
CAN_I = re.compile(r"\s*can\s+(?:i|we)\s+((?:please\s+)?(?:move|shift|change|cancel|skip|pause|resume|reschedule|postpone|push|delete|remove)\s.+?)\s*\??", re.I)
NONE_OF_THEM = whole(r"(?:(?:neither|none|not either|(?:in|inme|इनमें|dono|दोनों|koi|कोई)(?: from)?(?: (?:koi|कोई|dono|दोनों))? not)(?: of (?:them|these|those|the two))?(?: (?:date|day|time|one|is))*(?: \.)?)")


class AnswerButtons:
    """Mixed into the live review, which supplies the connection, the transport and the message handler."""

    # -- asking ----------------------------------------------------------------------------------------------------
    def ask(self, request, question, rows, now, templates=()):
        """Reply with a question. `rows` hold (label, answer); see telegram_ui.Choices for answers and templates."""
        choices = getattr(self, "choices", None)
        if choices is None or not (rows or templates):
            return self.reply(request, question)
        choices.day, choices.question = now.astimezone(IST).date(), question
        keyboard = choices.open(rows, now.timestamp(), templates)
        return self.reply(request, question, keyboard) if rows else self.reply(request, question)

    def clarify(self, u, text, reason, now):
        """Offer known answers when `text` can be completed, else give the reason."""
        found = None
        if getattr(self, "choices", None) is not None and self.daily:
            from dincharya.clarify_options import Options
            from dincharya.preference_review import reply_language
            found = Options(now, getattr(self, "gregorian_recurrence", False), lambda: reply_language(self)).find(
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
        answer = choices.option(text, now.timestamp())
        if answer is not None or not choices.waits(text, now.timestamp(), 60):
            return answer
        if conversation.drops(text):
            return "/abort"
        if self.about_another(text, now):
            return None
        from dincharya.clarify_options import Options
        options = Options(now, getattr(self, "gregorian_recurrence", False))

        def filled(words):
            words, _, tail = words.partition("; ")                      # reminders go behind everything else, unless the request has them already
            return next((answer for answer in (first + (f"; {tail}" if tail else "") for first in choices.filled(words, now.timestamp()) if not (tail and ";" in first))
                         if options.usable(re.sub(r"^(?:replace with |/modify \S+ )", "", answer, flags=re.I), 0)), None)

        local = now.astimezone(IST)
        title = conversation.activity(text, local) if any(first.endswith('"') for first, _ in choices.templates) else None
        if title:
            return next(iter(choices.filled(title, now.timestamp())), None)
        number = conversation.which(text, choices.answers)
        if number is not None:
            return choices.answers[number][1]
        offered = [n for name, _ in choices.answers for n in ui.minutes(name)]
        question, said, notes = conversation.answers(text, local, offered)
        answer = filled(text) if ANSWER.fullmatch(text.strip(" .")) and not (said and one_half(offered)) else None
        if answer is not None:
            return answer
        found = [(name, answer) for name, words in said if (answer := (len(words) == 5 and choices.option(name, now.timestamp())) or filled(words)) not in (None, ui.UNCLEAR)]
        if not found and " at " in question + "".join(words for _, words in said):      # "4 PM tomorrow", when tomorrow is what was asked for
            day = {words.partition(" at ")[0] for _, words in said}
            known = {f"on {d}" for first, _ in choices.templates for d in conversation.read_fields(first, now.astimezone(IST)).days}
            found = [(name, answer) for name, words in said if day <= known and (answer := filled(words.partition(" at ")[2])) is not None]
        texts = [answer for _, answer in choices.answers]
        if not found and (choices.templates or (len(offered) == 2 == len(texts) or not offered and texts) and all(isinstance(answer, str) for answer in texts)):
            first, _, tail = (choices.templates[0][0], "", "") if choices.templates else texts[0].partition("; ")
            begin = re.match(r"(?:replace with |/modify \S+ )?", first, re.I)[0]
            fields = conversation.restated(text, re.sub(r"(?: at)? $", "", first[len(begin):]), local, () if choices.templates else offered)
            if fields:
                from dincharya import intents
                meant = intents.complete(text, fields, tail, options, local)
                question, found = meant.reply, [(name, begin + answer) for name, answer in meant.options or (("", meant.text),) if answer]
        return ("read", question, tuple(found), notes) if found else None

    def about_another(self, text, now):
        """Whether `text` changes a saved schedule that the open question does not name: "move yoga to 7" after "Is that 5 AM or 5 PM?" """
        said = [answer[1] if isinstance(answer, tuple) and answer[0] == "edit" else answer for _, answer in self.choices.answers] + [first for first, _ in self.choices.templates]
        said = " ".join(words for words in said if isinstance(words, str))
        return bool(said) and any(how(text)[0] for how in (find_schedule.action, find_schedule.hinted)) and bool(self.elsewhere(text, now, said))

    def elsewhere(self, text, now, said):
        """The saved schedules, as find_schedule.fits has them, that `text` names and the request `said` does not."""
        if text.startswith("/") or find_schedule.Sentence(text).find(conversation.NAME):
            return []
        replaced = self.draft.change[:1] if self.draft else ()
        return find_schedule.elsewhere(text, [one for one in self.saved("cancel", now.astimezone(IST).date()) if one.rule not in replaced], said)

    def no_answer(self, text, now):
        """Whether `text` neither answers the open question nor asks for something else."""
        from dincharya import intents
        study = getattr(self, "study", None)
        if NONE_OF_THEM.fullmatch(find_schedule.Sentence(text).plain):
            return True                         # the question again: another answer can be typed
        if find_schedule.action(text)[0] in ("cancel", "skip", "resume", "pause") or self.about_another(text, now):
            return False
        if getattr(self, "vittiya", None) is not None and self.vittiya.claims(text, now):
            return False
        if getattr(self, "arogya", None) is not None and self.arogya.claims(text, now):
            return False
        if self.draft and conversation.edited(text, self.draft, now.astimezone(IST)):
            return False                        # changes the preview that the question is about
        if self.pending_lunar_natural or self.pending_intent or text.startswith("/") or text.endswith("?") or study is not None and study.claims(text, now):
            return False
        meant = intents.understand(text, now, getattr(self, "gregorian_recurrence", False))
        return intents.out_of_scope(text) if meant is None else bool(meant.reply) and meant.reply.startswith((intents.SCOPE, intents.NO_ACTIVITY))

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
            if kind == "read":                                          # an answer in other words: one meaning, or a choice
                question, found, notes = rest
                if len(found) > 1:
                    return self.ask(request, question, ui.rows_of(list(found), 3), now)
                if isinstance(found[0][1], tuple):
                    return self.act(request, found[0][1], m, now)
                m = {**m, "text": found[0][1]}
                return self.message({"update_id": request, "message": m, "preview_note": "".join("\n" + line for line in notes)}, m, now)
            if kind == "edit":
                return self.replace_preview(request, *rest, m, now)
            if kind == "saved":
                day, plan = rest
                return self.follow(request, plan, m, now) if day == now.astimezone(IST).date() else self.reply(request, ui.EXPIRED)
            if kind == "rule":
                return self.rule_choice(request, *rest, now)
            if kind == "item":                                          # one of several requests, with its own preview
                day, text = rest
                if day != now.astimezone(IST).date():
                    return self.reply(request, ui.EXPIRED)
                m = {**m, "text": text}
                return self.message({"update_id": request, "message": m}, m, now)
            if kind == "named":
                return self.choose(request, *rest, now) or self.reply(request, "That schedule changed in the meantime. Open /rules again.")
            if kind == "card":
                return self.study.save_card(request, *rest)
            if kind == "chintan":
                return self.chintan.act(request, *rest)
            if kind == "bill":
                return self.vittiya.act(request, rest, m, now)
            if kind == "routine":
                return self.arogya.act(request, rest, m, now)
            if kind == "lunar":
                self.pending_lunar_natural, answer = (now.timestamp() + 900, rest[0]), rest[1]
            else:                                                       # the time of a lunar follow-up
                period, answer, year = rest                             # "this year" is the year of the question
                if self.model_context(now) is None or year != now.astimezone(IST).year:
                    return self.reply(request, ui.EXPIRED)
                self.pending_intent = (now.timestamp() + 900, ("clock", period))
        elif getattr(self.choices, "day", None) != now.astimezone(IST).date() and MOVES.search(TITLE.sub("x", answer)):
            return self.reply(request, ui.EXPIRED)                      # most answers hold dates; this one would shift
        m = {**m, "text": answer}
        return self.message({"update_id": request, "message": m}, m, now)

    # -- changing the newest preview -------------------------------------------------------------------------------
    def remember_draft(self, u, m, proposal, message, now, offsets):
        changes = (u["change_target"], u["change_revision"]) if "change_revision" in u else ()
        kept = self.daily and "schedule" not in u and not u.get("explicit_point") and ("change_target" not in u or changes)
        self.draft = conversation.remembered(m["text"], proposal, message, now.astimezone(IST), changes, offsets if u.get("explicit_offsets") else None) if kept else None

    def short_reply(self, text, now):
        """Whether `text` belongs to the open question or to the newest preview."""
        waits = self.choices.waits(text, now.timestamp(), 1000) if getattr(self, "choices", None) is not None else False
        return (self.typed_answer(text, now) is not None or waits and self.no_answer(text, now) or self.draft is not None and self.draft.expires > now.timestamp()
                and (conversation.drops(text) or conversation.edited(text, self.draft, now.astimezone(IST)) is not None))

    def change_preview(self, u, m, text, now):
        """The reply to "make it 8", "no, Sunday" or "forget it" after a preview, or None when `text` is something else."""
        draft = self.draft
        if draft is None or draft.expires <= now.timestamp():
            self.draft = None
            return None
        request = u["update_id"]
        if conversation.drops(text):
            return self.reply(request, "The preview is withdrawn. Nothing was saved." if self.withdraw(request, m, now) else self.LEFT_OPEN)
        others = self.elsewhere(text, now, draft.fields.title)
        if any(level < 3 for *_, level in others):
            return None                                                 # "move yoga to 7" while the preview is about the dentist
        edit = conversation.edited(text, draft, now.astimezone(IST))
        if edit is None or edit.reply:
            return edit and self.reply(request, edit.reply)
        from dincharya import intents
        from dincharya.clarify_options import Options
        options = Options(now, getattr(self, "gregorian_recurrence", False))
        meant = intents.complete(text, edit.fields, "", options, now.astimezone(IST))
        if others and (meant.options or meant.text) and (plans := self.plans(text, others, now)[0]):       # "the meeting": the preview, or "Meeting with Asha"
            day = now.astimezone(IST).date()
            rows = [(", ".join(filter(None, (draft.fields.title, name))), ("edit", answer, meant.note, edit.another)) for name, answer in meant.options or (("", meant.text),)]
            result = self.ask(request, "Which one do you want to change?", [[row] for row in rows + [(plan.saved.title, ("saved", day, plan)) for _, plan in plans]], now)
            self.draft = draft
            return result
        if meant.options:                                               # the old preview stays until the answer
            result = self.ask(request, meant.reply, ui.rows_of([(name, ("edit", answer, meant.note, edit.another)) for name, answer in meant.options], 3), now)
            self.draft = draft
            return result
        problem = meant.reply or options.problem(meant.text)
        if problem:
            return self.reply(request, f"{problem}\nThe preview above is unchanged.")
        return self.replace_preview(request, meant.text, meant.note, edit.another, m, now)

    LEFT_OPEN = "I can’t change that preview any more. If it still has buttons, press the one that does not save it, then send the request again in full."

    def replace_preview(self, request, text, note, another, m, now):
        """Withdraw the newest preview and show the changed one. `another`: a second schedule, so the first preview stays."""
        draft = self.draft
        if draft is None:
            return self.reply(request, ui.EXPIRED)
        if not another and not self.withdraw(request, m, now):
            return self.reply(request, self.LEFT_OPEN)
        if draft.change and not another:
            text, self.rule_edit = "Replace with " + text, (now.timestamp() + 300, *draft.change)
        m = {**m, "text": text}
        return self.message({"update_id": request, "message": m, "preview_note": note}, m, now)

    def withdraw(self, request, m, now):
        """Press Cancel under the newest preview for the owner. Whether it is withdrawn now."""
        draft, self.draft = self.draft, None
        bot = {"id": self.bot, "is_bot": True}
        q = {"id": "withdrawn", "from": m["from"], "data": f"cancel/{draft.proposal}", "message": {"message_id": draft.message, "chat": m["chat"], "from": bot}}
        if self.offer and self.offer[0] == draft.proposal:              # shown as a page of overlaps, which has its own button
            return self.series_conflict_callback(request, {**q, "id": None, "data": self.offer[1]}, now) == "cancel"
        return self.callback(q) in WITHDRAWN

    def notice(self, q, text):
        """A short notice on the pressed button. It changes nothing and needs no stored receipt."""
        if isinstance(q.get("id"), str) and 0 < len(q["id"]) <= 128:
            self.acknowledge_replay(dict(callback_query_id=q["id"], text=text[:190]))
        return text

    # -- several requests -------------------------------------------------------------------------------------------
    def several_requests(self, u, m, text, now):
        """A button for each request in `text`, or one reply to several questions. None when it is one request."""
        request, local = u["update_id"], now.astimezone(IST)
        if getattr(self, "choices", None) is None or not whole(several.JOINS).search(find_schedule.Sentence(text).plain):
            return None
        saved = {}

        def schedules(wish):
            if wish not in saved:
                saved[wish] = self.saved(wish, local.date())
            return saved[wish]

        found = several.items(text, local, schedules, lambda title, day: self.starts(title, day, now))
        if not found:
            return None
        if len(found) > several.LIMIT:
            return self.reply(request, several.TOO_MANY)
        if all(item.command for item in found):
            return self.reply(request, "\n\n".join(self.answered(request, m, item.text, now) for item in found))
        listed = "\n".join(f"{n}. {item.label}" for n, item in enumerate(found, 1))
        rows = [[(f"{n}. {item.label}", ("item", local.date(), item.text))] for n, item in enumerate(found, 1)]
        return self.reply(request, f"I found {len(found)} requests and prepare one request at a time. Press each of them; only Confirm saves.\n\n{listed}",
                          self.choices.list_items(rows, now.timestamp()))

    def answered(self, request, m, text, now):
        """The reply to one question, without sending it."""
        said, m = [], {**m, "text": text}
        self.reply = lambda request, text, rows=None: said.append(text) or text
        try:
            self.message({"update_id": request, "message": m}, m, now)
        finally:
            del self.reply
        return "\n".join(said)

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

    def saved_schedule(self, request, m, text, now):
        """The answer to "move my yoga to 7", "Skip yoga tomorrow" or "Cancel the 5 PM walk", or None when `text` is something else."""
        from dincharya import intents
        if (said := NAMED.fullmatch(text)) and self.plainly_named(OPERATION.get(said[1].casefold(), said[1].casefold()), re.sub(r"^(?:my|the)\s+", "", said[2], flags=re.I)):
            return None                         # named_schedule knows this one
        text, _ = intents.without_shortcut(text)
        text = find_schedule.REASON.sub("", text)
        if asked := CAN_I.fullmatch(text):
            text = asked[1]
        for said in (find_schedule.action, find_schedule.hinted):       # a plain command first, then what is said in passing
            wish, s = said(text)
            if wish and not (said is find_schedule.action and intents.refusal(find_schedule.Sentence(text))) and (
                    answer := self.change_saved(request, m, text, said, wish, s, now)) is not None:
                return answer
        return self.about_saved(request, text, now)

    def about_saved(self, request, text, now):
        """The answer to a question that names a saved schedule and that nothing else answers: the day it asks about, or the schedule."""
        from dincharya import intents
        s, local = find_schedule.Sentence(text), now.astimezone(IST)
        if (not (text.rstrip().endswith("?") or s.find(r"what|when|how|which|kis|किस|kitne|कितने|kitni|कितनी")) or s.find(r"^(?:if|suppose|should|shall|would|could|can)|if|suppose|every .+ (?:remind|schedule)")
                or intents.refusal(s) or intents.read_command(text) or intents.question(text, local) or intents.lunar_question(text, local) or intents.festival_question(text, local)):
            return None
        named_ones = [one for one, _, level in find_schedule.fits(s, self.saved("change", local.date())) if level < 3]
        if len(named_ones) != 1:
            return None
        try:
            days, _ = find_schedule.read_days(s, local.date(), local)
        except Clarify:
            return None
        if len(days) == 1:
            return self.reply(request, self.calendar_answer(f"/day {days[0]}", now))
        return self.rules_command(request, plain(named_ones[0].title), 1, now)

    def change_saved(self, request, m, text, said, wish, s, now):
        from dincharya import intents
        local, passing = now.astimezone(IST), said is find_schedule.hinted
        if intents.question(text, local):
            return None                         # a setting, such as the default length
        schedules = self.saved(wish, local.date())
        named_ones = find_schedule.fits(s, schedules)
        timed = s.find(find_schedule.TIMED_ONE)                         # "the 9:30 one"
        pointed = not named_ones and not whole(EVERYTHING).search(s.plain) and find_schedule.names_nothing(s) and (timed or not passing)
        if pointed and (wish != "set" or timed or whole(find_schedule.POINTS).search(s.plain)):
            named_ones = [(one, (), 3) for one in schedules]        # "Cancel it": ask which one
        if wish == "set" and any(level < 3 for *_, level in named_ones):
            try:
                counted(find_schedule.Sentence(text))
            except Clarify as error:
                return self.reply(request, str(error))
        if not named_ones and whole("yaad").search(s.plain):
            return None                         # "gas band karne ki yaad dilana" is something to be reminded of
        if not named_ones:
            return self.not_found(request, wish, s, schedules) if wish != "set" and not passing else None
        plans, problem = self.plans(text, named_ones, now, said)
        if not plans:
            if wish == "set" or passing:
                return None                     # a new schedule with a similar name
            if pointed:
                return self.not_found(request, wish, s, schedules)
            title = named_ones[0][0].title
            return self.reply(request, problem or f"No schedule called {ui.label(title, 80)} fits that day and time. See /rules {ui.label(title, 80)}.")
        best = min(level for level, _ in plans)
        plans = [plan for level, plan in plans if level == best]
        plans = [plan for plan in plans if not plan.already] or plans[:1]
        if len(plans) == 1 and (timed or not pointed):
            return self.follow(request, plans[0], m, now)
        verb = {"set": "change"}.get(wish, wish)
        return self.which_schedule(request, verb, plans, now)

    def plans(self, text, named_ones, now, said=None):
        """([(level, plan)] for the schedules that `text` fits, the first problem). `said` is find_schedule.action or hinted."""
        local, plans, problem = now.astimezone(IST), [], None
        said = said or (find_schedule.action if find_schedule.action(text)[0] else find_schedule.hinted)
        for one, at, level in named_ones:
            try:
                plans.append((level, find_schedule.read(text, one, at, local, lambda day, title=one.title: self.starts(title, day, now), said)))
            except find_schedule.Misfit:
                continue
            except find_schedule.Already as error:
                plans.append((level, find_schedule.Plan("reply", one, reply=str(error), already=True)))
            except Clarify as error:
                problem = problem or str(error)
        return plans, problem

    def plainly_named(self, operation, said):
        """Whether `said` is exactly a title, or the reminders of one: "only the reminders, or the whole schedule?" """
        if self.known(operation, lambda title: plain(title) == plain(said), brief=True):
            return True
        found = next((m for pattern in WITH_KIND if (m := pattern.fullmatch(said))), None)
        name, kind = (found["name"], "reminder") if found and "name" in found.groupdict() else found.groups() if found else ("", "")
        return kind.casefold().startswith("reminder") and operation in ("cancel", "pause") and bool(
            self.known("pause", lambda title: named(title, name), brief=True))

    def which_schedule(self, request, verb, plans, now):
        day = now.astimezone(IST).date()
        told = {row[2]: row[:2] for row in self.known("cancel", lambda title: True)}
        rows = [(*told.get(plan.saved.rule, (plan.saved.title, "")), plan) for plan in plans[:10]]
        listed = "\n".join(f"{n}. {title}" + (f"\n{details}" if details else "") for n, (title, details, _) in enumerate(rows, 1))
        more = f"\nShowing 10 of {len(plans)}. /rules shows all." if len(plans) > 10 else ""
        return self.ask(request, ui.fit(f"Which one do you want to {verb}?{more}\n\n{listed}"),
                        [[(f"{n}. " + ", ".join(filter(None, (title, details))), ("saved", day, plan))] for n, (title, details, plan) in enumerate(rows, 1)], now)

    def not_found(self, request, wish, s, schedules):
        """The names there are."""
        if whole(EVERYTHING).search(s.plain):
            return self.reply(request, "I change one schedule at a time. Open /rules, or send for example: Cancel "
                              + (ui.label(schedules[0].title) if schedules else "Yoga"))
        if not schedules:
            return self.reply(request, f"You have no {'paused' if wish == 'resume' else 'active'} schedules, so there is nothing to change.")
        known = ", ".join(ui.label(one.title) for one in schedules[:5]) + (" and more" if len(schedules) > 5 else "")
        if find_schedule.names_nothing(s):
            return self.reply(request, f"Which one do you mean? Send it again with its name. You have: {known}. Or open /rules.")
        return self.reply(request, f"I can’t find {'a paused' if wish == 'resume' else 'an active'} schedule with that name. You have: {known}. Open /rules{' paused' if wish == 'resume' else ''} to choose the schedule.")

    def saved(self, wish, today):
        """The schedules that `wish` can be about."""
        paused = [find_schedule.Saved(rule, revision, title, kind="paused") for rule, revision, title in self.paused_rules()] if (
            wish in ("resume", "cancel") and getattr(self, "conflict_router", None) is not None) else []
        if wish == "resume":
            return paused
        extended = getattr(self, "gregorian_recurrence", False)
        return [find_schedule.saved(row, self.gregorian_rule(row[0]) if extended and row[3] == "gregorian" else None, today) for row in self.active_rules()] + paused

    def starts(self, title, day, now):
        """The starts of `title` on `day`, as the calendar has them: without skipped dates, and with moved ones."""
        if day < now.astimezone(IST).date():
            raise Clarify("That day has already passed.")
        return [row[1].astimezone(IST) for row in self.day_rows(day, now) if row[0] == title and row[1].astimezone(IST).date() == day and row[1] > now]

    def follow(self, request, plan, m, now):
        """Show the preview, or ask the question, of one plan."""
        from dincharya import intents
        from dincharya.clarify_options import Options
        one, day = plan.saved, now.astimezone(IST).date()
        if plan.kind == "reply":
            return self.reply(request, plan.reply)
        if plan.kind == "ask":
            return self.ask(request, plan.reply, [[(label, ("saved", day, choice))] for label, choice in plan.choices], now)
        if plan.kind in ("cancel", "pause", "resume", "modify"):
            return self.rule_choice(request, plan.kind, one.rule, one.revision, now, note=plan.note)
        if plan.kind == "skip":
            return self.gregorian_occurrence_preview(request, f"/skip-occurrence {one.rule} {plan.start:%Y-%m-%d %H:%M}")
        options = Options(now, getattr(self, "gregorian_recurrence", False))
        if len(plan.fields.clocks) != 1 or len(plan.fields.days) > 1:       # half of the day, or which day: ask first
            meant = intents.complete("", plan.fields, "", options, now.astimezone(IST))
            found = [(name, find_schedule.read_fields(answer, now.astimezone(IST))) for name, answer in meant.options]
            return self.ask(request, meant.reply, ui.rows_of([(name, ("saved", day, find_schedule.replace(plan, fields=find_schedule.replace(
                plan.fields, clocks=said.clocks, days=said.days if plan.fields.days else (), period=None)))) for name, said in found], 3), now)
        if plan.kind == "move":
            to = f"{plan.fields.days[0]} {find_schedule.clock(plan.fields.clocks[0])}"
            return self.gregorian_occurrence_preview(request, f"/move-occurrence {one.rule} {plan.start:%Y-%m-%d %H:%M} {to}")
        text = plan.fields.request()
        problem = options.problem(text)
        if problem:
            return self.reply(request, f"{problem}\n{ui.label(one.title, 80)} is unchanged.")
        title, details = self.about("modify", one.rule)
        if title is None:
            return self.reply(request, "That schedule changed in the meantime. Open /rules again.")
        self.rule_edit = (now.timestamp() + 300, one.rule, one.revision)
        m = {**m, "text": "Replace with " + text}
        return self.message({"update_id": request, "message": m, "preview_note": f"\nBefore: {title} · {details}"}, m, now)

    def named_schedule(self, request, text, now):
        """"Cancel Yoga": the preview for the one schedule with that name, or buttons when the words fit several."""
        m = NAMED.fullmatch(text)
        if not m:
            return None
        verb, said = m[1].casefold(), re.sub(r"^(?:my|the)\s+", "", m[2], flags=re.I)
        operation = OPERATION.get(verb, verb)
        if operation in ("pause", "resume") and getattr(self, "conflict_router", None) is None:
            return None
        exact = self.known(operation, lambda title: plain(title) in (plain(m[2]), plain(said)))
        if exact:
            return self.pick(request, operation, exact, said, False, now)
        quoted = re.fullmatch(r"[\"“].+[\"”]", said)
        if not quoted and re.fullmatch(rf"(?:all\s+)?{GENERIC}", said, re.I):
            return None                         # names no schedule
        before, after = (None, None) if quoted else (pattern.fullmatch(said) for pattern in WITH_KIND)
        name, kind = (after["name"], after["kind"]) if after else before.groups() if before else (said, "")
        only_reminders = kind.casefold().startswith("reminder")
        if only_reminders and operation in ("cancel", "pause"):
            titles = [title for title, *_ in self.known("pause", lambda title: named(title, name), brief=True)]
            if titles:
                shown = ui.label(plain(name, False))
                return self.ask(request, f"Do you mean only the reminders of {shown}, or the whole schedule?",
                                [[("Only the reminders", ("named", "modify", name, True))],
                                 [(f"{operation.capitalize()} the whole schedule", ("named", operation, name, False))]], now)
        return self.choose(request, operation, name, only_reminders, now)

    def choose(self, request, operation, name, only_reminders, now):
        rows = (self.known(operation, lambda title: plain(title) == plain(name))
                or self.known(operation, lambda title: named(title, name)))
        if not rows and operation in ("cancel", "modify"):
            return None                         # the ordinary guidance also covers dates, reminders and rule ids
        if not rows:
            return self.reply(request, f"I can’t find {'a paused' if operation == 'resume' else 'an active'} schedule called {plain(name, False)}. "
                              + ("See /rules paused." if operation == "resume" else "See /rules."))
        return self.pick(request, operation, rows, name, only_reminders, now)

    def pick(self, request, operation, rows, name, only_reminders, now):
        """Go on with the one schedule, or ask which. The numbered list says what tells the schedules apart."""
        if len(rows) == 1:
            return self.rule_choice(request, operation, *rows[0][2:], now, only_reminders)
        shown = rows[:10]
        more = "" if len(rows) <= 10 else f"\nShowing 10 of {len(rows)}. /rules {plain(name, False)} lists all."
        listed = "\n".join(f"{n}. {title}" + (f"\n{details}" if details else "") for n, (title, details, *_) in enumerate(shown, 1))
        return self.ask(request, ui.fit(f"Which one do you want to {operation}?{more}\n\n{listed}"),
                        [[(f"{n}. " + ", ".join(filter(None, (title, details))), ("rule", operation, rule, revision))]
                         for n, (title, details, rule, revision) in enumerate(shown, 1)], now)

    def known(self, operation, wanted, *, brief=False):
        """(title, details, rule, revision) of the schedules that `operation` can change and whose title is wanted. Equal
        ones also show the start of their ID."""
        if operation == "resume":
            found = [(title, "" if brief or not getattr(self, "gregorian_recurrence", False) else self.gregorian_summary(rule), rule, revision)
                     for rule, revision, title in self.paused_rules() if wanted(title)]
        else:
            found = [(row[2], "" if brief else self.details(row), row[0], row[1]) for row in self.active_rules() if wanted(row[2])]
            if operation == "cancel" and getattr(self, "conflict_router", None) is not None:
                found += [(title, "Paused", rule, revision) for rule, revision, title in self.paused_rules() if wanted(title)]
        same = Counter((plain(title), details) for title, details, *_ in found)
        return [(title, details if same[plain(title), details] == 1 else " · ".join(filter(None, (details, f"ID {str(rule)[:8]}"))), rule, revision)
                for title, details, rule, revision in found]

    def about(self, operation, rule):
        """(title, details) of one schedule, with the same details as in a list of schedules with its title."""
        rows = [(row[2], row[0]) for row in self.active_rules()] if operation != "resume" else []
        if operation == "resume" or (operation == "cancel" and getattr(self, "conflict_router", None) is not None):
            rows += [(row[2], row[0]) for row in self.paused_rules()]
        title = next((title for title, key in rows if str(key) == str(rule)), None)
        if title is None:
            return None, ""
        return next(row[:2] for row in self.known(operation, lambda other: plain(other) == plain(title)) if str(row[2]) == str(rule))

    def rule_choice(self, request, operation, rule, revision, now, only_reminders=False, note=""):
        """Start changing one schedule. Nothing changes before its preview is confirmed."""
        if operation == "modify":
            if self.conn.execute("SELECT beta.ui_is_lunar(%s,%s,%s)", (self.owner, self.bot, rule)).fetchone() == (True,):
                return self.reply(request, "A lunar schedule can’t be changed. Cancel it in /rules, then send the new one.")
            self.pending_lunar_natural = self.pending_intent = None
            title, details = self.about(operation, rule)
            result = self.reply(request, "Send the new version in full, starting with Replace with. For example: "
                                "Replace with Schedule Yoga every day at 7 AM"
                                + ("; none\nThe part after ; sets the reminders, and none means no reminders." if only_reminders else ".")
                                + " You see a preview first." + (f"\n\nChanging: {title}\n{details}" if title else ""))
            self.rule_edit = (now.timestamp() + 300, rule, revision)
            return result
        return self.rule_operation(request, operation, rule, revision, *([note] if note else []))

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

    def details(self, row):
        """Everything that tells one listed schedule from another with the same title."""
        *_, offsets, upcoming, duration, _ = row
        return " · ".join([ui.label(self.repeat_text(row), 160)] + ([ui.length(duration)] if duration else [])
                          + ([f"Next: {ui.day(upcoming.astimezone(IST))}"] if upcoming and row[3] != "once" else [])
                          + [f"Reminders: {ui.reminders(offsets)}"])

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

    def day_rows(self, day, now):
        today = day == now.astimezone(IST).date()                   # the calendar lists what is over for today only
        return self.conn.execute("SELECT * FROM beta.ui_agenda_v2(%s,%s,%s,%s,%s)", (self.owner, self.bot, day, day, today)).fetchall()

    def calendar_answer(self, text, now):
        """The reads that a question in ordinary words becomes: /day, /free, /next and /clashes."""
        from dincharya.daily_queries import WINDOWS, agenda, availability, overlapping
        command, *words = text.split()
        if command == "/next":
            name = " ".join(words)
            shorter = re.sub(r"\s+(?:appointment|meeting|session|class|visit|activity)$", "", name, flags=re.I)
            found = next((rows for said in (name, shorter) if (rows := [row for row in self.active_rules() if named(row[2], said)])), [])
            lines = [f"{row[2]} · {ui.day(row[7].astimezone(IST))}, {ui.clock(row[7].astimezone(IST))} (IST)" if row[7] else f"{row[2]} · no later date"
                     for row in sorted(found, key=lambda row: (row[7] is None, row[7] or now))]
            return ui.fit("\n".join(["Next:" if len(lines) == 1 else "Next dates:", *lines])) if lines else (
                f"No active schedule matches “{ui.label(name)}”. /rules shows them all." if name else "Send a name too, such as /next Yoga.")
        if command == "/why":
            return self.why(words, now)
        if command == "/clashes":
            rows, _ = self.week_rows(now.astimezone(IST).date())
            pairs = [f"{ui.day(a[0], year=False)}, {ui.clock(b[0])} · {a[2]} and {b[2]}" for a, b in overlapping(rows)]
            return ui.fit("\n".join(["Overlaps in the next 7 days (IST):", *pairs] if pairs else ["Nothing overlaps in the next 7 days."])
                          + "\n/held shows dates that wait for your decision.")
        try:
            day = date.fromisoformat(words[0])
            if day < now.astimezone(IST).date():
                return "That day is over. I can show /yesterday, today and later days."
            if command == "/day":
                return agenda(self.day_rows(day, now), now, "/day", day=day)
            rest = " ".join(words[1:])
            m = re.fullmatch(rf"({'|'.join(filter(None, WINDOWS))})?(?: ?for (\d{{1,4}}))?", rest)
            if m:
                return availability(self.day_rows(day, now), day, now, m[1] or "", int(m[2] or 0))
            clock, minutes = rest.split()
            return availability(self.day_rows(day, now), day, now, minutes=int(minutes), start=time.fromisoformat(clock))
        except (ValueError, IndexError):
            return f"Send a date too, such as {command} {now.astimezone(IST).date()}."

    def why(self, clocks, now):
        """Which schedules start or remind at one of the times that the owner names."""
        near = [int(c[:2]) * 60 + int(c[3:]) for c in clocks]
        rows = [row for row in self.active_rules() if any(
            abs((row[5].hour * 60 + row[5].minute - n - at + 720) % 1440 - 720) <= 5 for at in near for n in (0, *row[6]))]
        if not rows:
            return "I remind you of your saved schedules. " + (f"None of the active ones has a reminder or a start at {ui.words([ui.clock(time.fromisoformat(c)) for c in clocks])}. "
                                                               if clocks else "") + "/rules shows them with their reminders."
        return ui.fit("\n".join([f"{'This schedule has' if len(rows) == 1 else 'These schedules have'} a reminder or start at that time:",
                                 *(f"{row[2]} · {self.details(row)}" for row in rows[:10])]))

    def without_replaced(self, clashes, rule):
        """The overlaps without the schedule being replaced (one row with its title and time), and whether it is known."""
        old = next((row for row in self.active_rules() if row[0] == rule), None)
        mine = next((n for n, c in enumerate(clashes) if old and c[0] == old[2] and c[1].astimezone(IST).time() == old[5]), None)
        return [c for n, c in enumerate(clashes) if n != mine], old is not None

    # -- replacing a schedule --------------------------------------------------------------------------------------
    def lost_changes(self, rule):
        """The preview lines that name the skipped and moved dates of `rule`, which its replacement does not keep."""
        if self.conn.execute("SELECT to_regprocedure('beta.ui_single_date_changes(bigint,bigint,uuid)') IS NOT NULL").fetchone() != (True,):
            return ""
        rows = self.conn.execute("SELECT * FROM beta.ui_single_date_changes(%s,%s,%s)", (self.owner, self.bot, rule)).fetchall()
        if not rows:
            return ""

        def shown(value):
            return f"{ui.day(value.astimezone(IST))}, {ui.clock(value.astimezone(IST))}"
        return ("\nSingle-date changes are not kept. The new schedule applies to all its dates:"
                + "".join(f"\nMoved: {shown(old)} to {shown(new)}" if new else f"\nSkipped: {shown(old)}" for old, new in rows[:3])
                + (f"\nand {len(rows) - 3} more" if len(rows) > 3 else ""))

    def not_replaced(self, u):
        """Why a replacement could not be prepared."""
        row = next((row for row in self.active_rules() if row[0] == u["change_target"]), None)
        if row and row[1] == u.get("change_revision", row[1]) and row[8] and not u.get("duration_minutes"):
            return (f"The current schedule lasts {ui.length(row[8])}, so the new one needs a length too, for example: for {row[8]} minutes. "
                    "To have no length, cancel it and create a new one.")
        return "That schedule changed or ended in the meantime, so nothing was prepared. Open /rules and try again."


def one_half(offered):
    """Whether every offered time is in the same half of the day, so that a bare 7 needs no question."""
    return len(offered) > 2 and len({n < 720 for n in offered}) == 1


def named(title, words):
    """Whether every word of `words` occurs in `title`."""
    have = set(re.findall(r"[\w\u0900-\u097f]+", title.casefold()))
    want = set(re.findall(r"[\w\u0900-\u097f]+", words.casefold()))
    return bool(want) and want <= have


def plain(title, fold=True):
    """A title as it is compared: without quotes, capitals and closing punctuation."""
    text = " ".join(re.sub(r"[\"“”]", " ", title).split()).strip(" .!") or title
    return text.casefold() if fold else text
