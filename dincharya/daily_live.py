"""Owner-provisioned Telegram release. Import and default CLI invocation are inert."""
import argparse
from concurrent.futures import ThreadPoolExecutor, wait
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import hashlib
import httpx
import json
from pathlib import Path
from os.path import lexists
from uuid import UUID
from zoneinfo import ZoneInfo
import re
import signal
import sys
import time

from dincharya.attended_gateway import identity, positive, private
from dincharya.attended_operator import safe_exception_class, signed_route, telegram_transport
from dincharya import intents, reliability, telegram_ui as ui
from dincharya.daily_choices import AnswerButtons
from dincharya.daily_review import Review, Unconfirmed
from dincharya.recurring_intent import GREGORIAN_LABEL, gregorian_label
from dincharya.journal_delivery import NotSent
from dincharya.lunar_service import envelope
from dincharya.personal_recorded import PersonalReview
from dincharya.personal_service import deliver_due, roll_forward


TELEGRAM_API="https://api.telegram.org"
AWAY=5                     # seconds between two looks for a Telegram that could not be reached
REFUSED=(5,15,60,300)       # and for one that refuses: a revoked token (401, 404), a second reader (409)
APP_NUMBERS=2**62           # requests and messages of the app begin here; Telegram's numbers have at most 52 bits
NO_TELEGRAM=75              # exit code: Telegram could not be reached; the host starts the runtime again
# Test-run overrides. The release entry point reads none from its environment; only the L2/L3 harness launcher
# (tools/l2test/runner.LAUNCHER) sets this mapping before calling main(), so an ambient variable cannot redirect the
# bot token, the trust bundle or the database target of a release process.
TEST_ENVIRON=None


def telegram_settings(environ=None):
    """(API base, CA file or None). DINCHARYA_TELEGRAM_API_BASE and DINCHARYA_TELEGRAM_CA_FILE are for test runs only."""
    environ=(TEST_ENVIRON or {}) if environ is None else environ
    base=(environ.get("DINCHARYA_TELEGRAM_API_BASE") or TELEGRAM_API).rstrip("/")
    if not base.startswith("https://"):
        raise ValueError("Telegram API base must be https")
    return base,environ.get("DINCHARYA_TELEGRAM_CA_FILE") or None


def pg_settings(environ=None):
    """Connection target; DINCHARYA_PG_HOST (a directory means a unix socket), _PORT and _DBNAME override for test runs.
    Without an override the port is left to libpq, exactly as before the overrides existed."""
    environ=(TEST_ENVIRON or {}) if environ is None else environ
    settings=dict(host=environ.get("DINCHARYA_PG_HOST") or "db",
                  dbname=environ.get("DINCHARYA_PG_DBNAME") or "dincharya_personal_candidate")
    if environ.get("DINCHARYA_PG_PORT"):
        settings["port"]=int(environ["DINCHARYA_PG_PORT"])
    return settings


@dataclass(frozen=True)
class Approval:
    owner: int
    bot: int
    bot_username: str
    revision: str
    host: str
    profile: str
    start: int
    end: int
    commands: tuple

    @classmethod
    def read(cls, raw, revision, host, clock=time.time):
        value=json.loads(raw)
        if not isinstance(value,dict) or set(value)!=set(cls.__annotations__):
            raise ValueError("Invalid release fields")
        commands=value["commands"]
        if not isinstance(commands,list) or any(not isinstance(c,str) or not 0<len(c)<=500 for c in commands):
            raise ValueError("Invalid command scope")
        a=cls(**{**value,"commands":tuple(commands)})
        if (not positive(a.owner) or not positive(a.bot) or a.owner==a.bot
            or not re.fullmatch(r"[A-Za-z0-9_]{2,29}[Bb][Oo][Tt]",a.bot_username)
            or not re.fullmatch(r"[0-9a-f]{40}",revision) or a.revision!=revision
            or not host or a.host!=host or type(a.start)!=int or type(a.end)!=int
            or not a.start<=clock()<a.end or a.profile not in ("bounded","daily")
            or (a.profile=="bounded" and (len(set(commands))!=3 or len(commands)!=3 or a.end-a.start>3600))
            or (a.profile=="daily" and commands)):
            raise ValueError("Invalid release scope")
        if a.profile=="bounded":
            # Exact ordered allowlist: a Delhi query, silent one-off and at-start one-off.
            if not re.fullmatch(r"(?:Delhi tithi on|What was the tithi in Delhi on) [0-9]{4}-[0-9]{2}-[0-9]{2}[?]?",commands[0],re.I):
                raise ValueError("Expected one read-only Delhi question")
            times=[]
            for command,suffix in zip(commands[1:],("", "; at start")):
                match=re.fullmatch(r"Schedule ([^;\n]{1,80}) on (\d{4}-\d{2}-\d{2}) at (\d{2}:\d{2})"+suffix,command)
                if not match:
                    raise ValueError("Expected an approved civil one-off")
                dt=datetime.fromisoformat(match[2]+"T"+match[3]).replace(tzinfo=ZoneInfo("Asia/Kolkata"))
                if not a.start<dt.timestamp()<a.end:
                    raise ValueError("Appointment outside release window")
                times.append(dt)
            if times[0]==times[1]:
                raise ValueError("Conflicting appointment times")
        return a


@contextmanager
def operation_diagnostic(method,*,report_success=True):
    if method not in {"getMe","getUpdates","sendMessage","editMessageText","answerCallbackQuery","reminder"}:
        raise ValueError("Unreviewed diagnostic operation")
    start=time.monotonic_ns()
    outcome="interrupted"
    try:
        yield
        outcome="none"
    except Exception as exc:
        outcome=safe_exception_class(exc)
        raise
    finally:
        if report_success or outcome!="none":
            try:
                print(f"operation={method} elapsed_ms={(time.monotonic_ns()-start)//1_000_000} exception={outcome}",
                      file=sys.stderr,flush=True)
            except (OSError,ValueError):
                pass


class ExpiredCallback(Exception):
    """Telegram definitively rejected the callback notification."""


def telegram_answered(error):
    """True when Telegram refused, which shows that it can be reached."""
    return isinstance(error,ExpiredCallback) or (isinstance(error,httpx.HTTPStatusError)
        and error.response.status_code<500 and error.response.status_code!=429)


class DailyTelegram:
    def __init__(self,client,token,approval,gate,stopped,api_base=TELEGRAM_API):
        if not re.fullmatch(str(approval.bot)+r":[A-Za-z0-9_-]{20,}",token):
            raise ValueError("Bot token identity mismatch")
        self.client,self.approval=client,approval
        self.base=api_base+"/bot"+token+"/"
        self.gate,self.stopped=gate,stopped
        self.callback_id=None
        self.pressed=False              # whether the current button press has its answer
        self.verified=False
        self.consumed=set()
        self.lost,self.lost_at=0,0          # messages in a row without a known outcome, and when the last one was
        self.meanwhile,self.reading=None,None       # what the main thread does while a look at Telegram waits; the thread of that look

    def _call(self,method,body,*,operation=None):
        # Repeat only read operations at the same durable cursor. Never re-reserve
        # or replay a Telegram write, an n8n submission, or a database operation.
        delays = (0, 0.5, 1, 2) if self.approval.profile=="daily" and method in ("getMe","getUpdates") else (0,)
        for n, delay in enumerate(delays):
            deadline=time.monotonic()+delay
            while not self.stopped() and deadline>time.monotonic():
                if self.meanwhile:
                    self.meanwhile()
                time.sleep(min(0.2,max(0,deadline-time.monotonic())))
            if self.stopped():
                raise NotSent("Transport stopped")
            if n and body.get("limit",1)>1:
                body=dict(body,offset=0)        # the laptop may have slept in between: a repeated look confirms nothing
            try:
                with operation_diagnostic(operation or method,report_success=method!="getUpdates" or n>0):
                    return self._beside(method,body) if self.meanwhile and len(delays)>1 else self._request(method,body)
            except (httpx.ReadTimeout,httpx.ConnectTimeout,httpx.ReadError,httpx.RemoteProtocolError):
                if n+1==len(delays):
                    raise

    def _beside(self,method,body):
        """A look at Telegram in its own thread, which touches neither the database nor the journal. The main thread serves the app."""
        if self.reading is None:
            self.reading=ThreadPoolExecutor(max_workers=1,thread_name_prefix="telegram")
        job=self.reading.submit(self._request,method,body)
        while not job.done():
            self.meanwhile()
            wait((job,),0.1)
        return job.result()

    def _request(self,method,body):
        if self.stopped() or method not in ("getMe","getUpdates","sendMessage","editMessageText","answerCallbackQuery"):
            raise NotSent("Transport stopped")
        if method!="getMe" and not self.verified:
            raise NotSent("Bot identity unverified")
        reply=self.client.post(self.base+method,json=body,timeout=6 if method=="getUpdates" else 4)
        if method=="answerCallbackQuery" and reply.status_code==400:
            error=reply.json()
            if (error.get("ok") is False and error.get("error_code")==400 and
                error.get("description")=="Bad Request: query is too old and response timeout expired or query ID is invalid"):
                raise ExpiredCallback()
        reply.raise_for_status()
        result=reply.json()
        if result.get("ok") is not True:
            raise ValueError("Missing positive Telegram acknowledgement")
        return result

    def verify(self):
        self.verified=False
        me=self._call("getMe",{})["result"]
        if not identity(me,self.approval.bot,True) or me.get("username")!=self.approval.bot_username:
            raise ValueError("Dedicated bot identity mismatch")
        self.verified=True

    def poll(self,offset,*,limit=1):
        return self._call("getUpdates",dict(offset=offset,limit=limit,timeout=1,
                          allowed_updates=["message","callback_query"]))["result"]

    def outbound(self,method,body,kind):
        if self.stopped() or not self.verified:
            raise NotSent("Transport unavailable")
        if method=="answerCallbackQuery":
            if not self.callback_id or body.get("callback_query_id")!=self.callback_id:
                raise ValueError("Callback origin mismatch")
            self.pressed=True
        elif method not in ("sendMessage","editMessageText") or body.get("chat_id")!=self.approval.owner:
            raise ValueError("Destination mismatch")
        try:
            self.gate(kind)
        except NotSent:
            raise
        except Exception as error:
            raise NotSent("The database or the journal refused the send") from error
        try:
            reply=self._call(method,body,operation="reminder" if kind=="reminder" else None)
            if method=="sendMessage" and body.get("reply_markup") and reply["result"].get("reply_markup")!=body["reply_markup"]:
                raise ValueError("Unexpected preview controls")
        except Exception as error:
            if not telegram_answered(error):
                self.lost,self.lost_at=self.lost+1,time.monotonic()
            raise
        self.lost=0
        return reply

    def __call__(self,method,body):
        return self.outbound(method,body,method)

    def reminder(self,method,body):
        if method!="sendMessage":
            raise ValueError("Invalid reminder operation")
        return self.outbound(method,body,"reminder")


def model_failure(exc,operation="intent_model"):
    try:
        print("operation="+operation+" exception="+safe_exception_class(exc),file=sys.stderr,flush=True)
    except (OSError,ValueError):
        pass


class Interpretation:
    def __init__(self,provider,reserve,meter=None):
        self.provider,self.reserve,self.meter=provider,reserve,meter
        self.pool=ThreadPoolExecutor(max_workers=1,thread_name_prefix="intent")
        self.future=None
        self.reservation=None
        self.disabled=False

    def offer(self,text,context):
        if self.disabled or self.future and not self.future.done():
            return None
        try:
            self.reservation=self.reserve()
        except Exception as exc:
            model_failure(exc,"model_budget")
            self.disabled=True
            return None
        if not self.reservation:
            return None
        infer=self.provider.infer_metered if self.meter else self.provider.infer
        self.future=self.pool.submit(infer,text,context)
        return self.future

    def record_usage(self,job):
        if not self.meter or job is not self.future or not job or not job.done() or not self.reservation:
            return
        reservation,self.reservation=self.reservation,None
        try:
            if job.cancelled() or job.exception() is not None:
                return  # Retain the durable reservation when usage is unknown.
            if not self.meter(reservation,job.result()):
                raise RuntimeError("Model usage could not be settled")
        except Exception as exc:
            model_failure(exc,"model_budget")
            self.disabled=True

    def close(self):
        self.pool.shutdown(wait=False,cancel_futures=True)
        self.provider.client.close()


LONGEST = 400                   # characters of a sentence. Commands such as /topics can be longer.
READ_ONLY_COMMANDS = frozenset(("/help","/date","/status","/yesterday","/today","/tomorrow","/week","/upcoming","/rules","/rule","/panchang",
                                "/details","/observance","/settings","/tithi","/arogya","/bills","/chintan"))
OBSERVANCE_REPLY = ("I can’t schedule a festival by name, because traditions differ on the date. Give the date yourself, "
                    "or name a Tithi, for example Schedule Puja every Shukla Ekadashi at 6 AM.")
NO_LUNAR_DATES = ("I have no checked dates for that lunar schedule, so nothing was saved. Try the other month naming "
                  "(Purnimanta or Amanta), ordinary months, or one Paksha.")
RESTART = "Nothing was drafted. Send one complete request to start again."


TELEGRAM_TEXT_LIMIT = 4096
TOO_MANY_OVERLAPS = ("This would overlap your other schedules on more than 50 dates. Nothing was saved. "
                     "Choose another time, or an end date, for example: until 31 January.")


def _units(text):
    return len(text.encode("utf-16-le"))//2


def fit_rule_page(header, entries, footer, limit=TELEGRAM_TEXT_LIMIT):
    """Render a /rules page within Telegram's text limit. Only Gregorian cadences, whose complete text stays
    available through /rule <id>, may be shortened with an ellipsis; the label, the pointer and every other field
    are always kept. Returns None if the page cannot fit."""
    def render(width):
        rows=[]
        for prefix,cadence,label,rest in entries:
            if width is not None and _units(cadence)>width:
                if "/rule " not in label:
                    return None  # only rules with a /rule detail view may be shortened
                cadence=cadence[:max(width-1,8)].rstrip(" ,")+"…"
            rows.append(f"{prefix}{cadence}{label}{rest}")
        return "\n".join([*header,*rows,*footer])
    text=render(None)
    if _units(text)<=limit:
        return text
    longest=max((_units(cadence) for _,cadence,_,_ in entries),default=0)
    for width in range(longest-1,7,-1):
        text=render(width)
        if text is None:
            return None
        if _units(text)<=limit:
            return text
    return None


def lunar_repeat(frequency,tithi,month=None,*,paksha=None):
    """"Every month on Shukla Ekadashi" or "Every year on Kartika Shukla Ekadashi". `tithi` is 1 to 15."""
    from dincharya.historical_intent import label
    name=label(tithi).split(" ",1)[1] if paksha=="both" else label(tithi+(15 if paksha=="krishna" else 0))
    if paksha=="both":
        name="Purnima and Amavasya" if tithi==15 else f"{name} in both Pakshas"
    return ("Every year on "+(f"{month.title()} " if month else "") if frequency=="annual" else "Every month on ")+name


def lunar_policy(convention,kind,repeated):
    """The calendar choices in one line."""
    months={"ordinary":"ordinary months only","adhika":"Adhika months only","both":"ordinary and Adhika months"}.get(kind,kind)
    twice={"review":"is left out","first":"uses the first day","last":"uses the second day"}.get(repeated,repeated)
    return f"{convention.title()} month names, {months}. A Tithi that falls on two days {twice}."


def described(description):
    """(repeat, policy) in words from the calendar's own summary of a lunar rule (migration 0012)."""
    try:
        frequency,convention,month,ordinal,kind,repeated,_=description.split(" · ")
        ordinal=int(ordinal.removeprefix("Tithi ordinal "))
        return (lunar_repeat(frequency,(ordinal-1)%15+1,None if month=="any admitted month" else month,
                             paksha="shukla" if ordinal<=15 else "krishna"),
                lunar_policy(convention,kind,repeated.removeprefix("repeat ")))
    except (ValueError,AttributeError):
        return "Lunar schedule",str(description)


class LiveReview(AnswerButtons,PersonalReview):
    lunar_continuity=False      # set by configure_lunar_continuity when e0039_01 is installed
    lunar_notice_after=0
    daily_notices=False         # set by configure_daily_notices when e0040_00 is installed
    chintan=None                # configured in daily mode from e0044_00
    vittiya=None
    arogya=None                 # set by configure_arogya when e0042_00 is installed
    reliable=False              # set by reliability.configure when e0041_00 is installed
    trouble_after=0
    daily_notice_after=0
    daily_notice_retry,daily_notice_text={},None    # when a failed message is tried again; the prepared morning text
    host_status=None            # the file of the host script and the end of the approval, set by run()
    approval_end=None
    draft=None                  # the newest preview, see conversation.Draft
    offer=None                  # (proposal, button data that declines it) when a page of overlaps replaced its preview

    def __init__(self,conn,key,approval,transport,lookup,anniversary=None):
        # Connections already hold both ownership locks. Both channels use the same receipt path.
        Review.__init__(self,conn,key,approval.owner,approval.bot,transport)
        self.lookup=lookup
        self.anniversary=anniversary
        self.context=None
        self.pending_intent=None
        self.pending_lunar_natural=None
        self.rule_actions={}
        self.rule_edit=None
        self.choices=ui.Choices()   # the open question with answer buttons
        self.study=None             # attached by configure_study when the learning schema is installed
        self.daily=approval.profile=="daily"

    def calendar_request(self, *args):
        from dincharya.lunar_intent import Clarify
        try:
            return self.lookup(*args)
        except (RuntimeError,TimeoutError) as exc:
            model_failure(exc,"calendar")
            raise Clarify("I can’t calculate the calendar right now. Please try again in a minute.") from None

    def model_context(self,now):
        return self.context[1] if self.context and self.context[0]>now.timestamp() else None

    def model_candidate(self,update,now):
        from dincharya.plain_text import Unreadable
        try:
            return self.candidate(update,now)
        except Unreadable:
            return None     # message() answers it

    def candidate(self,update,now):
        from dincharya.beta_preview import preview
        from dincharya.daily_queries import read_command
        from dincharya.feedback_intent import (CALENDAR_CHANGE, INCOMPLETE_LUNAR, OBSERVANCE_WINDOWS, civil_relative, lunar_followup,
                                               panchang_question, pending_clock, reviewed_observance)
        from dincharya.lunar_intent import Clarify
        from dincharya.recurring_intent import DefinitiveClarify

        msg=update.get("message") or {}
        text=msg.get("text")
        if not self.daily or not isinstance(text,str) or not 1<=len(text)<=1000 or "\n" in text:
            return None
        text=text.strip()
        if getattr(self,"study",None) is not None and self.study.claims(text,now):
            return None
        if self.vittiya is not None and self.vittiya.claims(text,now):
            return None
        if self.arogya is not None and self.arogya.claims(text,now):
            return None
        from dincharya.daily_choices import NAMED
        from dincharya.find_schedule import action as wish
        if self.short_reply(text,now) or NAMED.fullmatch(text) or wish(text)[0]:
            return None     # a reply to the open question or the newest preview, or a schedule by name
        from dincharya import intents
        if intents.understand(text,now,getattr(self,"gregorian_recurrence",False)) is not None:
            return None     # read, asked about or refused here
        if getattr(self,"gregorian_recurrence",False):
            from dincharya.gregorian_intent import gregorian_request
            if gregorian_request(text):
                return None
        if (not text or text.startswith("/") or text.casefold().startswith("replace with ")
                or OBSERVANCE_WINDOWS.search(text) or re.search(r";\s*point\s*$",text,re.I)):
            return None
        context=self.model_context(now)
        from dincharya.lunar_natural import parse as parse_lunar
        if self.pending_lunar_natural and self.pending_lunar_natural[0]>now.timestamp():
            return None
        if self.pending_intent and self.pending_intent[0]>now.timestamp():
            return None  # an open clock question is answered or rejected deterministically, never model-merged
        try:
            if parse_lunar(text) is not None:
                return None
        except ValueError:
            return None
        if context and pending_clock(self.pending_intent,text,now):
            return None
        from dincharya.local_intent import recognize
        local = recognize(text, now, allow_duration=True)
        if local.disposition in ("resolved", "clarify"):
            return None
        if (read_command(text) or reviewed_observance(text) or INCOMPLETE_LUNAR.fullmatch(text)
                or lunar_followup(text,context)):
            return None
        try:
            normalized=civil_relative(text,now)
        except Clarify:
            return None
        try:
            preview({**update,"message":{**msg,"text":normalized}},self.owner,now)
            return None
        except DefinitiveClarify:
            return None
        except ValueError:
            pass
        try:
            if not CALENDAR_CHANGE.match(text) and panchang_question(text,now,context) is not None:
                return None
        except Clarify:
            return None
        return text,context

    def model_result(self,update,job,now):
        from dincharya.feedback_intent import OBSERVANCE_WINDOWS
        from dincharya.intent_model import ModelUsage, as_request
        from dincharya.lunar_intent import LUNAR
        if now.timestamp()-update["message"]["date"]>60:
            return
        choices=getattr(self,"choices",None)
        if choices is not None:
            choices.close()
        interpreted=None
        if job and job.done():
            try:
                result=job.result()
                choice=result.intent if isinstance(result,ModelUsage) else result
                original=update["message"]["text"]
                from dincharya.local_intent import identify_action, recognize
                from dincharya.recurring_intent import names_singular_weekday
                action = identify_action(original)
                local = recognize(original, now, allow_duration=True)
                if (choice and not (action and (not action.affirmative or local.disposition != "unresolved"))
                        and not (choice.kind == "civil_weekly" and names_singular_weekday(original))
                        and not OBSERVANCE_WINDOWS.search(original)
                        and not (LUNAR.search(original) and choice.kind.startswith("civil_"))):
                    interpreted=as_request(choice,self.model_context(now))
            except Exception as exc:
                model_failure(exc)
        if interpreted is None:
            self.reply(update["update_id"],"I didn’t understand that. Please give the activity, date and time, or see /help.")
            return
        msg={**update["message"],"text":interpreted}
        value,sig=envelope(self.key,dict(operation="daily_review",recipient=self.owner,bot_id=self.bot,
                           update={**update,"message":msg}),update["update_id"],now.timestamp)
        self.handle(value,sig,now)

    def complete_civil_recurrence(self,text,now,calendar_title):
        """A replacement that parses as a complete civil (Gregorian) recurrence is not a lunar follow-up."""
        from dincharya.feedback_intent import civil_relative
        from dincharya.gregorian_intent import gregorian_request
        from dincharya.lunar_intent import Clarify
        from dincharya.recurring_intent import parse_recurring
        if getattr(self,"gregorian_recurrence",False) and gregorian_request(text):
            return True
        local=now.astimezone(ZoneInfo("Asia/Kolkata"))
        try:
            parse_recurring(civil_relative(text,now),local.date(),local,civil_only=True,allow_calendar_title=calendar_title)
        except (Clarify,ValueError):
            return False
        return True

    def message(self,u,m,now):
        """Answer one message. A failure while only reading its words becomes a reply, so that the bot goes on."""
        from dincharya.plain_text import UNREADABLE, Unreadable
        try:
            return self.read_message(u,m,now)
        except Unreadable:
            return self.reply(u["update_id"],UNREADABLE)

    def read_message(self,u,m,now):
        from dincharya.daily_queries import EXAMPLES, agenda, health_lines, read_command
        from dincharya.feedback_intent import (CALENDAR_CHANGE, HISTORICAL_START, INCOMPLETE_LUNAR, IST, LUNAR_FOLLOW,
                                               MEDIA, civil_relative, lunar_followup, panchang_question, parse_followup,
                                               pending_clock, reviewed_observance)
        from dincharya.lunar_intent import Clarify
        from dincharya.local_intent import recognize, schedule_command
        from dincharya.recurring_intent import calendar_word_in_civil_title
        from uuid import UUID
        request=u["update_id"]

        def reply(text):
            return self.reply(request,text)

        def answered(text,about=None):
            return self.answer(request,text,about)

        text=m.get("text")
        if not isinstance(text,str):
            for field,name in MEDIA.items():
                if field in m:
                    return reply(f"I can’t process {name}. Please send the request as text.")
            return super().message(u,m,now)
        if len(text)>1000 or "\n" in text:
            return reply("Send one short text request.")
        text=re.sub(r"[^\S\n]{2,}"," ",text.strip())
        if len(text)>LONGEST and not text.startswith("/"):
            return reply(f"That message is too long. Send one request of at most {LONGEST} characters.")
        if self.chintan is not None and text.partition(" ")[0].casefold()=="/chintan":
            return self.chintan.message(request,text,now)
        choices=getattr(self,"choices",None)
        if choices is not None and self.daily:
            asked=choices.question if choices.waits(text,now.timestamp(),1000) else None
            answer=self.typed_answer(text,now)
            if answer is ui.UNCLEAR:
                return reply(answer)                    # the question stays open
            if answer is None and asked and self.no_answer(text,now):
                return reply(f"{asked}\nI am still waiting for this answer. To stop, send never mind.")
            if answer is not None or not (text.split(maxsplit=1)[:1] and text.split(maxsplit=1)[0].casefold() in READ_ONLY_COMMANDS
                                          or read_command(text) or intents.festival_question(text,now.astimezone(IST))
                                          or self.vittiya is not None and self.vittiya.beside(text,now)
                                          or self.arogya is not None and self.arogya.beside(text,now)):
                choices.close()
            if answer is not None:
                return self.act(request,answer,m,now)
        if self.vittiya is not None:
            bill=self.vittiya.message(request,text,m,now)
            if bill is not None:
                return bill
        if self.arogya is not None:
            routine=self.arogya.message(request,text,m,now)
            if routine is not None:
                return routine
        if getattr(self,"study",None) is not None and self.daily:
            studied=self.study.message(u,m,text,now)
            if studied is not None:
                return studied
        waiting = any(p and p[0]>now.timestamp() for p in (getattr(self,"pending_intent",None),getattr(self,"pending_lunar_natural",None)))
        if getattr(self,"daily",True) and not (waiting and not text.startswith("/")):
            if self.daily and not text.startswith("/"):
                if choices is not None and (item:=choices.item(text,now.timestamp())):
                    return self.act(request,item,m,now)     # the open list comes before the preview of one of its items
                changed=self.change_preview(u,m,text,now)
                if changed is None:
                    changed=self.several_requests(u,m,text,now)
                if changed is None:
                    changed=self.saved_schedule(request,m,text,now)
                if changed is not None:
                    return changed
            begin="Replace with " if text.casefold().startswith("replace with ") else ""
            meant=intents.understand(text[len(begin):].strip(),now,getattr(self,"gregorian_recurrence",False))
            if meant is not None and meant.reply:
                if meant.options or meant.templates:
                    options=[(name,begin+answer) for name,answer in meant.options]
                    width=3 if all(len(name)<=8 for name,_ in options) else 1
                    return self.ask(request,meant.reply,ui.rows_of(options,width),now,[(begin+first,last) for first,last in meant.templates])
                return (answered if meant.answer else reply)(meant.reply)
            if meant is not None and not (begin and meant.text.startswith("/")):
                text,u=begin+meant.text,{**u,"preview_note":meant.note,"only_sun":meant.only_sun}
                m={**m,"text":text}                      # a later "make it 8" changes what was understood
        calendar_title = False
        if getattr(self, "daily", True):
            try:
                body = text[len("replace with "):] if text.casefold().startswith("replace with ") else text
                calendar_title = calendar_word_in_civil_title(civil_relative(schedule_command(body), now))
            except Clarify:
                pass  # The local parser handles clarification after the context checks.
        remembered_context = self.model_context(now)
        legacy_followup = not calendar_title and remembered_context and lunar_followup(text,remembered_context)
        if getattr(self,"daily",True):
            from dincharya.local_intent import identify_action
            if text.casefold()=="/abort":
                # Unfinished conversation only. Saved schedules, approvals, reminders, replay records and any
                # confirmation preview already shown are database-owned and are not touched here.
                self.pending_lunar_natural=None
                self.pending_intent=None
                self.rule_edit=None
                self.context=None
                return reply("Cancelled the unfinished request. Nothing was changed or drafted. "
                             "Saved schedules and any preview already shown are unchanged.")
            if getattr(self,"rule_edit",None) and not text.casefold().startswith("replace with "):
                self.rule_edit=None
            first=text.split(maxsplit=1)[0].casefold() if text.startswith("/") else None
            if first is not None and first not in READ_ONLY_COMMANDS:
                self.pending_lunar_natural=None
                self.pending_intent=None
            if legacy_followup:
                self.pending_lunar_natural=None
            pending_intent=getattr(self,"pending_intent",None)
            pending_clock_question=pending_intent and pending_intent[0]>now.timestamp()
            if (pending_clock_question and not text.startswith("/")
                    and not (remembered_context and pending_clock(pending_intent,text,now))):
                # Not a valid clock answer: never merged into the stale question.
                self.pending_intent=None
                action=identify_action(text.casefold())
                if not (action and action.affirmative):
                    try:
                        read=read_command(text) or panchang_question(text,now,remembered_context)
                    except Clarify as exc:
                        return reply(str(exc))
                    if not read:
                        return reply(f"{intents.SCOPE}\n{RESTART}" if text.endswith("?") and intents.out_of_scope(text) else RESTART)
        if calendar_title:
            self.pending_lunar_natural = None
        if not text.startswith("/") and getattr(self,"daily",True) and not (legacy_followup or calendar_title):
            from dincharya.conversation import answers
            from dincharya.lunar_natural import NotAnAnswer, expected_field, parse as parse_lunar
            pending = self.pending_lunar_natural
            if pending and pending[0]<=now.timestamp():
                self.pending_lunar_natural=None
                pending=None
            if pending and getattr(self,"study",None) is not None and expected_field(pending[1])=="title":
                # Any words could be a title, so a complete learning request is recognised first.
                self.pending_lunar_natural=None
                studied=self.study.message(u,m,text,now)
                if studied is not None:
                    return studied
                self.pending_lunar_natural=pending
            if pending and expected_field(pending[1])=="clock":
                said=answers(text,now.astimezone(IST))[1]
                text=said[0][0] if len(said)==1 and said[0][1][:2].isdigit() else text      # "subah 6 baje" is 6 AM
            try:
                existing_read = (read_command(text) or panchang_question(text,now,remembered_context)) if pending else None
                try:
                    parsed = None if existing_read else parse_lunar(text,pending[1] if pending else None)
                except NotAnAnswer as exc:
                    self.pending_lunar_natural=None
                    if not exc.fresh:
                        hour=re.fullmatch(r"(?:at )?(\d{1,2})",text,re.I)
                        if hour and 1<=int(hour[1])<=12 and expected_field(pending[1])=="clock":
                            self.pending_lunar_natural=pending
                            return self.ask(request,"Morning or evening?",[[(f"{int(hour[1])} {half}",("lunar",pending[1],f"{int(hour[1])} {half}"))
                                                                          for half in ("AM","PM")]],now)
                        return reply(f"{intents.SCOPE}\n{RESTART}" if text.endswith("?") and intents.out_of_scope(text) else RESTART)
                    parsed = parse_lunar(text)  # fresh request: no field is inherited from the stale question
            except ValueError as exc:
                self.pending_lunar_natural=None
                baje=re.compile(r"(\d{1,2}(?::\d{2})?\s*(?:baje|बजे))",re.I)
                if str(exc).startswith("Is the time in the morning") and baje.search(text):
                    said=[(name,baje.sub(word+r" \1",text,count=1)) for name,word in (("Morning","subah"),("Evening","shaam"))]
                    return self.ask(request,str(exc),[[(name,("lunar",pending[1],answer) if pending else answer) for name,answer in said]],now)
                return reply(f"{exc} {RESTART}" if pending else str(exc))
            if parsed is not None:
                return self.natural_lunar_preview(request,parsed,now)
        if not calendar_title and reviewed_observance(text):
            return reply(OBSERVANCE_REPLY)
        if not getattr(self,"daily",True):
            return super().message(u,m,now)
        if text.split(maxsplit=1)[:1] == ["/settings"]:
            from dincharya.preference_review import settings_message
            return settings_message(self,request,text,now)
        by_name=self.named_schedule(request,text,now)
        if by_name is not None:
            return by_name
        point = re.search(r";\s*point\s*$",text,re.I)
        if point and re.match(r"(?:replace with )?(?:please )?(?:schedule|book|create|add)\s",text,re.I):
            text = text[:point.start()]
            if re.search(r"\b(?:from .+ to|for \d+|for one|lasting|duration)\b",text,re.I):
                return reply("Choose either point (no length) or a length, not both.")
            u={**u,"explicit_point":True}
        u={**u,"explicit_offsets": ";" in text or bool(re.search(r"don.t remind me",text,re.I))}
        day=now.astimezone(IST).date()
        if getattr(self,"gregorian_recurrence",False):
            from dincharya.gregorian_intent import gregorian_request
            if gregorian_request(text):
                return Review.message(self,{**u,"message":{**m,"text":text}},{**m,"text":text},now)
            if text.split(maxsplit=1)[0:1] in (["/skip-occurrence"],["/move-occurrence"]):
                return self.gregorian_occurrence_preview(request,text)
        # Existing structured follow-ups and rule replacement retain priority.
        local = None
        if not text.startswith("/") and not text.casefold().startswith("replace with "):
            remembered = self.model_context(now)
            # A historical anniversary request is validated by its own branch below (Delhi-only event,
            # strict anniversary grammar). The civil recognizer would misread its "in Delhi" as an
            # unsupported location for a civil appointment (PAN-06).
            from dincharya.local_intent import identify_action
            affirmative = identify_action(text)
            anniversary = (HISTORICAL_START.match(text) and LUNAR_FOLLOW.search(text)
                           and affirmative is not None and affirmative.affirmative)
            if not (anniversary or (remembered and (pending_clock(self.pending_intent,text,now)
                                                    or (not calendar_title and lunar_followup(text,remembered))))):
                local = recognize(text, now, allow_duration=True)
        if local and local.disposition == "clarify":
            from dincharya.local_intent import clarification
            return self.clarify(u,text,clarification(local),now)
        if local and local.disposition == "resolved":
            text = local.request
            if calendar_title:
                updated = {**m, "text": text}
                return Review.message(self, {**u, "message": updated}, updated, now)
        text=read_command(text) or text
        lower=text.strip().casefold()
        if lower.split(maxsplit=1)[:1] == ["/lunar-rule"]:
            return self.generic_lunar_preview(request,text)
        if lower == "/help" or lower.startswith("/help "):
            from dincharya.daily_queries import HELD_HELP, HELP_MORE, HINDI_HELP, HINGLISH_HELP, LUNAR_HELP
            from dincharya.preference_review import reply_language
            choice = " ".join(lower.split()[1:])
            if choice == "held":
                return answered(HELD_HELP)
            if re.search(r"lunar|tithi|paksha|purnimanta|amanta|adhika", choice):
                return answered(LUNAR_HELP)
            language = choice or reply_language(self)
            language = {"hindi": "hi", "हिंदी": "hi", "हिन्दी": "hi"}.get(language, language)
            on = []
            if getattr(self, "study", None) is not None and self.study.enabled():
                on += ["study", "cards"] if self.study.cards else ["study"]
            if self.arogya is not None and self.arogya.enabled():
                on += ["arogya", "steps"] if self.arogya.steps_available else ["arogya"]
            if self.chintan is not None:
                on.append("chintan")
            if self.vittiya is not None and self.vittiya.enabled():
                on.append("vittiya")
            if language in HELP_MORE:
                text = HINDI_HELP if language == "hi" else HINGLISH_HELP
                return answered(text + "\n" * bool(on) + "".join("\n" + HELP_MORE[language][name] for name in on))
            from dincharya import arogya as routines, chintan as reflection, vittiya as bills
            from dincharya.adhyayan import gateway as learning
            lines = {"study": learning.HELP, "cards": learning.CARDS_HELP, "arogya": routines.HELP, "steps": routines.STEPS_HELP,
                     "chintan": reflection.HELP, "vittiya": bills.HELP}
            return answered(EXAMPLES + "".join(lines[name] for name in on))
        if lower=="/date":
            return answered(f"{day:%A, %d %B %Y} · IST",f"calendar/day/{day}")
        if lower=="/observance" or lower.startswith("/observance "):
            from dincharya.daily_observance import observance_reply
            return answered(observance_reply(text,day))
        if lower.split(maxsplit=1)[:1]==["/tithi"]:
            from dincharya.lunar_dates import lunar_dates
            return answered(lunar_dates(self.conn,self.owner,self.bot,text,now.astimezone(IST)))
        if lower=="/held":
            router=getattr(self,"conflict_router",None)
            if router is None:
                return reply("There is nothing on hold.")
            # The reply is reserved first, so a repeated delivery of this message cannot send a second question (TD-01).
            ticket,=self.conn.execute("SELECT beta.ui_reply(%s,%s,%s)",(self.owner,self.bot,request)).fetchone()
            if ticket is None:
                return "held"
            review=router.present_held_review()
            if review is None:
                self.emit(ticket,"sendMessage",dict(chat_id=self.owner,text="The question may not have arrived. Send /held again."
                    if getattr(router,"held_unsent",None) is True else "Nothing on hold needs an answer now."))
                return "held"
            self.conn.execute("SELECT beta.ui_finish(%s,%s,%s,true,%s)",(self.owner,self.bot,ticket,router.dismissal_message(review)))
            return "held"
        if lower=="/status":
            pending,uncertain,unsettled=self.conn.execute("SELECT * FROM beta.ui_status(%s,%s)",(self.owner,self.bot)).fetchone()
            conflicts, = self.conn.execute(
                "SELECT beta.ui_projection_conflicts(%s,%s)", (self.owner,self.bot)).fetchone()
            health="\n\n"+health_lines(self.host_status,self.approval_end,now) if self.host_status else ""
            from dincharya.reliability import status_lines
            held=(status_lines(self,now) if self.reliable else
                  f"Reminders that may not have arrived: {uncertain}\nReplies Telegram did not confirm: {unsettled}")
            return answered(f"Reminders waiting to be sent: {pending}\n{held}\nDates on hold because of an overlap: {conflicts}"
                         +("\nOpen /held to answer about them." if conflicts else "")+self.projection_note()+self.daily_notice_note()+health,"settings/status")
        if re.match(r"/(?:day|free|next|clashes|why)(?:\s|$)",lower):
            return answered(self.calendar_answer(text,now),self.calendar_screen(text))
        if lower=="/yesterday":
            from dincharya.daily_queries import yesterday
            if self.conn.execute("SELECT to_regprocedure('beta.yesterday(bigint,bigint)') IS NOT NULL").fetchone() != (True,):
                return reply("Yesterday’s schedule is unavailable on this version.")
            rows=self.conn.execute("SELECT * FROM beta.yesterday(%s,%s)",(self.owner,self.bot)).fetchall()
            return answered(yesterday(rows, now),f"calendar/day/{day-timedelta(days=1)}")
        if lower in ("/today","/tomorrow","/upcoming"):
            first=day+timedelta(days=lower=="/tomorrow")
            if lower=="/upcoming":
                rows,more=self.week_rows(first)
                return answered(agenda(rows,now,lower,more),f"calendar/week/{day}")
            rows=self.conn.execute(
                "SELECT * FROM beta.ui_agenda_v2(%s,%s,%s,%s,%s)",
                (self.owner,self.bot,first,first,lower=="/today")).fetchall()
            note=self.study.agenda_note(now) if getattr(self,"study",None) is not None and lower=="/today" else ""
            return answered(agenda(rows,now,lower)+note,f"calendar/day/{first}")
        if lower=="/details":
            return reply("Put /details before a Panchang question, for example: /details What was the tithi on 15 August 1947?")
        detail=re.fullmatch(r"/rule ([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})",lower)
        if detail:
            summary=self.labelled_gregorian_summary(UUID(detail[1])) if getattr(self,"gregorian_recurrence",False) else ""
            return answered(f"{summary}\nID: {detail[1]}\nSkip or move one date: /skip-occurrence or /move-occurrence" if summary else
                            "No active schedule with that ID has more details. Open /rules.",f"schedule/{detail[1]}" if summary else "calendar/schedules")
        listed=(re.fullmatch(r"/rules()(?:\s+([1-9]|1[0-7]))?",lower)
                or re.fullmatch(r"/rules\s+(.{1,80}?)(?:\s+([1-9]|1[0-7]))?",lower))
        if listed and listed[1]!="paused":
            return self.rules_command(request,listed[1],int(listed[2] or 1),now)
        paused=re.fullmatch(r"(?:/paused|/rules\s+paused)(?:\s+([1-9]|1[0-7]))?",lower)
        if paused and getattr(self,"conflict_router",None) is None:
            return answered("You have no paused schedules.","calendar/schedules")
        if paused:
            return self.paused_rule_page(request,int(paused[1] or 1),now)
        edit=getattr(self,"rule_edit",None)
        if lower.startswith("replace with "):
            self.rule_edit=None
            if not edit or edit[0]<=now.timestamp():
                return reply("Open /rules and choose Modify again before sending a replacement.")
            text=text[len("replace with "):]
            try:
                replacement_title = calendar_word_in_civil_title(civil_relative(schedule_command(text), now))
            except Clarify:
                replacement_title = False
            if not replacement_title and reviewed_observance(text):
                return reply(OBSERVANCE_REPLY)
            if LUNAR_FOLLOW.search(text) and not self.complete_civil_recurrence(text, now, replacement_title):
                return reply("To switch to a lunar schedule, cancel the old one in /rules, then send the lunar one.")
            replacing={**u,"change_target":edit[1],"change_revision":edit[2]}
            try:
                if not text.casefold().startswith("schedule "):
                    raise Clarify("Send the new version in full, for example: Replace with Schedule Yoga every day at 7 AM.")
                if getattr(self,"gregorian_recurrence",False) and gregorian_request(text):
                    normalized = text
                else:
                    replacement = recognize(text, now, allow_duration=True)
                    if replacement.disposition == "clarify":
                        from dincharya.local_intent import clarification
                        return self.clarify(replacing,text,clarification(replacement),now)
                    normalized = replacement.request or civil_relative(text,now)
            except Clarify as exc:
                return self.clarify(replacing,text,str(exc),now)
            updated={**m,"text":normalized}
            return Review.message(self,{**replacing,"message":updated},updated,now)
        if lower.startswith("/modify "):
            parts=text.split(maxsplit=2)
            try:
                key=UUID(parts[1])
            except (ValueError,IndexError):
                return reply("Open /rules and choose Modify under the schedule.")
            if self.conn.execute("SELECT beta.ui_is_lunar(%s,%s,%s)",(self.owner,self.bot,key)).fetchone()==(True,):
                return reply("A lunar schedule can’t be changed. Cancel it in /rules, then send the new one.")
            if len(parts)==3:
                try:
                    normalized=civil_relative(parts[2],now)
                except Clarify as exc:
                    return reply(str(exc))
                updated={**m,"text":f"{parts[0]} {parts[1]} {normalized}"}
                return super().message({**u,"message":updated},updated,now)

        # Structured context stays only in this single owner's process and expires after 15 minutes.
        if self.context and self.context[0]<=now.timestamp():
            self.context=None
        if self.pending_intent and self.pending_intent[0]<=now.timestamp():
            self.pending_intent=None
        remembered=self.context[1] if self.context else None
        try:
            period=pending_clock(self.pending_intent,lower,now) if remembered else None
            if remembered and period:
                self.pending_intent=None
                text=f"Remind me {period} at {re.sub(r'^at ', '', lower)}"
            incomplete=INCOMPLETE_LUNAR.fullmatch(lower)
            if incomplete and remembered and remembered.get("basis"):
                self.pending_intent=(now.timestamp()+900,("clock",incomplete[1]))
                return self.ask(request,"What time should it start? Choose one, or type a time such as at 5:30 PM.",
                    ui.rows_of([(at,("clock",incomplete[1],at,day.year)) for at in ("6 AM","7 AM","9 AM","5 PM","7 PM","9 PM")],3),now)
            history_prefix=HISTORICAL_START.match(lower)
            if history_prefix and LUNAR_FOLLOW.search(text) and "every month" in lower:
                return reply("To repeat a Tithi every month, first ask for that date’s Tithi, then say Remind me on this tithi every month at 7 AM.")
            if history_prefix and LUNAR_FOLLOW.search(text):
                from dincharya.historical_intent import anniversary_text
                from dincharya.preference_review import load_preferences
                snapshot=load_preferences(self,request)
                settings=snapshot.settings
                text,*clauses = text.split(";")
                selections = {}
                retained = []
                for clause in clauses:
                    choice = clause.strip().casefold()
                    field = ("birth_basis" if choice in ("instant","sunrise") else
                             "intercalation" if choice in ("ordinary","adhika") else None)
                    if field is None:
                        retained.append(clause)
                    elif field in selections:
                        raise Clarify("Give each lunar choice only once.")
                    else:
                        selections[field] = choice
                text = ";".join([text,*retained])
                one_year=re.search(r"\b(this|next) year\b",text,re.I)
                event,clock,mode,convention,repeat,offsets,title,_=anniversary_text(
                    re.sub(r"\b(?:this|next) year\b","every year",text,count=1,flags=re.I) if one_year else text,
                    defaults=settings)
                if mode!="automatic":
                    raise Clarify("Say this year or every year.")
                if event.instant()>=now:
                    raise Clarify("Give the date and time of a past event in Delhi.")
                basis_choice=selections.get("birth_basis",settings.get("birth_basis")) or "instant"
                query = (f"{event.day.isoformat()} at {event.clock.isoformat()} Delhi" if basis_choice=="instant"
                         else f"{event.day.isoformat()} Delhi")
                result=self.calendar_request(query,False)
                basis=result["context"]["basis"].get(convention) if result.get("context") else None
                if not basis or basis.get("birth_basis")!=basis_choice:
                    raise Clarify("The Tithi or lunar month of that event is uncertain, so nothing was scheduled.")
                month_kind=selections.get("intercalation",settings.get("intercalation"))
                if month_kind and month_kind!=basis["intercalation"]:
                    raise Clarify("The lunar month of that event does not match your choice of ordinary or Adhika.")
                return self.lunar_preview({**u,"preference_snapshot":snapshot},dict(title=title,annual=not one_year,clock=clock,offsets=offsets,
                    rule={**basis,"repeated":repeat},year=day.year+bool(one_year and one_year[1].lower()=="next")),now)
            if lunar_followup(text,remembered) or period:
                from dincharya.preference_review import load_preferences
                snapshot=load_preferences(self,request)
                return self.lunar_preview({**u,"preference_snapshot":snapshot},
                    parse_followup(text,remembered,now,defaults=snapshot.settings),now)
            if not CALENDAR_CHANGE.match(text):
                q=panchang_question(text,now,remembered)
                if q is not None:
                    self.context=None
                    self.pending_intent=None
                    result=self.calendar_request(q,text.startswith("/details "))
                    about=(asked:=re.search(r"\d{4}-\d\d-\d\d",q)) and f"calendar/day/{asked[0]}"
                    if isinstance(result,str):
                        return answered(result,about)
                    said="\n".join(result["text"].split("\n")[:2]) if u.get("only_sun") else result["text"]      # the date and the sun times
                    answer=answered(u.get("preview_note","")+said,about)
                    if result.get("context"):
                        self.context=(now.timestamp()+900,result["context"])
                    return answer
            normalized=civil_relative(text,now)
        except Clarify as e:
            return self.clarify(u,text,str(e),now)
        if not text.startswith("/") and intents.out_of_scope(text):
            return reply(intents.SCOPE)
        return super().message({**u,"message":{**m,"text":normalized}},{**m,"text":normalized},now)

    def rule_page(self,request,rows,total,page,words,now):
        """One page of schedules with their change buttons."""
        from dincharya.daily_choices import PAGE
        from uuid import uuid4

        pages=(total+PAGE-1)//PAGE
        header=[f"Your schedules{f' matching {words}' if words else ''} · page {page} of {pages} (IST)"]
        entries=[]
        keyboard=[]
        actions={}
        for n,row in enumerate(rows,1):
            rule,revision,title,freq,_,_,offsets,next_start,duration,_=row
            local=next_start.astimezone(ZoneInfo("Asia/Kolkata")) if next_start else None
            facts=[ui.length(duration)] if duration else []
            if freq!="once" or local is None:
                facts.append(f"Next: {ui.day(local)}" if local else "Next: no date planned yet")
            facts.append(f"Reminders: {ui.reminders(offsets)}")
            entries.append((f"\n{n}. {title}\n",self.repeat_text(row),gregorian_label(freq)+(f"\nMore: /rule {rule}" if freq=="gregorian" else ""),
                            "\n"+" · ".join(facts)))
            buttons=[]
            for action in ("modify","cancel")+(("pause",) if getattr(self,"conflict_router",None) is not None else ()):
                if action=="modify" and freq.startswith("lunar "):
                    continue
                token=f"rule/{uuid4()}"
                actions[token]=(now.timestamp()+900,action,rule,revision)
                buttons.append((f"{action.title()} {n}",token))
            keyboard.append(buttons)
        text=fit_rule_page(header,entries,[f"\nNext page: /rules {words+' ' if words else ''}{page+1}"] if page<pages else [])
        if text is None:
            return self.answer(request,"This page is too long to show. Ask for one schedule by name, for example /rules yoga.","calendar/schedules")
        return self.send_rules(request,text,keyboard,actions)

    def send_rules(self,request,text,keyboard,actions):
        ticket,=self.conn.execute("SELECT beta.ui_reply(%s,%s,%s)",(self.owner,self.bot,request)).fetchone()
        message=self.emit(ticket,"sendMessage",dict(chat_id=self.owner,text=text,reply_markup=ui.keyboard(keyboard)))
        if message is not None:
            # Keep only the latest successfully delivered page.
            self.rule_actions={token:(message,*action) for token,action in actions.items()}
        return "rules"

    def is_lunar(self,rule):
        return self.conn.execute("SELECT beta.ui_is_lunar(%s,%s,%s)",(self.owner,self.bot,rule)).fetchone()==(True,)

    def paused_rule_page(self,request,page,now):
        from uuid import uuid4

        rows=self.conn.execute("SELECT * FROM beta.ui_paused_conflict_rules(%s,%s,%s)",
                               (self.owner,self.bot,page)).fetchall()
        if not rows:
            return self.answer(request,"You have no paused schedules." if page==1 else "No more paused schedules.","calendar/schedules")
        actions={}
        keyboard=[]
        for rule,revision,title in rows:
            lunar=self.is_lunar(rule)
            line=[]
            for action in ("cancel",) if lunar else ("resume","cancel"):    # a paused lunar schedule cannot start again
                token=f"rule/{uuid4()}"
                actions[token]=(now.timestamp()+900,action,rule,revision)
                line.append((f"{action.capitalize()} {title}",token))
            keyboard.append(line)
        more=f"\nNext page: /rules paused {page+1}" if len(rows)==6 and page<17 else ""
        return self.send_rules(request,"Paused schedules\n"+"\n".join(title for _,_,title in rows)+more,keyboard,actions)

    def configure_conflict_router(self):
        """Attach only when both the journal and the full unified SQL interface are installed."""
        if self.journal_application is None:
            return
        installed=self.conn.execute("""SELECT
          to_regprocedure('beta.occurrence_offer_lookup(bigint,bigint,uuid,uuid)') IS NOT NULL
          AND to_regprocedure('beta.occurrence_notice_origin(bigint,bigint,uuid)') IS NOT NULL
          AND to_regprocedure('beta.ui_paused_conflict_rules(bigint,bigint,integer)') IS NOT NULL
          AND to_regprocedure('beta.series_override_revision(bigint,bigint,uuid)') IS NOT NULL
          AND to_regprocedure('beta.initial_lunar_plan(beta.proposal)') IS NOT NULL,
          to_regclass('beta.gregorian_occurrence_edit') IS NOT NULL
          """).fetchone()
        if not installed or installed[0] is not True:
            return
        self.gregorian_recurrence=installed[1] is True
        from dincharya.conflict_action_routing import ActionRouter
        from dincharya.conflict_disclosure_receipt import Gateway
        from dincharya.conflict_postgres import PostgresConflictRepository
        from dincharya.conflict_occurrence_decision import OccurrenceGateway
        from dincharya.conflict_rule_transition import RuleTransitionGateway
        from types import SimpleNamespace

        def send(chat,text,buttons=None):
            body=dict(chat_id=chat,text=text)
            if buttons:
                body["reply_markup"]={"inline_keyboard":[[
                    {"text":label,"callback_data":value} for label,value in buttons
                ]]}
            reply=self.record("sendMessage",body)
            result=reply.get("result")
            if (reply.get("ok") is True and isinstance(result,dict) and positive(result.get("message_id"))
                    and private(result.get("chat"),self.owner) and identity(result.get("from"),self.bot,True)
                    and result.get("text")==text):
                return result
            return None

        transport=SimpleNamespace(send=send)
        self.series_conflicts=Gateway(
            PostgresConflictRepository(self.conn,self.journal_application.operations,self.owner,self.bot),transport,
            describe_proposal=self.conflict_heading,legacy_describe_proposal=self.legacy_conflict_heading)
        self.conflict_router=ActionRouter(
            owner=self.owner,bot=self.bot,
            occurrence=OccurrenceGateway(self.journal_application.operations,self.conn,self.owner,self.bot),
            transitions=RuleTransitionGateway(self.conn,self.owner,self.bot),
            transport=transport,gateway=self.conn,durable=True,require_inspection=True)

    def configure_study(self):
        """Attach learning only on top of the journal, the Gregorian calendar and the installed learning schema."""
        from dincharya.adhyayan.gateway import Study
        if self.journal_application is not None and getattr(self,"gregorian_recurrence",False) and Study.installed(self.conn):
            self.study=Study(self)
            self.study.cards = self.conn.execute("SELECT to_regclass('adhyayan.card') IS NOT NULL").fetchone() == (True,)

    def projection_note(self):
        """The schedules whose coming dates could not be added at the last hourly update."""
        failed=set(getattr(self,"not_projected",()))
        names=[row[2] for row in self.active_rules() if str(row[0]) in failed] if failed else []
        return (f"\nSchedules that could not be updated: {', '.join(names)}. The dates they already have stay. I try again every hour."
                if names else "")

    def configure_lunar_continuity(self):
        self.lunar_continuity=self.conn.execute(
            "SELECT to_regprocedure('beta.reserve_lunar_notice(bigint,bigint)') IS NOT NULL").fetchone()==(True,)

    def send_lunar_notice(self):
        from dincharya.lunar_continuity import send_notice
        return send_notice(self,time.monotonic())

    def configure_daily_notices(self):
        self.daily_notices=self.daily and self.journal_application is not None and self.conn.execute(
            "SELECT to_regprocedure('beta.press_reminder(bigint,bigint,bigint,text)') IS NOT NULL").fetchone()==(True,)

    def configure_vittiya(self):
        from dincharya.vittiya import Vittiya
        if self.daily and Vittiya.installed(self.conn):
            self.vittiya=Vittiya(self)

    def configure_arogya(self):
        from dincharya.arogya import Arogya
        if self.daily and Arogya.installed(self.conn):
            self.arogya=Arogya(self)
            self.arogya.steps_available=self.conn.execute("SELECT to_regclass('beta.routine_step_list') IS NOT NULL").fetchone()==(True,)

    def send_daily_notice(self):
        from dincharya.daily_notice import send_due
        return send_due(self,time.monotonic())

    def daily_notice_note(self):
        from dincharya.daily_notice import status_note
        return status_note(self)

    def labelled_gregorian_summary(self,rule):
        summary=self.gregorian_summary(rule) if getattr(self,"gregorian_recurrence",False) else ""
        return summary+GREGORIAN_LABEL if summary else ""

    def conflict_heading(self,proposal):
        """The preview that the conflict pages replace, without its own list of overlaps. After a restart an extended
        Gregorian rule still has its repeat text. The preview is held in memory only: after a restart a page can no longer be re-rendered (digest refusal), while
        an approval stays bound to the stored receipt of the page actually delivered, which carried this heading."""
        return getattr(self,"preview_headings",{}).get(str(proposal),"") or self.labelled_gregorian_summary(proposal)

    def legacy_conflict_heading(self,proposal):
        return self.gregorian_summary(proposal) if getattr(self,"gregorian_recurrence",False) else ""

    def send_unified_notice(self):
        router=getattr(self,"conflict_router",None)
        if router is not None:
            from dincharya.conflict_review_notice import send_next_review_notice
            return send_next_review_notice(self.conn,router.transport,self.owner,self.bot,review_entry=True)

    def present_series_conflicts(self,proposal):
        """Use the accepted disclosure and receipt path for an initial series. Returns (handled, message); handled is None when
        the series overlaps on more dates than the database lets one decision cover (50)."""
        from dincharya.conflict_disclosure_receipt import ApprovalRefused, IncompleteRetrieval, NotRenderable
        from dincharya.conflict_gateway_routing import make_callback

        gateway=self.series_conflicts
        try:
            reservation=gateway.repo.reserve_offer(proposal)
        except Exception as error:
            if getattr(error,"sqlstate",None)=="P2105":
                return False,None
            if getattr(error,"sqlstate",None)=="P2101":
                return None,None
            raise
        if reservation is None:
            return False,None
        offer_id,pair_count,expected,expires=reservation
        offer_id=str(offer_id)
        prior=gateway.repo.get_offer(offer_id)
        if prior is not None:
            return True,prior.page_message_ids.get(prior.page_count)
        try:
            revision,=self.conn.execute("SELECT beta.series_override_revision(%s,%s,%s)",
                                        (self.owner,self.bot,offer_id)).fetchone()
            if not positive(revision):
                return True,None
            offer,pages=gateway.open_offer(offer_id=offer_id,owner_id=self.owner,bot_id=self.bot,
                origin=f"chat:{self.owner}",proposal_id=str(proposal),proposal_revision=revision,
                spans=(),expires_at=expires,declared_count=pair_count)
            if offer.digest!=expected:
                return True,None
            for page in range(1,offer.page_count+1):
                buttons=[("Details",make_callback("inspect",offer_id,page)),("Don’t save",make_callback("cancel",offer_id,page))]
                if page==offer.page_count:
                    buttons.insert(0,("Save anyway",make_callback("approve",offer_id,page)))
                if not gateway.send_page(offer,pages,page,self.owner,buttons=buttons):
                    return True,None
            self.offer=(str(proposal),make_callback("cancel",offer_id,offer.page_count))
            stored=gateway.repo.get_offer(offer_id)
            return True,stored.page_message_ids[offer.page_count]
        except (ApprovalRefused,IncompleteRetrieval,NotRenderable):
            return True,None

    def series_conflict_callback(self,request,q,now):
        from dincharya.conflict_gateway_routing import BadCallback, parse_callback, route_callback

        try:
            action,offer_id,page=parse_callback(q.get("data"))
            if str(UUID(offer_id))!=offer_id:
                return "denied"
        except BadCallback:
            return None
        except ValueError:
            return "denied"
        message=q.get("message")
        if (not identity(q.get("from"),self.owner,False) or not isinstance(message,dict)
                or not private(message.get("chat"),self.owner) or not identity(message.get("from"),self.bot,True)
                or not positive(message.get("message_id")) or not positive(request)):
            return "denied"
        origin=f"chat:{self.owner}"
        gateway=self.series_conflicts
        mid=message["message_id"]
        if action=="approve":
            stored=gateway.repo.get_offer(offer_id)
            if stored is not None and stored.consumed:
                if page!=stored.page_count or stored.page_message_ids.get(page)!=mid:
                    return "denied"
                row=self.conn.execute("SELECT status FROM beta.journal_replay_override(%s,%s,%s,%s,true)",
                                      (self.owner,self.bot,offer_id,mid)).fetchone()
                return row[0] if row else "denied"
        try:
            result=route_callback(gateway,dict(data=q["data"],from_id=self.owner,bot_id=self.bot,
                origin=origin,message_id=mid,update_id=request),owner_id=self.owner,bot_id=self.bot,origin=origin,now=now)
        except Exception as error:
            if getattr(error,"sqlstate",None) in ("P2101","P2105","P2109"):
                return self.reply(request,self.review_refusal(gateway,offer_id))
            raise
        if not result.ok:
            return self.reply(request,self.review_refusal(gateway,offer_id))
        if result.action=="cancel":
            self.notice(q,"Nothing was saved. Your other schedules are unchanged.")
        if result.action=="approve" and result.intent:
            status,method,ticket,title,day,clock,duration=result.intent
            if status in ("active","replaced"):
                if method!="editMessageText" or ticket is None:
                    raise RuntimeError("Conflict approval edit requires inspection")
                text=(self.decided_text(status,title,self.offer_proposal(gateway,offer_id),day,clock,duration)
                      +"\nSaved at the same time as the overlapping dates you reviewed.")
                self.emit(ticket,method,dict(chat_id=self.owner,message_id=mid,text=text,
                                             reply_markup={"inline_keyboard":[]}))
                return status
        return result.action

    @staticmethod
    def offer_proposal(gateway,offer_id):
        offer=gateway.repo.get_offer(offer_id)
        return getattr(offer,"proposal_id",None)

    def review_refusal(self,gateway,offer_id):
        """Why an overlap page can no longer be used. A shortened title has to be opened before saving."""
        offer=gateway.repo.get_offer(offer_id)
        unread=[p for p in getattr(offer,"truncated_pages",None) or () if p not in (getattr(offer,"inspected_pages",None) or ())]
        if unread and not getattr(offer,"consumed",False):
            return f"Page {unread[0]} shortens a long title. Press Details on that page first, then Save anyway."
        return "This overlap question is no longer current. Please send the schedule again."

    def conflict_callback(self,router,request,q):
        """Conflict-review buttons. Identity is verified here exactly as for the other callbacks; the router then binds
        owner, bot, origin message and update id again, and the database and journal decide. Nothing here is live
        unless the application attached a router as `conflict_router` (it is absent by default)."""
        m=q.get("message") if isinstance(q,dict) else None
        if (not isinstance(m,dict) or not identity(q.get("from"),self.owner,False) or not private(m.get("chat"),self.owner)
                or not identity(m.get("from"),self.bot,True) or not positive(m.get("message_id"))
                or not positive(request)):
            return "denied"
        result=router.dispatch(dict(data=q["data"],from_id=self.owner,bot_id=self.bot,origin=m["message_id"],
                                    update_id=request))
        if not result.ok:
            self.notice(q,"Press Details first, then Approve." if result.reason=="inspection required" else
                        "This still needs an answer. Press Review." if result.action=="dismiss" and result.reason in ("decidable","path_not_enabled") else
                        "This button is no longer current. Open /held or /rules.")
            return "denied"
        done={"approve":"Approved. It is scheduled despite the overlap.","skip":"Skipped. It will not be scheduled.",
              "dismiss":"Question closed.","pause":"Paused. See /rules paused.","resume":"Resumed. See /rules."}.get(result.action)
        if done and result.state in ("approved","skipped","dismissed","paused","active"):
            self.notice(q,done)
        return result.state or result.action

    def callback_update(self,request,q,now):
        data=q.get("data") if isinstance(q,dict) else None
        if isinstance(data,str) and data.startswith("ask/"):
            return self.answer_button(request,q,now)
        if isinstance(data,str) and data.startswith("rem/"):
            from dincharya.daily_notice import callback
            return callback(self,q)     # an open preview or question stays open
        if isinstance(data,str) and data.startswith("ch/") and self.chintan is not None:
            return self.chintan.callback(q)
        if isinstance(data,str) and data.startswith("bi/undo/") and self.vittiya is not None:
            return self.vittiya.callback(q,now)
        if isinstance(data,str) and data.startswith("ar/") and self.arogya is not None:
            return self.arogya.callback(q,now)
        self.draft=None                 # decided, or another conversation starts
        choices=getattr(self,"choices",None)
        if choices is not None and isinstance(data,str) and data.startswith(("ad/","rule/","lunar/")):
            choices.close()             # another conversation starts
        if isinstance(data,str) and data.startswith("pref/"):
            from dincharya.preference_review import settings_callback
            return settings_callback(self,request,q)
        if isinstance(data,str) and data.startswith("lunar/"):
            from dincharya.lunar_continuity import callback
            return callback(self,request,q,now)
        if isinstance(data,str) and data.startswith("ad/"):
            return self.study.callback(request,q,now) if getattr(self,"study",None) is not None else "denied"
        router=getattr(self,"conflict_router",None)
        if router is not None:
            from dincharya.conflict_action_routing import is_action_data
            if is_action_data(data):
                return self.conflict_callback(router,request,q)
        if getattr(self,"series_conflicts",None) is not None and isinstance(q,dict):
            state=self.series_conflict_callback(request,q,now)
            if state is not None:
                return state
        if not isinstance(data,str) or not data.startswith("rule/"):
            return super().callback_update(request,q,now)
        action=self.rule_actions.get(data)
        m=q.get("message")
        if (not isinstance(m,dict) or not identity(q.get("from"),self.owner,False)
                or not private(m.get("chat"),self.owner) or not identity(m.get("from"),self.bot,True)
                or not positive(m.get("message_id"))):
            return "denied"
        if not action or m["message_id"]!=action[0] or now.timestamp()>=action[1]:
            self.notice(q,"This list is out of date. Open /rules again.")
            return "denied"
        _,_,operation,rule,revision=action
        self.rule_actions.pop(data,None)
        return self.rule_choice(request,operation,rule,revision,now)

    def rule_operation(self,request,operation,rule,revision,note=""):
        """Preview pausing, resuming or cancelling one rule."""
        router=getattr(self,"conflict_router",None)
        about,details=self.about(operation,rule)
        if operation in ("pause","resume") and router is not None:
            from dincharya.conflict_rule_transition import TransitionRefused
            from uuid import uuid4
            try:
                preview=router.present_transition(str(rule),operation,str(uuid4()),expected_revision=revision,
                                                 about=(about or "",details+note if details else note.strip()))
            except TransitionRefused as refused:
                if refused.reason=="conflict":
                    return self.reply(request,"One of its dates now overlaps something else, so it can’t be resumed. Change or cancel "
                                      "the other appointment first. Or cancel this schedule and create a new one.")
                preview=None
            if preview is None:
                return self.reply(request,"That schedule changed in the meantime. Open /rules again.")
            return "preview"
        row=self.change_draft({"update_id":request,"change_revision":revision},rule,"cancel",None,None,None,None,None)
        if row is None:
            return self.reply(request,"That schedule changed in the meantime. Open /rules again.")
        proposal,ticket,title=row
        self.emit(ticket,"sendMessage",dict(chat_id=self.owner,text=f"Cancel {title}? Its future dates and reminders stop."+(f"\n{details}" if details else ""),
            reply_markup={"inline_keyboard":[[{"text":"Confirm","callback_data":f"confirm/{proposal}"},
                                              {"text":"Keep it","callback_data":f"cancel/{proposal}"}]]}))
        return "preview"

    def apply_civil_preferences(self,u,duration,offsets):
        from dincharya.preference_review import load_preferences
        from dincharya.preferences import Capabilities, resolve
        snapshot = load_preferences(self,u["update_id"])
        explicit = {}
        if duration is not None or u.get("explicit_point"):
            explicit["default_duration"] = duration
        if u.get("explicit_offsets",True):
            explicit["reminder_offsets"] = offsets
        resolved = resolve(snapshot,explicit,owner_scope=snapshot.owner_scope,capabilities=Capabilities())
        return ({**u,"preference_snapshot":snapshot},
                resolved.settings["default_duration"],list(resolved.settings["reminder_offsets"]))

    def bind_preferences(self,request,proposal,snapshot):
        self.conn.execute("SELECT beta.ui_bind_preferences(%s,%s,%s,%s,%s)",
            (self.owner,self.bot,request,proposal,snapshot.revision))

    def reserve_preview(self,u,title,freq,day,clock,offsets):
        with self.conn.transaction():
            if "gregorian" in u and "change_target" not in u:
                row = self.conn.execute(
                    "SELECT * FROM beta.ui_gregorian_draft(%s,%s,%s,%s,%s,%s,%s::integer[],%s,%s::jsonb)",
                    (self.owner,self.bot,u["update_id"],title,day,clock,offsets,u.get("duration_minutes"),
                     json.dumps(u["gregorian"]))).fetchone()
                if row:
                    row = (*row,title)
            else:
                row = super().reserve_preview(u,title,freq,day,clock,offsets)
            if row and (row[1] is not None or "gregorian" not in u):
                self.bind_preferences(u["update_id"],row[0],u["preference_snapshot"])
            if row and row[1] is not None and "study_goal" in u:
                from dincharya.adhyayan.plan import VERSION
                self.conn.execute("SELECT adhyayan.link_plan(%s,%s,%s,%s,%s)",(self.owner,self.bot,row[0],u["study_goal"],VERSION))
            return row

    def preference_draft(self,request,snapshot,statement,args):
        with self.conn.transaction():
            row = self.conn.execute(statement,args).fetchone()
            if row:
                self.bind_preferences(request,row[0],snapshot)
            return row

    def change_draft(self,u,target,op,title,freq,day,clock,offsets):
        if "gregorian" in u:
            if "change_revision" not in u or op!="replace":
                return None
            return self.conn.execute(
                "SELECT * FROM beta.ui_gregorian_replace(%s,%s,%s,%s,%s,%s,%s,%s,%s::integer[],%s,%s::jsonb)",
                (self.owner,self.bot,u["update_id"],target,u["change_revision"],title,day,clock,offsets,
                 u.get("duration_minutes"),json.dumps(u["gregorian"]))).fetchone()
        if "change_revision" not in u:
            if "duration_minutes" in u:
                return None
            return super().change_draft(u,target,op,title,freq,day,clock,offsets)
        if "duration_minutes" in u:
            return self.conn.execute(
                "SELECT * FROM beta.ui_change_revision_v2(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::integer[],%s)",
                (self.owner,self.bot,u["update_id"],target,u["change_revision"],op,
                 title,freq,day,clock,offsets,u["duration_minutes"])).fetchone()
        return self.conn.execute(
            "SELECT * FROM beta.ui_change_revision(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::integer[])",
            (self.owner,self.bot,u["update_id"],target,u["change_revision"],op,title,freq,day,clock,offsets)
        ).fetchone()

    def gregorian_occurrence_preview(self,request,text):
        from datetime import date, time
        from uuid import UUID

        command, *arguments = text.split()
        moving = command=="/move-occurrence"
        example = ("/move-occurrence RULE-ID YYYY-MM-DD HH:MM YYYY-MM-DD HH:MM" if moving
                   else "/skip-occurrence RULE-ID YYYY-MM-DD HH:MM")
        try:
            if len(arguments) != (5 if moving else 3):
                raise ValueError
            raw, old_day, old_time, *destination = arguments
            rule=UUID(raw)
            if str(rule)!=raw or any(not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", day)
                                     for day in [old_day,*destination[:1]]) or any(
                    not re.fullmatch(r"[0-9]{2}:[0-9]{2}", clock) for clock in [old_time,*destination[1:]]):
                raise ValueError
            source=(date.fromisoformat(old_day),time.fromisoformat(old_time))
            new=(date.fromisoformat(destination[0]),time.fromisoformat(destination[1])) if moving else (None,None)
        except ValueError:
            return self.reply(request,f"Write it like this: {example}. The ID is in /rules, under More. Times are IST.")
        row=self.conn.execute(
            "SELECT * FROM beta.ui_gregorian_occurrence_draft(%s,%s,%s,%s,%s,%s,%s,%s)",
            (self.owner,self.bot,request,rule,*source,*new)).fetchone()
        if row is None:
            return self.reply(request,"I can’t find that date. Take the ID from /rules and give the exact date and time of one future appointment.")
        proposal,ticket,title,revision,generation,reason=row
        if reason:
            return self.reply(request,{
                "delivery_started":"A reminder for that date was already sent, so it can’t be changed.",
                "outside_horizon":"Choose a future time within the next 400 days.",
                "outside_limits":"Choose a date between the first and last date of this schedule.",
                "same_series":"This schedule already has a date at that time. Choose another time.",
                "conflict":"That time overlaps something else. Choose another time.",
                "on_hold":"That date is on hold because of an overlap, so it is not scheduled. To leave it out, press Review on my "
                          "question about it, then Skip.",
            }[reason])
        if ticket is not None:
            change=((f"Move {title} once?\nFrom: {ui.timing(*source)}\nTo: {ui.timing(*new)}"+self.move_reminders(proposal) if moving else
                     f"Skip {title} once?\n{ui.timing(*source)}")+"\nAll other dates stay the same.")
            self.emit(ticket,"sendMessage",dict(chat_id=self.owner,
                text=change,
                reply_markup={"inline_keyboard":[[{"text":"Confirm","callback_data":f"confirm/{proposal}"},
                                                  {"text":"Keep it","callback_data":f"cancel/{proposal}"}]]}))
        return "preview"

    def natural_lunar_preview(self, request, intent, now):
        from dataclasses import replace
        from datetime import time as civil_time
        from dincharya.lunar_natural import ANSWERS, expected_field, missing, policy_question
        from dincharya.preference_review import load_preferences

        snapshot=load_preferences(self,request)
        settings=snapshot.settings
        if intent.same_date and not intent.tithi:
            context=self.model_context(now)
            basis=context and context.get("basis",{}).get(intent.convention or settings.get("lunar_convention") or "purnimanta")
            if not basis:
                self.pending_lunar_natural=None
                return self.reply(request,"First ask for the Tithi of that date, for example Delhi tithi on 2020-05-01, then ask for the reminder.")
            intent=replace(intent,tithi=basis["tithi"],paksha=basis["paksha"],month=basis["month"],
                           intercalation=intent.intercalation or basis["intercalation"],
                           birth_basis=basis["birth_basis"])
        question=missing(intent)
        if question:
            self.pending_lunar_natural=(now.timestamp()+900,intent)
            return self.ask_lunar(request,intent,question,ANSWERS.get(expected_field(intent),()),now)
        self.pending_lunar_natural=None
        convention=intent.convention or settings.get("lunar_convention")
        kind=intent.intercalation or settings.get("intercalation")
        if not convention or not kind:
            self.pending_lunar_natural=(now.timestamp()+900,intent)
            return self.ask_lunar(request,intent,*policy_question(convention,kind),now)
        repeated=intent.repeated or settings.get("repeat_policy") or "review"
        clock=civil_time.fromisoformat(intent.clock)
        duration = None if intent.point else intent.duration if intent.duration is not None else settings.get("default_duration")
        offsets = list(intent.offsets if intent.offsets is not None else settings.get("reminder_offsets", ()))
        if intent.paksha == "both":
            return self.lunar_pair_draft(request,intent,snapshot,convention,kind,repeated,clock,duration,offsets,now)
        ordinal=intent.tithi+(15 if intent.paksha=="krishna" else 0)
        match=(intent.frequency,ordinal,intent.month,convention,kind,repeated,intent.birth_basis)
        count,row=self.matching_lunar_draft(request,match,intent.approval,clock,intent.title,duration,offsets,snapshot)
        if count!=1:
            return self.reply(request, NO_LUNAR_DATES)
        return self.generic_lunar_reply(request,row,intent.approval,clock,intent.title,duration,offsets)

    def ask_lunar(self,request,intent,question,options,now):
        """The next lunar question. Each button carries the request it belongs to."""
        width=3 if len(options)>4 else 2 if all(len(name)<=12 for name,_ in options) else 1
        return self.ask(request,question,ui.rows_of([(name,("lunar",intent,answer)) for name,answer in options],width),now)

    def matching_lunar_draft(self, request, match, policy, clock, title, duration, offsets, snapshot):
        # The lookup and reservation share the publication/withdrawal lock.
        # Commit the draft and its preference binding before emitting anything.
        with self.conn.transaction():
            profiles=self.conn.execute("SELECT * FROM beta.ui_matching_lunar_profiles(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (self.owner,self.bot,*match,clock)).fetchall()
            if len(profiles)!=1:
                return len(profiles),None
            row=self.reserve_generic_lunar_draft(request,profiles[0][0],policy,clock,title,duration,offsets,snapshot)
            return 1,row

    def reserve_generic_lunar_draft(self,request,profile,policy,clock,title,duration,offsets,snapshot):
        return self.preference_draft(request,snapshot,
            "SELECT * FROM beta.ui_draft_generic_lunar(%s,%s,%s,%s,%s,%s,%s,%s::integer[],%s)",
            (self.owner,self.bot,request,title,profile,policy=="auto",clock,offsets,duration))

    def generic_lunar_draft(self,request,profile,policy,clock,title,duration,offsets,snapshot):
        row=self.reserve_generic_lunar_draft(request,profile,policy,clock,title,duration,offsets,snapshot)
        return self.generic_lunar_reply(request,row,policy,clock,title,duration,offsets)

    def lunar_provenance(self, proposal):
        if not getattr(self,"algorithm_provenance",False):
            return ""
        source, = self.conn.execute("SELECT beta.ui_lunar_preview_source(%s,%s,%s)",
                                    (self.owner,self.bot,proposal)).fetchone()
        return {"algorithm":"Dates come from the reviewed astronomical calculation.",
                "direct":"Dates were checked against independent sources.",
                "synthetic":"Dates are invented test data."}[source]

    def lunar_pair_draft(self,request,intent,snapshot,convention,kind,repeated,clock,duration,offsets,now):
        from dincharya.daily_queries import reminder_text
        from dincharya.daily_review import IST, reviewed_time

        automatic = intent.approval == "auto"
        row = self.preference_draft(request,snapshot,
            """SELECT * FROM beta.ui_draft_lunar_pair(
                %s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::integer[],%s)""",
            (self.owner,self.bot,request,intent.title,intent.frequency,intent.tithi,intent.month,
             convention,kind,repeated,intent.birth_basis,automatic,clock,offsets,duration))
        if row is None:
            return self.reply(request,NO_LUNAR_DATES)
        proposal,ticket,shukla,krishna,start,end,withheld = row
        if ticket is None:
            return "preview"
        repeat=lunar_repeat(intent.frequency,intent.tithi,intent.month,paksha="both")+f" at {ui.clock(clock)}"
        later,withheld=self.lunar_until(proposal,end,withheld) if automatic else (
            "Only the first date in each Paksha is scheduled. Later dates need a new request.",withheld)
        lines=[intent.title,repeat,lunar_policy(convention,kind,repeated),
               f"First Shukla date: {reviewed_time(shukla,clock,duration)}",
               f"First Krishna date: {reviewed_time(krishna,clock,duration)}",
               f"Reminders: {reminder_text(offsets)}",later]
        if start>now.astimezone(IST).date():
            lines.append(f"Checked dates begin on {ui.long_day(start)}.")
        self.send_lunar_preview(ticket,proposal,lines,repeat,withheld,offsets)
        return "preview"

    def lunar_until(self,proposal,end,withheld):
        """(how long later dates follow, uncertain dates until then). With the continuation installed, the calendar records
        that this preview promises it, before the preview is sent."""
        row=self.conn.execute("SELECT * FROM beta.ui_lunar_continues(%s,%s,%s)",
                              (self.owner,self.bot,proposal)).fetchone() if self.lunar_continuity else None
        if row is None:
            return f"Later dates are scheduled automatically until {ui.long_day(end-timedelta(days=1))}, when the checked dates end.",withheld
        return (f"Later dates are scheduled automatically, for now until {ui.long_day(row[0]-timedelta(days=1))}. "
                "It continues by itself when later checked dates are added, and I tell you."),withheld+row[1]

    def draft_lunar_next(self,request,rule,now):
        """The ordinary preview for the periods after an earlier rule, with the same choices."""
        from dincharya.daily_queries import reminder_text
        from dincharya.daily_review import reviewed_time
        from dincharya.preference_review import load_preferences

        row=self.preference_draft(request,load_preferences(self,request),
            "SELECT * FROM beta.ui_draft_lunar_next(%s,%s,%s,%s)",(self.owner,self.bot,request,rule))
        if row is None:
            return self.reply(request,"Nothing to continue: this schedule was already continued or cancelled, or no later dates are ready. See /rules.")
        (proposal,ticket,firsts,_,end,withheld,title,clock,offsets,duration,frequency,ordinal,month,convention,kind,repeated)=row
        if ticket is None:
            return "preview"
        paksha="both" if len(firsts)==2 else "shukla" if ordinal<=15 else "krishna"
        repeat=lunar_repeat(frequency,(ordinal-1)%15+1,month,paksha=paksha)+f" at {ui.clock(clock)}"
        later,withheld=self.lunar_until(proposal,end,withheld)
        names=("First Shukla date","First Krishna date") if len(firsts)==2 else ("First date",)
        self.send_lunar_preview(ticket,proposal,[title,repeat,lunar_policy(convention,kind,repeated),
            *(f"{name}: {reviewed_time(day,clock,duration)}" for name,day in zip(names,firsts)),
            f"Reminders: {reminder_text(offsets)}",later],repeat,withheld,offsets)
        return "preview"

    def send_lunar_preview(self,ticket,proposal,lines,repeat,withheld,offsets):
        source=self.lunar_provenance(proposal)
        left_out=f"{withheld} uncertain date{'s are' if withheld!=1 else ' is'} left out." if withheld else ""
        text="\n".join([line for line in (*lines," ".join(x for x in (source,left_out) if x)) if line])
        self.remember_recurrence(proposal,repeat,offsets)
        self.emit(ticket,"sendMessage",dict(chat_id=self.owner,text=text,
            reply_markup=ui.keyboard([[(v.title(),f"{v}/{proposal}") for v in ("confirm","cancel")]])))

    def generic_lunar_reply(self,request,row,policy,clock,title,duration,offsets,*,notice=""):
        from dincharya.daily_queries import reminder_text
        from dincharya.daily_review import reviewed_time
        if row is None:
            return self.reply(request,NO_LUNAR_DATES)
        proposal,ticket,first,end,description,withheld=row
        repeat,policy_text=described(description)
        repeat+=f" at {ui.clock(clock)}"
        later,withheld=self.lunar_until(proposal,end,withheld) if policy=="auto" else (
            "Only this first date is scheduled. Later dates need a new request.",withheld)
        self.send_lunar_preview(ticket,proposal,[title,repeat,policy_text,notice.strip(),
            f"First date: {reviewed_time(first,clock,duration)}",f"Reminders: {reminder_text(offsets)}",
            later],repeat,withheld,offsets)
        return "preview"

    def generic_lunar_preview(self, request, text):
        from dincharya.lunar_intent import Clarify
        from dincharya.lunar_persistence import parse_command
        from datetime import time as civil_time

        point = re.search(r";\s*point\s*$",text,re.I)
        if point:
            text = text[:point.start()]
        try:
            profile, policy, clock, title, duration, offsets = parse_command(text)
            if point and duration is not None:
                raise Clarify("Choose either point (no length) or a length, not both.")
        except Clarify as exc:
            return self.reply(request,str(exc))
        clock = civil_time.fromisoformat(clock)
        from dincharya.preference_review import load_preferences
        snapshot = load_preferences(self,request)
        if duration is None and not point:
            duration = snapshot.settings.get("default_duration")
        clauses = text.split(";")[1:]
        if not any(not option.strip().startswith("duration ") for option in clauses):
            offsets = list(snapshot.settings.get("reminder_offsets", ()))
        return self.generic_lunar_draft(request,profile,policy,clock,title,duration,offsets,snapshot)

    def lunar_preview(self,u,intent,now):
        from dincharya.daily_review import IST, when
        from dincharya.lunar_intent import Clarify, printable
        if self.anniversary is None:
            raise Clarify("I have no checked date for that Tithi yet.")
        clock=intent["clock"]
        rule=intent["rule"]
        if clock.second or not intent["title"] or not printable(intent["title"]):
            raise Clarify("Give a short plain title and a time such as 7 AM.")
        if intent.get("monthly"):
            return self.monthly_dashami_preview(u,intent,now)
        labels={
            "unqualified":"No checked Delhi date is available for that year.",
            "skipped":"That Tithi is not present at any sunrise that month, so it has no date.",
            "repeated":"That Tithi is present at two sunrises. Add first or last at the end of your request.",
            "no_occurrence":"That lunar month and Tithi do not occur in that year.",
            "ambiguous":"The lunar date is too close to call that year, so I did not guess.",
        }
        first=intent["year"]
        horizon=now+timedelta(days=400)
        last=horizon.astimezone(IST).year if intent["annual"] else first
        if first>last:
            raise Clarify("I can only schedule dates within the next 400 days.")
        notices=[]
        candidate=None
        allow_profile=True
        for year in range(first,last+1):
            try:
                result=self.anniversary(rule,year)
            except (RuntimeError,TimeoutError) as exc:
                model_failure(exc,"calendar")
                raise Clarify("I can’t calculate lunar dates right now, so nothing was scheduled. Please try again in a minute.") from None
            # Compatible with injected legacy lookup adapters.
            result=result or {"status":"unqualified"}
            status=result.get("status","qualified")
            row=result.get("candidate",result) if status=="qualified" else None
            if row:
                day=date.fromisoformat(row["day"])
                when_at=datetime.combine(day,clock,IST)
                if when_at<=now:
                    if not intent["annual"]:
                        raise Clarify("That date has already passed this year. Say next year instead.")
                    notices.append(f"The {year} date has already passed.")
                    continue
                if when_at<=horizon:
                    candidate=row
                    break
                if not intent["annual"]:
                    raise Clarify("That date is more than 400 days away. Ask again closer to the time.")
                notices.append("The next date is more than 400 days away.")
                break
            if status not in ("unqualified","no_occurrence") or not intent["annual"]:
                raise Clarify(labels.get(status,labels["unqualified"]))
            if status=="no_occurrence":
                allow_profile=False
            notices.append(f"{year}: {labels[status]}")
        notice="".join(f"{line}\n" for line in notices)
        if not candidate and allow_profile and intent["annual"] and getattr(self,"algorithm_provenance",False):
            ordinal=rule["tithi"]+(15 if rule["paksha"]=="krishna" else 0)
            match=("annual",ordinal,rule["month"],rule["convention"],rule["intercalation"],rule["repeated"],rule["birth_basis"])
            count,row=self.matching_lunar_draft(u["update_id"],match,"auto",clock,intent["title"],None,
                intent["offsets"],u["preference_snapshot"])
            if count==1:
                return self.generic_lunar_reply(u["update_id"],row,"auto",clock,intent["title"],None,
                    intent["offsets"],notice=notice)
            if count>1:
                raise Clarify("More than one calendar fits that lunar schedule, so nothing was scheduled.")
        if not candidate:
            raise Clarify("No checked date is available in the next 400 days. " + " ".join(notices))
        p,t=self.preference_draft(u["update_id"],u["preference_snapshot"],"SELECT * FROM beta.ui_draft_lunar(%s,%s,%s,%s,%s,%s,%s::integer[],%s,%s,%s,%s,%s)",
            (self.owner,self.bot,u["update_id"],intent["title"],day,clock,intent["offsets"],candidate["rule"],
             candidate["month_kind"],intent["annual"],rule["birth_basis"],rule["repeated"]))
        repeat=("" if intent["annual"] else f"{day.year} only: ")+lunar_repeat("annual",rule["tithi"],rule["month"],paksha=rule["paksha"])
        if not intent["annual"]:
            repeat=repeat.replace("Every year on ","")
        repeat+=f" at {ui.clock(clock)}"
        lines=[intent["title"],repeat,lunar_policy(rule["convention"],rule["intercalation"],rule["repeated"]),notice.strip(),
               f"{'First date' if intent['annual'] else 'Date'}: {when(day,clock)}",f"Reminders: {ui.reminders(intent['offsets'])}",
               {"instant":"Uses the Tithi at the time of the event.","sunrise":"Uses the Tithi at sunrise on the day of the event."}.get(rule["birth_basis"],""),
               "Later years are scheduled only when their date is checked." if intent["annual"] else ""]
        self.remember_recurrence(p,repeat,intent['offsets'])
        self.emit(t,"sendMessage",dict(chat_id=self.owner,text="\n".join(line for line in lines if line),
            reply_markup=ui.keyboard([[(v.title(),f"{v}/{p}") for v in ("confirm","cancel")]])))
        self.pending_intent=(now.timestamp()+900,("approval",p))
        return "preview"

    def monthly_dashami_preview(self,u,intent,now):
        from dincharya.daily_queries import reminder_text
        from dincharya.daily_review import when
        from dincharya.lunar_intent import Clarify

        rule=intent["rule"]
        if (rule["paksha"],rule["tithi"],rule["intercalation"],rule["repeated"])!=("krishna",10,"ordinary","review"):
            raise Clarify("From a date lookup I can only repeat Krishna Dashami every month. For another Tithi, say for example Schedule Puja every Shukla Ekadashi at 6 AM.")
        preview=self.preference_draft(u["update_id"],u["preference_snapshot"],
            "SELECT * FROM beta.ui_draft_monthly_dashami(%s,%s,%s,%s,%s,%s::integer[],%s,%s)",
            (self.owner,self.bot,u["update_id"],intent["title"],intent["clock"],intent["offsets"],
             rule["convention"],rule["birth_basis"]))
        if preview is None:
            raise Clarify("No checked Krishna Dashami date is left in 2027 and 2028.")
        proposal,ticket,first=preview
        repeat=f"Every month on Krishna Dashami at {ui.clock(intent['clock'])}"
        text=(f"{intent['title']}\n{repeat}\n{lunar_policy(rule['convention'],'ordinary','review')}\n"
              f"First date: {when(first,intent['clock'])}\nReminders: {reminder_text(intent['offsets'])}\n"
              "Checked dates cover 2027 and 2028. Uncertain dates are left out.")
        self.remember_recurrence(proposal,repeat,intent['offsets'])
        self.emit(ticket,"sendMessage",dict(chat_id=self.owner,text=text,
            reply_markup={"inline_keyboard":[[{"text":action.title(),"callback_data":f"{action}/{proposal}"}
                                              for action in ("confirm","cancel")]]}))
        self.pending_intent=(now.timestamp()+900,("approval",proposal))
        return "preview"

    def acknowledge_replay(self,body):
        try:
            super().acknowledge_replay(body)
        except ExpiredCallback:
            # Replay has no database ticket to settle.
            return

    def emit(self,ticket,method,body):
        if method=="sendMessage" and body.get("reply_markup"):
            self.draft=None             # a newer preview or question; remember_draft follows for a preview that can be changed
        if ticket is not None and method=="sendMessage" and getattr(self,"series_conflicts",None) is not None:
            keyboard=body.get("reply_markup",{}).get("inline_keyboard",[])
            for row in keyboard:
                for button in row:
                    callback=button.get("callback_data","")
                    if isinstance(callback,str) and re.fullmatch(r"confirm/[0-9a-f-]{36}",callback):
                        # The conflict offer replaces this preview, so it carries the exact preview text as its heading.
                        headings=self.__dict__.setdefault("preview_headings",{})
                        headings[callback[8:]]=body.get("text","").partition("\nOverlaps ")[0]
                        while len(headings)>64:
                            headings.pop(next(iter(headings)))
                        handled,message=self.present_series_conflicts(callback[8:])
                        if handled is None:         # the preview cannot be confirmed, so it is not shown
                            return super().emit(ticket,method,dict(chat_id=self.owner,text=TOO_MANY_OVERLAPS))
                        if handled:
                            if message is None:
                                self.conn.execute("SELECT beta.ui_finish(%s,%s,%s,false,NULL)",(self.owner,self.bot,ticket))
                            return message
                        return super().emit(ticket,method,body)
        if ticket is None or method!="answerCallbackQuery":
            return super().emit(ticket,method,body)
        expired=False
        valid=False
        failure=None
        try:
            reply=self.record(method,body)
            valid=reply.get("ok") is True and reply.get("result") is True
        except ExpiredCallback:
            expired=True
        except Exception as error:
            failure=error
        if expired:
            sql="SELECT beta.expire_callback(%s,%s,%s)"
            params=(self.owner,self.bot,ticket)
        else:
            sql="SELECT beta.ui_finish(%s,%s,%s,%s,NULL)"
            params=(self.owner,self.bot,ticket,valid)
        settled=self.conn.execute(sql,params).fetchone()==(True,)
        if isinstance(failure,NotSent) and failure.__cause__ is not None:
            raise failure
        if not valid and not expired:
            raise Unconfirmed("Callback settlement requires inspection") from failure
        if not settled:
            raise RuntimeError("Callback settlement requires inspection")


def dispatch(review,tg,update,now,relay,interpret=None,gap=False):
    """`gap`: the bot was off or asleep and still catches up. What waited in the queue is answered once, never acted upon."""
    a=tg.approval
    if (not isinstance(update,dict) or set(update) not in ({"message","update_id"},{"callback_query","update_id"})
            or not positive(update.get("update_id"))):
        return reliability.not_read("shape")
    callback=update.get("callback_query")
    item=callback if "callback_query" in update else update["message"]
    if not isinstance(item,dict) or not identity(item.get("from"),a.owner,False):
        return reliability.not_read("sender")
    msg=item.get("message") if callback is not None else item
    if not isinstance(msg,dict) or not private(msg.get("chat"),a.owner):
        return reliability.not_read("chat")
    if callback is not None and not identity(msg.get("from"),a.bot,True):
        return reliability.not_read("chat")
    if update["update_id"]>=APP_NUMBERS or callback is not None and positive(msg.get("message_id")) and msg["message_id"]>=APP_NUMBERS:
        return reliability.not_read("number")       # those belong to the app (e0050)
    received=now
    if callback is None:
        stamp=msg.get("date")
        if type(stamp)!=int:
            return reliability.not_read("date")
        # The laptop's clock can fall behind Telegram's for a while. A message from "the future" is a fresh one, and its own time counts.
        ahead=stamp-now.timestamp()
        slow=ahead>reliability.AHEAD
        if slow or ahead<-60 or stamp<a.start:
            reliability.not_read("clock" if slow else "late")
            if gap or getattr(review,"reliable",False):
                reliability.was_off(review,update["update_id"],False,
                                    reliability.CLOCK_MESSAGE if slow else None if gap else reliability.LATE_MESSAGE)
            return
        if ahead>0:
            now=datetime.fromtimestamp(stamp,timezone.utc)
        if gap:
            reliability.looked(review,True)     # everything older was read
        if a.profile=="bounded":
            command=msg.get("text")
            if command not in a.commands or command in tg.consumed:
                return
            # The bounded database gate prohibits restarting a consumed session.
            tg.consumed.add(command)
    elif gap:                                   # a press has no time of its own
        reliability.not_read("late")
        return reliability.was_off(review,update["update_id"],True)
    value,sig=envelope(review.key,dict(operation="daily_review",recipient=a.owner,bot_id=a.bot,update=update),
                       update["update_id"],received.timestamp)
    relay(value,sig)
    if interpret is not None and callback is None:
        candidate=review.model_candidate(update,now)
        if candidate is not None:
            return interpret.offer(*candidate),update,time.monotonic()+22
    tg.callback_id=item.get("id") if callback is not None else None
    tg.pressed=False
    try:
        if review.handle(value,sig,now)=="denied":
            reliability.not_read("denied")
            if tg.callback_id and not tg.pressed:   # a press that nothing knows any more, for example of a preview that was never confirmed
                review.notice(callback,ui.EXPIRED)
    finally:
        tg.callback_id=None


def run(root,revision,host,*,recovery=None):
    import httpx
    import psycopg
    from importlib.metadata import version
    import logging
    if version("httpx")!="0.28.1" or version("httpcore")!="1.0.9" or version("psycopg")!="3.2.13":
        raise RuntimeError("Unexpected release dependencies")
    for name in ("httpx","httpcore"):
        logging.getLogger(name).setLevel(logging.CRITICAL)
    from dincharya.attended_runtime import WHEEL,KERNEL_SHA,telegram_tls,verify_wheel
    from dincharya.personal_history import anniversary, lookup
    from dincharya.intent_model import configured
    from dincharya.journal_runtime import bind_runtime
    raw=(root/"approval.json").read_bytes()
    a=Approval.read(raw,revision,host)
    pin=hashlib.sha256(raw).hexdigest()
    custody_pin=getattr(recovery,"approval_sha256",None)
    if custody_pin is not None and custody_pin!=pin:
        raise ValueError("Approval bytes changed after custody verification")
    stopping=False
    def stop(*_):
        nonlocal stopping
        stopping=True
    for sig in (signal.SIGINT,signal.SIGTERM):
        signal.signal(sig,stop)
    def stopped():
        return stopping or lexists(root/"STOP") or not a.start<=time.time()<a.end
    if stopped():
        raise RuntimeError("Release stopped")
    with ExitStack() as stack:
        def connect(role):
            connection=dict(**pg_settings(),user=role,autocommit=True,
                            connect_timeout=3,options="-c statement_timeout=5000 -c lock_timeout=2000")
            connection["password"]=(root/(role+".key")).read_text().strip()
            return stack.enter_context(psycopg.connect(**connection))
        gateway,worker=connect("personal_gateway"),connect("personal_worker")
        journal_application=bind_runtime(gateway,worker,recovery)
        for conn in (gateway,worker):
            if conn.execute("SELECT beta.acquire()").fetchone()!=(True,):
                raise RuntimeError("Release ownership unavailable")
        if journal_application and a.profile == "daily":
            from dincharya.planned_cutover import assert_daily_binding
            reliability.settle_interrupted(gateway,worker,recovery.journal)
            assert_daily_binding(gateway,recovery.journal,pin)
        gate_statement=("SELECT beta.journal_live_gate(%s,%s,%s,%s,%s,%s)" if journal_application
                        else "SELECT beta.live_gate(%s,%s,%s,%s,%s,%s)")

        def gate(op,next_id=None):
            if stopped():
                raise NotSent("Release stopped")
            if journal_application:
                recovery.journal.require_authority_tip()
            return gateway.execute(gate_statement,
                        (a.owner,a.bot,pin,a.profile,op,next_id)).fetchone()[0]
        if worker.execute("SELECT beta.recording_ready()").fetchone()!=(True,):
            raise RuntimeError("Release requires inspection")
        key=(root/"relay.key").read_text().strip()
        api_base,ca_file=telegram_settings()
        if ca_file:
            from dincharya.attended_runtime import telegram_test_tls
            tls=telegram_test_tls(ca_file)
        else:
            tls,_=telegram_tls()
        verify_wheel(root/WHEEL)
        with (root/"de440s.bsp").open("rb") as kernel:
            if hashlib.file_digest(kernel,"sha256").hexdigest()!=KERNEL_SHA:
                raise ValueError("Ephemeris identity mismatch")
        def client(transport):
            return stack.enter_context(httpx.Client(transport=transport,timeout=4,trust_env=False,follow_redirects=False))
        tg=DailyTelegram(client(telegram_transport(tls,"laptop-beta")),(root/"bot.key").read_text().strip(),a,gate,stopped,api_base)
        review=LiveReview(gateway,key,a,tg,
            lambda q,d,**limit:lookup(q,d,root/"de440s.bsp",root/WHEEL,structured=a.profile=="daily",**limit),
            lambda rule,year:anniversary(rule,year,root/"de440s.bsp",root/WHEEL,diagnostics=True))
        review.journal_application=journal_application
        review.configure_conflict_router()
        review.configure_study()
        review.configure_lunar_continuity()
        review.configure_daily_notices()
        review.configure_arogya()
        from dincharya.chintan import Chintan
        if review.daily_notices and Chintan.installed(gateway):
            review.chintan=Chintan(review)
        review.configure_vittiya()
        reliability.configure(review)
        from dincharya.telegram_cursor import Queue
        queue=Queue(gateway,a.owner,a.bot,gate) if review.reliable and Queue.installed(gateway) else None

        def finished(update):
            if queue is None:
                gate("ack",update+1)
            else:
                queue.ack(update)

        review.tg=tg
        reliability.resume_pause(review,time.monotonic())
        review.host_status,review.approval_end=root/"host-status.json",a.end
        review.algorithm_provenance=gateway.execute(
            "SELECT to_regprocedure('beta.ui_lunar_preview_source(bigint,bigint,uuid)') IS NOT NULL").fetchone()==(True,)
        options={**({"learning":True} if review.study is not None else {}),**({"buttons":True} if review.daily_notices else {}),
                 **({"hold":True} if review.reliable else {})}
        deliver=(recovery.worker(worker,tg.reminder,a.owner,a.bot,**options) if journal_application
                 else lambda:deliver_due(worker,tg.reminder,a.owner,a.bot))
        route=stack.enter_context(signed_route(key,client(httpx.HTTPTransport(retries=0,trust_env=False))))
        gate("start")
        from dincharya.actions import Inbox
        inbox=Inbox(review,lambda:datetime.now(timezone.utc)) if review.reliable and Inbox.installed(gateway) else None
        if inbox is None:
            tg.verify()
        else:
            review.exact_overlaps=True
            stack.callback(lambda:tg.reading and tg.reading.shutdown(wait=False,cancel_futures=True))
            tg.meanwhile=lambda:inbox.serve(stopped)
        online,retry,refusals,read_after,told=inbox is None,0,0,0,None

        def tell(state,code=None):
            """For the app and the log: whether Telegram works."""
            nonlocal told
            if inbox is not None and told!=(state,code):
                told=state,code
                gateway.execute("SELECT beta.app_telegram(%s,%s,%s,%s)",(a.owner,a.bot,state,code))
                if state=="refused":
                    print(f"operation=telegram_refused status={code}",file=sys.stderr,flush=True)

        def pause(error):
            """Seconds until the next look, longer with each refusal in a row."""
            nonlocal refusals
            if not telegram_answered(error):
                tell("away")
                return AWAY
            refusals+=1
            tell("refused",error.response.status_code)
            return REFUSED[min(refusals,len(REFUSED))-1]

        def away(error):
            """With the app's inbox, a Telegram that cannot be reached or refuses does not end the runtime. It serves the app and looks again."""
            nonlocal online,retry
            if inbox is None:
                return False
            if online or not retry:
                model_failure(error,"telegram_away")
            online,retry=False,time.monotonic()+pause(error)
            return True

        def connected():
            nonlocal online
            if time.monotonic()<retry:
                return False
            try:
                tg.verify()
            except httpx.HTTPError as error:
                if not away(error):
                    raise
                return False
            online=True
            return True
        interpret,pending=None,None
        if a.profile=="daily":
            try:
                provider=configured(root,tls,pin)
            except (OSError,ValueError,TypeError) as exc:
                model_failure(exc)
                provider=None
            if provider is not None:
                p=provider.profile
                def reserve():
                    return gateway.execute("SELECT beta.reserve_model_call(%s,%s,%s,%s,%s,%s)",
                        (a.owner,a.bot,pin,p.max_calls,p.max_micro_usd,p.per_call_micro_usd)).fetchone()[0]

                def meter(seq,usage):
                    return gateway.execute("SELECT beta.record_model_usage(%s,%s,%s,%s,%s,%s,%s)",
                        (a.owner,a.bot,pin,seq,usage.input_tokens,usage.output_tokens,usage.micro_usd)).fetchone()==(True,)

                interpret=(Interpretation(provider,lambda:True) if p.provider=="ollama"
                           else Interpretation(provider,reserve,meter))
                stack.callback(interpret.close)
        projection=0
        looked=time.time()
        while not stopped():
            if inbox is not None:
                inbox.serve(stopped)        # before any reminder: a receipt of the phone may wait
            if review.reliable and online and time.time()-looked>reliability.IDLE:
                online=inbox is not None and connected()
                if inbox is None:
                    tg.verify()     # the laptop slept: without a connection this ends the run before a reminder is tried
                    online=True
            looked=time.time()
            offset=gate("check")
            if offset<0:
                return
            if worker.execute("SELECT beta.recording_ready()").fetchone()!=(True,):
                raise RuntimeError("Release requires inspection")
            if time.monotonic()>=projection:
                review.not_projected=roll_forward(worker)
                projection=time.monotonic()+3600
            if not online and not connected():
                time.sleep(0.1)
                continue
            if reliability.may_send(tg,time.monotonic()):
                deliver()
            reliability.send_trouble(review,time.monotonic())
            review.send_unified_notice()
            review.send_lunar_notice()
            review.send_daily_notice()
            if gate("check")<0:
                return
            if pending is not None:
                job, original, deadline=pending
                if job is not None and not job.done() and time.monotonic()<deadline:
                    time.sleep(0.2)
                    continue
                if stopped():
                    return
                interpret.record_usage(job)
                try:
                    review.model_result(original,job,datetime.now(timezone.utc))
                except (Unconfirmed,httpx.HTTPError) as error:
                    if not review.reliable:
                        raise
                    reliability.unconfirmed(review,original["update_id"],error)
                finished(original["update_id"])
                pending=None
                continue
            if time.monotonic()<read_after:
                time.sleep(0.2)
                continue
            try:
                batch=queue.poll(tg,offset) if queue else tg.poll(offset)
            except httpx.HTTPError as error:
                if inbox is not None and telegram_answered(error) and error.response.status_code==409:
                    read_after=time.monotonic()+pause(error)    # another reader: nothing was read here, and sending still works
                    continue
                if not away(error):
                    raise
                continue
            refusals=0
            tell("ok")
            if stopped():
                return
            if batch is None:
                continue
            if not isinstance(batch,list) or len(batch)>1:
                raise ValueError("Unexpected polling batch")
            gap=reliability.looked(review,not batch)
            for update in batch:
                if not positive(update.get("update_id")) or update["update_id"]<offset:
                    raise ValueError("Invalid update sequence")
                try:
                    pending=dispatch(review,tg,update,datetime.now(timezone.utc),route,interpret,gap)
                except reliability.AskAgain as error:
                    model_failure(error,"off_answer")
                    break
                except (Unconfirmed,httpx.HTTPError) as error:
                    if not review.reliable:
                        raise
                    reliability.unconfirmed(review,update["update_id"],error)
                    pending=None
                if pending is None:
                    finished(update["update_id"])


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--authorized-root",type=Path)
    p.add_argument("--revision")
    p.add_argument("--host")
    p.add_argument("--custody-root",type=Path)
    p.add_argument("--custody-sha256")
    args=p.parse_args(argv)
    if not args.authorized_root:
        if args.custody_root or args.custody_sha256:
            p.error("Custody requires an explicitly authorized release root")
        return
    try:
        if not args.authorized_root.is_absolute():
            raise ValueError("Absolute approval root required")
        if (args.custody_root is None)!=(args.custody_sha256 is None):
            raise ValueError("Both custody root and reviewed digest are required")
        if args.custody_root is None:
            run(args.authorized_root,args.revision,args.host)
        else:
            from dincharya.daily_launcher import provision
            with provision(args.authorized_root,args.custody_root,args.custody_sha256,args.revision,args.host) as custody:
                run(args.authorized_root,args.revision,args.host,recovery=custody)
    except Exception as exc:
        text="Daily release stopped: "+safe_exception_class(exc)
        if isinstance(exc,httpx.HTTPError) and not telegram_answered(exc):
            print(text,file=sys.stderr,flush=True)
            raise SystemExit(NO_TELEGRAM) from None
        raise SystemExit(text) from None


if __name__=="__main__":
    main()
