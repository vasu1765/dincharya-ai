"""Standalone authenticated append-only local authority journal.

No database, transport, production key custody or recovery activation is performed.
An independently retained trusted head is required to detect valid-prefix rollback.
"""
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
from uuid import UUID, uuid4

FORMAT_VERSION = 1
MAX_RECORD_BYTES = 32768
MAX_RECORDS = 100000
ZERO_DIGEST = "0" * 64
_DIGEST = re.compile(r"[0-9a-f]{64}\Z")
_PHASES = {
    "grant_authorization": {"intent", "commit", "abort"},
    "profile_publication": {"intent", "commit", "abort"},
    "profile_withdrawal": {"intent", "commit", "abort"},
    "approval_consumption": {"intent", "commit", "abort"},
    "reminder": {"intent", "outcome"},
    "checkpoint": {"checkpoint"},
    "epoch_renewal": {"epoch"},
    "recovery_activation": {"intent", "activate", "abort"},
}
_ROLES = {
    "grant_authorization": "reviewer", "profile_publication": "publisher",
    "profile_withdrawal": "publisher", "approval_consumption": "gateway",
    "reminder": "worker", "checkpoint": "operator", "epoch_renewal": "recovery",
    "recovery_activation": "recovery",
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


class InvalidTransition(JournalError):
    code = "invalid_transition"


@dataclass(frozen=True, slots=True)
class Verification:
    records: tuple[dict, ...]
    head: dict


@dataclass(frozen=True, slots=True)
class Inspection:
    valid: bool
    completed_operations: tuple[dict, ...] = ()
    unresolved_intents: tuple[dict, ...] = ()
    negative_authority: tuple[dict, ...] = ()
    final_deliveries: tuple[dict, ...] = ()
    blockers: tuple[str, ...] = ()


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
    if str(parsed) != value:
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
    if event in ("grant_authorization", "profile_publication"):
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
        _integer(evidence["request_id"], "request identity")
        _digest(evidence["receipt_sha256"], "approval receipt digest")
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
    if event not in _PHASES or phase not in _PHASES[event] or role != _ROLES[event]:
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
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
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
    flags |= getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(root / name, flags, mode)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) & 0o077:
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
    return _parse(data)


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


def _verify_semantics(records):
    operations = {}
    grants, publications, approvals, attempts = {}, {}, {}, set()
    withdrawn, sent, uncertain, checkpoint_ids = set(), set(), set(), set()
    last_checkpoint = None
    for record in records:
        operation, event, phase = record["operation_id"], record["event"], record["phase"]
        obj, evidence = record["object"], record["evidence"]
        previous = operations.get(operation)
        if phase in ("intent", "checkpoint", "epoch"):
            if previous is not None:
                raise DuplicateOperation("Operation identity was reused")
        else:
            if previous is None or previous["phase"] != "intent":
                raise InvalidTransition("Final operation has no unresolved intent")
            for field in ("stream_id", "recovery_generation", "operation_id", "authority_epoch",
                          "writer_role", "event", "object"):
                if record[field] != previous[field]:
                    raise InvalidTransition("Operation identity changed before completion")
            if event != "reminder" and evidence != previous["evidence"]:
                raise InvalidTransition("Final operation evidence changed")

        if event in ("grant_authorization", "profile_publication") and obj["profile_sha256"] in withdrawn:
            raise InvalidTransition("A withdrawn profile cannot receive positive authority")
        if event == "checkpoint":
            if obj["checkpoint_id"] in checkpoint_ids:
                raise DuplicateOperation("Checkpoint identity was reused")
            checkpoint_ids.add(obj["checkpoint_id"])
        if phase == "intent":
            if event == "grant_authorization":
                identity = (obj["qualification_sha256"], obj["authorization_version"])
                if identity in grants:
                    raise DuplicateOperation("Grant identity was reused")
                grants[identity] = operation
            elif event == "profile_publication":
                profile = obj["profile_sha256"]
                if profile in publications:
                    raise DuplicateOperation("Profile publication was reused")
                publications[profile] = operation
            elif event == "profile_withdrawal":
                profile = obj["profile_sha256"]
                if profile in withdrawn:
                    raise DuplicateOperation("Profile withdrawal was reused")
                withdrawn.add(profile)
            elif event == "approval_consumption":
                identity = (record["authority_epoch"], obj["proposal_id"], obj["revision"])
                if identity in approvals:
                    raise DuplicateOperation("Approval was already consumed")
                approvals[identity] = operation
            elif event == "reminder":
                delivery = (obj["rule_id"], obj["occurrence_start"], obj["offset_minutes"])
                attempt = (*delivery, obj["attempt_lease"], obj["attempt_number"])
                if delivery in sent or delivery in uncertain or attempt in attempts:
                    raise InvalidTransition("Reminder may not be replayed or resent from uncertainty")
                attempts.add(attempt)
        if phase == "abort":
            if event == "grant_authorization":
                grants.pop((obj["qualification_sha256"], obj["authorization_version"]), None)
            elif event == "profile_publication":
                publications.pop(obj["profile_sha256"], None)
            elif event == "profile_withdrawal":
                withdrawn.discard(obj["profile_sha256"])
            elif event == "approval_consumption":
                approvals.pop((record["authority_epoch"], obj["proposal_id"], obj["revision"]), None)
        elif phase == "outcome":
            delivery = (obj["rule_id"], obj["occurrence_start"], obj["offset_minutes"])
            if evidence["outcome"] == "sent":
                if delivery in sent:
                    raise DuplicateOperation("Final delivery was duplicated")
                sent.add(delivery)
            elif evidence["outcome"] == "uncertain":
                uncertain.add(delivery)
        operations[operation] = record
        if event == "checkpoint":
            if obj["previous_checkpoint_sha256"] != last_checkpoint:
                raise InvalidTransition("Checkpoint chain is missing or reordered")
            last_checkpoint = _digest_record(record)


def _verify(records, head):
    generation, epoch, previous = None, None, ZERO_DIGEST
    epochs = set()
    for index, record in enumerate(records, 1):
        _exact(record, _RECORD_FIELDS, "record")
        if record["version"] != FORMAT_VERSION or record["sequence"] != index \
                or record["previous_digest"] != previous or record["stream_id"] != head["stream_id"]:
            raise HeadMismatchError("Sequence, stream or hash chain mismatch")
        _payload(record["event"], record["phase"], record["object"], record["evidence"])
        if record["recovery_generation"] < 1 or record["writer_role"] != _ROLES.get(record["event"]):
            raise InvalidTransition("Invalid generation or writer role")
        if generation is None:
            generation, epoch = record["recovery_generation"], record["authority_epoch"]
            epochs.add(epoch)
        if record["event"] == "epoch_renewal":
            if record["recovery_generation"] != generation + 1 or record["authority_epoch"] != epoch \
                    or record["object"]["previous_epoch"] != epoch:
                raise InvalidTransition("Recovery generation or previous epoch mismatch")
            if record["object"]["new_epoch"] in epochs:
                raise InvalidTransition("Authority epoch was reused")
            generation = record["recovery_generation"]
            epoch = record["object"]["new_epoch"]
            epochs.add(epoch)
        elif record["recovery_generation"] != generation or record["authority_epoch"] != epoch:
            raise InvalidTransition("Record belongs to another recovery generation or epoch")
        if record["event"] == "recovery_activation" and record["object"]["recovery_epoch"] != epoch:
            raise InvalidTransition("Recovery activation does not match the current authority epoch")
        previous = _digest_record(record)
    if not records:
        if head["sequence"] != 0 or head["record_digest"] != ZERO_DIGEST:
            raise HeadMismatchError("Empty history has a nonempty head")
    elif (head["sequence"], head["record_digest"], head["recovery_generation"], head["authority_epoch"]) \
            != (len(records), previous, generation, epoch):
        raise HeadMismatchError("Authenticated head does not match complete history")
    _verify_semantics(records)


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

    def __init__(self, root, key, lock_fd, records, head):
        self._root, self._key, self._lock_fd = root, key, lock_fd
        self._records = list(records)
        self._head = head
        self._closed = False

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
            return cls(root, key, lock_fd, [], head)
        except Exception:
            os.close(lock_fd)
            raise

    @classmethod
    def open(cls, path, key):
        key = _key(key)
        root = _root(path)
        lock_fd = cls._lock(root, True)
        try:
            records, head = _read_records(root, key)
            _verify_with_key(records, head, key)
            return cls(root, key, lock_fd, records, head)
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
    def read(cls, path, key, *, trusted_head=None):
        key = _key(key)
        root = _root(path)
        lock_fd = cls._lock(root, False)
        try:
            records, head = _read_records(root, key)
            _verify_with_key(records, head, key)
            if trusted_head is not None:
                cls._compare_head(root, key, head, trusted_head)
            return Verification(tuple(records), head)
        finally:
            os.close(lock_fd)

    @classmethod
    def local_head(cls, path, key):
        return cls.read(path, key).head

    @classmethod
    def checkpoint_head(cls, path, key):
        root = _root(path)
        key = _key(key)
        lock_fd = cls._lock(root, False)
        try:
            checkpoint = _read_json(root, "checkpoint.json")
            verified = _verified_head(key, checkpoint)
            history = cls.read(root, key)
            cls._compare_head(root, key, history.head, verified)
            return verified
        finally:
            os.close(lock_fd)

    @classmethod
    def _compare_head(cls, root, key, actual, trusted):
        if trusted is None:
            raise TrustedHeadRequired("An independently retained trusted head is required")
        if isinstance(trusted, (str, os.PathLike)):
            trusted = _read_json(_root(Path(trusted).parent), Path(trusted).name)
        trusted = _verified_head(key, trusted)
        for field in ("stream_id", "recovery_generation", "sequence", "record_digest", "authority_epoch"):
            if actual[field] != trusted[field]:
                raise TrustedHeadError(f"Trusted head mismatch in {field}; rollback, staleness or fork")
        return trusted

    @classmethod
    def inspect(cls, path, key, *, trusted_head=None):
        """Read-only status; this never returns authority to publish, schedule or send."""
        try:
            if trusted_head is None:
                raise TrustedHeadRequired("Independent checkpoint head is missing")
            verified = cls.read(path, key, trusted_head=trusted_head)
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
            blockers = [f'unresolved_intent:{record["operation_id"]}' for record in unresolved]
            blockers += [f'negative_authority:{record["operation_id"]}' for record in negative]
            if not any(record["event"] == "checkpoint" for record in records):
                blockers.append("checkpoint_required")
            return Inspection(True, completed, unresolved, negative, deliveries, tuple(blockers))
        except (JournalError, OSError, PermissionError) as error:
            code = error.code if isinstance(error, JournalError) else "history_unavailable"
            return Inspection(False, blockers=(code,))

    def close(self):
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

    def _refresh(self):
        records, head = _read_records(self._root, self._key)
        _verify_with_key(records, head, self._key)
        if head != self._head or records != self._records:
            raise HeadMismatchError("Journal files changed outside the exclusive writer")
        self._records, self._head = list(records), head

    def _append(self, event, phase, operation, epoch, role, obj, evidence, generation=None, head_epoch=None):
        if self._closed:
            raise ValueError("Journal session is closed")
        self._refresh()
        generation = generation or self._head["recovery_generation"]
        record = _record(self._key, self._head["stream_id"], generation, len(self._records) + 1,
                         self._head["record_digest"], operation, epoch, role, event, phase, obj, evidence)
        candidate = [*self._records, record]
        new_digest = _digest_record(record)
        new_head = _head(self._key, self._head["stream_id"], generation, len(candidate), new_digest,
                         head_epoch or epoch)
        _verify_with_key(candidate, new_head, self._key)
        data = record_bytes(record)
        fd = _open_file(self._root, "journal.log", os.O_WRONLY | os.O_APPEND)
        try:
            _write_all(fd, data)
            os.fsync(fd)
        finally:
            os.close(fd)
        _atomic_write(self._root, "head.json", canonical(new_head))
        self._records, self._head = candidate, new_head
        if event == "checkpoint":
            _atomic_write(self._root, "checkpoint.json", canonical(new_head))
        return record

    def begin(self, event, object_identity, evidence, *, operation_id=None):
        """Append an INTENT for grant/publication/withdrawal/approval/reminder/recovery."""
        if event not in ("grant_authorization", "profile_publication", "profile_withdrawal",
                         "approval_consumption", "reminder", "recovery_activation"):
            raise InvalidTransition("Event has no typed begin contract")
        return self._append(event, "intent", operation_id or str(uuid4()), self._head["authority_epoch"],
                            _ROLES[event], object_identity, evidence)

    def finish(self, operation_id, phase):
        """Append COMMIT, ABORT or ACTIVATE using the exact original intent payload."""
        if phase not in ("commit", "abort", "activate"):
            raise InvalidTransition("Unsupported final operation phase")
        initial = next((record for record in self._records if record["operation_id"] == operation_id), None)
        if initial is None or initial["phase"] != "intent" or initial["event"] == "reminder":
            raise InvalidTransition("No compatible unresolved operation intent")
        if phase == "activate" and initial["event"] != "recovery_activation" \
                or phase != "activate" and initial["event"] == "recovery_activation":
            raise InvalidTransition("Activation and ordinary operation phases were mixed")
        return self._append(initial["event"], phase, operation_id, initial["authority_epoch"],
                            initial["writer_role"], initial["object"], initial["evidence"])

    def reminder_outcome(self, operation_id, outcome, receipt_sha256):
        initial = next((record for record in self._records if record["operation_id"] == operation_id
                        and record["event"] == "reminder"), None)
        if initial is None or initial["phase"] != "intent":
            raise InvalidTransition("No unresolved reminder intent")
        return self._append("reminder", "outcome", operation_id, initial["authority_epoch"], "worker",
                            initial["object"], {"outcome": outcome, "receipt_sha256": receipt_sha256})

    def checkpoint(self, checkpoint_id, database_head_sha256, ciphertext_sha256, *, operation_id=None):
        previous = next((_digest_record(record) for record in reversed(self._records)
                         if record["event"] == "checkpoint"), None)
        return self._append("checkpoint", "checkpoint", operation_id or str(uuid4()), self._head["authority_epoch"],
                            "operator", {"checkpoint_id": checkpoint_id,
                                         "previous_checkpoint_sha256": previous},
                            {"database_head_sha256": database_head_sha256, "ciphertext_sha256": ciphertext_sha256})

    def renew_epoch(self, new_epoch, archive_sha256, checkpoint_sha256, *, operation_id=None):
        previous = self._head["authority_epoch"]
        return self._append("epoch_renewal", "epoch", operation_id or str(uuid4()), previous, "recovery",
                            {"previous_epoch": previous, "new_epoch": new_epoch},
                            {"archive_sha256": archive_sha256, "checkpoint_sha256": checkpoint_sha256},
                            generation=self._head["recovery_generation"] + 1, head_epoch=new_epoch)
