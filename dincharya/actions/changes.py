"""The kinds of package W: schedules, single dates, settings, sentences, and the confirmation of a preview."""
from datetime import timedelta

from dincharya.actions import MESSAGES, Invalid, Kind, Refused
from dincharya.actions import forms
from dincharya.lunar_intent import printable

SHOWN = ("preview_id", "revision", "digest")
TIMED = ("title", "time", "repeat", "duration_minutes", "reminders_before")


# -- the fields (in the service) --------------------------------------------------------------------------------------------------
def details(fields, needed):
    """What a form says about a schedule. What is left out stays out."""
    clean = {}
    for name, read in (("title", forms.title), ("time", forms.clock), ("repeat", forms.repeat)):
        if name in fields or needed:
            clean[name] = read(fields.get(name))
    if "duration_minutes" in fields:
        minutes = fields["duration_minutes"]
        clean["duration_minutes"] = minutes if minutes is None else forms.whole(minutes, "duration_minutes", 1, 1440)
    if "reminders_before" in fields:
        clean["reminders_before"] = forms.reminders(fields["reminders_before"])
    if fields.get("replaces") is not None:
        clean["replaces"] = forms.key(fields, "replaces")
    return clean


def one_schedule(fields):
    return dict(schedule_id=forms.key(fields, "schedule_id"), revision=forms.whole(fields.get("revision"), "revision", 1, 2**31 - 1))


def check_create(fields):
    forms.only(fields, *TIMED, "replaces")
    return details(fields, True)


def check_change(fields):
    forms.only(fields, *TIMED, "replaces", "schedule_id", "revision")
    clean = one_schedule(fields) | details(fields, False)
    if not set(clean) & set(TIMED):
        raise Invalid("name at least one field that changes")
    return clean


def check_state(fields):
    forms.only(fields, "schedule_id", "revision")
    return one_schedule(fields)


def check_date(*more):
    def check(fields):
        forms.only(fields, "schedule_id", "starts", *more)
        return dict(schedule_id=forms.key(fields, "schedule_id"), **{name: forms.instant(fields, name) for name in ("starts", *more)})
    return check


def check_settings(fields):
    forms.only(fields, "revision", "values")
    return dict(revision=forms.whole(fields.get("revision"), "revision", 0, 2**31 - 1), values=forms.settings(fields.get("values")))


def check_text(fields):
    forms.only(fields, "text")
    text = fields.get("text")
    if not isinstance(text, str) or not text.strip() or len(text) > 1000 or not printable(text.strip()):
        raise Invalid("text must be one line of 1 to 1000 characters")
    return dict(text=text.strip())


def check_choice(fields):
    forms.only(fields, "choice")
    return dict(choice=forms.key(fields, "choice"))


def check_confirm(fields):
    forms.only(fields, *SHOWN)
    digest = fields.get("digest")
    if not isinstance(digest, str) or len(digest) != 64 or not set(digest) <= set("0123456789abcdef"):
        raise Invalid("digest must be that of the preview")
    return dict(preview_id=forms.key(fields, "preview_id"), revision=forms.whole(fields.get("revision"), "revision", 0, 2**31 - 1), digest=digest)


def check_decline(fields):
    forms.only(fields, "preview_id")
    return dict(preview_id=forms.key(fields, "preview_id"))


# -- schedules (in the bot) ----------------------------------------------------------------------------------------------------------
def conversation(do):
    from dincharya.actions.talk import talk
    return talk(do)


def saved(do, rule, *states):
    """The schedule as it is now."""
    row = do.conn.execute("SELECT * FROM beta.app_rules(%s,%s,%s)", (do.owner, do.bot, rule)).fetchone()
    if row is None or row[0]["state"] not in (states or ("active", "paused")):
        raise Refused("not_found", "This schedule is not there any more.")
    return row[0]


def put_away(do, fields):
    """The owner went back to the form: the older preview of this one closes."""
    if "replaces" in fields:
        close(do, fields["replaces"], "superseded")


def create(do, fields):
    talk = conversation(do)
    put_away(do, fields)
    minutes, offsets, form = fields.get("duration_minutes"), fields.get("reminders_before"), fields["repeat"]
    point = "duration_minutes" in fields and minutes is None
    if form["kind"] in forms.LUNAR:
        return create_lunar(do, talk, fields, form, minutes, point, offsets)
    talk.plan(forms.request(fields["title"], fields["time"], form, do.now, duration=minutes, offsets=offsets), do.now,
              explicit_point=point, explicit_offsets=offsets is not None)
    return talk.outcome(do, typed=True)


def create_lunar(do, talk, fields, form, minutes, point, offsets):
    from dincharya.lunar_natural import LunarIntent
    from dincharya.preference_review import load_preferences
    stored = load_preferences(talk).settings
    for name, field, words in (("convention", "lunar_convention", "how the lunar months are named"), ("months", "intercalation", "ordinary or Adhika months")):
        if not form.get(name) and not stored.get(field):
            raise Refused("needs_choice", f"Choose {words}: repeat.{name}. Settings has no choice yet.")
    talk.natural_lunar_preview(do.fresh(), LunarIntent(
        title=fields["title"], frequency=forms.LUNAR[form["kind"]], tithi=form["tithi"], paksha=form["paksha"], month=form.get("month"), clock=fields["time"],
        duration=minutes, point=point, offsets=None if offsets is None else tuple(offsets), convention=form.get("convention"), intercalation=form.get("months"),
        repeated=form.get("two_days"), approval="auto"), do.now)
    return talk.outcome(do, typed=True)


def about(preview):
    """A schedule that is no longer as the app showed it: refused, with the preview for its present state."""
    def run(do, fields):
        talk = conversation(do)
        facts = saved(do, fields["schedule_id"])
        made = preview(do, talk, facts, fields)
        if facts["revision"] != fields["revision"]:
            raise Refused("changed", "This schedule changed in the meantime. This is the change for how it is now.", made)
        return made
    return run


def change(do, talk, facts, fields):
    if facts["is_lunar"]:
        raise Refused("unsupported", "A lunar schedule can’t be changed yet. Cancel it and create the new one.")
    if facts["state"] != "active":
        raise Refused("unsupported", "This schedule is paused. Resume it first.")
    form = fields.get("repeat") or forms.form_of(facts)
    if form["kind"] in forms.LUNAR:
        raise Refused("unsupported", "To switch to a lunar schedule, cancel this one and create the lunar one.")
    put_away(do, fields)
    minutes = fields["duration_minutes"] if "duration_minutes" in fields else facts["duration"]
    offsets = fields.get("reminders_before", facts["offsets"])
    from uuid import UUID
    talk.plan(forms.request(fields.get("title", facts["title"]), fields.get("time", facts["time"]), form, do.now, duration=minutes, offsets=offsets), do.now,
              explicit_point=minutes is None, explicit_offsets=True, change_target=UUID(facts["id"]), change_revision=facts["revision"])
    return talk.outcome(do, typed=True)


def cancel(do, talk, facts, fields):
    from uuid import UUID
    talk.rule_operation(do.fresh(), "cancel", UUID(facts["id"]), facts["revision"])
    return talk.outcome(do, typed=True)


def switch(action):
    """Pausing and resuming have a review of their own in the database, without a draft."""
    def preview(do, talk, facts, fields):
        from dincharya.conflict_rule_transition import TransitionRefused
        try:
            review = talk.conflict_router.transitions.preview(facts["id"], action)
        except TransitionRefused as refused:
            if refused.reason == "conflict":
                raise Refused("overlap", "One of its dates now overlaps something else, so it can’t be resumed. Change or cancel the other appointment first.") from None
            if refused.reason == "wrong_state":
                raise Refused("unchanged", "This schedule is already " + ("paused." if action == "pause" else "active.")) from None
            raise Refused("unsupported", "A paused lunar schedule can’t start again. Cancel it and create a new one." if refused.reason == "lunar_resume_fenced" else None) from None
        before = forms.shape(facts)
        ends = "stop until you resume it." if action == "pause" else "start again."
        text = f"{action.capitalize()} {facts['title']}? Its dates and reminders {ends}\n{before['repeat_text']}"
        return talk.card(
            do, do.fresh(), dict(transition=[review.rule_id, action, review.revision, review.generation_digest, review.conflict_digest]), revision=review.revision,
            expires=do.now + timedelta(minutes=15), target=facts["id"], operation=action, schedule_id=facts["id"], title=facts["title"], text=text, before=before, after=None,
            notes=[], overlaps=[], can_confirm=True, confirm_label=action.capitalize())
    return preview


# -- single dates ----------------------------------------------------------------------------------------------------------------------
def date_change(do, fields):
    from dincharya.actions.talk import moment
    talk = conversation(do)
    facts = saved(do, fields["schedule_id"])
    if facts["state"] != "active":
        raise Refused("unsupported", "This schedule is paused. Resume it first.")
    if facts["is_lunar"]:
        raise Refused("unsupported", "Single dates of a lunar schedule can’t be changed yet.")
    places = [f"{moment(fields[name]):%Y-%m-%d %H:%M}" for name in ("starts", "to") if name in fields]
    talk.gregorian_occurrence_preview(do.fresh(), f"/{'move' if 'to' in fields else 'skip'}-occurrence {facts['id']} {' '.join(places)}")
    return talk.outcome(do, typed=True)


def date_restore(do, fields):
    from dincharya.actions.talk import moment, spoken
    talk = conversation(do)
    facts, at = saved(do, fields["schedule_id"], "active"), moment(fields["starts"])
    row = do.conn.execute("SELECT * FROM beta.ui_date_restore_draft(%s,%s,%s,%s,%s)", (do.owner, do.bot, do.fresh(), facts["id"], at)).fetchone()
    if row is None:
        raise Refused("not_found", "This date was not skipped or moved.")
    proposal, ticket, name, _, back, reason = row
    if reason:
        raise Refused(*{"past": ("past", "Its usual time is over, so it can’t go back."), "conflict": ("overlap", "Its usual time now overlaps something else."),
                        "delivery_started": ("reminder_sent", "A reminder for this date was already sent, so it can’t be changed.")}[reason])
    back = moment(back.isoformat())
    text = f"Put {name} back?\n" + (f"Now skipped: {spoken(at)}" if back == at else f"Now: {spoken(at)}\nBack to: {spoken(back)}") + "\nAll other dates stay the same."
    talk.emit(ticket, "sendMessage", dict(chat_id=do.owner, text=text, reply_markup={"inline_keyboard": [[
        {"text": "Confirm", "callback_data": f"confirm/{proposal}"}, {"text": "Keep it", "callback_data": f"cancel/{proposal}"}]]}))
    return talk.outcome(do, typed=True)


# -- settings --------------------------------------------------------------------------------------------------------------------------
def change_settings(do, fields):
    from dincharya.preference_review import LABELS, load_preferences, name_of, propose_settings, shown, switched
    talk = conversation(do)
    request = do.fresh()
    snapshot = load_preferences(talk, request)
    old, values, lines = snapshot.settings, dict(snapshot.settings), []
    heading, unset, effect, _, _ = LABELS[old.get("language", "en")]
    for name, value in fields["values"].items():
        if name == "parts":
            for part, on in value.items():
                domain = forms.PARTS[part]
                if on != (domain in values.get("enabled_domains", ())):
                    values["enabled_domains"] = switched(values, domain, on)
                    lines.append(f"{part.capitalize()}: {'off → on' if on else 'on → off'}. Existing schedules and reminders stay as they are.")
            continue
        field = forms.STORED[name]
        if value is None:
            values.pop(field, None)
        else:
            values[field] = None if value == "none" else value
        if (field in old, old.get(field)) != (field in values, values.get(field)):
            lines.append(f"{name_of(field)}: {shown(old, field, unset)} → {shown(values, field, unset)}")
    if not lines:
        raise Refused("unchanged", "These are already your settings.")
    propose_settings(talk, request, snapshot, values, "\n".join([heading, *lines, effect]))
    made = talk.outcome(do, typed=True)
    if snapshot.revision != fields["revision"]:
        raise Refused("changed", "Your settings changed in the meantime. This is the change for how they are now.", made)
    return made


# -- sentences -------------------------------------------------------------------------------------------------------------------------
def send_text(do, fields):
    talk = conversation(do)
    talk.write(fields["text"], do.now)
    return talk.outcome(do)


def choose(do, fields):
    talk = conversation(do)
    button = talk.buttons.pop(fields["choice"], None)
    if button is None:
        raise Refused("expired", "This question has expired. Please send the request again.")
    number, data, text = button
    talk.press(do.fresh(), number, data, text, do.now)
    return talk.outcome(do)


# -- the decision ------------------------------------------------------------------------------------------------------------------------
def opened(do, fields):
    return do.conn.execute("SELECT * FROM beta.app_card_open(%s,%s,%s,%s,%s)", (do.owner, do.bot, *(fields[name] for name in SHOWN))).fetchone()


def close(do, card, reason, result=None):
    from psycopg.types.json import Jsonb
    return do.conn.execute("SELECT * FROM beta.app_card_close(%s,%s,%s,%s,%s)", (do.owner, do.bot, card, reason, result and Jsonb(result))).fetchone()


def keep(do, fields, outcome, text, rule):
    """The result on the preview itself, so that it can be asked for again under another action."""
    row = rule and do.conn.execute("SELECT * FROM beta.app_rules(%s,%s,%s)", (do.owner, do.bot, rule)).fetchone()
    found = dict(type="saved", outcome=outcome, schedule_id=rule and str(rule), revision=row[0]["revision"] if row else None, text=text, repeated=False)
    close(do, fields["preview_id"], "saved", found)
    return found


def confirm(do, fields):
    """The stored number goes to the same decision as a button of Telegram. Without the right id, revision and digest there is no number."""
    import json
    why, number, button, proposal, kind, body, result, shown = opened(do, fields)
    if why == "saved" and result:
        return result | dict(repeated=True)
    found = look(do, fields)            # decided before the bot ended
    if found:
        return found
    if why:
        raise Refused(why, MESSAGES[why], again(do, kind, body, why))
    shown = json.loads(shown)
    talk = conversation(do)
    if "transition" in button:
        return confirm_switch(do, fields, talk, number, button["transition"], shown, kind, body)
    returned = talk.press(do.fresh(), number, button["yes"], shown["text"], do.now)
    from dincharya.actions.talk import OUTCOMES
    status = talk.decided or returned
    if status in OUTCOMES:
        rule = None if status == "applied" else proposal if status in ("active", "replaced") else shown["schedule_id"]
        return keep(do, fields, shown["operation"] if shown["operation"] == "other" else OUTCOMES[status], talk.said(status), rule)
    if status == "conflict":
        close(do, fields["preview_id"], "changed")
        raise Refused("overlap", talk.said(status), again(do, kind, body, "changed"))
    close(do, fields["preview_id"], "changed")
    raise Refused("changed", None, again(do, kind, body, "changed"))


def confirm_switch(do, fields, talk, number, review, shown, kind, body):
    from dincharya.conflict_rule_transition import TransitionPreview, TransitionRefused
    try:
        state = talk.conflict_router.transitions.apply(TransitionPreview(*review), number)
    except TransitionRefused as refused:
        close(do, fields["preview_id"], "changed")
        if refused.reason == "conflict":
            raise Refused("overlap", "One of its dates now overlaps something else, so it can’t be resumed.") from None
        raise Refused("changed", None, again(do, kind, body, "changed")) from None
    return keep(do, fields, *switched_to(state, shown), review[0])


def switched_to(state, shown):
    return ("paused", f"Paused · {shown['title']}") if state == "paused" else ("resumed", f"Resumed · {shown['title']}")


def look(do, fields):
    """What was already decided for this preview, or None. It only reads the decision and keeps it with the preview."""
    import json
    from dincharya.actions.talk import OUTCOMES
    from dincharya.daily_review import NOTICE, STATUS
    why, number, button, proposal, _, _, result, shown = opened(do, fields)
    if why in ("not_found", "mismatch"):
        return None
    if why == "saved" and result:
        return result | dict(repeated=True)
    shown, who = json.loads(shown), (do.owner, do.bot)
    if "transition" in button:
        rule, action = button["transition"][:2]
        row = do.conn.execute("SELECT * FROM beta.rule_transition_replay(%s,%s,%s,%s,%s)", (*who, rule, action, number)).fetchone()
        return row and keep(do, fields, *switched_to(row[0], shown), rule)
    if proposal is None:
        outcome, = do.conn.execute("SELECT beta.journal_replay_preference(%s,%s,%s,%s)", (*who, button["yes"].split("/")[2], number)).fetchone()
        return keep(do, fields, shown["operation"], "Settings saved.", None) if outcome == "applied" else None
    facts, = do.conn.execute("SELECT beta.app_draft(%s,%s,%s)", (*who, proposal)).fetchone()
    status = facts["outcome"] or (facts["state"] in ("active", "paused") and "active")
    if status not in OUTCOMES:
        return None
    return keep(do, fields, OUTCOMES[status], f"{STATUS.get(status, NOTICE[status])} · {shown['title']}", proposal if status in ("active", "replaced") else shown["schedule_id"])


def again(do, kind, body, why):
    """The same form for how everything is now, or None. A sentence is not read a second time."""
    if why not in ("expired", "changed") or kind is None or kind in ("text.send", "choice"):
        return None
    try:
        if "schedule_id" in body and "revision" in body:
            body = body | dict(revision=saved(do, body["schedule_id"])["revision"])
        if kind == "settings.change":
            from dincharya.preference_review import load_preferences
            body = body | dict(revision=load_preferences(do.review).revision)
        return KINDS[kind].run(do, {name: value for name, value in body.items() if name != "replaces"})
    except Refused:
        return None


def decline(do, fields):
    row = close(do, fields["preview_id"], "declined")
    if row is None:
        raise Refused("not_found", "This preview is not there any more.")
    number, button, was = row
    if was == "saved":
        raise Refused("saved", "This preview was already saved, so closing it changes nothing.")
    if was is None:
        withdraw(do, number, button)
    return dict(type="declined")


def withdraw(do, number, button):
    """Also the draft behind it ends. One that is over already says so itself."""
    if "no" in button:
        conversation(do).press(do.fresh(), number, button["no"], "", do.now)


KINDS = {
    "schedule.create": Kind(check_create, create), "schedule.change": Kind(check_change, about(change)), "schedule.cancel": Kind(check_state, about(cancel)),
    "schedule.pause": Kind(check_state, about(switch("pause"))), "schedule.resume": Kind(check_state, about(switch("resume"))),
    "date.skip": Kind(check_date(), date_change), "date.move": Kind(check_date("to"), date_change), "date.restore": Kind(check_date(), date_restore),
    "settings.change": Kind(check_settings, change_settings), "text.send": Kind(check_text, send_text, once=True), "choice": Kind(check_choice, choose, once=True),
    "preview.confirm": Kind(check_confirm, confirm, look=look), "preview.decline": Kind(check_decline, decline),
}
