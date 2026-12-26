"""Owner settings review using the existing gateway receipt transport."""
import re
from uuid import UUID

from dincharya.attended_gateway import identity, positive, private
from dincharya.lunar_intent import Clarify
from dincharya.preferences import ENUMS, FIELDS, PreferenceSnapshot
from dincharya.recurring_intent import notification

LABELS = {
    "en": ("Settings", "Unset", "Applies to new proposals.", "Confirm", "Reject"),
    "hi": ("सेटिंग्स", "तय नहीं", "केवल नए प्रस्तावों पर लागू।", "पुष्टि", "अस्वीकार"),
    "hinglish": ("Settings", "Set nahi hai", "Sirf naye proposals par lagu.", "Confirm", "Reject"),
}


def load_preferences(review, request=None):
    epoch, revision, values = review.conn.execute(
        "SELECT * FROM beta.ui_preferences(%s,%s,%s)",
        (review.owner, review.bot, request)).fetchone()
    return PreferenceSnapshot(owner_scope=str(epoch), revision=revision, settings=values)


def change_value(settings, field, value):
    if field not in FIELDS:
        raise Clarify("Choose a field shown in /settings.")
    updated = dict(settings)
    if value == "unset":
        updated.pop(field, None)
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
        raise Clarify("That value is unsupported. Reviewed scheduling location is Delhi, Asia/Kolkata.")
    return updated


def display(value, unset):
    if value is None:
        return unset
    if isinstance(value, (list, tuple)):
        from dincharya.daily_queries import reminder_text
        return reminder_text(value)
    return str(value)


def settings_message(review, request, text):
    snapshot = load_preferences(review, request if text.startswith("/settings set ") else None)
    heading, unset, effect, _, _ = LABELS[snapshot.settings.get("language", "en")]
    if text == "/settings":
        lines = [f"{heading} · r{snapshot.revision}", "Delhi · Asia/Kolkata"]
        lines.extend(f"{field} · {display(snapshot.settings.get(field),unset)}" for field in sorted(FIELDS))
        return review.reply(request, "\n".join(lines + ["/settings set FIELD VALUE · unset resets a field", effect]))
    parts = text.split(maxsplit=3)
    if len(parts) != 4 or parts[1] != "set":
        return review.reply(request,"Use /settings set FIELD VALUE.")
    _, _, field, value = parts
    try:
        values = change_value(snapshot.settings, field, value)
    except Clarify as exc:
        return review.reply(request,str(exc))
    after = ("Point appointment" if field == "default_duration" and field in values and values[field] is None
             else display(values.get(field),unset))
    return propose_settings(review,request,snapshot,values,
        f"{heading} · r{snapshot.revision}\n{field} · {display(snapshot.settings.get(field),unset)} → {after}\n{effect}")


def propose_settings(review, request, snapshot, values, text):
    """Preview one complete new settings revision. Used by calendar and learning settings."""
    _, _, _, confirm, reject = LABELS[snapshot.settings.get("language", "en")]
    desired = PreferenceSnapshot(owner_scope=snapshot.owner_scope, revision=snapshot.revision+1, settings=values)
    row = review.conn.execute(
        "SELECT * FROM beta.ui_draft_preference(%s,%s,%s,%s,%s::jsonb)",
        (review.owner,review.bot,request,snapshot.revision,desired.settings_json())).fetchone()
    if row is None:
        return review.reply(request,"No change to review. Open /settings for current values.")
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
    return review.reply(request, {
        "applied":"Settings approved for new proposals.",
        "rejected":"Settings change rejected.",
        "expired":"Settings review expired.",
        "stale":"Settings changed. Open /settings and review again.",
    }[outcome])
