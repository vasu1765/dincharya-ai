"""Serial test execution, deterministic evaluation and scoped proposal cleanup."""
import asyncio
import os
from datetime import datetime, timezone
import re
import time

from .model import READ, RULE_ID, RUN_ID, Refused
from .transport import MockTelegram


SHAPES = {
    "help": r"\ASchedule in IST\.",
    "status": r"\AReminders waiting to be sent: \d+\nReminders that may not have arrived: \d+",
    "date": r"\A(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday), \d{2} [A-Za-z]+ \d{4} · IST\Z",
    "settings": r"\A(?:Settings|सेटिंग्स)\nUsual reminders \(reminder_offsets\) · ",
    "availability": r"(?i)free|available|occupied|appointment|block",
    "agenda": r"\A(?:Today|Tomorrow|Next 7 days)[,:] [A-Z][a-z]{2}, \d{1,2} [A-Z][a-z]{2} [^\n]*\(IST\)(?:\n|\Z)",
    "rules": r"\A(?:You have no active schedules|Your schedules|No active schedule matches)",
    "tithi": r" · New Delhi \(IST\)\nSunrise: [^\n]+ · Sunset: [^\n]+\nTithi at sunrise: ",
    "observance": r"\AJanmashtami · reviewed observance dates",
    "withheld": r"(?i)withheld|no checked dates?|uncertain|can’t name the tithi",
    "preview": r"(?i)preview|reminders:|withheld",
    "clarify": r"(?i)please|which|choose|need|\?$",
    "rejected": r"(?i)\A(?:cancelled|rejected|nothing was saved)\b",
    "aborted": r"(?i)aborted|cleared|discarded|cancelled the unfinished request",
    "unsupported": r"(?i)unsupported|unavailable|cannot|can’t|use a daily",
    "created": r"\ACreated\b",
    "persisted": r"\APersisted\b",
    "modified": r"\AModified\b",
    "paused": r"\APaused\b",
    "resumed": r"\AResumed\b",
    "reminder": r"\AReminder observed\b",
    "cancelled": r"\ACancelled\b",
}
CONTROL = re.compile(r"(confirm|cancel)/(" + RULE_ID.pattern + ")")
READ_ONLY_CONTROLS = re.compile(r"^(?:Next|Previous|Modify [1-9][0-9]*|Cancel [1-9][0-9]*)$")
MUTATION = frozenset({"create", "persist", "modify", "pause", "resume", "cancel-rule", "reminder"})


def safe_shape(expected, text):
    return bool(re.search(SHAPES[expected], text))


def associated_controls(messages):
    candidates = [m for m in messages if m.buttons]
    if len(candidates) != 1 or len(candidates[0].buttons) != 2:
        raise Refused("Unexpected proposal controls")
    msg = candidates[0]
    controls = {}
    for button in msg.buttons:
        parsed = CONTROL.fullmatch(button.data)
        if button.kind != "callback" or not parsed:
            raise Refused("Unexpected proposal callback")
        action, identity = parsed.groups()
        label = button.label.casefold()
        if (action in controls or (action == "confirm" and label not in ("confirm", "पुष्टि"))
                or (action == "cancel" and label not in ("cancel", "reject", "keep rule", "अस्वीकार"))):
            raise Refused("Unexpected proposal button label")
        controls[action] = (identity, button)
    if set(controls) != {"confirm", "cancel"} or controls["confirm"][0] != controls["cancel"][0]:
        raise Refused("Proposal controls have different identities")
    return msg, controls


class ObservedOutcome(Exception):
    def __init__(self, disposition, reason):
        super().__init__(reason)
        self.disposition = disposition


class Runner:
    def __init__(self, transport, target, stop, *, limit=180, spacing=6, expiry=None,
                 run_id=None, mutation_approved=False, persist=None):
        self.transport, self.target, self.stop = transport, target, stop
        self.limit, self.expiry, self.spacing = limit, expiry, spacing
        self.run_id, self.mutation_approved = run_id, mutation_approved
        self.persist = persist or (lambda _: None)
        self.pending = None
        self.rules = set()
        self.last_action = None
        self.results = []
        self.unsettled = False
        self.in_flight = False
        self.disconnected = False

    def check(self):
        if (os.path.lexists(self.stop) or self.expiry and datetime.now(timezone.utc) >= self.expiry
                or time.monotonic() >= self.deadline):
            raise Refused("STOP, approval expiry or run deadline reached")

    async def act(self, action):
        if self.last_action is not None:
            while time.monotonic() < self.last_action + self.spacing:
                self.check()
                await asyncio.sleep(min(0.2, max(0, self.last_action + self.spacing - time.monotonic())))
        self.check()
        if self.transport.live:
            await self.transport.check_idle()
            self.check()
        self.last_action = time.monotonic()
        self.in_flight = True
        self.persist(self.snapshot())
        try:
            return await action()
        except BaseException:
            self.unsettled = True
            raise

    async def run(self, cases):
        self.deadline = time.monotonic() + self.limit
        active = None
        try:
            async with asyncio.timeout(self.limit):
                self.check()
                await self.transport.connect(self.target)
                for case in cases:
                    active = case
                    steps = []
                    self.results.append({"id": case.id, "category": case.category, "refs": case.refs,
                                         "state": "INCONCLUSIVE", "steps": steps})
                    self.persist(self.snapshot())
                    await self.case(case, steps)
                    self.results[-1]["state"] = self.classify(case, steps)
                    self.persist(self.snapshot())
                    active = None
        except ObservedOutcome as exc:
            self.record_stop(active, exc.disposition, str(exc))
        except Refused as exc:
            self.record_stop(active, "SAFETY ISSUE", str(exc))
        except (TimeoutError, asyncio.CancelledError, KeyboardInterrupt):
            self.record_stop(active, "INCONCLUSIVE", "Execution interrupted or timed out")
        except Exception as exc:
            # Exception messages from network/auth adapters can contain private material.
            self.record_stop(active, "INCONCLUSIVE", f"Transport or runner failed ({type(exc).__name__})")
        finally:
            try:
                async with asyncio.timeout(5):
                    await self.transport.disconnect()
                self.disconnected = True
            except Exception:
                self.record_stop(None, "INCONCLUSIVE", "Transport did not close cleanly")
            done = {row["id"] for row in self.results}
            self.results.extend({"id": case.id, "category": case.category, "refs": case.refs,
                                 "state": "NOT TESTED", "steps": []}
                                for case in cases if case.id not in done)
            self.persist(self.snapshot())
        return self.snapshot()

    def record_stop(self, case, state, reason):
        if case:
            self.results[-1].update(state=state, reason=reason)
        else:
            self.results.append({"id": "RUN", "category": "execution", "refs": [],
                                 "state": state, "reason": reason, "steps": []})

    def snapshot(self):
        return {"transport": "live" if self.transport.live else "synthetic", "results": self.results,
                "cleanup": {"disconnected": self.disconnected, "unresolved_proposal": self.pending is not None,
                            "exact_synthetic_rule_ids": sorted(self.rules),
                            "uncertain_action": self.unsettled or self.in_flight}}

    async def case(self, case, steps):
        if self.pending or self.rules:
            raise Refused("An unfinished interaction must be resolved before another case")
        is_mutation = case.mode == "mutation"
        if (self.transport.live and case.mode != "read"
                or is_mutation and (type(self.transport) is not MockTelegram or not self.mutation_approved
                                    or not self.run_id or not RUN_ID.fullmatch(self.run_id))):
            raise Refused("Case mode has no execution authority")
        for turn in case.turns:
            start = time.monotonic()
            if turn.action == "send":
                if self.pending or (case.mode == "read" and turn.text not in READ):
                    raise Refused("New message outside the permitted conversation state")
                if is_mutation:
                    raise Refused("Mutation uses exact synthetic rule actions")
                outbound = turn.text
                anchor = await self.act(lambda: self.transport.send(outbound))
            elif turn.action == "reject" and self.pending and not self.transport.live:
                outbound = "[reject associated test preview]"
                message, button = self.pending
                anchor = await self.act(lambda: self.transport.click(message, button))
            elif turn.action in MUTATION and is_mutation:
                if turn.action != "create" and len(self.rules) != 1:
                    raise Refused("Synthetic mutation requires exactly one captured rule identity")
                identity = next(iter(self.rules), "")
                outbound = f"{turn.action} {self.run_id} {identity}".rstrip()
                anchor = await self.act(lambda: self.transport.send(outbound))
            else:
                raise Refused("Action is outside the permitted conversation state")
            async with asyncio.timeout(case.timeout + 1):
                replies = await self.transport.receive(anchor, case.timeout, self.check)
            self.in_flight = False
            if not replies:
                self.unsettled = case.mode != "read" or turn.action == "reject"
                steps.append({"action": outbound, "expected": turn.expected, "observed": "timeout", "buttons": []})
                raise TimeoutError
            if not is_mutation and any(re.search(r"(?im)^Confirmed ·|^Settings approved", message.text) for message in replies):
                self.unsettled = True
                raise Refused("Possible unexpected mutation in a non-mutating scenario")
            if any(len(message.text) > 4096 for message in replies):
                raise Refused("Oversized response")
            has_buttons = any(message.buttons for message in replies)
            matches = [message for message in replies if safe_shape(turn.expected, message.text)]
            if case.mode == "read" and has_buttons:
                if (turn.expected != "rules" or self.transport.live
                        or any(button.kind != "callback" or not READ_ONLY_CONTROLS.fullmatch(button.label)
                               for message in replies for button in message.buttons)):
                    raise Refused("Unexpected controls on a read-only response")
            elif has_buttons:
                # Record unresolved state even when the controls are malformed.
                self.pending = (None, None)
                if turn.expected != "preview" or self.transport.live or is_mutation:
                    raise Refused("Unexpected controls for this step")
                message, controls = associated_controls(replies)
                if message.reply_to != anchor or message.id <= anchor:
                    raise Refused("Proposal controls are not bound to the current turn")
                self.pending = (message, controls["cancel"][1])
            if turn.action == "reject" and len(matches) == len(replies) == 1:
                if matches[0].reply_to != anchor and not (matches[0].edited and matches[0].id == self.pending[0].id):
                    raise Refused("Proposal cancellation has no associated receipt")
                self.pending = None
            if is_mutation and matches:
                if len(matches) != 1:
                    raise Refused("Ambiguous synthetic mutation receipt")
                receipt = matches[0]
                if (receipt.reply_to != anchor or receipt.run_id != self.run_id or not RULE_ID.fullmatch(receipt.rule_id or "")
                        or (turn.action != "create" and receipt.rule_id not in self.rules)
                        or (turn.action == "create" and self.rules)):
                    raise Refused("Mutation receipt does not name the exact test rule")
                self.rules.add(receipt.rule_id)
                if turn.action == "cancel-rule":
                    self.rules.remove(receipt.rule_id)
            observed = turn.expected if len(matches) == len(replies) == 1 else "ambiguous"
            if len(matches) > 1 and len({message.id for message in matches}) == 1:
                observed = turn.expected
            elif (not self.transport.live and len(replies) > 1 and matches
                  and all(not message.buttons and message.reply_to == anchor for message in replies)):
                observed = turn.expected  # synthetic threaded multipart evidence
            step = {"action": outbound, "expected": turn.expected, "observed": observed,
                    "seconds": round(time.monotonic() - start, 3),
                    "edited": any(message.edited for message in replies),
                    "response_count": len(replies), "buttons": [
                        button.label if button.label in ("Confirm", "Cancel", "Reject", "Keep rule", "Controls present")
                        else "other control" for message in replies for button in message.buttons],
                    "responses": [{"shape": turn.expected if safe_shape(turn.expected, message.text) else "unclassified",
                                   "edited": message.edited, "threaded": message.reply_to == anchor}
                                  for message in replies]}
            steps.append(step)
            self.persist(self.snapshot())
            if observed == "ambiguous":
                if self.transport.live or case.mode != "read":
                    self.unsettled = True
                    raise TimeoutError
                return
        if self.pending or self.rules:
            raise Refused("Unresolved test proposal or rule requires owner attention")

    @staticmethod
    def classify(case, steps):
        if any(step["observed"] == "ambiguous" for step in steps):
            return "INCONCLUSIVE"
        if case.classification == "unsupported":
            return "UNSUPPORTED"
        if case.classification == "subjective":
            return "PARTIAL"
        return "PASS"
