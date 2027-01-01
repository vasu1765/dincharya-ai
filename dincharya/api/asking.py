"""POST /v1/ask: what the bot would answer to one sentence. The bot's own rules read it, on a fresh review that stands alone: no open
question, no preview, no memory. Nothing can be changed here, for three reasons: only the reads below reach the database, its
transaction is read only, and its login may execute nothing that writes. An answer is only what the bot marks as one
(`Review.answer`). Whatever asks for more or would prepare something is "change"; the owner sends that sentence in Telegram."""
import re

from dincharya import intents, telegram_ui as ui
from dincharya.adhyayan.gateway import Study
from dincharya.api import reader
from dincharya.arogya import Arogya, dated
from dincharya.chintan import Chintan
from dincharya.daily_live import LiveReview
from dincharya.daily_queries import HINGLISH_HELP, host_facts, read_command
from dincharya.lunar_intent import DIGITS
from dincharya.plain_text import REMIND, Sentence
from dincharya.preference_review import LABELS
from dincharya.vittiya import Vittiya

READS = frozenset(("beta.ui_agenda_v2 beta.ui_rule_page_v2 beta.ui_paused_conflict_rules beta.ui_gregorian_spec beta.ui_status beta.ui_projection_conflicts "
                   "beta.recent_trouble beta.unconfirmed_daily_notices beta.yesterday beta.ui_preferences beta.ui_lunar_dates beta.routines beta.routine_days "
                   "beta.routine_steps beta.bills beta.bill_dues beta.bill_totals beta.reflection_status adhyayan.load adhyayan.history").split())
INSTALLED = re.compile(r"SELECT to_reg(?:procedure|class)\('[^']+'\) IS NOT NULL")
SHOWS = re.compile(r"/(?:day|free|next|clashes|why|panchang|tithi|observance|today|tomorrow|upcoming|yesterday|rules|help|date|details|arogya|bills)(?:\s|$)")
# Words that ask for something to be done. They only decide between "change" and "unknown"; neither answers anything.
WANTS = (rf"{intents.CREATE}|{intents.CHANGE}|{intents.DOING}|{intents.CONFIRMING}|{REMIND}|set|put|turn|switch|start|track|paid|every|daily|weekly|monthly|yearly|"
         r"roz|rozana|har|रोज|हर|karo|kar|करो|कर|appointment|meeting|reminder|alarm|goal|learn|study|done|did")

ALSO = re.compile(r"\b(?:b(?:a)?je|swap|delay|shorten|from now on|finished|later|ho ga[iy]a)\b|बजे|हो गया", re.I)


class Change(BaseException):
    """This sentence would prepare or record something. Not an Exception, so nothing on the way turns it into a reply."""


class Router:
    """Pausing, resuming and dates on hold are there, and all of it is a change."""

    def __getattr__(self, name):
        raise Change


class Reads:
    """The connection of the request, for the reads above only."""

    def __init__(self, conn):
        self.conn = conn

    def execute(self, statement, args=()):
        called = set(re.findall(r"(?:beta|adhyayan)\.\w+", statement))
        if not (called and called <= READS and statement.startswith("SELECT ") and ";" not in statement or INSTALLED.fullmatch(statement)):
            raise Change
        return self.conn.execute(statement, args)

    def transaction(self):
        raise Change


class Asking(LiveReview):
    def __init__(self, source):
        self.conn, self.owner, self.bot = Reads(source.conn), source.owner, source.bot
        self.calendar = self.context = self.pending_intent = self.pending_lunar_natural = self.rule_edit = self.journal_application = None
        self.daily = self.daily_notices = self.gregorian_recurrence = self.reliable = True
        self.decision_reminders = False
        self.rule_actions, self.choices = {}, ui.Choices()
        self.conflict_router = Router()
        self.study, self.arogya, self.vittiya, self.chintan = Study(self), Arogya(self), Vittiya(self), Chintan(self)
        self.study.cards = self.arogya.steps_available = True
        self.said = None
        try:
            path = reader.FOLDER / "host-status.json"
            self.approval_end = float(host_facts(path)["approval_end"])
            self.host_status = path
        except Exception:
            self.host_status = None

    def lookup(self, question, detailed):
        return reader.calendar.lookup(question, detailed)

    def calendar_request(self, *args):
        return self.lookup(*args)               # a failure is the error `calendar_unavailable`

    # -- what the bot would send -----------------------------------------------------------------------------------
    def answer(self, request, text, about=None):
        self.said = dict(kind="answer", text=ui.fit(text), link=about, options=[])
        return text

    def reply(self, request, text, rows=None):
        if rows:
            raise Change                        # buttons that do something
        self.said = dict(kind=None, text=ui.fit(text), link=None, options=[])
        return text

    def send_rules(self, request, text, keyboard, actions):
        rules = {str(action[2]) for action in actions.values()}
        return self.answer(request, text, f"schedule/{rules.pop()}" if len(rules) == 1 else "calendar/schedules")

    def is_lunar(self, rule):
        return True                             # it only decides about buttons, and nothing here has any

    def ask(self, request, question, rows, now, templates=()):
        found = [option for row in rows for option in row]
        if found and not templates and all(isinstance(text, str) and text.startswith("/settings set ") for _, text in found):
            return self.answer(request, question, "settings")           # one setting with its values
        if not found or templates or not all(isinstance(text, str) and SHOWS.match(read_command(text) or text) for _, text in found):
            raise Change
        self.said = dict(kind="question", text=question, link=None, options=[dict(label=label, text=text) for label, text in found])
        return question

    def answered(self, request, m, text, now):
        """One of several questions. All of them are answers, or none is."""
        self.said = None
        self.message({"update_id": request, "message": {**m, "text": text}}, {**m, "text": text}, now)
        if self.said is None or self.said["kind"] != "answer":
            raise Change
        return self.said["text"]

    def emit(self, *args, **kwargs):
        raise Change

    record = acknowledge_replay = emit


def language(text):
    """For reading aloud: the script that most of it is written in."""
    hindi, latin = (len(re.findall(letters, text)) for letters in ("[\u0900-\u097f]", "[A-Za-z]"))
    return "hi" if hindi > latin else "hinglish" if text.startswith(HINGLISH_HELP) or LABELS["hinglish"][2] in text else "en"


def wants(text, review, now):
    """Whether `text` asks for something to be done, as far as its words tell."""
    if review.study.pending or review.pending_lunar_natural or review.pending_intent or review.rule_edit:
        return True                             # the bot asks for the rest of a request
    if text.startswith("/"):
        return text.split()[0].casefold() in intents.COMMANDS
    s = Sentence(text.translate(DIGITS))
    asks = text.endswith("?") or intents.ASKS_ABOUT.match(s.plain)
    return bool(s.find(WANTS) or not asks and (ALSO.search(text) or dated(text, now)))


def answer(source, now, text):
    text = text.strip()
    review, message = Asking(source), {"text": text, "date": int(now.timestamp())}
    try:
        review.message({"update_id": None, "message": message}, message, now)
        said = review.said
        if said is None or said["kind"] is None and wants(text, review, now) and not said["text"].startswith(intents.SCOPE):
            raise Change
    except Change:
        said = dict(kind="change", text=text, link=None, options=[])
    if said["kind"] is None:
        said = said | dict(kind="unknown", text=said["text"].split(" For example:\n")[0])
    return dict(said, language=language(said["text"]), proposal=None)
