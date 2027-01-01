"""Shared handling of routine records and payments with persistent Undo buttons."""
from uuid import UUID

from dincharya import telegram_ui as ui
from dincharya.attended_gateway import identity, positive, private


class Tracker:
    def __init__(self, review):
        self.review = review

    def sql(self, call, *args):
        return self.review.conn.execute(f"SELECT * FROM beta.{call}", (self.review.owner, self.review.bot, *args))

    def enabled(self):
        from dincharya.preference_review import load_preferences
        return self.domain in load_preferences(self.review).settings.get("enabled_domains", ())

    def waiting(self, now):
        review, study = self.review, self.review.study
        return (any(p and p[0] > now.timestamp() for p in (review.pending_intent, review.pending_lunar_natural))
                or study is not None and study._waiting(now))

    def claims(self, text, now):
        return self.meant(text, now) is not None

    def answered(self, request, now, answer, about=None):
        """Send what `answer` returns: a text with None or rows of answers, or a record to save. A failure becomes a reply; a lost
        database connection is left to the caller, as everywhere. `about`: a question was asked, see `answer` of the review."""
        from psycopg import OperationalError
        try:
            said = answer()
            undo = None
            if said[0] == "record":
                text, saved = self.record(request, now, *said[1:])
                undo = [[("Undo", f"{self.prefix}{saved}")]] if saved else None
                said = text, None
        except OperationalError:
            raise
        except Exception as error:
            self.log(error)
            said, undo, about = (self.failed, None), None, None
        if said[1]:
            return self.review.ask(request, said[0], said[1], now)
        draft = self.review.draft
        result = self.review.answer(request, said[0], about) if about else self.review.reply(request, said[0], undo)
        self.review.draft = draft                   # Undo is no preview: the open one can still be changed
        return result

    def log(self, error):
        from dincharya.daily_live import model_failure
        model_failure(error, self.domain)

    def callback(self, q, now):
        """Undo. The record is found by its id, so the button works after a restart."""
        from dincharya.daily_notice import _edit
        origin = q.get("message")
        if (not isinstance(origin, dict) or not identity(q.get("from"), self.review.owner, False) or not private(origin.get("chat"), self.review.owner)
                or not identity(origin.get("from"), self.review.bot, True) or not positive(origin.get("message_id"))):
            return "denied"
        try:
            row = self.sql(self.undo_call, UUID(q["data"].removeprefix(self.prefix))).fetchone()
        except ValueError:
            row = None
        self.review.notice(q, "Removed." if row else ui.EXPIRED)
        if row:
            _edit(self.review, origin["message_id"], f"Removed: {self.done(*row, now)}", [])
        return "removed" if row else "denied"
