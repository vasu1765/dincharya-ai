"""Owner settings review using the existing gateway receipt transport."""
from datetime import datetime, time
import re
from uuid import UUID

from dincharya.attended_gateway import identity, positive, private
from dincharya.lunar_intent import Clarify
from dincharya.preferences import ENUMS, FIELDS, PreferenceSnapshot
from dincharya.recurring_intent import notification

LABELS = {
    "en": ("Settings", "not set", "Applies to new schedules only.", "Confirm", "Reject"),
    "hi": ("सेटिंग्स", "तय नहीं", "केवल नए कार्यक्रमों पर लागू।", "पुष्टि", "अस्वीकार"),
    "hinglish": ("Settings", "set nahi hai", "Sirf naye schedules par lagu.", "Confirm", "Reject"),
}
# field: (plain name, what it does, values in words, an example value, values offered as buttons)
EXPLAIN = {
    "reminder_offsets": ("Usual reminders", "When I remind you if a request doesn’t say.",
                         "none, at start, or times before such as 15 minutes before, 1 hour before (up to 7 days, at most nine)",
                         "1 hour before, 15 minutes before", ("none", "at start", "15 minutes before", "1 hour before")),
    "default_duration": ("Usual length", "How long an activity lasts if a request doesn’t say.",
                         "1 to 1440 minutes, or point for no length", "45", ("point", "30", "45", "60")),
    "language": ("Language", "The language of settings, confirmation buttons, help and day choices.", "en, hi or hinglish", "hinglish", ("en", "hi", "hinglish")),
    "lunar_convention": ("Lunar month names", "Purnimanta months end at the full moon, Amanta months at the new moon. "
                         "It only changes the month name of Krishna dates.", "purnimanta or amanta", "purnimanta", ("purnimanta", "amanta")),
    "intercalation": ("Extra lunar months", "Whether lunar schedules use ordinary months, the extra Adhika month, or both.",
                      "ordinary, adhika or both", "ordinary", ("ordinary", "adhika", "both")),
    "repeat_policy": ("Tithi on two days", "What to do when one Tithi is present at two sunrises.",
                      "review (leave the date out), first (use the first day) or last (use the second day)", "first", ("review", "first", "last")),
    "birth_basis": ("Lunar birthdays", "Which Tithi of the birth date counts: the one at the moment of birth, or the one at sunrise.",
                    "instant or sunrise", "sunrise", ("instant", "sunrise")),
    "observance_preferences": ("Festival traditions", "Reserved for later. It can’t be changed yet.", "", "", ()),
    "location": ("Place", "The place used for sunrise and Tithi. Only Delhi is available.", "delhi", "delhi", ()),
    "timezone": ("Timezone", "The timezone of every time I show. Only Indian Standard Time is available.", "Asia/Kolkata", "Asia/Kolkata", ()),
    "morning_message": ("Morning message", "One message each morning with your day, study that is due, sunrise and the Tithi.",
                        "off, or a time such as 7:00 AM", "7:00 AM", ("6:00 AM", "7:00 AM", "8:00 AM", "off")),
}


def fields(review):
    """The settings this installation has. The morning message needs e0040_00."""
    return [field for field in EXPLAIN if field != "morning_message" or getattr(review, "daily_notices", False) is True]


def day_time(value):
    """"7:00 AM", "7 pm" or "19:00" as "HH:MM", else None."""
    m = re.fullmatch(r"(\d{1,2})(?::(\d\d))? ?([ap])\.?m\.?|(\d{1,2}):(\d\d)", value.strip(), re.I)
    if m is None:
        return None
    hour, minute = int(m[1] or m[4]), int(m[2] or m[5] or 0)
    if m[3]:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + 12 * (m[3].lower() == "p")
    return f"{hour:02d}:{minute:02d}" if hour < 24 and minute < 60 else None


def name_of(field):
    return EXPLAIN[field][0] if field in EXPLAIN else field


def load_preferences(review, request=None):
    epoch, revision, values = review.conn.execute(
        "SELECT * FROM beta.ui_preferences(%s,%s,%s)",
        (review.owner, review.bot, request)).fetchone()
    return PreferenceSnapshot(owner_scope=str(epoch), revision=revision, settings=values)


def reply_language(review):
    if not getattr(review, "daily_notices", False):
        return "en"
    return load_preferences(review).settings.get("language", "en")


def change_value(settings, field, value):
    if field not in FIELDS and field != "morning_message":
        raise Clarify("I don’t know that setting. See the names in /settings.")
    updated = dict(settings)
    if value == "unset" or (field == "morning_message" and value.casefold() == "off"):
        updated.pop(field, None)
    elif field == "morning_message" and day_time(value):
        updated[field] = day_time(value)
    elif field in ENUMS and value in ENUMS[field]:
        updated[field] = value
    elif field == "default_duration" and (value == "point" or re.fullmatch(r"[0-9]{1,4}", value)
                                           and 1 <= int(value) <= 1440):
        updated[field] = None if value == "point" else int(value)
    elif field == "reminder_offsets":
        updated[field] = notification(value)
    elif (field, value) in {("location", "delhi"), ("timezone", "Asia/Kolkata")}:
        updated[field] = value
    else:
        raise Clarify(f"I can’t use that value for {field}. Possible values: {EXPLAIN[field][2] or 'none yet'}.")
    return updated


def display(value, unset, field=None):
    if value is None:
        return unset
    if isinstance(value, (list, tuple)):
        from dincharya.daily_queries import reminder_text
        return reminder_text(value)
    if field == "default_duration":
        return f"{value} min"
    return str(value)


def shown(settings, field, unset):
    """The saved value in words. A usual length can be saved as "no length"."""
    if field == "default_duration" and field in settings and settings[field] is None:
        return "point (no length)"
    if field == "morning_message":
        from dincharya.telegram_ui import clock
        return clock(time.fromisoformat(settings[field])) if field in settings else "off"
    return display(settings.get(field), unset, field)


def settings_lines(settings, unset, names):
    return [f"{name_of(field)} ({field}) · {shown(settings,field,unset)}" for field in names if field != "observance_preferences"]


def morning_effect(value):
    if value is None:
        return "No morning message from now on."
    from dincharya.feedback_intent import IST
    late = f"{datetime.now(IST):%H:%M}" >= value
    return "It comes every day at this time, or later that day if I was off." + (" If today’s was not sent yet, it comes when you confirm." if late else "")


def explain_setting(field, settings, unset):
    """(what it does, its values and an example, value buttons)."""
    name, purpose, values, example, choices = EXPLAIN[field]
    lines = [f"{name} ({field})", purpose, f"Now: {shown(settings,field,unset)}"]
    if values:
        lines += [f"Values: {values}. unset clears it.", f"Example: /settings set {field} {example}"]
    return "\n".join(lines), [(value, f"/settings set {field} {value}") for value in choices]


def settings_message(review, request, text, now=None):
    said = re.fullmatch(r"/settings (arogya|vittiya) (on|off)", " ".join(text.casefold().split()))
    if said and getattr(review, said[1], None) is not None:
        return switch_domain(review, request, said[1], said[2] == "on")
    snapshot = load_preferences(review, request if text.startswith("/settings set ") else None)
    settings = snapshot.settings
    heading, unset, effect, _, _ = LABELS[settings.get("language", "en")]
    names = fields(review)
    if text == "/settings":
        return review.answer(request, "\n".join([heading, *settings_lines(settings,unset,names), "",
            effect + (" The morning message changes at once." if "morning_message" in names else ""),
            "Change one: /settings set FIELD VALUE, for example /settings set default_duration 45",
            "What each one does: /settings help"]), "settings")
    parts = text.split(maxsplit=3)
    if parts[1:] == ["help"]:
        return review.answer(request, "\n".join(["What each setting does", *(
            f"{name} ({field}): {purpose}" for field in names if field != "observance_preferences" for name, purpose, *_ in [EXPLAIN[field]]),
            "", "Send /settings and a name for its values and an example, such as /settings default_duration"]), "settings")
    if len(parts) in (2, 3) and parts[-1] in names and (len(parts) == 2 or parts[1] == "set"):
        answer, choices = explain_setting(parts[-1], settings, unset)
        ask = getattr(review, "ask", None)
        if choices and now is not None and ask is not None:
            return ask(request, answer, [choices[n:n+2] for n in range(0,len(choices),2)], now)
        return review.answer(request, answer, "settings")
    if len(parts) != 4 or parts[1] != "set":
        return review.reply(request, "Use /settings set FIELD VALUE, for example /settings set default_duration 45. "
                                     "/settings help explains every setting.")
    _, _, field, value = parts
    try:
        values = change_value(settings, field if field in names else "", value)
    except Clarify as exc:
        return review.reply(request, str(exc))
    if field == "morning_message":
        effect = morning_effect(values.get(field))
    return propose_settings(review, request, snapshot, values,
        f"{heading}\n{name_of(field)} ({field}) · {shown(settings,field,unset)} → {shown(values,field,unset)}\n{effect}")


def switched(settings, domain, on):
    """The optional parts that are on after switching `domain`. The others stay."""
    return sorted({*settings.get("enabled_domains", ())} - {domain} | ({domain} if on else set()))


def switch_domain(review, request, domain, on):
    name = "Routines" if domain == "arogya" else "Bills"
    snapshot = load_preferences(review, request)
    if on == (domain in snapshot.settings.get("enabled_domains", ())):
        return review.reply(request, f"{name} are already {'on' if on else 'off'}.")
    return propose_settings(review, request, snapshot, {**snapshot.settings, "enabled_domains": switched(snapshot.settings, domain, on)},
                            f"{name}: {'off → on' if on else 'on → off'}. Existing schedules and reminders stay as they are.")


def propose_settings(review, request, snapshot, values, text):
    """Preview one complete new settings revision. Used by calendar and learning settings."""
    _, _, _, confirm, reject = LABELS[snapshot.settings.get("language", "en")]
    desired = PreferenceSnapshot(owner_scope=snapshot.owner_scope, revision=snapshot.revision+1, settings=values)
    row = review.conn.execute(
        "SELECT * FROM beta.ui_draft_preference(%s,%s,%s,%s,%s::jsonb)",
        (review.owner,review.bot,request,snapshot.revision,desired.settings_json())).fetchone()
    if row is None:
        return review.reply(request,"That is already your setting. /settings shows all of them.")
    token,ticket = row
    review.emit(ticket,"sendMessage",dict(chat_id=review.owner,text=text,
        reply_markup={"inline_keyboard":[[{"text":confirm,"callback_data":f"pref/yes/{token}"},
                                           {"text":reject,"callback_data":f"pref/no/{token}"}]]}))
    return "preview"


def settings_callback(review, request, query):
    message = query.get("message")
    if (not isinstance(message,dict) or not identity(query.get("from"),review.owner,False)
            or not private(message.get("chat"),review.owner) or not identity(message.get("from"),review.bot,True)
            or not positive(message.get("message_id"))):
        return "denied"
    try:
        _, action, raw = query["data"].split("/")
        token = UUID(raw)
        if str(token) != raw or action not in ("yes","no"):
            return "denied"
    except ValueError:
        return "denied"
    args = (review.owner,review.bot,token,message["message_id"],action=="yes")
    journal = getattr(review,"journal_application",None)
    if journal is not None:
        outcome = journal.decide_preference(*args)
    else:
        outcome, = review.conn.execute("SELECT beta.ui_decide_preference(%s,%s,%s,%s,%s)",args).fetchone()
    if outcome is None:
        return "denied"
    text = {
        "applied":"Settings approved and saved. They apply to new schedules.",
        "rejected":"Change rejected. Your settings stay as they were.",
        "expired":"This settings preview expired. Please send the change again.",
        "stale":"Your settings changed since this preview. Open /settings and try again.",
    }[outcome]
    if outcome == "applied" and ("(morning_message)" in str(message.get("text")) or str(message.get("text")).startswith(("Routines: ", "Bills: "))):
        text = "Settings approved and saved."
    return review.reply(request, text + (saved_policy(review) if outcome == "applied" else ""))


def saved_policy(review):
    """Everything now in force. The change is already saved, so a failed read only shortens the reply."""
    try:
        settings = load_preferences(review).settings
        unset = LABELS[settings.get("language","en")][1]
        lines = ["", "", "Now in force", *settings_lines(settings,unset,fields(review))]
        if settings.get("learning") or "adhyayan" in settings.get("enabled_domains", ()):
            from dincharya.adhyayan.gateway import DEFAULTS, _settings_text
            lines += ["", _settings_text({**DEFAULTS, **settings.get("learning",{})}, "adhyayan" in settings.get("enabled_domains",()))]
        if "arogya" in settings.get("enabled_domains", ()):
            lines += ["", "Routines: on"]
        if "vittiya" in settings.get("enabled_domains", ()):
            lines += ["", "Bills: on"]
        return "\n".join(lines)
    except Exception:
        return " Open /settings to see them."
