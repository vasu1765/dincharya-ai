"""One reflection question a day. Only the owner adds prompts. The journal stays outside the chat."""
import re
from datetime import time

from dincharya import telegram_ui as ui
from dincharya.attended_gateway import identity, positive, private
from dincharya.lunar_intent import printable
from dincharya.preference_review import day_time

HELP = "\n\n/chintan · Set up a daily reflection question. Keep your writing outside Telegram."
PRIVACY = ("Telegram sees your questions and button presses. Write in your notebook. "
           "Keep private thoughts outside this chat.")
USAGE = ("/chintan add What went well today?\n/chintan remove 1\n/chintan time 9:30 PM\n/chintan off")
BUTTONS = ui.keyboard([[("Written", "ch/written"), ("Not today", "ch/skip")]])
RESULTS = {"full": "You have 10 questions. Remove one first.", "gone": "That question is no longer active.",
           "empty": "Add a question first. For example, /chintan add What went well today?"}
MARK = {"written": "Written", "skip": "Not today"}


def prompt(question):
    return f"{question}\n\nWrite in your notebook. Only press a button here."


class Chintan:
    def __init__(self, review):
        self.review = review

    @staticmethod
    def installed(conn):
        return conn.execute("SELECT to_regprocedure('beta.reserve_reflection(bigint,bigint,uuid[])') IS NOT NULL").fetchone() == (True,)

    def sql(self, call, *args):
        return self.review.conn.execute(f"SELECT * FROM beta.{call}", (self.review.owner, self.review.bot, *args)).fetchone()

    def message(self, request, text, now):
        """No free-form reply mode. A new question needs the add command and confirmation."""
        _, _, value = text.partition(" ")
        if value and getattr(self.review, "choices", None) is not None:
            self.review.choices.close()
        action, _, argument = value.partition(" ")
        action, argument = action.casefold(), argument.strip()
        if not value:
            chosen, questions, written, skipped = self.sql("reflection_status(%s,%s)")
            listing = "\n".join(f"{number}. {ui.label(question, 150)}" for number, question in enumerate(questions, 1))
            clock = f"{ui.clock(chosen)} IST" if chosen is not None else "off"
            return self.review.answer(request, f"Daily reflection · {clock}\nLast 7 days · Written on {written} of 7 days · Not today: {skipped}"
                                      f"\n\n{listing or 'No questions yet.'}\n\n{PRIVACY}\n\n{USAGE}", "area/reflection")
        if action == "add" and 1 <= len(argument) <= 200 and printable(argument):
            question = f"Add this question to the rotation?\n{argument}\n\n{PRIVACY}"
        elif action == "remove" and re.fullmatch(r"[1-9]|10", argument):
            questions = self.sql("reflection_status(%s,%s)")[1]
            if int(argument) > len(questions):
                return self.review.reply(request, "Check the question number in /chintan.")
            argument = questions[int(argument) - 1]
            question = f"Stop asking this question?\n{argument}\nEarlier records stay. Removing the last question turns prompts off."
        elif action == "time" and (clock := day_time(argument)):
            argument = clock
            question = (f"Ask one of your questions every day at {ui.clock(time.fromisoformat(clock))} IST? "
                        f"If that time has passed, the first question may arrive now.\n\n{PRIVACY}")
        elif action == "off" and not argument:
            argument = None
            question = "Stop the daily question? Questions and earlier records stay."
        else:
            return self.review.reply(request, f"{PRIVACY}\nQuestions take 1 to 200 characters.\n{USAGE}")
        if getattr(self.review, "choices", None) is None:
            return self.review.reply(request, "Confirmation is unavailable. Please try /chintan again.")
        options = [[("Confirm", ("chintan", action, argument)), ("Reject", ("chintan", "reject", None))]]
        return self.review.ask(request, question, options, now)

    def act(self, request, action, value):
        if action == "reject":
            return self.review.reply(request, "Nothing changed.")
        result, = self.sql("change_reflection(%s,%s,%s,%s)", action, value)
        saved = "Daily reflection is off." if action == "off" else "Saved. See /chintan for your time and questions."
        return self.review.reply(request, saved if result == "saved" else RESULTS.get(result, ui.EXPIRED))

    def callback(self, query):
        """Database-bound to the delivered prompt. A second press reads the original mark."""
        from dincharya.daily_notice import _edit
        origin = query.get("message")
        if (not isinstance(origin, dict) or not identity(query.get("from"), self.review.owner, False)
                or not private(origin.get("chat"), self.review.owner) or not identity(origin.get("from"), self.review.bot, True)
                or not positive(origin.get("message_id")) or query.get("data") not in ("ch/written", "ch/skip")):
            return "denied"
        message = origin["message_id"]
        row = self.sql("answer_reflection(%s,%s,%s,%s)", message, query["data"].removeprefix("ch/"))
        saved = row[0] if row else None
        self.review.notice(query, MARK.get(saved, "This prompt is closed."))
        if saved in MARK:
            _edit(self.review, message, MARK[saved], [])
        return saved or "denied"
