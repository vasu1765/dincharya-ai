"""Deterministic daily commands and short-lived Panchang follow-up intent."""
from datetime import datetime, timedelta
import re
from zoneinfo import ZoneInfo

from dincharya.lunar_intent import Clarify, TITLE
from dincharya.recurring_intent import DefinitiveClarify

IST = ZoneInfo("Asia/Kolkata")
RELATIVE = {"today":0,"tomorrow":1,"yesterday":-1}
MEDIA = {"voice":"voice messages","photo":"images","video":"videos","document":"documents",
         "video_note":"videos","animation":"videos","audio":"audio files"}
DAY_WORD = re.compile(r"\b(today|tomorrow|yesterday)(?:['’]s)?\b",re.I)
LUNAR_FOLLOW = re.compile(r"\b(?:remind|schedule)\b.*\b(?:this (?:tithi|year)|next year|every year|every month|when this occur)",re.I)


CLOCK_REPLY = re.compile(r"(?:at )?(?:\d{1,2}:\d{2}(?:\s*[ap]m)?|\d{1,2}\s*[ap]m)", re.I)
INCOMPLETE_LUNAR = re.compile(r"remind me (?:when this occurs? )?(this year|next year|every year|every month)[.?!]?", re.I)
HISTORICAL_START = re.compile(r"^(?:i was (?:born|married)|birth(?:day)?|wedding|marriage)\b", re.I)
CALENDAR_CHANGE = re.compile(r"^(?:please\s+)?(?:schedule|remind|book|create|/modify|/cancel|मुझे|mujhe)\b", re.I)
OBSERVANCE = re.compile(r"ek[aā]da[sś]h?[iī]|deepa[wv]ali|d[iī]p[aā]val[iī]|rama?\s*navam[iī]|"
                        r"janm[aā]s[hṣ]?[tṭ]am[iī]|vai(?:sh|ṣ)\w*nava|smarta|"
                        r"दीपावली|रामनवमी|जन्माष्टमी|एकादशी|वैष्णव|स्मार्त", re.I)
OBSERVANCE_WINDOWS = re.compile(r"\b(?:mah[aā]d[vw][aā]da[sś]h?[iī]|p[aā]ra[nṇ]a|"
                                r"aru[nṇ]odaya|hari\s+v[aā]sara)\b|महाद्वादशी|पारण|अरुणोदय|हरि\s*वासर",re.I)


def reviewed_observance(text):
    return CALENDAR_CHANGE.match(text) and (OBSERVANCE.search(text) or OBSERVANCE_WINDOWS.search(text))


def lunar_followup(text, remembered):
    return LUNAR_FOLLOW.search(text) and (HISTORICAL_START.match(text)
        or re.search(r"tithi|(?:this|next) year|every month|when this",text,re.I)
        or remembered and text.casefold().startswith("remind me"))


def pending_clock(pending, text, now):
    if (pending and pending[0]>now.timestamp() and pending[1][0]=="clock"
            and CLOCK_REPLY.fullmatch(text.strip())):
        return pending[1][1]


def panchang_question(text, now, remembered=None):
    from dincharya.historical_intent import DATE, NUMERIC_DATE, historical_text
    q=text.strip()
    explicit=q.startswith(("/details ","/panchang"))
    if q.startswith("/details "):
        q=q[9:]
    if q.startswith("/panchang"):
        parts=q.split(maxsplit=1)
        if parts[0]!="/panchang":
            return None
        q=parts[1] if len(parts)>1 else "today"
    local=now.astimezone(IST)
    if (not explicit and "date" in q.casefold().split()
            and not re.search(r"tithi|panchang|तिथि|पंचांग",q,re.I)):
        return None
    if re.fullmatch(r"(?:what (?:is|was) )?(?:the )?(?:date )?(?:today|tomorrow|yesterday)(?:'s (?:date|tithi))?[?!.]?",q,re.I):
        word=DAY_WORD.search(q)[1].lower()
        return (local.date()+timedelta(days=RELATIVE[word])).isoformat()
    if re.fullmatch(r"(?:what is )?(?:the )?(?:tithi|date|panchang)(?: (?:now|today))?[?!.]?",q,re.I):
        return local.date().isoformat()
    if remembered and re.fullmatch(r"(?:and )?at (?:\d{1,2}:\d{2}|\d{1,2}\s*[ap]m)(?:\s*[ap]m)?[?.]?",q,re.I):
        return remembered["day"]+" "+re.sub(r"^and\s+","",q.rstrip("?."),flags=re.I)
    if DAY_WORD.search(q) and re.search(r"tithi|panchang|date",q,re.I):
        if DATE.search(q) or NUMERIC_DATE.search(q) or len(DAY_WORD.findall(q))!=1:
            raise Clarify("Give one Delhi date.")
        return DAY_WORD.sub(lambda m:(local.date()+timedelta(days=RELATIVE[m[1].lower()])).isoformat(),
                            re.sub(r"\bdate\b(?!\w)"," ",q,flags=re.I))
    if explicit or re.search(r"tithi|panchang|तिथि|पंचांग",q,re.I):
        return q
    if DATE.search(q) or NUMERIC_DATE.search(q):
        try:
            historical_text(q)
        except Clarify:
            return None
        return q
    return None


RELATIVE_DATE = re.compile(r"(?<!\w)(on\s+)?(?:(today|tomorrow)|(?:the\s+)?day\s+after\s+tomorrow)\s+(at|from)\s+", re.I)
PARSO = re.compile(r"(?<!\w)(?:parso|परसों)(?!\w)", re.I)


def civil_relative(text,now):
    if not re.match(r"schedule\s",text,re.I):
        return text
    core, sep, tail=text.partition(";")
    local=now.astimezone(IST)
    if PARSO.search(TITLE.sub(" ", core)):
        raise DefinitiveClarify("Please give an explicit date or say 'day after tomorrow'. Parso can also mean the day before yesterday.")
    match=re.fullmatch(r"(schedule\s+.+?)\s+in\s+(\d{1,3})\s+(minutes?|hours?)",core,re.I)
    if match:
        minutes=int(match[2])*(60 if match[3].lower().startswith("h") else 1)
        if not 1<=minutes<=7*1440:
            raise Clarify("Use a relative time from one minute to seven days.")
        at=local.replace(second=0,microsecond=0)+timedelta(minutes=minutes)
        core=f"{match[1]} on {at:%Y-%m-%d} at {at:%H:%M}"
    else:
        def normalize(part):
            def dated(match):
                on, word, clock_clause = match.groups()
                day = local.date() + timedelta(days=RELATIVE[word.lower()] if word else 2)
                # In a range, preserve a trailing 'on' in the title as before.
                prefix = on if on and clock_clause.casefold() == "from" else ""
                return f"{prefix}on {day.isoformat()} {clock_clause} "

            part = RELATIVE_DATE.sub(dated, part)
            return re.sub(r"(\bat\s+)(\d{1,2})\s*([ap]m)\b", r"\g<1>\2:00 \3", part, flags=re.I)

        # Leave quoted activity names intact.
        pieces = []
        end = 0
        for title in TITLE.finditer(core):
            pieces.extend((normalize(core[end:title.start()]), title[0]))
            end = title.end()
        core = "".join([*pieces, normalize(core[end:])])
    return core+sep+tail


def parse_followup(text, context, now, *, defaults=None):
    if not LUNAR_FOLLOW.search(text):
        return None
    if not context or not context.get("basis"):
        raise Clarify("Ask for one clear Delhi Panchang date or event time before scheduling this tithi.")
    raw,*options=[x.strip() for x in text.split(";")]
    pattern=r'(?:remind me(?: when this occurs?)?|schedule)\s*(?:"([^"\n]{1,60})"\s*)?(?:on this tithi\s+|this tithi\s+)?(this year|next year|every year|every month)\s+at\s+(\d{1,2}(?::\d{2})?\s*(?:am|pm)?)[.?!]?'
    match=re.fullmatch(pattern,raw,re.I)
    if not match:
        raise Clarify('Use: Remind me "Anniversary" every year at 7 AM; Purnimanta; ordinary; review')
    from dincharya.historical_intent import TIME, clock_value
    from dincharya.recurring_intent import notification
    at=match[3].strip().casefold()
    parsed_clock=TIME.fullmatch(at)
    if not parsed_clock:
        raise Clarify("Give HH:MM or a time with AM or PM.")
    clock=clock_value(parsed_clock,at)
    defaults = defaults or {}
    convention = defaults.get("lunar_convention") or "purnimanta"
    repeated = defaults.get("repeat_policy","review")
    requested = defaults.get("intercalation")
    offsets = list(defaults.get("reminder_offsets",[0]))
    seen=set()
    for option in options:
        option=option.casefold()
        if option in ("purnimanta","amanta"):
            field,convention="convention",option
        elif option in ("review","first","last"):
            field,repeated="repeated",option
        elif option in ("ordinary","adhika"):
            field,requested="intercalation",option
        else:
            field,offsets="notifications",notification(option)
        if field in seen:
            raise Clarify("Give each lunar option once.")
        seen.add(field)
    basis=context["basis"].get(convention)
    if basis is None or (requested and requested!=basis["intercalation"]):
        raise Clarify("The requested month is uncertain or its ordinary/Adhika distinction disagrees.")
    return dict(title=(match[1] or "Lunar anniversary").strip(),annual=match[2].lower()=="every year",
                monthly=match[2].lower()=="every month",
                clock=clock,offsets=offsets,rule={**basis,"repeated":repeated},
                year=now.astimezone(IST).year+(match[2].lower()=="next year"))
