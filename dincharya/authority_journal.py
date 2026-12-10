"""Standalone authenticated append-only local authority journal.

No database, transport, production key custody or recovery activation is performed.
An independently retained trusted head is required to detect valid-prefix rollback.
"""
from copy import deepcopy
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
import fcntl
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import stat
from threading import RLock
from uuid import UUID, uuid4

FORMAT_VERSION = 1
MAX_RECORD_BYTES = 32768
MAX_RECORDS = 100000
MAX_HISTORY_BYTES = 128 * 1024 * 1024
ZERO_DIGEST = "0" * 64
_DIGEST = re.compile(r"[0-9a-f]{64}\Z")
_PHASES = {
    "grant_authorization": {"intent", "commit", "abort"},
    "profile_publication": {"intent", "commit", "abort"},
    "planned_cutover": {"intent", "commit", "abort"},
    "profile_withdrawal": {"intent", "commit", "abort"},
    "approval_consumption": {"intent", "commit", "abort"},
    "preference_change": {"intent", "commit", "abort"},
    "occurrence_review": {"intent", "commit", "abort"},
    "occurrence_dismissal": {"intent", "commit", "abort"},
    "reminder": {"intent", "outcome"},
    "checkpoint": {"checkpoint"},
    "epoch_renewal": {"epoch"},
    "recovery_activation": {"intent", "activate", "abort"},
    "reconciliation": {"quarantine"},
}
_ROLES = {
    "planned_cutover": "operator",
    "grant_authorization": "reviewer", "profile_publication": "publisher",
    "profile_withdrawal": "publisher", "approval_consumption": "gateway", "preference_change": "gateway",
    "occurrence_review": "gateway", "occurrence_dismissal": "gateway",
    "reminder": "worker", "checkpoint": "operator", "epoch_renewal": "recovery",
    "recovery_activation": "recovery", "reconciliation": "recovery",
}
_RECORD_FIELDS = {"version", "stream_id", "recovery_generation", "sequence", "previous_digest",
                  "operation_id", "authority_epoch", "writer_role", "event", "phase",
                  "object", "evidence", "auth_tag"}
_HEAD_FIELDS = {"version", "stream_id", "recovery_generation", "sequence", "record_digest",
                "authority_epoch", "auth_tag"}


class JournalError(Exception):
    code = "invalid_history"


class MissingHistoryError(JournalError):
    code = "missing_history"


class TruncatedRecordError(JournalError):
    code = "truncated_record"


class EncodingError(JournalError):
    code = "noncanonical_record"


class AuthenticationError(JournalError):
    code = "invalid_authentication"


class HeadMismatchError(JournalError):
    code = "head_history_mismatch"


class TrustedHeadError(JournalError):
    code = "trusted_head_mismatch"


class TrustedHeadRequired(JournalError):
    code = "trusted_head_required"


class WriterLocked(JournalError):
    code = "writer_locked"


class DuplicateOperation(JournalError):
    code = "duplicate_operation"


class AppendIndeterminate(JournalError):
    code = "append_indeterminate"


class InvalidTransition(JournalError):
    code = "invalid_transition"


@dataclass(frozen=True, slots=True)
class Verification:
    records: tuple[dict, ...]
    head: dict
    history_status: str = "authenticated_local"


@dataclass(frozen=True, slots=True)
class Inspection:
    valid: bool
    completed_operations: tuple[dict, ...] = ()
    unresolved_intents: tuple[dict, ...] = ()
    negative_authority: tuple[dict, ...] = ()
    final_deliveries: tuple[dict, ...] = ()
    blockers: tuple[str, ...] = ()
    history_status: str = "unverified"
    reconciled_intents: tuple[dict, ...] = ()


def canonical(value) -> bytes:
    """Deterministic JSON bytes shared by records and authenticated heads."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False).encode("ascii")


def record_bytes(record: dict) -> bytes:
    """Canonical on-disk representation of one complete record."""
    _exact(record, _RECORD_FIELDS, "record")
    return canonical(record) + b"\n"


def _key(key):
    if type(key) is not bytes or len(key) != 32:
        raise ValueError("A 32-byte ephemeral or provisioned HMAC key is required")
    return key


def _tag(key, domain, body):
    return hmac.new(key, domain + canonical(body), hashlib.sha256).hexdigest()


def _check_tag(key, domain, body, supplied):
    expected = _tag(key, domain, body)
    if type(supplied) is not str or not _DIGEST.fullmatch(supplied) \
            or not hmac.compare_digest(expected, supplied):
        raise AuthenticationError("Authentication tag mismatch")


def _exact(value, fields, label):
    if type(value) is not dict or set(value) != fields:
        raise EncodingError(f"Unexpected {label} fields")


def _uuid(value, label):
    if type(value) is not str:
        raise EncodingError(f"Invalid {label}")
    try:
        parsed = UUID(value)
    except ValueError as error:
        raise EncodingError(f"Invalid {label}") from error
    if str(parsed) != value or parsed.int == 0:
        raise EncodingError(f"Noncanonical {label}")


def _digest(value, label, empty=False):
    if empty and value is None:
        return
    if type(value) is not str or not _DIGEST.fullmatch(value):
        raise EncodingError(f"Invalid {label}")


def _integer(value, label, minimum=1, maximum=2**31 - 1):
    if type(value) is not int or not minimum <= value <= maximum:
        raise EncodingError(f"Invalid {label}")


def _timestamp(value, label):
    if type(value) is not str or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", value):
        raise EncodingError(f"Invalid {label}")
    try:
        parsed = datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError as error:
        raise EncodingError(f"Invalid {label}") from error
    if parsed.strftime("%Y-%m-%dT%H:%M:%SZ") != value:
        raise EncodingError(f"Invalid {label}")


def _payload(event, phase, obj, evidence):
    if event == "planned_cutover":
        _exact(obj, {"plan_sha256"}, "cutover object")
        _digest(obj["plan_sha256"], "cutover plan digest")
        _exact(evidence, {"archive_sha256", "history_sha256", "approval_sha256"}, "cutover evidence")
        for value in evidence.values():
            _digest(value, "cutover evidence digest")
    elif event in ("grant_authorization", "profile_publication"):
        _exact(obj, {"profile_sha256", "qualification_sha256", "authorization_version"}, "grant object")
        _digest(obj["profile_sha256"], "profile digest")
        _digest(obj["qualification_sha256"], "qualification digest")
        _integer(obj["authorization_version"], "authorization version")
        if event == "grant_authorization":
            _exact(evidence, {"candidate_sha256", "expires_at"}, "grant evidence")
            _digest(evidence["candidate_sha256"], "candidate digest")
            _timestamp(evidence["expires_at"], "grant expiry")
        else:
            _exact(evidence, set(), "publication evidence")
    elif event == "profile_withdrawal":
        _exact(obj, {"profile_sha256"}, "withdrawal object")
        _digest(obj["profile_sha256"], "profile digest")
        _exact(evidence, {"reason_sha256"}, "withdrawal evidence")
        _digest(evidence["reason_sha256"], "withdrawal reason digest")
    elif event == "approval_consumption":
        _exact(obj, {"proposal_id", "revision", "decision"}, "approval object")
        _uuid(obj["proposal_id"], "proposal identity")
        _integer(obj["revision"], "proposal revision")
        if obj["decision"] not in ("accept", "reject"):
            raise EncodingError("Invalid approval decision")
        _exact(evidence, {"request_id", "receipt_sha256"}, "approval evidence")
        _integer(evidence["request_id"], "request identity", maximum=2**63-1)
        _digest(evidence["receipt_sha256"], "approval receipt digest")
    elif event == "occurrence_review":
        _exact(obj, {"review_id", "rule_id", "rule_revision", "decision", "offer_id", "digest_sha256",
                     "digest_version"}, "occurrence review object")
        _uuid(obj["review_id"], "review identity")
        _uuid(obj["rule_id"], "rule identity")
        _integer(obj["rule_revision"], "rule revision")
        if obj["decision"] not in ("accept_override", "skip"):
            raise EncodingError("Invalid occurrence decision")
        _uuid(obj["offer_id"], "offer identity")
        _digest(obj["digest_sha256"], "occurrence conflict-set digest")
        if obj["digest_version"] != 1 or type(obj["digest_version"]) is not int:
            raise EncodingError("Invalid occurrence digest version")
        _exact(evidence, {"request_id", "receipt_sha256"}, "occurrence review evidence")
        _integer(evidence["request_id"], "request identity", maximum=2**63-1)
        _digest(evidence["receipt_sha256"], "occurrence receipt digest")
    elif event == "occurrence_dismissal":
        _exact(obj, {"review_id", "rule_id", "rule_revision", "decision", "candidates_sha256", "digest_version"},
               "occurrence dismissal object")
        _uuid(obj["review_id"], "review identity")
        _uuid(obj["rule_id"], "rule identity")
        _integer(obj["rule_revision"], "rule revision")
        if obj["decision"] != "dismiss":
            raise EncodingError("Invalid occurrence dismissal decision")
        _digest(obj["candidates_sha256"], "occurrence dismissal candidates digest")
        if obj["digest_version"] != 1 or type(obj["digest_version"]) is not int:
            raise EncodingError("Invalid occurrence dismissal digest version")
        _exact(evidence, {"request_id", "receipt_sha256"}, "occurrence dismissal evidence")
        _integer(evidence["request_id"], "request identity", maximum=2**63-1)
        _digest(evidence["receipt_sha256"], "occurrence dismissal receipt digest")
    elif event == "preference_change":
        _exact(obj, {"change_id", "expected_revision", "decision", "settings_sha256"}, "preference object")
        _uuid(obj["change_id"], "preference change")
        _integer(obj["expected_revision"], "expected revision", 0, 2**63-1)
        if obj["decision"] not in ("accept", "reject"):
            raise EncodingError("Invalid preference decision")
        _digest(obj["settings_sha256"], "settings digest")
        _exact(evidence, {"request_id", "receipt_sha256"}, "preference evidence")
        _integer(evidence["request_id"], "request identity", maximum=2**63-1)
        _digest(evidence["receipt_sha256"], "preference receipt digest")
    elif event == "reminder":
        _exact(obj, {"rule_id", "occurrence_start", "offset_minutes", "attempt_lease", "attempt_number"},
               "reminder object")
        _uuid(obj["rule_id"], "rule identity")
        _timestamp(obj["occurrence_start"], "occurrence start")
        _integer(obj["offset_minutes"], "reminder offset", 0, 10080)
        _uuid(obj["attempt_lease"], "attempt lease")
        _integer(obj["attempt_number"], "attempt number", 1, 5)
        if phase == "intent":
            _exact(evidence, set(), "reminder intent evidence")
        else:
            _exact(evidence, {"outcome", "receipt_sha256"}, "reminder outcome evidence")
            if evidence["outcome"] not in ("sent", "rejected", "uncertain"):
                raise EncodingError("Invalid reminder outcome")
            _digest(evidence["receipt_sha256"], "reminder receipt digest")
    elif event == "checkpoint":
        _exact(obj, {"checkpoint_id", "previous_checkpoint_sha256"}, "checkpoint object")
        _uuid(obj["checkpoint_id"], "checkpoint identity")
        _digest(obj["previous_checkpoint_sha256"], "previous checkpoint digest", empty=True)
        _exact(evidence, {"database_head_sha256", "ciphertext_sha256"}, "checkpoint evidence")
        _digest(evidence["database_head_sha256"], "database head digest")
        _digest(evidence["ciphertext_sha256"], "ciphertext digest")
    elif event == "epoch_renewal":
        _exact(obj, {"previous_epoch", "new_epoch"}, "epoch object")
        _uuid(obj["previous_epoch"], "previous epoch")
        _uuid(obj["new_epoch"], "new epoch")
        if obj["previous_epoch"] == obj["new_epoch"]:
            raise EncodingError("Epoch was not renewed")
        _exact(evidence, {"archive_sha256", "checkpoint_sha256"}, "epoch evidence")
        _digest(evidence["archive_sha256"], "archive digest")
        _digest(evidence["checkpoint_sha256"], "checkpoint digest")
    elif event == "reconciliation":
        _exact(obj, {"intent_operation_id", "intent_sha256"}, "reconciliation object")
        _uuid(obj["intent_operation_id"], "original operation")
        _digest(obj["intent_sha256"], "original intent digest")
        _exact(evidence, {"review_sha256"}, "reconciliation evidence")
        _digest(evidence["review_sha256"], "review digest")
    elif event == "recovery_activation":
        _exact(obj, {"recovery_epoch"}, "activation object")
        _uuid(obj["recovery_epoch"], "recovery epoch")
        _exact(evidence, {"reconciliation_sha256", "owner_authorization_sha256", "checkpoint_sha256"},
               "activation evidence")
        for name in evidence:
            _digest(evidence[name], name)
    else:
        raise EncodingError("Unknown journal event")


def _record(key, stream, generation, sequence, previous, operation, epoch, role, event, phase,
            obj, evidence):
    if (type(event) is not str or type(phase) is not str or event not in _PHASES
            or phase not in _PHASES[event] or role != _ROLES[event]):
        raise InvalidTransition("Event, phase and writer role do not form a typed contract")
    _uuid(stream, "stream identity")
    _integer(generation, "recovery generation")
    _integer(sequence, "sequence", 0)
    _digest(previous, "previous-record digest")
    _uuid(operation, "operation identity")
    _uuid(epoch, "authority epoch")
    _payload(event, phase, obj, evidence)
    body = dict(version=FORMAT_VERSION, stream_id=stream, recovery_generation=generation,
                sequence=sequence, previous_digest=previous, operation_id=operation,
                authority_epoch=epoch, writer_role=role, event=event, phase=phase,
                object=obj, evidence=evidence)
    body["auth_tag"] = _tag(key, b"DINCHARYA-JOURNAL-RECORD-v1\0", body)
    data = record_bytes(body)
    if len(data) > MAX_RECORD_BYTES:
        raise EncodingError("Journal record exceeds size bound")
    return body


def _head(key, stream, generation, sequence, digest, epoch):
    _uuid(stream, "stream identity")
    _integer(generation, "recovery generation")
    _integer(sequence, "sequence", 0)
    _digest(digest, "head record digest")
    _uuid(epoch, "authority epoch")
    body = dict(version=FORMAT_VERSION, stream_id=stream, recovery_generation=generation,
                sequence=sequence, record_digest=digest, authority_epoch=epoch)
    body["auth_tag"] = _tag(key, b"DINCHARYA-JOURNAL-HEAD-v1\0", body)
    return body


def _digest_record(record):
    return hashlib.sha256(record_bytes(record)).hexdigest()


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise EncodingError("Duplicate JSON object key")
        result[key] = value
    return result


def _parse(data):
    try:
        value = json.loads(data, object_pairs_hook=_pairs,
                           parse_constant=lambda value: (_ for _ in ()).throw(EncodingError("Nonfinite number")))
    except (ValueError, UnicodeDecodeError, RecursionError) as error:
        raise EncodingError("Invalid canonical JSON") from error
    return value


def _root(path, create=False):
    path = Path(path)
    if create and not path.exists():
        path.mkdir(mode=0o700)
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode) or info.st_uid != os.geteuid() \
            or stat.S_IMODE(info.st_mode) & 0o077:
        raise PermissionError("Journal requires an owner-only non-symlink directory")
    return path


def _open_file(root, name, flags, mode=0o600):
    flags |= os.O_NOFOLLOW | os.O_NONBLOCK
    fd = os.open(root / name, flags, mode)
    try:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                or stat.S_IMODE(info.st_mode) & 0o077 or info.st_nlink != 1):
            raise PermissionError("Journal files require owner-only regular files")
        return fd
    except Exception:
        os.close(fd)
        raise


def _write_all(fd, data):
    view = memoryview(data)
    while view:
        written = os.write(fd, view)
        if written <= 0:
            raise OSError("Short journal write")
        view = view[written:]


def _atomic_write(root, name, data):
    temporary = f".{name}.tmp.{os.getpid()}.{uuid4().hex}"
    fd = _open_file(root, temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL)
    try:
        _write_all(fd, data)
        os.fsync(fd)
        os.close(fd)
        fd = -1
        os.replace(root / temporary, root / name)
        directory = os.open(root / ".", os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
                            | getattr(os, "O_NOFOLLOW", 0))
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if fd >= 0:
            os.close(fd)
        try:
            (root / temporary).unlink()
        except FileNotFoundError:
            pass


def _read_json(root, name):
    try:
        fd = _open_file(root, name, os.O_RDONLY)
    except FileNotFoundError as error:
        raise MissingHistoryError(f"Missing {name}") from error
    with os.fdopen(fd, "rb", closefd=True) as handle:
        data = handle.read(MAX_RECORD_BYTES + 1)
    if len(data) > MAX_RECORD_BYTES:
        raise EncodingError("Authenticated head exceeds size bound")
    value = _parse(data)
    if canonical(value) != data:
        raise EncodingError("Noncanonical authenticated head bytes")
    return value


def _verified_head(key, value):
    _exact(value, _HEAD_FIELDS, "head")
    if value["version"] != FORMAT_VERSION:
        raise EncodingError("Unsupported journal head version")
    tag = value["auth_tag"]
    body = {field: value[field] for field in _HEAD_FIELDS - {"auth_tag"}}
    expected = _head(key, value["stream_id"], value["recovery_generation"], value["sequence"],
                     value["record_digest"], value["authority_epoch"])
    if canonical(body) != canonical({field: expected[field] for field in body}):
        raise EncodingError("Invalid authenticated head fields")
    _check_tag(key, b"DINCHARYA-JOURNAL-HEAD-v1\0", body, tag)
    return value


def _read_records(root, key):
    verification_head = _verified_head(key, _read_json(root, "head.json"))
    try:
        fd = _open_file(root, "journal.log", os.O_RDONLY)
    except FileNotFoundError as error:
        raise MissingHistoryError("Missing journal history") from error
    records = []
    with os.fdopen(fd, "rb", closefd=True) as handle:
        if os.fstat(handle.fileno()).st_size > MAX_HISTORY_BYTES:
            raise EncodingError("Journal byte count exceeds bound")
        while True:
            raw = handle.readline(MAX_RECORD_BYTES + 1)
            if not raw:
                break
            if len(records) >= MAX_RECORDS:
                raise EncodingError("Journal record count exceeds bound")
            if len(raw) > MAX_RECORD_BYTES or not raw.endswith(b"\n"):
                raise TruncatedRecordError("Incomplete or oversized journal record")
            record = _parse(raw[:-1])
            if record_bytes(record) != raw:
                raise EncodingError("Noncanonical journal record bytes")
            records.append(record)
    return records, verification_head


class _ReplayState:
    """In-memory reference implementation of the verified replay-state port."""

    def __init__(self):
        self.entries = {}

    def get(self, namespace, identity, default=None):
        return self.entries.get((namespace, identity), default)

    def put(self, namespace, identity, value):
        self.entries[namespace, identity] = value

    def remove(self, namespace, identity):
        del self.entries[namespace, identity]


def _apply_semantics(state, record):
    operation, event, phase = record["operation_id"], record["event"], record["phase"]
    obj, evidence = record["object"], record["evidence"]
    pair = state.get("operation", operation)
    previous = pair[-1] if pair else None
    unresolved = state.get("counter", "unresolved", 0)
    if phase in ("intent", "checkpoint", "epoch", "quarantine"):
        if previous is not None:
            raise DuplicateOperation("Operation identity was reused")
    else:
        if previous is None or previous["phase"] != "intent":
            raise InvalidTransition("Final operation has no unresolved intent")
        for field in ("authority_epoch", "recovery_generation", "writer_role", "event", "object"):
            if record[field] != previous[field]:
                raise InvalidTransition("Operation identity changed before completion")
        if event != "reminder" and evidence != previous["evidence"]:
            raise InvalidTransition("Final operation evidence changed")

    recovery = state.get("lifecycle", "recovery")
    if event == "epoch_renewal":
        checkpoint = evidence["checkpoint_sha256"]
        if state.get("checkpoint", checkpoint) != evidence["archive_sha256"]:
            raise InvalidTransition("Epoch renewal requires the archive bound to an authenticated checkpoint")
        state.put("lifecycle", "recovery", [checkpoint, None])
    elif event == "reconciliation":
        target_id = obj["intent_operation_id"]
        target_pair = state.get("operation", target_id)
        target = target_pair[-1] if target_pair else None
        if (recovery is None or target is None or target["phase"] != "intent"
                or target["authority_epoch"] == record["authority_epoch"]
                or state.get("reconciled", target_id) or obj["intent_sha256"] != _digest_record(target)):
            raise InvalidTransition("Reconciliation requires an exact unresolved earlier-epoch intent")
        state.put("reconciled", target_id, True)
        unresolved -= 1
    elif event == "recovery_activation":
        if recovery is None or evidence["checkpoint_sha256"] != recovery[0]:
            raise InvalidTransition("Activation requires the current recovery checkpoint")
        if phase == "intent":
            if recovery[1] is not None:
                raise InvalidTransition("An activation review is already pending")
            state.put("lifecycle", "recovery", [recovery[0], operation])
        elif recovery[1] != operation:
            raise InvalidTransition("Activation review is not current")
        elif phase == "abort":
            state.put("lifecycle", "recovery", [recovery[0], None])
        elif unresolved != 1:
            raise InvalidTransition("Unresolved pre-recovery intents require conservative reconciliation")
        else:
            state.remove("lifecycle", "recovery")
    elif recovery is not None and event != "checkpoint":
        raise InvalidTransition("Ordinary operations remain fenced during recovery")

    pending_cutover = state.get("lifecycle", "pending_cutover")
    if event == "planned_cutover":
        if phase == "intent":
            if pending_cutover is not None or unresolved:
                raise InvalidTransition("Cutover requires settled journal operations")
            state.put("lifecycle", "pending_cutover", operation)
        elif pending_cutover != operation:
            raise InvalidTransition("Cutover intent is not current")
        else:
            state.remove("lifecycle", "pending_cutover")
            if phase == "commit":
                state.put("lifecycle", "committed_cutover", operation)
    elif pending_cutover is not None:
        raise InvalidTransition("Unresolved cutover fences other journal operations")

    if (event in ("grant_authorization", "profile_publication") and phase != "abort"
            and state.get("withdrawal", obj["profile_sha256"])):
        raise InvalidTransition("A withdrawn profile cannot receive positive authority")
    if event == "checkpoint":
        checkpoint_id = obj["checkpoint_id"]
        if state.get("checkpoint_id", checkpoint_id):
            raise DuplicateOperation("Checkpoint identity was reused")
        if obj["previous_checkpoint_sha256"] != state.get("lifecycle", "last_checkpoint"):
            raise InvalidTransition("Checkpoint chain is missing or reordered")
        digest = _digest_record(record)
        state.put("checkpoint_id", checkpoint_id, True)
        state.put("lifecycle", "last_checkpoint", digest)
        state.put("checkpoint", digest, evidence["ciphertext_sha256"])

    keys = ()
    if event == "grant_authorization":
        keys = (("grant", (obj["qualification_sha256"], obj["authorization_version"])),)
    elif event == "profile_publication":
        keys = (("publication", obj["profile_sha256"]),)
    elif event == "profile_withdrawal":
        keys = (("withdrawal", obj["profile_sha256"]),)
    elif event in ("approval_consumption", "preference_change"):
        approval = ((obj["proposal_id"], obj["revision"]) if event == "approval_consumption"
                    else (obj["change_id"], obj["expected_revision"]))
        keys = (("approval", approval), ("request", evidence["request_id"]))
    if event == "occurrence_review":
        # A stale or expired attempt burns only its own offer and request; the terminal review is a database invariant.
        keys = (("offer", obj["offer_id"]), ("request", evidence["request_id"]))
    if event == "occurrence_dismissal":
        # A refused attempt burns only its request; the terminal dismissal is a database invariant.
        keys = (("request", evidence["request_id"]),)
    for namespace, identity in keys:
        if phase == "intent":
            if state.get(namespace, identity):
                raise DuplicateOperation("Authority operation identity was reused")
            state.put(namespace, identity, True)
        elif phase == "abort":
            state.remove(namespace, identity)

    if event == "reminder":
        delivery = _delivery_key(record)
        attempt, lease = obj["attempt_number"], obj["attempt_lease"]
        epoch = record["authority_epoch"]
        if phase == "intent":
            prior_attempt, prior_outcome, prior_epoch = state.get("delivery", delivery, (0, "rejected", epoch))
            if (prior_outcome != "rejected" or prior_epoch != epoch
                    or attempt != prior_attempt + 1 or state.get("lease", lease)):
                raise InvalidTransition("Reminder requires a fresh lease and next attempt after definite rejection")
            state.put("lease", lease, True)
            outcome = "unresolved"
        else:
            outcome = evidence["outcome"]
        state.put("delivery", delivery, [attempt, outcome, epoch])
    if phase == "intent":
        unresolved += 1
    elif previous is not None:
        unresolved -= 1
    state.put("counter", "unresolved", unresolved)
    state.put("operation", operation, [pair[0],record] if pair is not None else [record])


def _verify_frame(record, state, stream, index, previous, generation, epoch):
    _exact(record, _RECORD_FIELDS, "record")
    if record["version"] != FORMAT_VERSION or record["sequence"] != index \
            or record["previous_digest"] != previous or record["stream_id"] != stream:
        raise HeadMismatchError("Sequence, stream or hash chain mismatch")
    event, phase = record["event"], record["phase"]
    if (type(event) is not str or type(phase) is not str or event not in _PHASES
            or phase not in _PHASES[event] or record["writer_role"] != _ROLES[event]):
        raise InvalidTransition("Invalid event, phase or writer role")
    _integer(record["version"], "record version", FORMAT_VERSION, FORMAT_VERSION)
    _integer(record["sequence"], "record sequence")
    _integer(record["recovery_generation"], "recovery generation")
    _uuid(record["operation_id"], "operation identity")
    _uuid(record["authority_epoch"], "authority epoch")
    _payload(event, phase, record["object"], record["evidence"])
    if generation is None:
        generation, epoch = record["recovery_generation"], record["authority_epoch"]
        state.put("epoch", epoch, True)
    if event == "epoch_renewal":
        if record["recovery_generation"] != generation + 1 or record["authority_epoch"] != epoch \
                or record["object"]["previous_epoch"] != epoch:
            raise InvalidTransition("Recovery generation or previous epoch mismatch")
        new_epoch = record["object"]["new_epoch"]
        if state.get("epoch", new_epoch):
            raise InvalidTransition("Authority epoch was reused")
        generation, epoch = record["recovery_generation"], new_epoch
        state.put("epoch", epoch, True)
    elif record["recovery_generation"] != generation or record["authority_epoch"] != epoch:
        raise InvalidTransition("Record belongs to another recovery generation or epoch")
    if event == "recovery_activation" and record["object"]["recovery_epoch"] != epoch:
        raise InvalidTransition("Recovery activation does not match the current authority epoch")
    _apply_semantics(state, record)
    return generation, epoch


def _verify(records, head):
    generation, epoch, previous = None, None, ZERO_DIGEST
    state = _ReplayState()
    for index, record in enumerate(records, 1):
        generation, epoch = _verify_frame(record, state, head["stream_id"], index, previous, generation, epoch)
        previous = _digest_record(record)
    if not records:
        if head["sequence"] != 0 or head["record_digest"] != ZERO_DIGEST:
            raise HeadMismatchError("Empty history has a nonempty head")
    elif (head["sequence"], head["record_digest"], head["recovery_generation"], head["authority_epoch"]) \
            != (len(records), previous, generation, epoch):
        raise HeadMismatchError("Authenticated head does not match complete history")


def _verify_with_key(records, head, key):
    for record in records:
        body = {field: record[field] for field in _RECORD_FIELDS - {"auth_tag"}}
        _check_tag(key, b"DINCHARYA-JOURNAL-RECORD-v1\0", body, record["auth_tag"])
    _verify(records, head)


def _delivery_key(record):
    obj = record["object"]
    return f'{obj["rule_id"]}/{obj["occurrence_start"]}/{obj["offset_minutes"]}'


class AuthorityJournal:
    """Exclusive-writer journal session. Callers must inspect after any append error."""

    def __init__(self, root, key, lock_fd, records, head, *, independently_pinned):
        self._root, self._key, self._lock_fd = root, key, lock_fd
        self._records = list(records)
        self._head = head
        self._closed = False
        self._poisoned = False
        self._mutex = RLock()
        self._pid = os.getpid()
        self._independently_pinned = independently_pinned
        self._tip_custodian = None

    @classmethod
    def create(cls, path, key, *, stream_id=None, authority_epoch=None, recovery_generation=1):
        key = _key(key)
        root = _root(path, create=True)
        lock_fd = cls._lock(root, True, create=True)
        try:
            if {entry.name for entry in root.iterdir()} != {"writer.lock"}:
                raise FileExistsError("Refusing to initialize a nonempty journal directory")
            stream = stream_id or str(uuid4())
            epoch = authority_epoch or str(uuid4())
            _uuid(stream, "stream identity")
            _uuid(epoch, "authority epoch")
            _integer(recovery_generation, "recovery generation")
            fd = _open_file(root, "journal.log", os.O_WRONLY | os.O_CREAT | os.O_EXCL)
            os.close(fd)
            head = _head(key, stream, recovery_generation, 0, ZERO_DIGEST, epoch)
            _atomic_write(root, "head.json", canonical(head))
            return cls(root, key, lock_fd, [], head, independently_pinned=True)
        except Exception:
            os.close(lock_fd)
            raise

    @classmethod
    def open(cls, path, key, *, trusted_head=None):
        if cls is AuthorityJournal and os.path.lexists(Path(path) / "segments.json"):
            from dincharya.segmented_journal import SegmentedJournal
            return SegmentedJournal.open(path, key, trusted_head=trusted_head)
        key = _key(key)
        root = _root(path)
        lock_fd = cls._lock(root, True)
        try:
            records, head = _read_records(root, key)
            _verify_with_key(records, head, key)
            if trusted_head is not None:
                cls._compare_head(root, key, head, trusted_head)
            return cls(root, key, lock_fd, records, head, independently_pinned=trusted_head is not None)
        except Exception:
            os.close(lock_fd)
            raise

    @staticmethod
    def _lock(root, exclusive, create=False):
        flags = os.O_RDWR | (os.O_CREAT if create else 0)
        try:
            fd = _open_file(root, "writer.lock", flags)
        except FileNotFoundError as error:
            raise MissingHistoryError("Journal writer lock is missing") from error
        try:
            fcntl.flock(fd, (fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH) | fcntl.LOCK_NB)
            return fd
        except BlockingIOError as error:
            os.close(fd)
            raise WriterLocked("Another journal writer holds the exclusive lock") from error
        except Exception:
            os.close(fd)
            raise

    @classmethod
    def read(cls, path, key, *, trusted_head=None, trusted_checkpoint=None):
        if cls is AuthorityJournal and os.path.lexists(Path(path) / "segments.json"):
            from dincharya.segmented_journal import SegmentedJournal
            return SegmentedJournal.read(path, key, trusted_head=trusted_head, trusted_checkpoint=trusted_checkpoint)
        if trusted_head is not None and trusted_checkpoint is not None:
            raise ValueError("Choose an exact trusted tip or a trusted checkpoint")
        key = _key(key)
        root = _root(path)
        lock_fd = cls._lock(root, False)
        try:
            records, head = _read_records(root, key)
            _verify_with_key(records, head, key)
            status = "authenticated_local"
            if trusted_head is not None:
                cls._compare_head(root, key, head, trusted_head)
                status = "trusted_tip_match"
            if trusted_checkpoint is not None:
                anchor = cls._compare_checkpoint(root, key, head, records, trusted_checkpoint)
                status = "authenticated_suffix" if len(records) > anchor["sequence"] else "checkpoint_only"
            return Verification(tuple(records), head, status)
        finally:
            os.close(lock_fd)

    @classmethod
    def local_head(cls, path, key):
        return cls.read(path, key).head

    @classmethod
    def checkpoint_head(cls, path, key):
        if cls is AuthorityJournal and os.path.lexists(Path(path) / "segments.json"):
            from dincharya.segmented_journal import SegmentedJournal
            return SegmentedJournal.checkpoint_head(path,key)
        root = _root(path)
        key = _key(key)
        lock_fd = cls._lock(root, False)
        try:
            checkpoint = _read_json(root, "checkpoint.json")
            verified = _verified_head(key, checkpoint)
            history = cls.read(root, key)
            cls._compare_checkpoint(root, key, history.head, history.records, verified)
            cls._compare_head(root, key, history.head, verified)
            return verified
        finally:
            os.close(lock_fd)

    @classmethod
    def _trusted(cls, root, key, trusted):
        if trusted is None:
            raise TrustedHeadRequired("An independently retained trusted head is required")
        if isinstance(trusted, (str, os.PathLike)):
            trusted = _read_json(_root(Path(trusted).parent), Path(trusted).name)
        return _verified_head(key, trusted)

    @classmethod
    def _compare_head(cls, root, key, actual, trusted):
        trusted = cls._trusted(root, key, trusted)
        if actual != trusted:
            raise TrustedHeadError("Trusted tip mismatch; rollback, staleness or fork")
        return trusted

    @classmethod
    def _compare_checkpoint(cls, root, key, head, records, trusted):
        trusted = cls._trusted(root, key, trusted)
        seq = trusted["sequence"]
        if not 1 <= seq <= len(records):
            raise TrustedHeadError("Checkpoint is ahead of history or empty")
        record = records[seq-1]
        if record["event"] != "checkpoint" or trusted != _head(
                key, head["stream_id"], record["recovery_generation"], seq,
                _digest_record(record), record["authority_epoch"]):
            raise TrustedHeadError("Checkpoint is not an ancestor of this history")
        return trusted

    @classmethod
    def inspect(cls, path, key, *, trusted_head=None, trusted_checkpoint=None):
        """Read-only status; this never returns authority to publish, schedule or send."""
        try:
            if trusted_head is None and trusted_checkpoint is None:
                raise TrustedHeadRequired("Independent checkpoint head is missing")
            verified = cls.read(path, key, trusted_head=trusted_head, trusted_checkpoint=trusted_checkpoint)
            records = verified.records
            operations = {}
            for record in records:
                operations[record["operation_id"]] = record
            completed = tuple(record for record in records
                              if record["phase"] in ("commit", "checkpoint", "epoch", "activate")
                              or record["phase"] == "outcome" and record["evidence"]["outcome"] != "uncertain")
            unresolved = tuple(record for record in operations.values() if record["phase"] == "intent"
                               or record["phase"] == "outcome" and record["evidence"]["outcome"] == "uncertain")
            negative = tuple(record for record in operations.values() if record["event"] == "profile_withdrawal"
                             and record["phase"] in ("intent", "commit"))
            deliveries = tuple({"delivery_key": _delivery_key(record),
                                "receipt_sha256": record["evidence"]["receipt_sha256"],
                                "operation_id": record["operation_id"]}
                               for record in records if record["event"] == "reminder" and record["phase"] == "outcome"
                               and record["evidence"]["outcome"] == "sent")
            reconciled = tuple(record for record in records if record["event"] == "reconciliation")
            blockers = [f'unresolved_intent:{record["operation_id"]}' for record in unresolved]
            blockers += [f'negative_authority:{record["operation_id"]}' for record in negative]
            if not any(record["event"] == "checkpoint" for record in records):
                blockers.append("checkpoint_required")
            if verified.history_status != "trusted_tip_match":
                blockers.append("tip_not_independently_proven")
            changes = [record for record in records if record["phase"] in ("epoch", "activate")]
            if changes and changes[-1]["phase"] == "epoch":
                blockers.append("recovery_activation_required")
            return Inspection(True, completed, unresolved, negative, deliveries, tuple(blockers),
                              verified.history_status, reconciled)
        except (JournalError, OSError, PermissionError) as error:
            code = error.code if isinstance(error, JournalError) else "history_unavailable"
            return Inspection(False, blockers=(code,))

    def close(self):
        if os.getpid() != self._pid:
            if not self._closed:
                os.close(self._lock_fd)
                self._closed = True
            return
        with self._mutex:
            if not self._closed:
                os.close(self._lock_fd)
                self._closed = True

    def __enter__(self):
        return self

    def __exit__(self, *unused):
        self.close()

    @property
    def head(self):
        return dict(self._head)

    def require_authority_tip(self):
        """Require a verified tip on existing history before a side-effect boundary."""
        if self._closed or self._poisoned or os.getpid() != self._pid:
            raise AppendIndeterminate("A usable writer is required")
        if not self._independently_pinned:
            raise TrustedHeadRequired("A current independent tip is required before side effects")
        with self._mutex:
            if self._tip_custodian is not None and self._tip_custodian.read() != self._head:
                raise TrustedHeadError("Independent current tip differs from the writer head")

    @contextmanager
    def hold_authority_tip(self, *, expected_tip=None):
        """Hold the verified writer across a tip-bound database side effect."""
        if os.getpid() != self._pid:
            raise WriterLocked("A forked process cannot use the inherited writer")
        with self._mutex:
            self.require_authority_tip()
            if expected_tip is not None and expected_tip != self._head["record_digest"]:
                raise TrustedHeadError("Journal advanced after the operation was reviewed")
            yield dict(self._head)

    def bind_tip_custodian(self, custodian):
        """Bind an independently held exact head and durable compare-and-swap port."""
        self.require_authority_tip()
        if not callable(getattr(custodian, "read", None)) or not callable(getattr(custodian, "advance", None)):
            raise TrustedHeadRequired("Independent tip custody is required")
        with self._mutex:
            self._refresh()
            if self._tip_custodian is not None or custodian.read() != self._head:
                raise TrustedHeadError("Independent current tip differs from the writer head")
            self._tip_custodian = custodian

    def authority_snapshot(self):
        """Return a detached view while holding the verified exclusive writer."""
        with self.hold_authority_tip():
            self._refresh()
            return Verification(tuple(deepcopy(self._records)), dict(self._head), "trusted_tip_match")

    def verify_recovery_history(self):
        with self.hold_authority_tip():
            self._refresh()

    def operation(self, operation_id):
        """Return detached original and latest records for an exact operation."""
        if self._closed or self._poisoned:
            raise AppendIndeterminate("Open verified journal required before inspecting operations")
        matches = [record for record in self._records if record["operation_id"] == operation_id]
        if not matches:
            raise InvalidTransition("Unknown operation")
        return deepcopy(matches[0]), deepcopy(matches[-1])

    def _refresh(self):
        records, head = _read_records(self._root, self._key)
        _verify_with_key(records, head, self._key)
        if head != self._head or records != self._records:
            raise HeadMismatchError("Journal files changed outside the exclusive writer")
        self._records, self._head = list(records), head

    def _append(self, event, phase, operation, epoch, role, obj, evidence, generation=None, head_epoch=None,
                *, expected_tip=None):
        if os.getpid() != self._pid:
            raise WriterLocked("A forked process cannot use the inherited writer")
        with self._mutex:
            if expected_tip is not None and expected_tip != self._head["record_digest"]:
                raise TrustedHeadError("Journal advanced after the operation was reviewed")
            if self._tip_custodian is not None and self._tip_custodian.read() != self._head:
                raise TrustedHeadError("Independent current tip differs from the writer head")
            return self._append_locked(event, phase, operation, epoch, role, obj, evidence, generation, head_epoch)

    def _append_locked(self, event, phase, operation, epoch, role, obj, evidence, generation, head_epoch):
        if self._closed:
            raise ValueError("Journal session is closed")
        if self._poisoned:
            raise AppendIndeterminate("Close and verify this journal before further operations")
        self._refresh()
        if len(self._records) >= MAX_RECORDS:
            raise EncodingError("Journal record count exceeds bound")
        generation = generation or self._head["recovery_generation"]
        record = _record(self._key, self._head["stream_id"], generation, len(self._records) + 1,
                         self._head["record_digest"], operation, epoch, role, event, phase, deepcopy(obj), deepcopy(evidence))
        candidate = [*self._records, record]
        new_digest = _digest_record(record)
        new_head = _head(self._key, self._head["stream_id"], generation, len(candidate), new_digest,
                         head_epoch or epoch)
        _verify_with_key(candidate, new_head, self._key)
        data = record_bytes(record)
        fd = _open_file(self._root, "journal.log", os.O_WRONLY | os.O_APPEND)
        try:
            if os.fstat(fd).st_size+len(data) > MAX_HISTORY_BYTES:
                raise EncodingError("Journal byte count exceeds bound")
            self._poisoned = True
            try:
                _write_all(fd, data)
                os.fsync(fd)
                _atomic_write(self._root, "head.json", canonical(new_head))
                if event == "checkpoint":
                    _atomic_write(self._root, "checkpoint.json", canonical(new_head))
            except OSError as error:
                raise AppendIndeterminate("Append may have reached durable storage; verify before proceeding") from error
            if self._tip_custodian is not None:
                try:
                    advanced = self._tip_custodian.advance(dict(self._head), dict(new_head))
                    if advanced is not True or self._tip_custodian.read() != new_head:
                        raise TrustedHeadError("Independent tip update was not confirmed")
                except Exception as error:
                    raise AppendIndeterminate("Local append completed without a confirmed independent tip") from error
            self._records, self._head = candidate, new_head
            self._poisoned = False
        finally:
            os.close(fd)
        return deepcopy(record)

    def begin(self, event, object_identity, evidence, *, operation_id=None, expected_tip=None):
        """Append an INTENT for grant/publication/withdrawal/approval/reminder/recovery."""
        if type(event) is not str or event not in ("grant_authorization", "profile_publication", "profile_withdrawal",
                         "approval_consumption", "preference_change", "occurrence_review", "occurrence_dismissal", "reminder",
                         "recovery_activation", "planned_cutover"):
            raise InvalidTransition("Event has no typed begin contract")
        return self._append(event, "intent", str(uuid4()) if operation_id is None else operation_id, self._head["authority_epoch"],
                            _ROLES[event], object_identity, evidence, expected_tip=expected_tip)

    def finish(self, operation_id, phase, *, expected_tip=None):
        """Append COMMIT, ABORT or ACTIVATE using the exact original intent payload."""
        if type(phase) is not str or phase not in ("commit", "abort", "activate"):
            raise InvalidTransition("Unsupported final operation phase")
        initial, _ = self.operation(operation_id)
        if initial["phase"] != "intent" or initial["event"] == "reminder":
            raise InvalidTransition("No compatible unresolved operation intent")
        if phase not in _PHASES[initial["event"]]:
            raise InvalidTransition("Activation and ordinary operation phases were mixed")
        return self._append(initial["event"], phase, operation_id, initial["authority_epoch"],
                            initial["writer_role"], initial["object"], initial["evidence"], expected_tip=expected_tip)

    def reminder_outcome(self, operation_id, outcome, receipt_sha256):
        initial, _ = self.operation(operation_id)
        if initial["event"] != "reminder" or initial["phase"] != "intent":
            raise InvalidTransition("No unresolved reminder intent")
        return self._append("reminder", "outcome", operation_id, initial["authority_epoch"], "worker",
                            initial["object"], {"outcome": outcome, "receipt_sha256": receipt_sha256})

    def reconcile_earlier(self, intent_operation_id, intent_sha256, review_sha256, *, operation_id=None):
        """Record a recovery quarantine; an old intent can never become a commit or sent."""
        return self._append("reconciliation", "quarantine", str(uuid4()) if operation_id is None else operation_id,
                            self._head["authority_epoch"], "recovery",
                            {"intent_operation_id":intent_operation_id, "intent_sha256":intent_sha256},
                            {"review_sha256":review_sha256})

    def _last_checkpoint(self):
        return next((_digest_record(record) for record in reversed(self._records)
                     if record["event"] == "checkpoint"), None)

    def checkpoint(self, checkpoint_id, database_head_sha256, ciphertext_sha256, *, operation_id=None):
        previous = self._last_checkpoint()
        return self._append("checkpoint", "checkpoint", str(uuid4()) if operation_id is None else operation_id, self._head["authority_epoch"],
                            "operator", {"checkpoint_id": checkpoint_id,
                                         "previous_checkpoint_sha256": previous},
                            {"database_head_sha256": database_head_sha256, "ciphertext_sha256": ciphertext_sha256})

    def renew_epoch(self, new_epoch, archive_sha256, checkpoint_sha256, *, operation_id=None):
        previous = self._head["authority_epoch"]
        return self._append("epoch_renewal", "epoch", str(uuid4()) if operation_id is None else operation_id, previous, "recovery",
                            {"previous_epoch": previous, "new_epoch": new_epoch},
                            {"archive_sha256": archive_sha256, "checkpoint_sha256": checkpoint_sha256},
                            generation=self._head["recovery_generation"] + 1, head_epoch=new_epoch)
