"""Separately approved civil preview and clarification trial."""
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import asyncio
import json
import re
import time
from zoneinfo import ZoneInfo

from .model import Case, Refused, Turn
from .runner import ObservedOutcome, Runner, associated_controls
from .transport import Button, Message, RestrictedTelegram


MISSING_TIME = "What time should it start in IST? Include the activity and date in your reply."
IST = ZoneInfo("Asia/Kolkata")


@dataclass(frozen=True)
class PreviewPlan:
    day: date
    tag: str

    def __post_init__(self):
        if not re.fullmatch(r"[a-f0-9]{12}", self.tag):
            raise Refused("Preview tag must contain exactly 12 lowercase hexadecimal digits")

    def cases(self):
        cases = []
        for name, mode, clock in (("Preview", "preview", "02:10"), ("Clarify", "conversation", "02:20")):
            title = f"UAT {self.tag} {name}"
            request = f"Schedule {title} on {self.day.isoformat()}"
            turns = [Turn("send", request, "clarify")] if mode == "conversation" else []
            turns.extend((Turn("send", f"{request} at {clock}; none; point", "preview"), Turn("reject", "", "rejected")))
            cases.append(Case(f"LIVE-{name.upper()}-01", "civil preview", ("SCH-04", "NLP-03"), name,
                              "Approved owner and an idle chat with no pending review", mode, tuple(turns),
                              ("send", "reject"), ("confirm", "mutate"), 18, "Temporary proposal only",
                              "Reject only the associated proposal", "deterministic"))
        return tuple(cases)

    def title(self, case):
        return f"UAT {self.tag} " + ("Clarify" if case.mode == "conversation" else "Preview")

    def manifest(self, target, expires):
        return {"scope": "uat-civil-preview-v1", "target": vars(target), "expires": expires,
                "day": self.day.isoformat(), "tag": self.tag,
                "cases": [{"id": case.id, "turns": [vars(turn) for turn in case.turns]} for case in self.cases()],
                "permitted_actions": ["send_exact_civil_inputs", "read_target_replies", "reject_exact_preview"],
                "spacing_seconds": 6, "max_seconds": 180, "max_rejections": 2}


def approve_preview(raw, digest, target, now=None):
    if sha256(raw).hexdigest() != digest:
        raise Refused("Approval digest differs")
    try:
        data = json.loads(raw)
        expiry = datetime.fromisoformat(data["expires"])
        plan = PreviewPlan(date.fromisoformat(data["day"]), data["tag"])
    except (ValueError, KeyError, TypeError) as exc:
        raise Refused("Invalid preview trial manifest") from exc
    now = now or datetime.now(timezone.utc)
    if (expiry.utcoffset() is None or not timedelta(0) < expiry - now <= timedelta(hours=1)
            or not 1 <= (plan.day - now.astimezone(IST).date()).days <= 14):
        raise Refused("Preview approval or proposed date is outside its window")
    if data != plan.manifest(target, data["expires"]):
        raise Refused("Approval does not match the exact preview trial")
    return plan, expiry


def preview_matches(text, title, day, clock):
    local = datetime.combine(day, datetime.strptime(clock, "%H:%M").time(), tzinfo=IST)
    expected = f"{title}\nOnce · {local:%d %b %Y · %I:%M %p} IST\nReminders: none"
    return text == expected


class PreviewTelegram(RestrictedTelegram):
    """Expose only exact cancellation on a fresh reviewed, fixed civil preview."""

    def __init__(self, *args, plan, callback_type, callback_request, callback_timeout, **kwargs):
        super().__init__(*args, **kwargs)
        self.plan = plan
        self.callback_type, self.callback_request = callback_type, callback_request
        self.callback_timeout = callback_timeout
        self.actions = iter((case, turn) for case in plan.cases() for turn in case.turns)

    def require_action(self, case, action, text=""):
        allowed = next(self.actions, None)
        if allowed is None or (case, action, text) != (allowed[0], allowed[1].action, allowed[1].text):
            raise Refused("Action differs from the approved preview sequence")

    async def send(self, text, *, case):
        self.require_action(case, "send", text)
        return await self._send_pinned(text)

    def buttons(self, row):
        if not row.reply_markup:
            return ()
        rows = getattr(row.reply_markup, "rows", ())
        if not rows:
            return (Button("", "", "unknown"),)
        buttons = []
        for group in rows:
            for button in group.buttons:
                action = getattr(button, "type", None)
                if not isinstance(action, self.callback_type) or action.requires_password:
                    buttons.append(Button("", "", "unknown"))
                    continue
                try:
                    buttons.append(Button(button.text, action.data.decode("ascii")))
                except UnicodeError:
                    buttons.append(Button("", "", "unknown"))
        return tuple(buttons)

    def draft(self, case, messages, anchor):
        if len(messages) != 1:
            raise Refused("Preview reply is ambiguous")
        message, controls = associated_controls(messages)
        clock = "02:20" if case.mode == "conversation" else "02:10"
        if (message.id <= anchor or message.reply_to not in (None, anchor) or message.edited
                or not preview_matches(message.text, self.plan.title(case), self.plan.day, clock)):
            raise Refused("Preview does not match approved title, date, time and silent point details")
        return message, controls["cancel"][1]

    async def reject(self, case, draft, anchor, check):
        self.require_action(case, "reject")
        if self._peer is None or anchor != self._last:
            raise Refused("Rejection requires the current outbound origin")
        current = await self._call(self._client.get_messages(self._peer, ids=draft.id))
        if (not current or current.id != draft.id or current.out or current.sender_id != self._bot_id
                or current.reply_to_msg_id != draft.reply_to or current.edit_date):
            raise Refused("Original preview changed before rejection")
        observed = Message(current.id, current.raw_text or "", self.buttons(current), current.reply_to_msg_id)
        message, reject = self.draft(case, (observed,), anchor)
        if message != draft or not reject.data.startswith("cancel/"):
            raise Refused("Cancellation does not match the observed preview")
        await self.check_idle()
        check()
        answered = True
        try:
            await self._call(self._client(self.callback_request(
                peer=self._peer, msg_id=message.id, data=reject.data.encode("ascii"))))
        except self.callback_timeout:
            # Cancellation may commit via editMessageText without a callback answer.
            answered = False
        end = time.monotonic() + case.timeout
        timing = message.text.splitlines()[1].removeprefix("Once · ")
        expected = f"Cancelled · {self.plan.title(case)}\n{timing}"
        while time.monotonic() < end:
            check()
            await self.check_idle()
            row = await self._call(self._client.get_messages(self._peer, ids=message.id))
            if (not row or row.id != message.id or row.out or row.sender_id != self._bot_id):
                raise Refused("Cancellation receipt no longer points to the preview")
            if row.edit_date:
                if row.reply_markup or row.raw_text != expected:
                    raise Refused("Unexpected edit after cancellation")
                return answered
            await asyncio.sleep(min(2, max(0, end-time.monotonic())))
        raise TimeoutError


class PreviewRunner(Runner):
    """Persist only fixed sanitized excerpts and preserve uncertainty on stop."""

    async def case(self, case, steps):
        if self.pending:
            raise Refused("A prior preview has no cancellation receipt")
        draft = anchor = None
        for turn in case.turns:
            start = time.monotonic()
            if turn.action == "reject":
                if not draft:
                    raise Refused("No exact test preview to reject")
                answered = await self.act(lambda: self.transport.reject(case, draft, anchor, self.check))
                self.pending = None
                observed, excerpt, attribution = "rejected", "Cancelled · [test activity]", "edited original"
                if not answered:
                    attribution = "edited original after callback answer timed out"
            else:
                # A timeout during preview delivery may leave a pending proposal.
                self.pending = True
                anchor = await self.act(lambda: self.transport.send(turn.text, case=case))
                messages = await self.transport.receive(anchor, case.timeout, self.check)
                if any(re.match(r"(?i)(Confirmed|Replacement confirmed|Settings approved|Future schedule cancelled)\b", m.text)
                       for m in messages):
                    raise Refused("Possible unexpected mutation in a preview trial")
                if turn.expected == "clarify":
                    if len(messages) != 1 or messages[0].buttons or messages[0].text != MISSING_TIME:
                        if len(messages) == 1 and not messages[0].buttons and messages[0].reply_to == anchor:
                            raise ObservedOutcome("DEFECT", "Threaded reply did not request a missing clock")
                        raise TimeoutError
                    self.pending = None
                    observed, excerpt = "clarify", MISSING_TIME
                    attribution = "server reply" if messages[0].reply_to == anchor else "unthreaded exact clarification shape"
                else:
                    if len(messages) == 1 and not messages[0].buttons and messages[0].text.startswith(
                            "I could not check availability for that time, so I have not prepared a confirmation."):
                        self.pending = None
                        self.in_flight = False
                        steps.append({"action": turn.text, "expected": "preview", "observed": "availability withheld",
                                      "seconds": round(time.monotonic()-start, 3),
                                      "attribution": "known availability refusal",
                                      "sanitized_text": "I could not check availability for that time, so I have not prepared a confirmation."})
                        raise ObservedOutcome("INCONCLUSIVE", "Release withheld the preview because availability was unavailable")
                    draft, _ = self.transport.draft(case, messages, anchor)
                    observed, excerpt = "preview", "[test activity]\nOnce · [approved date and time] IST\nReminders: none"
                    attribution = "fresh ID and exact test title"
            self.in_flight = False
            steps.append({"action": turn.text or "[reject exact test preview]", "expected": turn.expected,
                          "observed": observed, "seconds": round(time.monotonic()-start, 3),
                          "attribution": attribution, "sanitized_text": excerpt})
            self.persist(self.snapshot())

    @staticmethod
    def classify(case, steps):
        return "PASS" if len(steps) == len(case.turns) else "INCONCLUSIVE"
