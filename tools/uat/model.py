"""Reviewed case data and exact execution permissions."""
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path

import re


READ = frozenset({
    "/help", "/status", "/date", "/settings", "/today", "/tomorrow", "/upcoming", "/rules",
    "/panchang", "Delhi tithi on 2023-12-06", "Delhi tithi on 2027-08-15",
    "/observance janmashtami 2025", "/observance janmashtami 2030",
    "आज की तिथि क्या है", "aaj ki tithi kya hai",
})
TRIAL = ("BASIC-01", "BASIC-02", "AGENDA-01", "PREF-01", "BASIC-03", "OBS-01")
MODES = {"read", "preview", "conversation", "mutation", "exploratory"}
RUN_ID = re.compile(r"^UAT-[a-f0-9]{12}$")
USERNAME = re.compile(r"[a-zA-Z0-9_]{5,32}")
RULE_ID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")


class Refused(Exception):
    """A deterministic policy refusal with no private payload."""


@dataclass(frozen=True)
class Target:
    owner_id: int
    bot_id: int
    username: str

    def __post_init__(self):
        if (type(self.owner_id) is not int or type(self.bot_id) is not int
                or min(self.owner_id, self.bot_id) <= 0 or self.owner_id == self.bot_id
                or not isinstance(self.username, str) or not USERNAME.fullmatch(self.username)
                or not self.username.lower().endswith("bot")):
            raise Refused("Invalid owner or bot pin")


@dataclass(frozen=True)
class Turn:
    action: str
    text: str
    expected: str


@dataclass(frozen=True)
class Case:
    id: str
    category: str
    refs: tuple
    description: str
    preconditions: str
    mode: str
    turns: tuple
    allowed: tuple
    forbidden: tuple
    timeout: int
    changes: str
    cleanup: str
    classification: str


def load_cases(path=None):
    rows = json.loads((path or Path(__file__).with_name("catalogue.json")).read_text())
    result = {}
    for row in rows:
        case = Case(**{**row, "turns": tuple(Turn(**turn) for turn in row["turns"])})
        if (case.id in result or case.mode not in MODES or not case.turns
                or type(case.timeout) is not int or not 1 <= case.timeout <= 60
                or any(turn.action not in case.allowed for turn in case.turns)):
            raise Refused("Invalid catalogue entry")
        result[case.id] = case
    return result


def trial_manifest(target, cases, expires):
    return {
        "scope": "uat-read-only-v1", "target": vars(target), "expires": expires,
        "messages": [{"id": key, "text": cases[key].turns[0].text} for key in TRIAL],
        "permitted_actions": ["send_catalogued_text", "read_target_replies"],
        "spacing_seconds": 6, "max_seconds": 180,
    }


def scope_digest(manifest):
    canonical = json.dumps(manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return sha256(canonical.encode()).hexdigest()


def authorize_trial(raw, digest, target, cases, now=None):
    if not re.fullmatch(r"[a-f0-9]{64}", digest) or sha256(raw).hexdigest() != digest:
        raise Refused("Approval digest differs")
    try:
        data = json.loads(raw)
        expiry = datetime.fromisoformat(data["expires"])
    except (ValueError, KeyError, TypeError) as exc:
        raise Refused("Invalid approval window") from exc
    now = now or datetime.now(timezone.utc)
    if expiry.utcoffset() is None or not 0 < (expiry - now).total_seconds() <= 3600:
        raise Refused("Approval must expire within one hour")
    if data != trial_manifest(target, cases, data["expires"]):
        raise Refused("Approval does not match the exact initial trial")
    for key in TRIAL:
        case = cases[key]
        if case.mode != "read" or len(case.turns) != 1 or case.turns[0].action != "send" or case.turns[0].text not in READ:
            raise Refused("Initial trial includes an action outside the read-only list")
    return tuple(cases[key] for key in TRIAL), expiry


def approve_mock_mutation(path, digest, run_id, cases):
    from .local import read_private

    raw = read_private(path)
    expected = {"scope": "uat-mock-mutation-v1", "run_id": run_id, "cases": [case.id for case in cases]}
    if sha256(raw).hexdigest() != digest or json.loads(raw) != expected:
        raise Refused("Mock mutation manifest differs")
