"""The bot's own review with the app in the place of Telegram: the same parser, the same previews and the same decisions, and a conversation
of its own. What it would send is kept and becomes the result of the action."""
from datetime import datetime, timedelta
import hashlib
import json
from uuid import uuid4

from psycopg.types.json import Jsonb

from dincharya import telegram_ui as ui
from dincharya.actions import Refused
from dincharya.actions.forms import STORED, settings_shown, shape
from dincharya.daily_live import NO_LUNAR_DATES, TOO_MANY_OVERLAPS, LiveReview
from dincharya.daily_review import IST, NOTICE, Review

# What the bot would reply instead of a preview, as a code. Its words stay the message.
CODES = ((TOO_MANY_OVERLAPS, "too_many_overlaps"), (NO_LUNAR_DATES, "no_lunar_dates"), ("overlaps something else", "overlap"), ("already has a date at that time", "overlap"),
         ("could not check that time", "internal"), ("was already sent", "reminder_sent"), ("future time within", "outside_limits"), ("first and last date of", "outside_limits"),
         ("is on hold", "on_hold"), ("find that date", "not_found"), ("needs a length", "unsupported"), ("in the meantime", "changed"), ("no longer active", "changed"),
         ("first date passed", "past"), ("already your setting", "unchanged"), ("are already o", "unchanged"), ("within the next 400 days", "outside_limits"))
OUTCOMES = {"active": "created", "replaced": "changed", "removed": "cancelled", "occurrence_skipped": "skipped", "occurrence_moved": "moved",
            "occurrence_restored": "restored", "applied": "settings"}
OPERATIONS = {None: "create", "replace": "change", "cancel": "cancel", "skip_occurrence": "skip", "move_occurrence": "move", "restore_occurrence": "restore"}
KEPT = 300          # buttons in memory


def refusal(text):
    return Refused(next((code for words, code in CODES if words in text), "unsupported"), text)


class Journal:
    """The journal of the bot, and what it decided last."""

    def __init__(self, real, talk):
        self.real, self.talk = real, talk

    def __getattr__(self, name):
        return getattr(self.real, name)

    def decide(self, *args):
        row = self.real.decide(*args)
        self.talk.decided = row and row[0]
        return row

    def decide_preference(self, *args):
        self.talk.decided = self.real.decide_preference(*args)
        return self.talk.decided


class Talk(LiveReview):
    reliable = False

    def __init__(self, live):
        super().__init__(live.conn, live.key, live.tg.approval, self.take, live.lookup, live.anniversary)
        self.exact_overlaps, self.journal_application = True, Journal(live.journal_application, self)
        self.live, self.fresh, self.buttons = live, None, {}
        self.configure_conflict_router()
        self.configure_study()
        self.configure_lunar_continuity()
        self.configure_daily_notices()
        self.configure_arogya()
        from dincharya.chintan import Chintan
        if self.daily_notices and Chintan.installed(self.conn):
            self.chintan = Chintan(self)
        self.configure_vittiya()
        self.host_status, self.approval_end, self.algorithm_provenance = live.host_status, live.approval_end, getattr(live, "algorithm_provenance", False)
        self.begin(None)

    def begin(self, do):
        """A new action: nothing said yet."""
        self.fresh = do and do.fresh
        self.sent, self.edits, self.notices, self.link, self.decided, self.offer = [], [], [], None, None, None
        return self

    def take(self, method, body):
        """The transport. A message gets a number of the app, and the app is where it arrives."""
        if method == "answerCallbackQuery":
            self.notices.append(body["text"])
            return {"ok": True, "result": True}
        if method == "sendMessage":
            number = self.fresh()
            self.sent.append((number, body))
        else:
            number = body["message_id"]
            self.edits.append(body["text"])
        return {"ok": True, "result": {"message_id": number, "chat": {"id": self.owner, "type": "private"}, "from": {"id": self.bot, "is_bot": True},
                                       "text": body["text"], "reply_markup": body.get("reply_markup") or {}}}

    def answer(self, request, text, about=None):
        self.link = about
        return super().answer(request, text, about)

    # -- what the owner does ---------------------------------------------------------------------------------------------------
    def me(self, now):
        return {"chat": {"id": self.owner, "type": "private"}, "from": {"id": self.owner, "is_bot": False}, "date": int(now.timestamp())}

    def write(self, text, now, **more):
        request = self.fresh()
        m = dict(self.me(now), message_id=request, text=text)
        return self.message({"update_id": request, "message": m, **more}, m, now)

    def plan(self, schedule, now, **more):
        """A form, past the parser and through everything after it."""
        request = self.fresh()
        m = dict(self.me(now), message_id=request, text=schedule["activity"]["title"])
        return Review.message(self, {"update_id": request, "message": m, "schedule": schedule, **more}, m, now)

    def press(self, request, number, data, shown, now):
        """One button under the message with this number."""
        return self.callback_update(request, {
            "id": "app", "from": {"id": self.owner, "is_bot": False}, "data": data,
            "message": {"message_id": number, "chat": {"id": self.owner, "type": "private"}, "from": {"id": self.bot, "is_bot": True}, "text": shown}}, now)

    # -- what the app shows ----------------------------------------------------------------------------------------------------
    def outcome(self, do, *, typed=False):
        """The result of what was said: a preview, a question, an answer. `typed`: a form asked, so words alone are a refusal."""
        rows = [button for _, body in self.sent for row in (body.get("reply_markup") or {}).get("inline_keyboard", ()) for button in row]
        found = {button["callback_data"].partition("/")[0].partition("|")[0]: button["callback_data"] for button in rows}
        number, last = self.sent[-1] if self.sent else (None, dict(text=self.notices[-1] if self.notices else ""))
        if "confirm" in found:
            return self.schedule_preview(do, number, found["confirm"].split("/")[1], last["text"], dict(yes=found["confirm"], no=found["cancel"]), [], "Confirm")
        if self.offer and "approve" in found:
            return self.overlap_preview(do, self.offer[0], dict(yes=found["approve"], no=found["cancel"]))
        if "pref" in found:
            return self.settings_preview(do, number, last["text"], rows)
        text = "\n\n".join(body["text"] for _, body in self.sent) or "\n".join(self.edits + self.notices)
        if typed:
            raise refusal(text)
        if self.decided in OUTCOMES:
            return dict(type="saved", outcome=OUTCOMES[self.decided], schedule_id=None, revision=None, text="\n".join(self.edits) or text, repeated=False)
        options = []
        for at, body in self.sent:
            for row in (body.get("reply_markup") or {}).get("inline_keyboard", ()):
                for button in row:
                    choice = str(uuid4())
                    self.buttons[choice] = at, button["callback_data"], body["text"]
                    options.append(dict(label=button["text"], choice=choice))
        while len(self.buttons) > KEPT:
            self.buttons.pop(next(iter(self.buttons)))
        if options and options[0] and any(data.startswith("ask/") for _, data, _ in list(self.buttons.values())[-len(options):]):
            return dict(type="question", text=text, options=options)
        return dict(type="answer", text=text, link=self.link, options=options)

    def card(self, do, number, button, *, revision, expires, proposal=None, target=None, settings_revision=None, **shown):
        """Keep exactly what goes to the app, and its digest. The digest is not part of what it covers."""
        expires = min(expires, do.now + timedelta(minutes=15))
        made = dict(type="preview", preview_id=str(uuid4()), revision=revision, expires=expires.astimezone(IST).isoformat(timespec="seconds"), **shown)
        written = json.dumps(made, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        digest, = self.conn.execute("SELECT beta.app_show(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)", (
            self.owner, self.bot, made["preview_id"], do.action, revision, written, number, Jsonb(button), proposal, target, settings_revision, expires)).fetchone()
        if digest != hashlib.sha256(written.encode()).hexdigest():
            raise RuntimeError("the preview was not stored as shown")
        return made | dict(digest=digest)

    def schedule_preview(self, do, number, proposal, text, button, overlaps, label):
        facts, = self.conn.execute("SELECT beta.app_draft(%s,%s,%s)", (self.owner, self.bot, proposal)).fetchone()
        operation, old, source = OPERATIONS[facts["action"]], facts["before"], facts["from"]
        before, after = old and shape(old), None if operation == "cancel" else shape(facts, planned=True)
        if source:
            place = f"{facts['starts']}T{facts['time']}:00+05:30"
            before = dict(title=facts["title"], starts=datetime.fromisoformat(source).astimezone(IST).isoformat())
            after = None if operation == "skip" else dict(title=facts["title"], starts=place)
        heading, taken, _ = text.partition("\nOverlaps ")
        blocked = bool(taken) and self.overlap_advice in text
        return self.card(
            do, number, button, revision=facts["target_revision"] or 1, expires=datetime.fromisoformat(facts["expires"]), proposal=proposal, target=facts["target"],
            operation=operation, schedule_id=facts["target"], title=(old or facts)["title"], text=text, before=before, after=after,
            notes=[line for line in text.split("\n") if line.startswith(("Single-date changes", "Too late", "No reminder", "The first date is more", "Kal", "Aaj", "Parso"))],
            overlaps=overlaps, can_confirm=not blocked, confirm_label=label)

    def overlap_preview(self, do, proposal, button):
        """The pages of overlaps as a list. The app shows all of them in full, so a page that Telegram had to shorten counts as opened."""
        gateway, offer_id, origin = self.series_conflicts, button["yes"].split("|")[1], f"chat:{self.owner}"
        offer = gateway.repo.get_offer(offer_id)
        entries = [entry for group in gateway._current_groups(offer) for entry in group]
        number = offer.page_message_ids[offer.page_count]
        for page in sorted(set(offer.truncated_pages or ()) - set(offer.inspected_pages or ())):
            gateway.inspect_page(offer_id, page, owner_id=self.owner, bot_id=self.bot, origin=origin, message_id=offer.page_message_ids[page], now=do.now)

        def at(value):
            return value.astimezone(IST).isoformat()
        overlaps = [dict(title=e.existing_title, starts=at(e.existing_start), ends=at(e.existing_end), new_starts=at(e.proposed_start), new_ends=at(e.proposed_end)) for e in entries]
        return self.schedule_preview(do, number, proposal, self.conflict_heading(proposal), button, overlaps, "Save anyway")

    def settings_preview(self, do, number, text, rows):
        yes, no = (next(button for button in rows if button["callback_data"].startswith(f"pref/{word}/")) for word in ("yes", "no"))
        from dincharya.preference_review import load_preferences
        now = load_preferences(self)
        desired, expires = self.conn.execute("SELECT * FROM beta.app_settings_draft(%s,%s,%s)", (self.owner, self.bot, yes["callback_data"].split("/")[2])).fetchone()
        old, new = settings_shown(now.settings), settings_shown(desired)
        changed = [name for name in (*STORED, "parts") if old[name] != new[name]]
        return self.card(do, number, dict(yes=yes["callback_data"], no=no["callback_data"]), revision=now.revision, expires=expires, settings_revision=now.revision,
                         operation="settings" if changed else "other", schedule_id=None, title=text.split("\n")[0], text=text, before={name: old[name] for name in changed},
                         after={name: new[name] for name in changed}, notes=[], overlaps=[], can_confirm=True, confirm_label=yes["text"])

    def said(self, returned):
        """The words after a decision."""
        return next((text for text in (*self.edits[-1:], *(body["text"] for _, body in self.sent[-1:]), *self.notices[-1:]) if text), NOTICE.get(returned, str(returned)))


def talk(do):
    """The one conversation of the app. It lives as long as the bot."""
    live = do.review
    if getattr(live, "app_talk", None) is None:
        live.app_talk = Talk(live)
    return live.app_talk.begin(do)


def moment(text):
    return datetime.fromisoformat(text).astimezone(IST)


def spoken(value):
    return ui.timing(value.date(), value.time())
