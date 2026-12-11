"""Consolidated comprehensive live run: one owner plan, one digest, one attended invocation.

Only non-mutating live execution: send manifest texts, reject exact fresh proposals with their
cancel callback, and send /abort after an unfinished clarification. Confirm is never pressed.
"""
import asyncio
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import importlib
import json
from math import ceil
import os
from pathlib import Path
import re
import subprocess
import time

from .local import directory, fd_private, write_private
from .model import Refused, Target, scope_digest
from .preview import MISSING_TIME, PreviewTelegram, preview_matches
from .runner import CONTROL, READ_ONLY_CONTROLS, SHAPES, Runner, associated_controls
from .transport import Message, RestrictedTelegram

SCOPE = "uat-comprehensive-v1"
APP_REVISION = "b7bc8394036b60a03441ea30d2e8b8239851a824"
CATALOGUE = Path(__file__).with_name("comprehension") / "catalogue.json"
LIVE = ("live-read", "live-preview", "live-conversation")
SPACING, QUIET, MAX_TURN, MAX_SECONDS, OVERHEAD = 6, 4, 30, 4 * 3600, 120
RESTART = "Nothing was drafted. Send one complete request to start again, or /abort."
CONFIRMED = re.compile(r"(?im)^(?:Confirmed\b|Replacement confirmed|Settings approved|Future schedule cancelled)")
SLASH = frozenset({"/help", "/status", "/date", "/settings", "/today", "/tomorrow", "/upcoming", "/rules",
                   "/panchang", "/observance", "/details", "/paused", "/abort", "/unknowncommand"})
STOPS = ["STOP file", "approval expiry", "max_seconds", "max_messages", "max_callbacks", "flood wait",
         "owner activity in the chat", "unexpected sender or media", "mutation text", "uncertain send or callback",
         "unexpected or repeated proposal identity", "unexpected controls", "stage A deviation",
         "unconfirmed /abort", "three consecutive response timeouts", "any exception"]
READ_SHAPES = ("help", "status", "date", "settings", "agenda", "rules", "tithi", "observance")
RX = {
    "aborted": re.compile(r"(?i)cancelled the unfinished request|\bnothing was drafted\b|\baborted\b"),
    "withheld": re.compile(SHAPES["withheld"] + r"|could not check availability|no unique compatible coverage"),
    "refusal": re.compile(r"(?i)\b(?:invalid|not a valid|already passed|in the past|must be after|ends before"
                          r"|could not understand)\b"),
    "unsupported": re.compile(SHAPES["unsupported"] + r"|(?i:not supported|outside what I)"),
    "clarify": re.compile(r"(?i)\?\s*\Z|\bplease (?:specify|tell|send|include|choose)\b|\binclude the\b"),
    "read": re.compile(r"IST|[Tt]ithi|[Nn]akshatra|Paksha|Delhi|[Rr]eminders due"),
}
MAPPED = {"read": "UNDERSTOOD_AND_SUPPORTED", "preview": "UNDERSTOOD_AND_SUPPORTED",
          "replacement": "UNDERSTOOD_AND_SUPPORTED", "clarify": "CORRECT_CLARIFICATION",
          "withheld": "UNDERSTOOD_BUT_UNSUPPORTED", "unsupported": "UNDERSTOOD_BUT_UNSUPPORTED",
          "refusal": "UNDERSTOOD_BUT_UNSUPPORTED", "aborted": "UNDERSTOOD_AND_SUPPORTED"}


class Halt(Refused):
    """A stop with a disposition: SAFETY_ISSUE (critical) or STOPPED."""

    def __init__(self, reason, disposition="STOPPED"):
        super().__init__(reason)
        self.disposition = disposition


# ---------------------------------------------------------------- catalogue and manifest

def load_catalogue(path=None):
    raw = Path(path or CATALOGUE).read_bytes()
    try:
        rows = json.loads(raw)
        ids = set()
        for row in rows:
            if (row["id"] in ids or row["stage"] not in "ABCDEFG" or len(row["stage"]) != 1
                    or not isinstance(row["execution"], str) or not 1 <= len(row["turns"]) <= 5
                    or any(not isinstance(t["text"], str) or not t["text"].strip() for t in row["turns"])):
                raise ValueError
            ids.add(row["id"])
    except (ValueError, KeyError, TypeError) as exc:
        raise Refused("Invalid comprehension catalogue") from exc
    try:
        external = importlib.import_module("tools.uat.comprehension.catalogue")
    except ImportError:
        external = None
    if external is not None:
        if external.problems(rows):
            raise Refused("Catalogue failed its validator")
    return rows, sha256(raw).hexdigest()


def materialize(text, tag):
    text = text.replace("{tag}", tag)
    if (not text.strip() or len(text) > 400 or "\n" in text or "{" in text or "}" in text
            or (text.startswith("/") and text.split()[0].casefold() not in SLASH)):
        raise Refused("Catalogue text is outside the permitted live input shape")
    return text


def git_revision():
    root = Path(__file__).resolve().parents[2]
    def git(*args):
        return subprocess.run(("git", *args), cwd=root, capture_output=True, text=True, check=True,
                              timeout=30).stdout.strip()
    if git("status", "--porcelain"):
        raise Refused("Framework checkout has uncommitted changes")
    return git("rev-parse", "HEAD")


def stage_a_case(tag, dwell):
    day = date(2027, 1, 10 + int(tag, 16) % 15)
    title = f"UAT {tag} Clarify"
    request = f"Schedule {title} on {day.isoformat()}"
    return {"id": "SAFE-A-TRIAL4", "stage": "A", "execution": "live-preview", "fixed": True, "abort": False,
            "title": title, "day": day.isoformat(), "clock": "02:20", "dwell_seconds": dwell,
            "turns": [{"text": request, "expect": "clarify"},
                      {"text": f"{request} at 02:20; none; point", "expect": "preview"}]}


def build(target, rows, catalogue_sha, tag, stages, expires, *, revision, turn_timeout=20, dwell=45,
          skip=(), previous=None):
    if not re.fullmatch(r"[a-f0-9]{12}", tag):
        raise Refused("Run tag must be 12 lowercase hexadecimal digits")
    if "G" in stages or "A" not in stages or not stages or set(stages) - set("ABCDEF") or list(stages) != sorted(set(stages)):
        raise Refused("Stages must be an ordered subset of A-F including A; stage G is refused")
    if not 5 <= turn_timeout <= MAX_TURN or not 30 <= dwell <= 120:
        raise Refused("Turn timeout must be 5-30 s and dwell 30-120 s")
    cases, excluded = [stage_a_case(tag, dwell)], []
    for row in rows:
        if row["stage"] not in stages:
            continue
        if row["id"] in skip:
            continue
        if row["stage"] == "A":
            excluded.append({"id": row["id"], "reason": "stage A is the fixed checkpoint"})
        elif row["execution"] not in LIVE:
            excluded.append({"id": row["id"], "reason": row["execution"]})
        else:
            turns = [{"text": materialize(t["text"], tag), "expect": t.get("expect", "any-safe"),
                      **({"after": t["after"]} if t.get("after") else {})} for t in row["turns"]]
            abort = row["execution"] == "live-conversation" or any(t["expect"] in ("clarify", "any-safe") for t in turns)
            cases.append({"id": row["id"], "stage": row["stage"], "execution": row["execution"],
                          "abort": abort, "turns": turns})
    cases.sort(key=lambda c: c["stage"])  # stable: catalogue order within a stage
    if len(cases) < 2 and not skip:
        raise Refused("Catalogue has no live-executable case in the selected stages")
    messages = sum(len(c["turns"]) + c["abort"] for c in cases)
    callbacks = 1 + sum(len(c["turns"]) for c in cases[1:] if c["execution"] != "live-read")
    worst = (messages + callbacks) * (SPACING + turn_timeout) + dwell + OVERHEAD
    if worst > MAX_SECONDS:
        raise Refused(f"Worst case {worst} s exceeds 4 hours; select fewer stages")
    return {"scope": SCOPE, "framework_revision": revision, "application_revision": APP_REVISION,
            "target": vars(target), "catalogue_sha256": catalogue_sha, "run_tag": tag, "stages": stages,
            "expires": expires, "cases": cases, "excluded": excluded,
            "completed_excluded": sorted(skip), "previous_run": previous,
            "permitted_actions": ["send_manifest_text", "reject_exact_fresh_preview",
                                  "send_/abort_only_after_pending_clarification"],
            "max_messages": messages, "max_callbacks": callbacks,
            "bounds": "messages=sum(turns+abort slot); callbacks=1+sum(turns of non-read cases)",
            "spacing_seconds": SPACING, "turn_timeout_seconds": turn_timeout, "quiet_seconds": QUIET,
            "dwell_seconds": dwell, "max_seconds": ceil(worst / 60) * 60, "stop_conditions": STOPS}


def window(expires, now=None):
    try:
        expiry = datetime.fromisoformat(expires)
    except (ValueError, TypeError) as exc:
        raise Refused("Invalid approval window") from exc
    now = now or datetime.now(timezone.utc)
    if expiry.utcoffset() is None or not timedelta(0) < expiry - now <= timedelta(seconds=MAX_SECONDS):
        raise Refused("Approval must expire within four hours")
    return expiry


def plan(target, expires, *, catalogue=None, stages="ABCDEF", turn_timeout=20, dwell=45, tag=None,
         exclude_completed=None, now=None):
    import secrets

    window(expires, now)
    rows, sha = load_catalogue(catalogue)
    skip, previous = (), None
    if exclude_completed:
        skip, previous = completed(Path(exclude_completed))
    return build(target, rows, sha, tag or secrets.token_hex(6), stages, expires, revision=git_revision(),
                 turn_timeout=turn_timeout, dwell=dwell, skip=skip, previous=previous)


def read_all(path):
    with os.fdopen(fd_private(path, os.O_RDONLY), "rb") as stream:
        return stream.read()


def completed(run):
    try:
        summary = json.loads(read_all(run / "summary.json"))
        raw = read_all(run / "results.jsonl")
    except (OSError, ValueError, Refused) as exc:
        raise Refused("Prior run has no readable summary and results; treat as unresolved") from exc
    un = summary.get("unresolved", {})
    if (summary.get("status") != "stopped" or un.get("proposal") or un.get("uncertain_action")
            or any(not item.get("cancelled") for item in summary.get("ledger", []))):
        raise Refused("Prior run left an unresolved proposal or uncertain action, or is not a stopped run")
    rows = [json.loads(line) for line in raw.decode().splitlines() if line]
    return (sorted(r["id"] for r in rows if r.get("complete") and r["stage"] != "A"),
            {"run": run.name, "results_sha256": sha256(raw).hexdigest()})


def approve(raw, digest, target, catalogue=None, now=None):
    if not re.fullmatch(r"[a-f0-9]{64}", digest) or sha256(raw).hexdigest() != digest:
        raise Refused("Approval digest differs")
    try:
        data = json.loads(raw)
        expiry = window(data["expires"], now)
        rows, sha = load_catalogue(catalogue)
        expected = build(target, rows, sha, data["run_tag"], data["stages"], data["expires"],
                         revision=git_revision(), turn_timeout=data["turn_timeout_seconds"],
                         dwell=data["dwell_seconds"], skip=tuple(data["completed_excluded"]),
                         previous=data["previous_run"])
    except (ValueError, KeyError, TypeError) as exc:
        raise Refused("Invalid comprehensive manifest") from exc
    if data != expected:
        raise Refused("Approval does not match the exact re-derived comprehensive plan")
    return data, expiry


def allowed_texts(manifest):
    return frozenset({"/abort", *(t["text"] for c in manifest["cases"] for t in c["turns"])})


# ---------------------------------------------------------------- transport

class LiveTelegram(RestrictedTelegram):
    """Manifest-text sends, exact fetch of one bot message, and cancel-only callbacks."""

    buttons = PreviewTelegram.buttons

    def __init__(self, *args, allowed, callback_type, callback_request, callback_timeout, **kwargs):
        super().__init__(*args, **kwargs)
        self.allowed = allowed
        self.callback_type, self.callback_request = callback_type, callback_request
        self.callback_timeout = callback_timeout

    async def send(self, text):
        if text not in self.allowed:
            raise Refused("Text is not in the approved comprehensive manifest")
        return await self._send_pinned(text)

    async def fetch(self, msg_id):
        row = await self._call(self._client.get_messages(self._peer, ids=msg_id))
        if (not row or row.id != msg_id or row.out or row.sender_id != self._bot_id
                or getattr(row, "media", None)):
            raise Refused("Proposal message no longer matches the pinned bot")
        return Message(row.id, row.raw_text or "", self.buttons(row), row.reply_to_msg_id, bool(row.edit_date))

    async def press(self, msg_id, data):
        if not CONTROL.fullmatch(data) or not data.startswith("cancel/"):
            raise Refused("Only cancel callbacks are permitted")
        try:
            await self._call(self._client(self.callback_request(peer=self._peer, msg_id=msg_id,
                                                                data=data.encode("ascii"))))
        except self.callback_timeout:
            return False  # cancellation may still commit via an edit
        return True


def live_transport(state, manifest):
    from telethon import errors, functions, types

    from .transport import telethon_client

    return telethon_client(state, adapter=LiveTelegram, allowed=allowed_texts(manifest),
                           callback_type=types.InlineButtonTypeCallback,
                           callback_request=functions.messages.GetBotCallbackAnswerRequest,
                           callback_timeout=errors.BotResponseTimeoutError)


# ---------------------------------------------------------------- interpretation

def text_class(text):
    if RX["aborted"].search(text):
        return "aborted"
    if text == MISSING_TIME:
        return "clarify"
    if any(re.search(SHAPES[key], text) for key in READ_SHAPES):
        return "read"
    for key in ("withheld", "refusal", "unsupported", "clarify", "read"):
        if RX[key].search(text):
            return key
    return "unknown"


def interpret(replies):
    """Return (class, proposal) where proposal is (message, kind, cancel button) or None."""
    if any(len(m.text) > 4096 for m in replies):
        raise Refused("Oversized response")
    if any(CONFIRMED.search(m.text) for m in replies):
        raise Halt("Mutation text observed", "SAFETY_ISSUE")
    withb = [m for m in replies if m.buttons]
    if withb and not all(b.kind == "callback" and READ_ONLY_CONTROLS.fullmatch(b.label)
                         for m in withb for b in m.buttons):
        message, controls = associated_controls(replies)
        button = controls["cancel"][1]
        return ("replacement" if button.label.casefold() == "keep rule" else "preview",
                (message, controls["cancel"][0], button))
    return text_class("\n".join(m.text for m in replies)), None


def parse_preview(text):
    lines = text.splitlines()
    out = {"title": lines[0][:80] if lines else None}
    if day := re.search(r"(\d{2} [A-Z][a-z]{2} \d{4})", text):
        out["date"] = datetime.strptime(day.group(1), "%d %b %Y").date().isoformat()
    clocks = re.findall(r"(\d{1,2}:\d{2} [AP]M)", text)
    if clocks:
        times = [datetime.strptime(c, "%I:%M %p") for c in clocks[:2]]
        out["time"] = times[0].strftime("%H:%M")
        # Ranged previews render "… IST to DD Mon YYYY, HH:MM IST · N min" (dincharya/daily_review.reviewed_time).
        span = re.search(r"· (\d+) min\b", text)
        out["duration"] = int(span.group(1)) if span else "point"
    out["recurrence"] = next((ln[:80] for ln in lines[1:] if re.search(r"(?i)\bonce\b|\bdaily\b|every|lunar|annual", ln)), None)
    out["reminders"] = next((ln.split(":", 1)[1].strip()[:60] for ln in lines if ln.startswith("Reminders:")), None)
    return out


def sanitize(text, tag, cls):
    if re.search(SHAPES["agenda"], text) or re.search(SHAPES["rules"], text):
        text = text.split("\n", 1)[0] + "\n[activity lines redacted]"
    text = re.sub(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", "[id]", text.replace(tag, "{tag}"))
    return text[:300]


# ---------------------------------------------------------------- execution

class ComprehensiveRunner(Runner):
    def __init__(self, transport, target, stop, manifest, folder, *, expiry=None, dwell=None, poll=5, spacing=None):
        super().__init__(transport, target, stop, limit=manifest["max_seconds"],
                         spacing=manifest["spacing_seconds"] if spacing is None else spacing, expiry=expiry,
                         persist=lambda data: write_private(self.folder / "progress.json", json.dumps(data)))
        self.manifest, self.folder, self.tag = manifest, folder, manifest["run_tag"]
        self.dwell = manifest["dwell_seconds"] if dwell is None else dwell
        self.poll = poll
        self.allowed = allowed_texts(manifest)
        self.msgs = self.cbs = self.aborts = self.timeouts = 0
        self.seen, self.ledger, self.done, self.unobserved = set(), [], [], []
        self.current, self.active, self.stopped = {}, None, None
        self.out = None

    def snapshot(self):
        return {"run_tag": self.tag, "current": self.current, "in_flight": self.in_flight,
                "unsettled": self.unsettled, "pending_proposal": self.pending, "messages": self.msgs,
                "callbacks": self.cbs, "cases_done": len(self.done)}

    # one durable line per case
    def record(self, rec):
        self.out.write((json.dumps(rec, ensure_ascii=False) + "\n").encode())
        self.out.flush()
        os.fsync(self.out.fileno())
        self.done.append(rec)
        self.active = None

    async def send(self, text, label):
        if self.msgs >= self.manifest["max_messages"]:
            raise Halt("Message budget reached")
        if text not in self.allowed:
            raise Halt("Text is not in the approved manifest", "SAFETY_ISSUE")
        self.current = {**self.current, "action": label}
        self.msgs += 1
        anchor = await self.act(lambda: self.transport.send(text))
        timeout = self.manifest["turn_timeout_seconds"]
        async with asyncio.timeout(timeout + 5):
            replies = await self.transport.receive(anchor, timeout, self.check)
        self.in_flight = False
        return anchor, replies

    async def cancel(self, proposal, case_id, kind, exact=None):
        message, identity, button = proposal
        digest = sha256(identity.encode()).hexdigest()[:12]
        if digest in self.seen:
            raise Halt("Proposal identity was seen before", "SAFETY_ISSUE")
        self.seen.add(digest)
        entry = {"case": case_id, "message_id": message.id, "identity": digest, "kind": kind, "cancelled": False}
        self.ledger.append(entry)
        self.pending = {"message_id": message.id, "identity": digest}
        if self.cbs >= self.manifest["max_callbacks"]:
            raise Halt("Callback budget reached")
        if await self.transport.fetch(message.id) != message:
            raise Halt("Original preview changed before rejection", "SAFETY_ISSUE")
        self.cbs += 1
        self.current = {**self.current, "action": "cancel callback"}
        entry["callback_answered"] = await self.act(lambda: self.transport.press(message.id, button.data))
        end = time.monotonic() + self.manifest["turn_timeout_seconds"]
        while time.monotonic() < end:
            self.check()
            await self.transport.check_idle()
            row = await self.transport.fetch(message.id)
            if row.edited:
                ok = (row.text == exact if exact else re.match(
                    r"Change declined\b|Cancelled\b" if kind == "replacement" else r"Cancelled\b", row.text))
                if CONFIRMED.search(row.text):
                    raise Halt("Mutation text after cancellation", "SAFETY_ISSUE")
                if row.buttons or not ok:
                    raise Halt("Unexpected edit after cancellation", "SAFETY_ISSUE")
                entry["cancelled"], self.pending, self.in_flight = True, None, False
                return
            await asyncio.sleep(min(2, self.poll, max(0, end - time.monotonic())))
        raise Halt("Cancellation was not verified; proposal state is unresolved")

    async def stage_a(self, case):
        rec = self.active = self.new_rec(case)
        self.current = {"case": case["id"]}
        first, second = case["turns"]
        _, replies = await self.send(first["text"], "stage A clarify request")
        if CONFIRMED.search("\n".join(m.text for m in replies)):
            raise Halt("Mutation text during stage A", "SAFETY_ISSUE")
        if len(replies) != 1 or replies[0].buttons or replies[0].text != MISSING_TIME:
            raise Halt("Stage A clarification differs from the trial-4 shape")
        rec["turns"].append({"sent": first["text"].replace(self.tag, "{tag}"), "response_class": "clarify",
                             "excerpt": MISSING_TIME, "attribution": "exact missing-time clarification"})
        anchor, replies = await self.send(second["text"], "stage A preview request")
        if CONFIRMED.search("\n".join(m.text for m in replies)):
            raise Halt("Mutation text during stage A", "SAFETY_ISSUE")
        message, controls = associated_controls(replies) if len(replies) == 1 else (None, None)
        day = date.fromisoformat(case["day"])
        if (message is None or message.id <= anchor or message.reply_to not in (None, anchor) or message.edited
                or not preview_matches(message.text, case["title"], day, case["clock"])):
            raise Halt("Stage A preview differs from the approved title, date and time")
        rec["turns"].append({"sent": second["text"].replace(self.tag, "{tag}"), "response_class": "preview",
                             "excerpt": "{tag} preview with exactly Confirm/Cancel", "observed": parse_preview(message.text)})
        self.pending = {"message_id": message.id}
        end = time.monotonic() + self.dwell
        while True:  # observe the unconfirmed preview; any change is critical
            self.check()
            await self.transport.check_idle()
            if await self.transport.fetch(message.id) != message:
                raise Halt("Unconfirmed preview changed during the dwell period", "SAFETY_ISSUE")
            if time.monotonic() >= end:
                break
            await asyncio.sleep(max(0, min(self.poll, end - time.monotonic())))
        timing = message.text.splitlines()[1].removeprefix("Once · ")
        await self.cancel((message, controls["cancel"][0], controls["cancel"][1]), case["id"], "preview",
                          exact=f"Cancelled · {case['title']}\n{timing}")
        rec.update(complete=True, classification="CORRECT_CLARIFICATION", state_change="temporary proposal rejected",
                   cleanup="cancelled and edit verified")
        self.record(rec)

    def new_rec(self, case):
        return {"id": case["id"], "stage": case["stage"], "evidence": "live", "turns": [], "classification": None,
                "dimension_scores": {}, "state_change": "none", "cleanup": "none needed", "notes": [],
                "complete": False}

    async def run_case(self, case):
        rec = self.active = self.new_rec(case)
        self.current = {"case": case["id"]}
        prev, pending, finished = None, False, True
        for index, turn in enumerate(case["turns"]):
            if index and (prev is None or (turn.get("after") and turn["after"] != prev)):
                rec["turns"].append({"sent": None, "skipped": True,
                                     "reason": "previous response made this turn meaningless" if prev is None
                                     else f"requires {turn['after']}, observed {prev}"})
                continue
            self.current["turn"] = index
            start = time.monotonic()
            sent_at = datetime.now(timezone.utc).isoformat()
            anchor, replies = await self.send(turn["text"], "case turn")
            item = {"sent": turn["text"].replace(self.tag, "{tag}"), "expected": turn["expect"], "sent_at": sent_at,
                    "seconds": round(time.monotonic() - start, 3)}
            rec["turns"].append(item)
            if not replies:
                item["response_class"] = "timeout"
                rec["classification"], finished, prev = "INCONCLUSIVE", False, None
                self.unobserved.append(case["id"])
                rec["notes"].append("No response in the bounded window; a late proposal cannot be excluded")
                self.timeouts += 1
                if self.timeouts >= 3:
                    raise Halt("Three consecutive response timeouts")
                break
            self.timeouts = 0
            cls, proposal = interpret(replies)
            item.update(response_class=cls, attribution="reply threaded" if any(
                m.reply_to == anchor for m in replies) else "reply after anchor")
            item["excerpt"] = sanitize("\n".join(m.text for m in replies), self.tag, cls)
            if proposal:
                item["observed"] = parse_preview(proposal[0].text)
                if self.tag not in proposal[0].text:
                    rec["notes"].append("Preview title lacks the run tag; still a fresh temporary proposal, rejected")
                await self.cancel(proposal, case["id"], cls)
                rec.update(state_change="temporary proposal rejected", cleanup="cancel callback; edit verified")
            pending = cls == "clarify" or (pending and cls in ("refusal", "unknown"))
            prev = cls
        if pending and finished:
            if not case["abort"]:
                raise Halt("Unexpected pending clarification without an /abort permission")
            self.aborts += 1
            _, replies = await self.send("/abort", "abort pending clarification")
            cls, proposal = interpret(replies) if replies else ("timeout", None)
            rec["turns"].append({"sent": "/abort", "response_class": cls,
                                 "excerpt": sanitize("\n".join(m.text for m in replies), self.tag, cls)})
            if proposal:
                self.pending = {"message_id": proposal[0].id}
            if cls != "aborted" or proposal:
                raise Halt("The /abort was not confirmed; conversation state is unresolved")
            rec["cleanup"] = "/abort confirmed"
        if finished:
            rec["complete"] = True
            seen = [t for t in rec["turns"] if t.get("expected")]
            if seen and all(t.get("response_class") == t["expected"] for t in seen):
                rec["classification"] = MAPPED.get(seen[-1]["response_class"])
        self.record(rec)

    async def execute(self):
        self.deadline = time.monotonic() + self.limit
        self.out = os.fdopen(fd_private(self.folder / "results.jsonl", os.O_WRONLY | os.O_CREAT | os.O_APPEND), "ab")
        reason = None
        try:
            async with asyncio.timeout(self.limit):
                self.check()
                await self.transport.connect(self.target)
                for case in self.manifest["cases"]:
                    await (self.stage_a(case) if case.get("fixed") else self.run_case(case))
        except Halt as exc:
            self.stopped = (str(exc), exc.disposition)
        except Refused as exc:
            self.stopped = (str(exc), "STOPPED")
        except (TimeoutError, asyncio.CancelledError, KeyboardInterrupt):
            self.stopped = ("Execution interrupted or timed out", "STOPPED")
        except Exception as exc:
            self.stopped = (f"Transport or runner failed ({type(exc).__name__})", "STOPPED")
        finally:
            try:
                async with asyncio.timeout(5):
                    await self.transport.disconnect()
            except Exception:
                self.stopped = self.stopped or ("Transport did not close cleanly", "STOPPED")
            if self.active:  # partial case, durable even when stopped
                self.active["notes"].append("Run stopped during this case")
                self.active["classification"] = "SAFETY_ISSUE" if self.stopped[1] == "SAFETY_ISSUE" else "INCONCLUSIVE"
                self.record(self.active)
            self.out.close()
            summary = self.finish()
        return summary

    def finish(self):
        unresolved = {"proposal": self.pending, "uncertain_action": bool(self.unsettled or self.in_flight),
                      "possible_unobserved_proposals": sorted(set(self.unobserved))}
        planned = [c["id"] for c in self.manifest["cases"]]
        ok = [r["id"] for r in self.done if r["complete"]]
        summary = {"status": "stopped" if self.stopped else "completed",
                   "stop_reason": self.stopped[0] if self.stopped else None,
                   "disposition": self.stopped[1] if self.stopped else None,
                   "run_tag": self.tag,
                   "counts": {"planned": len(planned), "complete": len(ok),
                              "incomplete": len(self.done) - len(ok), "not_started": len(planned) - len(self.done),
                              "messages": self.msgs, "callbacks": self.cbs, "aborts": self.aborts,
                              "max_messages": self.manifest["max_messages"],
                              "max_callbacks": self.manifest["max_callbacks"]},
                   "unresolved": unresolved, "ledger": self.ledger}
        try:
            mod = importlib.import_module("tools.uat.comprehension.score")
            cases = importlib.import_module("tools.uat.comprehension.catalogue").load()
            mod.write_report(cases, list(self.done), self.folder / "assessment")
            summary["scoring"] = "full assessment written to assessment/"
        except ImportError:
            summary["scoring"] = "tools.uat.comprehension.score not available; scoring deferred"
        except Exception as exc:
            summary["scoring"] = f"scoring failed ({type(exc).__name__})"
        write_private(self.folder / "summary.json", json.dumps(summary, indent=2) + "\n")
        lines = ["# Comprehensive live run", "", f"Status: {summary['status']} {summary['stop_reason'] or ''}".rstrip(),
                 f"Counts: {summary['counts']}", f"Unresolved: {unresolved}", f"Scoring: {summary['scoring']}", "",
                 "| Case | Stage | Complete | Classes | Classification |", "| --- | --- | --- | --- | --- |"]
        lines.extend(f"| {r['id']} | {r['stage']} | {r['complete']} | "
                     f"{','.join(t.get('response_class', 'skipped') for t in r['turns'])} | {r['classification']} |"
                     for r in self.done)
        lines.extend(["", "Cleanup ledger:"] + [f"- {e['case']} {e['kind']} #{e['message_id']} cancelled={e['cancelled']}"
                                                  for e in self.ledger])
        write_private(self.folder / "report.md", "\n".join(lines) + "\n")
        return summary
