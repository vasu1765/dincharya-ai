"""Isolated daily UX candidate. Only injected recording transport; no poll or HTTP client."""
from datetime import datetime, timedelta
import hmac
from uuid import UUID
from zoneinfo import ZoneInfo

from dincharya.attended_gateway import identity, positive, private
from dincharya.beta_preview import preview
from dincharya.lunar_service import sign
from dincharya.recurring_intent import gregorian_label

IST = ZoneInfo("Asia/Kolkata")
AGENDA_LIMIT = 16  # beta.ui_agenda_v2 returns at most 16 rows (0027)
STATUS = {"kept":"Change declined · original kept","removed":"Future schedule cancelled","replaced":"Replacement confirmed", "active":"Confirmed", "cancelled":"Cancelled", "expired":"Preview expired",
          "paused":"Paused", "conflict":"Time already occupied"}
NOTICE = {"kept":"Original rule kept.","removed":"Future occurrences already cancelled.","replaced":"Replacement already confirmed.", "active":"Already confirmed. To change it, request a new review.",
          "cancelled":"Already cancelled.", "expired":"This preview expired. Request a fresh one.",
          "paused":"This schedule is paused.", "conflict":"Please choose another time."}
STATUS.update(occurrence_skipped="Occurrence skipped", occurrence_moved="Occurrence moved")
NOTICE.update(occurrence_skipped="This occurrence is skipped.", occurrence_moved="This occurrence has moved.")


def when(day, clock):
    return f"{day:%d %b %Y} · {clock:%I:%M %p} IST"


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
    from dincharya.historical_panchang import HistoricalPanchang, historical_text, label
    event = historical_text(question)
    reader = HistoricalPanchang(calendar)
    value = reader.read(event)
    if detailed:
        return reader.display(event,value)
    return concise(event,value,label,devanagari=any("\u0900"<=c<="\u097f" for c in question))


def label_for_rule(rule):
    from dincharya.historical_intent import label
    ordinal=rule["tithi"]+(15 if rule["paksha"]=="krishna" else 0)
    return f"{rule['month'].title()} Māsa · {label(ordinal)} · {rule['convention'].title()}, {rule['intercalation']}"


def month_text(months):
    def name(convention):
        value=months.get(convention)
        if not value:
            return "withheld"
        return ("Adhika " if value["intercalation"]=="adhika" else "")+value["month"].title()
    return f"Māsa: {name('purnimanta')} (Purnimanta) · {name('amanta')} (Amanta)"


def concise(event,value,label,*,devanagari=False):
    if devanagari:
        names=("प्रतिपदा","द्वितीया","तृतीया","चतुर्थी","पञ्चमी","षष्ठी","सप्तमी","अष्टमी","नवमी",
               "दशमी","एकादशी","द्वादशी","त्रयोदशी","चतुर्दशी")
        def label(n):
            name="पूर्णिमा" if n==15 else "अमावस्या" if n==30 else names[(n-1)%15]
            return ("शुक्ल" if n<=15 else "कृष्ण")+" "+name
        sunrise=value["sunrise"]
        lines=[f"{event.day:%d %b %Y} · नई दिल्ली (IST)",
               "सूर्योदय पर: "+label(sunrise) if sunrise else "सूर्योदय के पास तिथि परिवर्तन है। तिथि अनिश्चित है।"]
        lines.append(month_text(value.get("sunrise_months",{})))
        if event.clock is not None:
            lines.append(month_text(value.get("months",{})))
            lines.append(f"{event.clock:%H:%M} पर: {label(value['interval']['ordinal'])}")
        for row in value["transitions"]:
            at=datetime.fromisoformat(row["at"]).astimezone(IST)
            lines.append(f"{label(row['ordinal'])} · आरम्भ {at:%H:%M}")
        return "\n".join(lines)
    sunrise = value["sunrise"]
    lines=[f"{event.day:%d %b %Y} · New Delhi (IST)",
           f"At sunrise: {label(sunrise)}" if sunrise else "Sunrise tithi withheld: the transition is too close to sunrise."]
    if "sunrise_months" in value:
        lines.append(month_text(value["sunrise_months"]))
    elif not sunrise:
        lines.append("Māsa and Paksha withheld at sunrise.")
    if event.clock is not None:
        lines.append("Event "+month_text(value.get("months",{})))
        lines.append(f"At {event.clock:%I:%M %p}: {label(value['interval']['ordinal'])}")
    for row in value["transitions"]:
        at=datetime.fromisoformat(row["at"]).astimezone(IST)
        lines.append(f"{label(row['ordinal'])} begins at {at:%I:%M %p}.")
    return "\n".join(lines)



def reminder_notes(offsets):
    return ", ".join("at start" if x==0 else f"{x} min before" for x in offsets) or "none"
def reviewed_time(day, clock, duration):
    timing = when(day, clock)
    if duration is None:
        return timing
    end = datetime.combine(day, clock) + timedelta(minutes=duration)
    return f"{timing} to {end:%d %b %Y, %H:%M} IST · {duration} min"


class Review:
    database_identity=("dincharya_beta_rehearsal","daily_gateway","daily_gateway")
    decision_reminders=False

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
        finally:
            settled=self.conn.execute("SELECT beta.ui_finish(%s,%s,%s,%s,%s)",
                (self.owner,self.bot,ticket,valid,message if valid else None)).fetchone()[0]
        if not settled:
            raise RuntimeError("UI operation requires inspection")
        return message

    def acknowledge_replay(self,body):
        response=self.record("answerCallbackQuery",body)
        if response.get("ok") is not True or response.get("result") is not True:
            raise RuntimeError("Callback acknowledgement unavailable")

    def reply(self,request,text):
        if len(text.encode("utf-16-le"))>8000:
            raise ValueError("Use a shorter response page")
        ticket,=self.conn.execute("SELECT beta.ui_reply(%s,%s,%s)",(self.owner,self.bot,request)).fetchone()
        self.emit(ticket,"sendMessage",dict(chat_id=self.owner,text=text))
        return text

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
            return reply(curated(error,"Please give an activity, date and time, or ask a Delhi tithi question."))
        a=v["activity"]
        rule=a["recurrence_rule"]
        freq=rule["frequency"]
        extended = freq == "gregorian" and getattr(self,"gregorian_recurrence",False)
        if not extended and (freq not in ("once","daily","weekly","yearly") or rule.get("interval_count")!=1):
            return reply("This recurrence needs a separate review.")
        title=a["title"]
        if not isinstance(title,str) or not title.isprintable() or not 1<=len(title)<=80:
            return reply("Please give a short activity name.")
        day=datetime.fromisoformat(rule["start_date"]).date()
        clock=datetime.strptime(a["start_time"],"%H:%M").time()
        offsets=v["offset_minutes"]
        if extended:
            recurrence = rule["summary"]
            u = {**u, "gregorian": rule["gregorian"], "explicit_offsets": a["explicit_offsets"],
                 "explicit_point": a["explicit_point"] or u.get("explicit_point",False)}
        else:
            recurrence={"once":"Once","daily":"Daily","weekly":f"Every {day:%A}","yearly":f"Every year on {day:%d %b}"}[freq]
        recurrence += gregorian_label(freq)
        duration = a.get("duration_minutes")
        if duration is not None and u.get("explicit_point"):
            return reply("Choose either a point appointment or an explicit duration.")
        if getattr(self, "daily", False):
            u, duration, offsets = self.apply_civil_preferences(u,duration,offsets)
        if duration is not None and not getattr(self, "daily", False):
            return reply("Duration needs the daily scheduling profile.")
        if duration is not None:
            if not extended and day > now.astimezone(IST).date() + timedelta(days=400):
                return reply("Duration needs a start within the 400-day scheduling horizon.")
            u = {**u, "duration_minutes": duration}
        try:
            outside_projection = extended and day > now.astimezone(IST).date()+timedelta(days=400)
            clashes=[] if outside_projection else self.overlaps(day,clock,duration)
        except Exception:
            return reply("I could not check availability for that time, so I have not prepared a confirmation. Please try again.")
        try:
            row=self.reserve_preview(u,title,freq,day,clock,offsets)
        except Exception as error:
            if not extended or getattr(error,"sqlstate",None)!="P2001":
                raise
            return reply("The first occurrence changed before the preview could be saved. Send the schedule again.")
        if row is None:
            if "change_target" in u and getattr(self,"gregorian_recurrence",False):
                return reply("Review the current rule in /rules. A rule with occurrence changes needs cancellation "
                             "before you can create a replacement series.")
            return reply("That rule is no longer active. Use /rules for the current list.")
        p,ticket,heading=row
        notes=reminder_notes(offsets)
        if outside_projection:
            notes += " · Slots will be projected when the first occurrence enters the 400-day window."
        timing = reviewed_time(day, clock, duration)
        confirm,cancel = ("Confirm","Cancel")
        if "preference_snapshot" in u:
            from dincharya.preference_review import LABELS
            _,_,_,confirm,cancel = LABELS[u["preference_snapshot"].settings.get("language","en")]
        conflict="".join(f"\nConflict: overlaps '{t}' at {a:%H:%M} ({f'{d} min' if d is not None else 'duration unspecified'})."
                         for t,a,d in clashes[:3])
        if len(clashes)>3:
            more=len(clashes)-3
            conflict+=f"\nand {more} more overlapping appointment{'s' if more>1 else ''}."
        if conflict and "change_target" in u:
            conflict+=("\nA listed appointment may be the rule being replaced. Check each one before confirming."
                       "\nThis check is advisory; confirmation is final.")
        elif conflict:
            conflict+=("\nThis appointment cannot be confirmed as drafted. Change the time or cancel."
                       "\nThis check is advisory; confirmation is final.")
        self.emit(ticket,"sendMessage",dict(chat_id=self.owner,text=f"{heading}\n{recurrence} · {timing}\nReminders: {notes}{u.get('preview_note','')}{conflict}",
            reply_markup={"inline_keyboard":[[{"text":label,"callback_data":f"{action}/{p}"}
                for label,action in ((confirm,"confirm"),(cancel,"cancel"))]]}))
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
        rows=self.conn.execute("SELECT * FROM beta.ui_agenda_v2(%s,%s,%s,%s,%s)",
                               (self.owner,self.bot,day,max(day,proposed_end.date()),False)).fetchall()
        if len(rows)>=AGENDA_LIMIT and rows[-1][1].astimezone(IST)<=proposed_end:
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
            text=f"{STATUS[status]} · {title}\n{reviewed_time(day,clock,timing[0] if timing else None)}"
            if status=="active" and self.decision_reminders:
                text+=self.committed_reminders(token)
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
            return "\nReminders not scheduled yet (outside the projection horizon): "+reminder_notes(
                [minutes for minutes,_ in rows])
        text="\nReminders: "+reminder_notes([minutes for minutes,state in rows if state=="saved"])
        missed=[minutes for minutes,state in rows if state=="elapsed"]
        return text+("\nAlready passed, not sent: "+reminder_notes(missed) if missed else "")
