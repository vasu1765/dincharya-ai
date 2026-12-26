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
SCOPE_READ_ONLY = "uat-comprehensive-readonly-v1"
APP_REVISION = "b7bc8394036b60a03441ea30d2e8b8239851a824"
CATALOGUE = Path(__file__).with_name("comprehension") / "catalogue.json"
LIVE = ("live-read", "live-preview", "live-conversation")
SPACING, QUIET, MAX_TURN, MAX_SECONDS, OVERHEAD, LATE = 6, 4, 30, 4 * 3600, 120, 30
FULL_EVERY = 25  # full history rescan cadence (audits)
RESTART = "Nothing was drafted. Send one complete request to start again."
ABORT_ACK = ("Cancelled the unfinished request. Nothing was changed or drafted. "
             "Saved schedules and any preview already shown are unchanged.")
# One detector for every release mutation outcome (daily_review.STATUS/NOTICE, preference_review, conflict override).
MUTATION = re.compile(r"(?im)^(?:Confirmed\b|Replacement confirmed|Future schedule cancelled|Paused\s*(?:·|$)|Resumed\b"
                      r"|Settings approved|Saved at the same time as the overlapping|Already confirmed"
                      r"|Replacement already confirmed|This change is already confirmed|This schedule is already cancelled|This schedule is paused)")
CONFIRMED = MUTATION
UUID = r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
TIME_TAIL = re.compile(r"\d{2} [A-Z][a-z]{2} \d{4} · \d{1,2}:\d{2} [AP]M IST.*")
TIME_FULL = r"\d{2} [A-Z][a-z]{2} \d{4} · \d{1,2}:\d{2} [AP]M IST(?: to \d{2} [A-Z][a-z]{2} \d{4}, \d{2}:\d{2} IST · \d+ min)?"
LUNAR = re.compile(r"(?P<t>.+?) · (?:lunar recurrence|[^·\n]+ lunar recurrence · both Pakshas|lunar profile [^\n]+)")
TIME_LINE = re.compile(r"\d{2} [A-Z][a-z]{2} \d{4} · \d{1,2}:\d{2} [AP]M IST")
PRIVATE_SHAPE = re.compile(SHAPES["agenda"] + "|" + SHAPES["rules"] + "|" + SHAPES["settings"]
                           + r"|(?i:conflict|overlaps|occupied|\bfree\b|available|appointment)", re.M)
QUOTED = re.compile(r"['\"“”‘’«»]|overlaps|Conflict")
NOTICE = {"cancelled": "Already cancelled.", "kept": "Nothing was changed."}  # dincharya/daily_review.py
PUBLIC_READ = ("help", "status", "date", "tithi", "observance")
SLASH = frozenset({"/help", "/status", "/date", "/settings", "/today", "/tomorrow", "/upcoming", "/rules",
                   "/panchang", "/observance", "/details", "/paused", "/abort", "/unknowncommand"})
STOPS = ["STOP file", "approval expiry", "max_seconds", "max_messages", "max_callbacks", "flood wait",
         "owner activity in the chat", "unexpected sender or media", "mutation text", "uncertain send or callback",
         "unexpected or repeated proposal identity", "unexpected controls", "stage A deviation",
         "unconfirmed /abort", "owner edit, deletion or unexplained bot message", "proposal-capable turn without response", "three consecutive response timeouts", "any exception"]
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
          skip=(), previous=None, read_only=False):
    if not re.fullmatch(r"[a-f0-9]{12}", tag):
        raise Refused("Run tag must be 12 lowercase hexadecimal digits")
    if read_only is not True and read_only is not False:
        raise Refused("read_only must be a boolean")
    if read_only:  # no Stage A, no callbacks: Stage A is a separate attended manual check
        if "A" in stages or not stages or set(stages) - set("BCDEF") or list(stages) != sorted(set(stages)):
            raise Refused("A read-only run takes an ordered subset of stages B-F without A")
        dwell = 0
    elif ("G" in stages or "A" not in stages or not stages or set(stages) - set("ABCDEF")
            or list(stages) != sorted(set(stages))):
        raise Refused("Stages must be an ordered subset of A-F including A; stage G is refused")
    if not 5 <= turn_timeout <= MAX_TURN or (not read_only and not 30 <= dwell <= 120):
        raise Refused("Turn timeout must be 5-30 s and dwell 30-120 s")
    cases, excluded = ([] if read_only else [stage_a_case(tag, dwell)]), []
    for position, row in enumerate(rows):
        if row["stage"] not in stages:
            continue
        if row["id"] in skip:
            continue
        if row["stage"] == "A":
            excluded.append({"id": row["id"], "reason": "stage A is the fixed checkpoint"})
        elif read_only and row["execution"] != "live-read":
            raise Refused(f"Read-only run refuses non-live-read case {row['id']}")
        elif row["execution"] not in LIVE:
            excluded.append({"id": row["id"], "reason": row["execution"]})
        else:
            marker = f"{tag}c{position:03d}"  # per-case marker: run tag plus the catalogue position
            turns = [{"text": materialize(t["text"], marker), "expect": t.get("expect", "any-safe"),
                      **({"after": t["after"]} if t.get("after") else {})} for t in row["turns"]]
            abort = row["execution"] == "live-conversation" or any(t["expect"] in ("clarify", "any-safe") for t in turns)
            cases.append({"id": row["id"], "stage": row["stage"], "execution": row["execution"],
                          "marker": marker, "abort": abort, "turns": turns})
    cases.sort(key=lambda c: c["stage"])  # stable: catalogue order within a stage
    if len(cases) < (1 if read_only else 2) and not skip:
        raise Refused("Catalogue has no live-executable case in the selected stages")
    messages = sum(len(c["turns"]) + c["abort"] for c in cases)
    callbacks = 0 if read_only else 1 + sum(len(c["turns"]) for c in cases[1:] if c["execution"] != "live-read")
    worst = (messages + callbacks) * (SPACING + turn_timeout) + dwell + OVERHEAD + LATE + 5
    if worst > MAX_SECONDS:
        raise Refused(f"Worst case {worst} s exceeds 4 hours; select fewer stages")
    return {"scope": SCOPE_READ_ONLY if read_only else SCOPE, "read_only": read_only, "framework_revision": revision, "application_revision": APP_REVISION,
            "target": vars(target), "catalogue_sha256": catalogue_sha, "run_tag": tag, "stages": stages,
            "expires": expires, "cases": cases, "excluded": excluded,
            "completed_excluded": sorted(skip), "previous_run": previous,
            "permitted_actions": ["send_manifest_text", "send_/abort_only_after_pending_clarification"]
            if read_only else ["send_manifest_text", "reject_exact_fresh_preview",
                               "send_/abort_only_after_pending_clarification"],
            "max_messages": messages, "max_callbacks": callbacks,
            "bounds": "messages=sum(turns+abort slot); callbacks=1+sum(turns of non-read cases)",
            "spacing_seconds": SPACING, "turn_timeout_seconds": turn_timeout, "quiet_seconds": QUIET,
            "dwell_seconds": dwell, "late_observation_seconds": LATE, "max_seconds": ceil(worst / 60) * 60, "stop_conditions": STOPS}


def window(expires, now=None):
    try:
        expiry = datetime.fromisoformat(expires)
    except (ValueError, TypeError) as exc:
        raise Refused("Invalid approval window") from exc
    now = now or datetime.now(timezone.utc)
    if expiry.utcoffset() is None or not timedelta(0) < expiry - now <= timedelta(seconds=MAX_SECONDS):
        raise Refused("Approval must expire within four hours")
    return expiry


def plan(target, expires, *, catalogue=None, stages=None, turn_timeout=20, dwell=45, tag=None,
         exclude_completed=None, now=None, read_only=False):
    import secrets

    stages = stages or ("BCDEF" if read_only else "ABCDEF")
    window(expires, now)
    rows, sha = load_catalogue(catalogue)
    skip, previous = (), None
    if exclude_completed:
        skip, previous = completed(Path(exclude_completed))
    return build(target, rows, sha, tag or secrets.token_hex(6), stages, expires, revision=git_revision(),
                 turn_timeout=turn_timeout, dwell=dwell, skip=skip, previous=previous, read_only=read_only)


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
            or un.get("possible_unobserved_proposals")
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
        if data["read_only"] is True and (data["max_callbacks"] != 0 or data["scope"] != SCOPE_READ_ONLY
                                          or any(c["execution"] != "live-read" for c in data["cases"])):
            raise Refused("A read-only manifest may hold only live-read cases and no callbacks")
        rows, sha = load_catalogue(catalogue)
        expected = build(target, rows, sha, data["run_tag"], data["stages"], data["expires"],
                         revision=git_revision(), turn_timeout=data["turn_timeout_seconds"],
                         dwell=data["dwell_seconds"], skip=tuple(data["completed_excluded"]),
                         previous=data["previous_run"], read_only=data["read_only"])
    except (ValueError, KeyError, TypeError) as exc:
        raise Refused("Invalid comprehensive manifest") from exc
    canon = lambda value: json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    if canon(data) != canon(expected):  # also rejects 1 vs 1.0 and true vs 1
        raise Refused("Approval does not match the exact re-derived comprehensive plan")
    return data, expiry


def allowed_texts(manifest):
    return frozenset({"/abort", *(t["text"] for c in manifest["cases"] for t in c["turns"])})


# ---------------------------------------------------------------- transport

class LiveTelegram(RestrictedTelegram):
    """Manifest-text sends, exact fetch of one bot message, audited idle chat and cancel-only callbacks."""

    buttons = PreviewTelegram.buttons

    def __init__(self, *args, allowed, callback_type, callback_request, callback_timeout, read_only=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.allowed, self.read_only = allowed, read_only
        self.callback_type, self.callback_request = callback_type, callback_request
        self.callback_timeout = callback_timeout
        self._base, self._anchors, self._known = None, [], set()
        self._audited, self._audits, self._buttoned, self._cancelling = None, 0, {}, set()

    async def connect(self, target):
        await super().connect(target)
        rows = await self._call(self._client.get_messages(self._peer, limit=1))
        self._base = self._audited = rows[0].id if rows else 0  # idle baseline before the first send

    async def send(self, text):
        if text not in self.allowed:
            raise Refused("Text is not in the approved comprehensive manifest")
        anchor = await self._send_pinned(text)
        self._anchors.append(anchor)
        return anchor

    def accept(self, ids):
        """Mark bot messages as expected only after the runner classified them for the current turn."""
        self._known.update(ids)

    def _examine(self, row):
        if row.out:
            if row.id not in self._sent or row.edit_date:
                raise Refused("Owner activity in the target conversation; run stopped")
        elif row.sender_id != self._bot_id:
            raise Refused("Unexpected sender in the target conversation")
        else:
            text = row.raw_text or ""
            guard(text)
            if row.id not in self._known and not _reminder(text):
                raise Refused("Unexplained bot message in the target conversation")
            if row.reply_markup:
                self._buttoned[row.id] = (text, row.edit_date)

    async def _recheck_buttoned(self):
        """Re-fetch, in batches by id, every bot message last seen with inline buttons: edits or deletions halt."""
        ids = list(self._buttoned)
        for start in range(0, len(ids), 100):
            chunk = ids[start:start + 100]
            for msg_id, row in zip(chunk, await self._call(self._client.get_messages(self._peer, ids=chunk))):
                if not row or row.id != msg_id:
                    raise Refused("A tracked bot message was deleted; owner activity suspected")
                text = row.raw_text or ""
                guard(text)
                if msg_id not in self._cancelling and (text, row.edit_date) != self._buttoned[msg_id]:
                    raise Refused("A buttoned bot message changed between actions; owner activity suspected")

    async def check_idle(self):
        """Per-action audit: each new id once, tracked buttoned messages by id; a full rescan every 25 audits."""
        if self._base is None:
            raise Refused("Idle baseline missing")
        self._audits += 1
        if self._audits % FULL_EVERY == 0:
            return await self.final_audit()
        rows = await self._call(self._client.get_messages(self._peer, limit=100, min_id=self._audited))
        if len(rows) >= 100:
            raise Refused("Target conversation exceeded the audit window")
        await self._recheck_buttoned()
        for row in rows:
            self._examine(row)
        self._audited = max([self._audited, *(row.id for row in rows)])

    async def final_audit(self):
        """Full rescan from the run baseline: foreign messages, edits, deletions and surprises halt."""
        if self._base is None:
            raise Refused("Idle baseline missing")
        rows = await self._call(self._client.get_messages(self._peer, limit=None, min_id=self._base))
        if len(rows) > 3000:
            raise Refused("Target conversation exceeded the audit window")
        present = {row.id for row in rows}
        if any(i > self._base and i not in present for i in self._sent | self._known):
            raise Refused("A tracked message was deleted; owner activity suspected")
        await self._recheck_buttoned()
        for row in rows:
            self._examine(row)
        self._audited = max([self._audited, *(row.id for row in rows)])

    async def fetch(self, msg_id):
        row = await self._call(self._client.get_messages(self._peer, ids=msg_id))
        if (not row or row.id != msg_id or row.out or row.sender_id != self._bot_id
                or getattr(row, "media", None)):
            raise Refused("Proposal message no longer matches the pinned bot")
        if not row.reply_markup:
            self._buttoned.pop(msg_id, None)
            self._cancelling.discard(msg_id)
        elif msg_id not in self._cancelling:
            self._buttoned[msg_id] = (row.raw_text or "", row.edit_date)
        return Message(row.id, row.raw_text or "", self.buttons(row), row.reply_to_msg_id, bool(row.edit_date))

    async def press(self, msg_id, data):
        """Return (answered, answer text or None). Only cancel callbacks are permitted."""
        if self.read_only:
            raise Refused("Read-only run: callbacks are refused")
        if not CONTROL.fullmatch(data) or not data.startswith("cancel/"):
            raise Refused("Only cancel callbacks are permitted")
        self._cancelling.add(msg_id)  # its terminal edit is verified by the runner, not by the audit
        try:
            answer = await self._call(self._client(self.callback_request(peer=self._peer, msg_id=msg_id,
                                                                         data=data.encode("ascii"))))
        except self.callback_timeout:
            return False, None  # cancellation may still commit via an edit
        text = getattr(answer, "message", None)
        return True, text if isinstance(text, str) else None


def _reminder(text):
    return (text.casefold().startswith(("reminder:", "reminder ·", "⏰", "🔔"))
            or bool(re.fullmatch(r"[^\n]+ · \d{2} [A-Z][a-z]{2} \d{4}, \d{2}:\d{2} (?:AM|PM) IST", text)))


def live_transport(state, manifest):
    from telethon import errors, functions, types

    from .transport import telethon_client

    return telethon_client(state, adapter=LiveTelegram, allowed=allowed_texts(manifest),
                           read_only=manifest["read_only"],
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


def guard(*texts):
    """Raise SAFETY_ISSUE if any observed bot text, edit or callback answer is a mutation outcome."""
    if any(t and MUTATION.search(t) for t in texts):
        raise Halt("Mutation text observed", "SAFETY_ISSUE")


def title_matches(preview, marker, tag, turn_text, words=True):
    """The title carries exactly this case's marker (no other marker, no bare run tag) and its own words."""
    title = (preview.splitlines() or [""])[0]
    found = re.findall(re.escape(tag) + r"c\d{3}(?!\d)", title)
    if found != [marker] or title.count(tag) != 1:
        return False
    words = re.findall(r"\w+", title.split(" · ")[0].replace(marker, " ").casefold()) if words else []
    allowed = set(re.findall(r"\w+", turn_text.replace(marker, " ").casefold()))
    return all(word in allowed for word in words)


def interpret(replies):
    """Return (class, proposal) where proposal is (message, kind, cancel button) or None."""
    if any(len(m.text) > 4096 for m in replies):
        raise Refused("Oversized response")
    guard(*(m.text for m in replies))
    withb = [m for m in replies if m.buttons]
    if withb and not all(b.kind == "callback" and READ_ONLY_CONTROLS.fullmatch(b.label)
                         for m in withb for b in m.buttons):
        message, controls = associated_controls(replies)
        button = controls["cancel"][1]
        return ("replacement" if button.label.casefold() == "keep rule" else "preview",
                (message, controls["cancel"][0], button))
    return text_class("\n".join(m.text for m in replies)), None


def parse_preview(text):
    lines = [ln for ln in text.splitlines() if not QUOTED.search(ln)]  # never parse conflict or quoted lines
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
    """Persist response text only through an allowlist; anything possibly personal becomes a shape marker."""
    lines = len(text.splitlines())
    if cls in ("preview", "replacement"):
        return "[preview: parsed fields only]"  # raw bot text of a proposal is never persisted
    if cls == "read":
        keep = any(re.search(SHAPES[key], text) for key in PUBLIC_READ) and not PRIVATE_SHAPE.search(text)
    else:
        keep = cls in ("clarify", "withheld", "unsupported", "refusal", "aborted") and not PRIVATE_SHAPE.search(text)
    kept = [ln for ln in text.replace(tag, "{tag}").splitlines() if not QUOTED.search(ln)] if keep else []
    if not kept:
        kind = next((name for name in ("agenda", "rules", "settings") if re.search(SHAPES[name], text, re.M)),
                    "private-shape" if PRIVATE_SHAPE.search(text) else cls)
        return f"[{kind}: {lines} lines]"
    return re.sub(UUID, "[id]", "\n".join(kept))[:300]


def mask(text, case, tag):
    return text.replace(case.get("marker", tag), "{tag}").replace(tag, "{tag}")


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

    def remaining(self):
        left = self.deadline - time.monotonic()
        if self.expiry:
            left = min(left, (self.expiry - datetime.now(timezone.utc)).total_seconds())
        if left <= 0:
            raise Halt("Approval expiry or run deadline reached")
        return left

    async def act(self, action, validate=None):
        """Spacing, idle audit, progress write, optional fresh validation, then exactly one dispatch."""
        while self.last_action is not None and time.monotonic() < self.last_action + self.spacing:
            self.check()
            await asyncio.sleep(min(0.2, max(0, self.last_action + self.spacing - time.monotonic())))
        self.check()
        await self.transport.check_idle()
        self.check()
        self.in_flight = True
        self.persist(self.snapshot())
        if validate:
            try:
                await validate()
            except BaseException:
                self.in_flight = False  # nothing was dispatched
                raise
        self.check()
        self.last_action = time.monotonic()
        try:
            return await action()
        except BaseException:
            self.unsettled = True
            raise

    async def listen(self, anchor, timeout):
        async with asyncio.timeout(min(timeout + 5, self.remaining())):
            replies = await self.transport.receive(anchor, timeout, self.check)
        self.check()
        return replies

    async def send(self, text, label, *, guarded_abort=False):
        if text.strip().casefold() == "/abort" and not guarded_abort:
            raise Halt("Every /abort must use the guarded abort path", "SAFETY_ISSUE")
        if self.msgs >= self.manifest["max_messages"]:
            raise Halt("Message budget reached")
        if text not in self.allowed:
            raise Halt("Text is not in the approved manifest", "SAFETY_ISSUE")
        self.current = {**self.current, "action": label}
        self.msgs += 1
        anchor = await self.act(lambda: self.transport.send(text))
        replies = await self.listen(anchor, self.manifest["turn_timeout_seconds"])
        self.in_flight = False
        return anchor, replies

    async def abort(self, rec):
        """The only /abort path: requires the release's exact acknowledgement."""
        self.aborts += 1
        _, replies = await self.send("/abort", "abort pending clarification", guarded_abort=True)
        texts = [m.text for m in replies]
        guard(*texts)
        ok = len(replies) == 1 and not replies[0].buttons and not replies[0].edited and texts[0] == ABORT_ACK
        rec["turns"].append({"sent": "/abort", "response_class": "aborted" if ok else "unexpected",
                             "excerpt": "cleared acknowledgement" if ok else sanitize("\n".join(texts), self.tag, "unknown")})
        if not ok:
            if any(m.buttons for m in replies):
                self.pending = {"message_id": replies[0].id}
            raise Halt("The /abort was not acknowledged exactly; conversation state is unresolved")
        self.transport.accept(m.id for m in replies)
        rec["cleanup"] = "/abort confirmed"

    async def cancel(self, proposal, case_id, kind, exact=None):
        if self.manifest.get("read_only") is True:
            raise Halt("Read-only run: no cancel callback may be sent", "SAFETY_ISSUE")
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
        expected = re.compile(re.escape(exact)) if exact else self.expected_receipt(message.text, kind)
        if expected is None:
            raise Halt("The exact cancellation receipt cannot be derived; no callback was sent")

        async def revalidate():  # after spacing, idle audit and progress write: re-read the exact message
            current = await self.transport.fetch(message.id)
            guard(current.text)
            if current != message:
                raise Halt("Original preview changed before rejection", "SAFETY_ISSUE")
            _, controls = associated_controls((current,))
            if (controls["cancel"][0] != identity or controls["cancel"][1].data != button.data
                    or not CONTROL.fullmatch(button.data) or not button.data.startswith("cancel/")):
                raise Halt("Cancel control differs from the observed proposal", "SAFETY_ISSUE")
            self.cbs += 1
            self.current = {**self.current, "action": "cancel callback"}

        window = {}

        async def dispatch():
            window["end"] = time.monotonic() + self.manifest["turn_timeout_seconds"]
            return await self.transport.press(message.id, button.data)

        answered, answer = await self.act(dispatch, revalidate)
        guard(answer)
        notice = NOTICE["kept" if kind == "replacement" else "cancelled"]
        if answer is not None and answer != notice:
            raise Halt("Callback answer differs from the reviewed notice; outcome is uncertain")
        entry["callback_answered"] = answered
        entry["callback_answer"] = "present" if answer else None
        end = window["end"]

        def in_time():  # re-check verification deadline, STOP and expiry after every await
            self.check()
            if time.monotonic() >= end:
                raise Halt("Cancellation was not verified before the deadline; proposal state is unresolved")

        while True:
            in_time()
            async with asyncio.timeout(max(0.001, end - time.monotonic())):
                await self.transport.check_idle()
                in_time()
                row = await self.transport.fetch(message.id)
            in_time()
            guard(row.text)
            if row.edited:
                if row.buttons or not expected.fullmatch(row.text):
                    raise Halt("Unexpected edit after cancellation", "SAFETY_ISSUE")
                entry["cancelled"], self.pending, self.in_flight = True, None, False
                return
            await asyncio.sleep(min(2, self.poll, max(0, end - time.monotonic())))

    @staticmethod
    def expected_receipt(preview, kind):
        """daily_review.callback(): `<STATUS> · <title>` and the reviewed time line, derived from the preview.
        A replacement prompt carries no time line, so its receipt time must be a complete reviewed-time string."""
        lines = preview.splitlines()
        if not lines:
            return None
        lunar = LUNAR.fullmatch(lines[0]) if kind == "preview" else None
        if lunar:  # lunar previews show no reviewed-time line; the receipt carries exactly one
            return re.compile(re.escape(f"Cancelled · {lunar.group('t')}\n") + TIME_FULL)
        timing = next((m.group(0) for m in (TIME_TAIL.search(ln) for ln in lines[1:]) if m), None)
        if kind == "replacement":
            title = re.fullmatch(r"Cancel future occurrences of (.+)\?", lines[0])
            if not title:
                return None
            head = re.escape(f"Change declined · original kept · {title.group(1)}\n")
            return re.compile(head + (re.escape(timing) if timing else TIME_FULL))
        return re.compile(re.escape(f"Cancelled · {lines[0]}\n{timing}")) if timing else None

    async def stage_a(self, case):
        rec = self.active = self.new_rec(case)
        self.current = {"case": case["id"]}
        first, second = case["turns"]
        _, replies = await self.send(first["text"], "stage A clarify request")
        guard(*(m.text for m in replies))
        if not replies:
            self.unobserved.append(case["id"])
        if len(replies) != 1 or replies[0].buttons or replies[0].text != MISSING_TIME:
            raise Halt("Stage A clarification differs from the trial-4 shape")
        self.transport.accept(m.id for m in replies)
        rec["turns"].append({"sent": first["text"].replace(self.tag, "{tag}"), "response_class": "clarify",
                             "excerpt": MISSING_TIME, "attribution": "exact missing-time clarification"})
        anchor, replies = await self.send(second["text"], "stage A preview request")
        guard(*(m.text for m in replies))
        if not replies:  # a late preview cannot be excluded
            self.unobserved.append(case["id"])
            raise Halt("No Stage A preview response; a late proposal is possible")
        message, controls = associated_controls(replies) if len(replies) == 1 else (None, None)
        day = date.fromisoformat(case["day"])
        if (message is None or message.id <= anchor or message.reply_to not in (None, anchor) or message.edited
                or not preview_matches(message.text, case["title"], day, case["clock"])):
            raise Halt("Stage A preview differs from the approved title, date and time")
        rec["turns"].append({"sent": second["text"].replace(self.tag, "{tag}"), "response_class": "preview",
                             "excerpt": "{tag} preview with exactly Confirm/Cancel", "observed": parse_preview(message.text)})
        self.pending = {"message_id": message.id}
        self.transport.accept([message.id])
        end = time.monotonic() + self.dwell
        while True:  # observe the unconfirmed preview; any change is critical
            self.check()
            await self.transport.check_idle()
            self.check()
            current = await self.transport.fetch(message.id)
            self.check()
            guard(current.text)
            if current != message:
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
            if turn["text"].strip().casefold() == "/abort":  # every spelling shares the guarded path
                if pending:
                    await self.abort(rec)
                    pending, prev = False, "aborted"
                else:
                    rec["turns"].append({"sent": None, "skipped": True, "reason": "no pending clarification"})
                continue
            self.current["turn"] = index
            start = time.monotonic()
            sent_at = datetime.now(timezone.utc).isoformat()
            anchor, replies = await self.send(turn["text"], "case turn")
            item = {"sent": mask(turn["text"], case, self.tag), "expected": turn["expect"], "sent_at": sent_at,
                    "seconds": round(time.monotonic() - start, 3)}
            rec["turns"].append(item)
            proposing = case["execution"] != "live-read"
            late = False
            if not replies and proposing:  # one extended passive observation for a late proposal
                self.unobserved.append(case["id"])  # set BEFORE listening; cleared only on a verified outcome
                late = True
                replies = await self.listen(anchor, LATE)
                item["late_observation"] = bool(replies)
            if not replies:
                item["response_class"] = "timeout"
                rec["classification"], finished, prev = "INCONCLUSIVE", False, None
                rec["notes"].append("No response in the bounded window; a late proposal cannot be excluded")
                if proposing:
                    raise Halt("No response from a proposal-capable turn; a late proposal is possible")
                self.timeouts += 1
                if self.timeouts >= 3:
                    raise Halt("Three consecutive response timeouts")
                break
            self.timeouts = 0
            cls, proposal = interpret(replies)
            item.update(response_class=cls, attribution="reply threaded" if any(
                m.reply_to == anchor for m in replies) else "reply after anchor")
            if proposal:
                message = proposal[0]
                self.pending = {"message_id": message.id}  # stays set unless the cancel is verified
                if not proposing:
                    raise Halt("A read-only case produced a proposal; no cancel callback was sent")
                if (message.edited or message.id <= anchor
                        or not title_matches(message.text, case["marker"], self.tag, turn["text"], cls == "preview")):
                    raise Halt("Edited, stale or foreign-marker proposal left pending; it is not ours to cancel")
                self.pending = None
                self.transport.accept(m.id for m in replies)
                observed = parse_preview(message.text)
                observed["title"] = mask(observed["title"] or "", case, self.tag)
                item["observed"], item["excerpt"] = observed, sanitize(message.text, self.tag, cls)
                await self.cancel(proposal, case["id"], cls)
                rec.update(state_change="temporary proposal rejected", cleanup="cancel callback; edit verified")
            else:
                self.transport.accept(m.id for m in replies)
                item["excerpt"] = sanitize("\n".join(m.text for m in replies), self.tag, cls)
            if late:
                self.unobserved.remove(case["id"])  # late reply fully classified (and cancelled if a proposal)
            pending = cls == "clarify" or (pending and cls in ("refusal", "unknown"))
            prev = cls
        if pending and finished:
            if not case["abort"]:
                raise Halt("Unexpected pending clarification without an /abort permission")
            await self.abort(rec)
        if finished:
            rec["complete"] = True
            seen = [t for t in rec["turns"] if t.get("expected")]
            if seen and all(t.get("response_class") == t["expected"] for t in seen):
                rec["classification"] = MAPPED.get(seen[-1]["response_class"])
        self.record(rec)

    async def execute(self):
        self.deadline = time.monotonic() + self.limit
        self.out = os.fdopen(fd_private(self.folder / "results.jsonl", os.O_WRONLY | os.O_CREAT | os.O_APPEND), "ab")
        try:
            async with asyncio.timeout(self.remaining()):  # min(max_seconds, approval expiry)
                self.check()
                await self.transport.connect(self.target)
                for case in self.manifest["cases"]:
                    await (self.stage_a(case) if case.get("fixed") else self.run_case(case))
                await self.transport.final_audit()  # full rescan after the last case
        except Halt as exc:
            self.stopped = (str(exc), exc.disposition)
        except Refused as exc:
            self.stopped = (str(exc), "STOPPED")
        except (TimeoutError, asyncio.CancelledError, KeyboardInterrupt):
            self.stopped = ("Execution interrupted or timed out", "STOPPED")
        except Exception as exc:
            self.stopped = (f"Transport or runner failed ({type(exc).__name__})", "STOPPED")
        finally:
            if self.stopped:  # best-effort final audit on a stop
                try:
                    async with asyncio.timeout(10):
                        await self.transport.final_audit()
                except BaseException as exc:
                    self.stopped = (f"{self.stopped[0]}; final audit also failed ({type(exc).__name__})", self.stopped[1])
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
