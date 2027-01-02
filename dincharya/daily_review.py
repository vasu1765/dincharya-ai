"""Isolated daily UX candidate. Only injected recording transport; no poll or HTTP client."""
from datetime import datetime, timedelta
import hmac
import sys
from uuid import UUID
from zoneinfo import ZoneInfo

from dincharya import telegram_ui as ui
from dincharya.attended_gateway import identity, positive, private
from dincharya.beta_preview import preview
from dincharya.journal_delivery import NotSent
from dincharya.lunar_intent import printable
from dincharya.lunar_service import sign
from dincharya.recurring_intent import gregorian_label

IST = ZoneInfo("Asia/Kolkata")
AGENDA_LIMIT = 16  # beta.ui_agenda_v2 returns at most 16 rows (0027)
STATUS = {"kept":"Not changed","removed":"Future schedule cancelled","replaced":"Replacement confirmed","active":"Confirmed","cancelled":"Cancelled",
          "expired":"Preview expired","paused":"Paused","conflict":"Not saved, that time is already taken",
          "occurrence_skipped":"Skipped once","occurrence_moved":"Moved once","occurrence_restored":"Back at its usual time"}
NOTICE = {"kept":"Nothing was changed.","removed":"This schedule is already cancelled.","replaced":"This change is already confirmed.",
          "active":"Already confirmed. To change it, open /rules.","cancelled":"Already cancelled.",
          "expired":"This preview expired. Please send the request again.","paused":"This schedule is paused.",
          "conflict":"That time is already taken. Please choose another time.",
          "occurrence_skipped":"This date is skipped.","occurrence_moved":"This date has moved.",
          "occurrence_restored":"This date is back."}


def when(day, clock):
    return ui.timing(day, clock)


SAFE_UNSUPPORTED={"Historical location or calculation profile requires review",
    "Event instant falls inside a tithi transition uncertainty interval",
    "Historical lunar month needs independent review. No rule derived.",
    "Supported instant range is 1900 through 2100 UTC",
    "Instant is inside numerical transition uncertainty"}


def curated(error,fallback):
    from dincharya.lunar_intent import Clarify
    text=str(error)
    if text and (isinstance(error,Clarify) or text in SAFE_UNSUPPORTED):
        return text
    return fallback


def historical_reply(question, calendar, *, detailed=False):
    from dincharya.delhi_sun import sun_times
    from dincharya.historical_panchang import HistoricalPanchang, historical_text, label
    event = historical_text(question)
    reader = HistoricalPanchang(calendar)
    value = reader.read(event)
    value.update(sun_times(calendar.kernel,event.day,value["dawns"]))
    if detailed:
        return detailed_text(reader,event,value)
    return concise(event,value,label,devanagari=any("\u0900"<=c<="\u097f" for c in question))


def label_for_rule(rule):
    from dincharya.historical_intent import label
    ordinal=rule["tithi"]+(15 if rule["paksha"]=="krishna" else 0)
    return f"{rule['month'].title()} Māsa · {label(ordinal)} · {rule['convention'].title()}, {rule['intercalation']}"


def month_text(months):
    """The lunar month in both conventions, once when they agree."""
    def name(convention):
        value=months.get(convention)
        return ("Adhika " if value["intercalation"]=="adhika" else "")+value["month"].title() if value else "uncertain"
    purnimanta,amanta=name("purnimanta"),name("amanta")
    if purnimanta==amanta:
        return f"Lunar month: {purnimanta}"
    return f"Lunar month: {purnimanta} (Purnimanta), {amanta} (Amanta)"


def sun_text(value,words=("Sunrise","Sunset","not available")):
    """Sunrise and sunset in Delhi. A time the calculation withholds is named, never estimated."""
    def shown(name):
        at=value.get(name)
        if at is None:
            return words[2]
        at=(at+timedelta(seconds=30)).astimezone(IST)       # to the nearest minute
        return ui.clock(at)+("" if at.utcoffset()==timedelta(hours=5,minutes=30) else f" (UTC{at:%:z})")
    return f"{words[0]}: {shown('sunrise_at')} · {words[1]}: {shown('sunset_at')}"


def detailed_text(reader,event,value):
    """The detailed reply with the sun times under its date line."""
    head,_,rest=reader.display(event,value).partition("\n")
    rest=rest.replace("Sunrise Lunar month:","Lunar month at sunrise:").replace("Event Lunar month:","Lunar month at that time:")
    return f"{head}\n{sun_text(value)}\n{rest}"


def concise(event,value,label,*,devanagari=False):
    if devanagari:
        names=("प्रतिपदा","द्वितीया","तृतीया","चतुर्थी","पञ्चमी","षष्ठी","सप्तमी","अष्टमी","नवमी",
               "दशमी","एकादशी","द्वादशी","त्रयोदशी","चतुर्दशी")
        def label(n):
            name="पूर्णिमा" if n==15 else "अमावस्या" if n==30 else names[(n-1)%15]
            return ("शुक्ल" if n<=15 else "कृष्ण")+" "+name
    sunrise=value["sunrise"]
    if devanagari:
        lines=[f"{ui.day(event.day)} · नई दिल्ली (IST)",sun_text(value,("सूर्योदय","सूर्यास्त","उपलब्ध नहीं")),
               "सूर्योदय पर तिथि: "+label(sunrise) if sunrise else "सूर्योदय के पास तिथि परिवर्तन है। तिथि अनिश्चित है।"]
    else:
        lines=[f"{ui.day(event.day)} · New Delhi (IST)",sun_text(value),
               f"Tithi at sunrise: {label(sunrise)}" if sunrise else
               "Tithi at sunrise: uncertain. It changes too close to sunrise to name one."]
    if value.get("sunrise_months"):
        lines.append(month_text(value["sunrise_months"]))
    if event.clock is not None:
        tithi=label(value["interval"]["ordinal"])
        lines.append(f"{ui.clock(event.clock)} पर तिथि: {tithi}" if devanagari else f"Tithi at {ui.clock(event.clock)}: {tithi}")
        if value.get("months",{})!=value.get("sunrise_months"):
            lines.append(month_text(value.get("months",{})))
    for row in value["transitions"]:
        at=ui.clock(datetime.fromisoformat(row["at"]).astimezone(IST))
        lines.append(f"{label(row['ordinal'])} · आरम्भ {at}" if devanagari else f"{label(row['ordinal'])} begins at {at}.")
    return "\n".join(lines)


def reminder_notes(offsets):
    return ui.reminders(offsets)


def reviewed_time(day, clock, duration):
    return ui.timing(day, clock, duration)+(f" · {ui.length(duration)}" if duration else "")


def recurrence_text(rule, day, clock):
    """(how it repeats, its first dates). A one-off has neither."""
    freq=rule["frequency"]
    if freq=="once":
        return "",[]
    if freq=="gregorian":
        from dincharya.gregorian import GregorianRecurrence
        repeat=GregorianRecurrence.from_payload(rule["gregorian"])
        text,dates=repeat.summary(clock),repeat.dates(day,day+timedelta(days=min(400,(datetime.max.date()-day).days)))[:3]
    else:
        text={"daily":"Every day","weekly":f"Every {day:%A}","yearly":f"Every year on {day.day} {day:%b}"}[freq]+f" at {ui.clock(clock)}"
        step={"daily":1,"weekly":7}.get(freq)
        dates=[day+timedelta(days=step*n) for n in range(3)] if step else [day]
    return text+gregorian_label(freq),dates


def endless(rule):
    """True for a repeat without an end. An end date or a number of times is already part of the repeat text."""
    bounds=rule.get("gregorian") or {}
    return rule["frequency"]!="once" and not (bounds.get("until") or bounds.get("count"))


class Unconfirmed(Exception):
    """Telegram did not confirm a reply. The database already has it as uncertain."""


class Review:
    database_identity=("dincharya_beta_rehearsal","daily_gateway","daily_gateway")
    decision_reminders=False
    overlap_advice="It can’t be saved at this time. Choose another time or cancel."

    def __init__(self,conn,key,owner,bot,record,calendar=None):
        if (not conn.autocommit or not positive(owner) or not positive(bot) or owner==bot
                or not isinstance(key,str) or len(key)<32 or conn.execute(
                    "SELECT current_database(),current_user,session_user").fetchone()!=self.database_identity):
            raise ValueError("Scoped rehearsal connection required")
        self.conn,self.key,self.owner,self.bot,self.record,self.calendar=conn,key,owner,bot,record,calendar

    def emit(self,ticket,method,body):
        if ticket is None:
            return
        valid=False
        message=None
        failure=None
        try:
            response=self.record(method,body)
            result=response["result"]
            if method=="answerCallbackQuery":
                valid=response["ok"] is True and result is True
            else:
                message=result["message_id"]
                valid=(response["ok"] is True and positive(message) and private(result["chat"],self.owner)
                       and identity(result["from"],self.bot,True) and result.get("text")==body["text"])
                if method=="editMessageText":
                    valid=valid and message==body["message_id"] and not (result.get("reply_markup") or {}).get("inline_keyboard")
        except Exception as error:
            failure=error
        settled=self.conn.execute("SELECT beta.ui_finish(%s,%s,%s,%s,%s)",
            (self.owner,self.bot,ticket,valid,message if valid else None)).fetchone()[0]
        if isinstance(failure,NotSent) and failure.__cause__ is not None:
            raise failure                       # not Telegram: the database or the journal refused
        if not valid:
            raise Unconfirmed("UI operation requires inspection") from failure
        if not settled:
            raise RuntimeError("UI operation requires inspection")
        return message

    def remember_draft(self,u,m,proposal,message,now,offsets):
        """The live review keeps the newest preview, so that the next message can change it."""

    def remember_recurrence(self,proposal,text,offsets):
        """Keep how a previewed schedule repeats and its reminders, so its confirmation can say them again. In memory only."""
        known=self.__dict__.setdefault("recurrences",{})
        known[str(proposal)]=text,tuple(offsets)
        while len(known)>64:
            known.pop(next(iter(known)))

    def recurrence_of(self,proposal):
        return self.__dict__.get("recurrences",{}).get(str(proposal),("",()))

    def decided_text(self,status,title,proposal,day,clock,duration):
        """The edited preview: what happened, to which schedule, when it starts, and the reminders of a repeat that is saved now.
        Those of a single date come from committed_reminders."""
        repeat,offsets=self.recurrence_of(proposal)
        first=("First: " if repeat else "")+reviewed_time(day,clock,duration)
        reminders="Reminders: "+reminder_notes(offsets) if repeat and status in ("active","replaced") else ""
        return "\n".join(line for line in (f"{STATUS[status]} · {title}",repeat,first,reminders) if line)

    def without_replaced(self,clashes,rule):
        """(overlaps, whether the schedule being replaced was left out). Only the live review can tell them apart."""
        return clashes,False

    def acknowledge_replay(self,body):
        response=self.record("answerCallbackQuery",body)
        if response.get("ok") is not True or response.get("result") is not True:
            raise RuntimeError("Callback acknowledgement unavailable")

    def reply(self,request,text,rows=None):
        """One answer. `rows` of (label, callback data) become buttons."""
        text=ui.fit(text)           # a long answer is shortened with a note, never dropped
        ticket,=self.conn.execute("SELECT beta.ui_reply(%s,%s,%s)",(self.owner,self.bot,request)).fetchone()
        body=dict(chat_id=self.owner,text=text)
        if rows:
            body["reply_markup"]=ui.keyboard(rows)
        self.emit(ticket,"sendMessage",body)
        return text

    def answer(self,request,text,about=None):
        """The reply to a question, which changes nothing and asks nothing back. Telegram gets it as any other reply; the app shows only
        these as answers (dincharya/api/asking.py), with `about`, the screen of the app that shows more."""
        return self.reply(request,text)

    def clarify(self,u,text,reason,now):
        """Say what is missing. The live review adds known answers as buttons."""
        return self.reply(u["update_id"],reason)

    def handle(self,envelope,signature,now):
        if (now.utcoffset() is None or not isinstance(envelope,dict) or set(envelope)!={"command","timestamp","nonce"}
                or type(envelope["timestamp"]) is not int or abs(now.timestamp()-envelope["timestamp"])>60
                or not isinstance(signature,str) or not signature.isascii()
                or not hmac.compare_digest(sign(self.key,"command",envelope),signature)):
            return "denied"
        cmd=envelope["command"]
        if not isinstance(cmd,dict) or set(cmd)!={"operation","bot_id","recipient","update"} or cmd["operation"]!="daily_review":
            return "denied"
        u=cmd["update"]
        if not isinstance(u,dict) or set(u) not in ({"update_id","message"},{"update_id","callback_query"}) or not positive(u.get("update_id")) or envelope["nonce"]!=str(u["update_id"]):
            return "denied"
        if any(not positive(cmd[k]) or cmd[k]!=v for k,v in (("bot_id",self.bot),("recipient",self.owner))):
            return "denied"
        if set(u)=={"update_id","callback_query"}:
            return self.callback_update(u["update_id"],u["callback_query"],now)
        m=u.get("message")
        if not isinstance(m,dict) or not private(m.get("chat"),self.owner) or not identity(m.get("from"),self.owner,False):
            return "denied"
        if type(m.get("date")) is not int or not 0<=now.timestamp()-m["date"]<=60:
            return "That message expired. Please send a fresh request."
        return self.message(u,m,now)

    def message(self,u,m,now):
        def reply(text):
            return self.reply(u["update_id"],text)
        text=m.get("text")
        if not isinstance(text,str) or len(text)>1000:
            return reply("Please send one scheduling request or Panchang question.")
        from dincharya.lunar_intent import Clarify
        from dincharya.recurring_intent import calendar_word_in_civil_title
        daily = getattr(self, "daily", False)
        if self.calendar is not None and not (daily and calendar_word_in_civil_title(text)):
            from dincharya.historical_panchang import historical_route
            from prototypes.panchang.astronomy import Unsupported
            detailed=text.startswith("/details ")
            q=text[9:] if detailed else text
            if historical_route(q)=="historical_panchang":
                try:
                    answer=historical_reply(q,self.calendar,detailed=detailed)
                except (Clarify,Unsupported) as error:
                    return reply(curated(error,"Please check the date, time and Delhi location."))
                return reply(answer)
        try:
            v=u.get("schedule")         # a study plan arrives parsed
            if v is None and getattr(self,"gregorian_recurrence",False):
                from dincharya.gregorian_intent import gregorian_request, preview_gregorian
                if gregorian_request(text):
                    v=preview_gregorian(u,self.owner,now)
            if v is None:
                v=preview(u,self.owner,now,allow_calendar_title=daily)
        except (Clarify,ValueError) as error:
            return self.clarify(u,text,curated(error,"Please give an activity, date and time, or ask a Delhi tithi question."),now)
        a=v["activity"]
        rule=a["recurrence_rule"]
        freq=rule["frequency"]
        extended = freq == "gregorian" and getattr(self,"gregorian_recurrence",False)
        if not extended and (freq not in ("once","daily","weekly","yearly") or rule.get("interval_count")!=1):
            return reply("I can’t schedule that kind of repeat yet.")
        title=a["title"]
        if not isinstance(title,str) or not printable(title) or not 1<=len(title)<=80:
            return reply("Please give a short activity name.")
        day=datetime.fromisoformat(rule["start_date"]).date()
        clock=datetime.strptime(a["start_time"],"%H:%M").time()
        offsets=v["offset_minutes"]
        if extended:
            u = {**u, "gregorian": rule["gregorian"], "explicit_offsets": a["explicit_offsets"],
                 "explicit_point": a["explicit_point"] or u.get("explicit_point",False)}
        recurrence,dates=recurrence_text(rule,day,clock)
        duration = a.get("duration_minutes")
        if duration is not None and u.get("explicit_point"):
            return reply("Choose either point (no length) or a length, not both.")
        if getattr(self, "daily", False):
            u, duration, offsets = self.apply_civil_preferences(u,duration,offsets)
        if duration is not None and not getattr(self, "daily", False):
            return reply("A length can’t be saved here. Please give only a start time.")
        if duration is not None:
            if not extended and day > now.astimezone(IST).date() + timedelta(days=400):
                return reply("With a length, the first date must be within the next 400 days.")
            u = {**u, "duration_minutes": duration}
        known=True
        try:
            outside_projection = extended and day > now.astimezone(IST).date()+timedelta(days=400)
            clashes=[] if outside_projection else self.overlaps(day,clock,duration)
            if clashes and "change_target" in u:
                clashes,known=self.without_replaced(clashes,u["change_target"])
        except Exception:
            return reply("I could not check that time for overlaps, so nothing was prepared. Please try again.")
        try:
            row=self.reserve_preview(u,title,freq,day,clock,offsets)
        except Exception as error:
            if not extended or getattr(error,"sqlstate",None)!="P2001":
                raise
            return reply("The first date passed before the preview was ready. Please send the request again.")
        if row is None:
            if "change_target" in u and getattr(self,"gregorian_recurrence",False):
                return reply(self.not_replaced(u))
            return reply("That schedule is no longer active. Open /rules for the current list.")
        p,ticket,heading=row
        lines=[heading,recurrence or reviewed_time(day,clock,duration)]
        if recurrence:
            lines.append(f"First date{'s' if len(dates)>1 else ''}: {ui.days(dates)} (IST)")
            if duration:
                lines.append(f"Duration: {ui.length(duration)}, until {ui.ending(datetime.combine(day,clock),duration)}")
        lines.append("Reminders: "+reminder_notes(offsets))
        if endless(rule):
            lines.append("Ends: no end date, repeats until you cancel it")
        if outside_projection:
            lines.append("The first date is more than 400 days away. It appears in your agenda closer to the time.")
        text="\n".join(lines)+u.get("preview_note","")
        if "change_target" in u and getattr(self,"daily",False):
            text+=self.lost_changes(u["change_target"])
        confirm,cancel = ("Confirm","Cancel")
        if "preference_snapshot" in u:
            from dincharya.preference_review import LABELS
            _,_,_,confirm,cancel = LABELS[u["preference_snapshot"].settings.get("language","en")]
        if clashes:
            text+="".join(f"\nOverlaps {t} at {ui.clock(a)}"+(f" ({ui.length(d)})" if d else "") for t,a,d in clashes[:3])
            more=len(clashes)-3
            if more>0:
                text+=f"\nand {more} more overlapping appointment{'s' if more>1 else ''}"
            text+="\n"+(self.overlap_advice if known else
                        "If that is the schedule you are replacing, you can confirm. Otherwise choose another time.")
        self.remember_recurrence(p,recurrence,offsets)
        message=self.emit(ticket,"sendMessage",dict(chat_id=self.owner,text=text,
            reply_markup={"inline_keyboard":[[{"text":label,"callback_data":f"{action}/{p}"}
                for label,action in ((confirm,"confirm"),(cancel,"cancel"))]]}))
        self.remember_draft(u,m,p,message,now,v["offset_minutes"])
        return "preview"

    def overlaps(self,day,clock,duration):
        """Existing active appointments overlapping the first proposed occurrence (read-only agenda query).

        Half-open intervals [start, end): touching ends are not clashes. A proposed or existing point
        appointment (no duration) is zero-length: it clashes only at an identical start or strictly inside
        the other interval. Filtering uses absolute times in Python, so other-day rows never match."""
        if not getattr(self,"daily",False):
            return []
        proposed=datetime.combine(day,clock,IST)
        proposed_end=proposed+timedelta(minutes=duration or 0)
        # ui_agenda_v2 already returns intervals that end after the first day's midnight (an existing overnight
        # block). A proposed overnight interval also reads the following day.
        exact=getattr(self,"exact_overlaps",False)      # the span itself, from e0050 on
        if exact:
            rows=self.conn.execute("SELECT * FROM beta.ui_overlapping(%s,%s,%s,%s)",(self.owner,self.bot,proposed,proposed_end)).fetchall()
        else:
            rows=self.conn.execute("SELECT * FROM beta.ui_agenda_v2(%s,%s,%s,%s,%s)",
                                   (self.owner,self.bot,day,max(day,proposed_end.date()),False)).fetchall()
        if not exact and len(rows)>=AGENDA_LIMIT and rows[-1][1].astimezone(IST)<=proposed_end:
            # The agenda is truncated and an unseen row could still overlap: fail closed.
            raise RuntimeError("agenda truncated before the proposed interval ends")
        found=[]
        for title,starts,ends,length in rows:
            starts=starts.astimezone(IST)
            if starts==proposed or (starts<proposed_end and proposed<(ends or starts).astimezone(IST)):
                found.append((title,starts,length))
        return found

    def reserve_preview(self,u,title,freq,day,clock,offsets):
        if "duration_minutes" in u:
            p, ticket = self.conn.execute(
                "SELECT * FROM beta.ui_draft_v2(%s,%s,%s,%s,%s,%s,%s,%s::integer[],%s)",
                (self.owner,self.bot,u["update_id"],title,freq,day,clock,offsets,u["duration_minutes"])
            ).fetchone()
            return p,ticket,title
        p,t=self.conn.execute("SELECT * FROM beta.ui_draft(%s,%s,%s,%s,%s,%s,%s,%s::integer[])",
            (self.owner,self.bot,u["update_id"],title,freq,day,clock,offsets)).fetchone()
        return p,t,title

    def callback_update(self,request,q,now):
        return self.callback(q)

    def callback(self,q):
        if not isinstance(q,dict) or not identity(q.get("from"),self.owner,False):
            return "denied"
        m=q.get("message")
        if (not isinstance(m,dict) or not private(m.get("chat"),self.owner) or not identity(m.get("from"),self.bot,True)
                or not positive(m.get("message_id")) or not isinstance(q.get("id"),str) or not 0<len(q["id"])<=128):
            return "denied"
        try:
            action,raw=q["data"].split("/")
            token=UUID(raw)
            if str(token)!=raw or action not in ("confirm","cancel"):
                return "denied"
        except (ValueError,KeyError,AttributeError):
            return "denied"
        args = (self.owner,self.bot,token,m["message_id"],action=="confirm")
        journal = getattr(self,"journal_application",None)
        if journal is not None:
            row = journal.decide(*args)
        else:
            statement = ("SELECT * FROM beta.ui_decide_v2(%s,%s,%s,%s,%s)" if getattr(self, "daily", False)
                         else "SELECT * FROM beta.ui_decide(%s,%s,%s,%s,%s)")
            row = self.conn.execute(statement,args).fetchone()
        if row is None:
            return "denied"
        status,method,ticket,title,day,clock,*timing=row
        if method=="editMessageText":
            text=self.decided_text(status,title,token,day,clock,timing[0] if timing else None)
            if status=="active" and self.decision_reminders:
                text+=self.committed_reminders(token)
            elif status=="occurrence_moved":
                text+=self.move_reminders(token)
            body=dict(chat_id=self.owner,message_id=m["message_id"],text=text,reply_markup={"inline_keyboard":[]})
        elif method=="answerCallbackQuery":
            body=dict(callback_query_id=q["id"],text=NOTICE[status])
            if ticket is None and journal is not None:
                self.acknowledge_replay(body)
                return NOTICE[status]
        else:
            raise RuntimeError("Unexpected UI operation")
        self.emit(ticket,method,body)
        return NOTICE[status]

    def move_reminders(self,proposal):
        """What a date moved so near loses: the reminders whose time has passed. As for a new schedule."""
        try:
            rows=self.conn.execute("SELECT * FROM beta.ui_move_reminders(%s,%s,%s)",(self.owner,self.bot,proposal)).fetchall()
        except Exception as error:
            print(f"operation=move_reminders error={type(error).__name__}",file=sys.stderr,flush=True)
            return "\nI could not check the reminders of this date. Some may be too late to be sent."
        missed=[minutes for minutes,elapsed in rows if elapsed]
        return ("\nToo late for this date, not sent: "+reminder_notes(missed) if missed else "")+(
            "\nNo reminder will be sent for this date." if missed and len(missed)==len(rows) else "")

    def committed_reminders(self,proposal):
        # The decision and edit reservation are already committed. This optional
        # read can fail on older schemas without interrupting the reserved edit.
        try:
            rows=self.conn.execute("SELECT * FROM beta.ui_decision_reminders(%s,%s,%s)",
                                   (self.owner,self.bot,proposal)).fetchall()
        except Exception:
            return ""
        if not rows:
            return ""
        if rows[0][1]=="beyond_horizon":
            return ("\nReminders: "+reminder_notes([minutes for minutes,_ in rows])
                    +"\nThe first date is more than 400 days away. It appears in your agenda closer to the time.")
        text="\nReminders: "+reminder_notes([minutes for minutes,state in rows if state=="saved"])
        missed=[minutes for minutes,state in rows if state=="elapsed"]
        return text+("\nToo late for this date, not sent: "+reminder_notes(missed) if missed else "")
