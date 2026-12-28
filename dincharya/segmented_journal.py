"""Append-only segmented authority history with an authenticated replay index."""
from contextlib import contextmanager
from copy import deepcopy
import hashlib
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import time_ns
from uuid import uuid4

from dincharya.authority_journal import (
    AppendIndeterminate, AuthenticationError, AuthorityJournal, EncodingError, HeadMismatchError,
    InvalidTransition, MAX_RECORD_BYTES, MissingHistoryError, TrustedHeadRequired, Verification, ZERO_DIGEST,
    WriterLocked, _RECORD_FIELDS, _atomic_write, _check_tag, _delivery_key, _digest, _exact, _head, _integer, _key,
    _open_file, _parse, _record, _root, _tag, _verified_head, _verify_frame, _write_all, canonical, record_bytes,
)
from dincharya.journal_replay_index import EMPTY_ROOT, ReplayBuild, ReplayIndex


SEGMENT_RECORDS = 4096
SEGMENT_BYTES = 8 * 1024 * 1024
MAX_SEGMENTS = 4096
MAX_SEGMENTED_RECORDS = 1_100_000
MAX_MANIFEST_BYTES = 4 * 1024 * 1024
SCRUB_MAX_AGE_NS = 24 * 60 * 60 * 10**9
MANIFEST = "segments.json"
INDEX = "replay.sqlite"
_DOMAIN = b"DINCHARYA-SEGMENT-MANIFEST-v1\0"
_EMPTY_SHA = hashlib.sha256(b"").hexdigest()


def _segment_name(number):
    return f"segment-{number:08d}.log"


def _stamp(fd):
    info = os.fstat(fd)
    return [info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns]


def _file_stamp(root, name):
    fd = _open_file(root,name,os.O_RDONLY)
    try:
        return _stamp(fd)
    finally:
        os.close(fd)


def _directory_sync(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _read_manifest(root, key):
    try:
        fd = _open_file(root, MANIFEST, os.O_RDONLY)
    except FileNotFoundError as error:
        raise MissingHistoryError("Segmented manifest is missing") from error
    with os.fdopen(fd,"rb") as handle:
        raw = handle.read(MAX_MANIFEST_BYTES + 1)
        stamp = _stamp(handle.fileno())
    if len(raw) > MAX_MANIFEST_BYTES:
        raise EncodingError("Segmented manifest exceeds bound")
    manifest = _parse(raw)
    if canonical(manifest) != raw:
        raise EncodingError("Noncanonical segmented manifest")
    _exact(manifest, {"version","head","segments","index_root","index_stamp","scrubbed_ns","auth_tag"}, "manifest")
    _check_tag(key, _DOMAIN, {k:v for k,v in manifest.items() if k != "auth_tag"}, manifest["auth_tag"])
    _integer(manifest["version"], "manifest version", 1, 1)
    _integer(manifest["scrubbed_ns"], "scrub time", 1, 2**63-1)
    head = _verified_head(key, manifest["head"])
    _integer(head["sequence"], "history length", 0, MAX_SEGMENTED_RECORDS)
    _digest(manifest["index_root"], "index root")
    _validate_stamp(manifest["index_stamp"])
    segments = manifest["segments"]
    if type(segments) is not list or not 1 <= len(segments) <= MAX_SEGMENTS:
        raise EncodingError("Invalid segment count")
    next_sequence, tip = 1, ZERO_DIGEST
    for entry in segments:
        _exact(entry, {"first","last","start","tip","sha256","stamp"}, "segment")
        if entry["first"] != next_sequence or entry["start"] != tip:
            raise HeadMismatchError("Discontinuous segment manifest")
        first, last = entry["first"], entry["last"]
        _integer(first, "first sequence", 1, MAX_SEGMENTED_RECORDS + 1)
        empty = len(segments) == 1 and head["sequence"] == 0
        _integer(last, "last sequence", first if not empty else 0, first+SEGMENT_RECORDS-1)
        for field in ("start","tip","sha256"):
            _digest(entry[field], field)
        stamp_values = entry["stamp"]
        _validate_stamp(stamp_values)
        if not (0 <= stamp_values[2] <= SEGMENT_BYTES and bool(stamp_values[2]) != empty):
            raise EncodingError("Invalid segment byte count")
        if empty and (last != 0 or entry["tip"] != ZERO_DIGEST or entry["sha256"] != _EMPTY_SHA):
            raise HeadMismatchError("Empty segmented journal has historical data")
        next_sequence, tip = last + 1, entry["tip"]
    if (next_sequence - 1,tip) != (head["sequence"],head["record_digest"]):
        raise HeadMismatchError("Segment manifest does not end at the exact journal head")
    return manifest, stamp


def _validate_stamp(stamp):
    if type(stamp) is not list or len(stamp) != 5:
        raise EncodingError("Malformed file metadata")
    for value in stamp:
        _integer(value,"file metadata",0,2**64-1)


def _write_manifest(root, key, manifest):
    body = {k:v for k,v in manifest.items() if k != "auth_tag"}
    signed = {**body,"auth_tag":_tag(key,_DOMAIN,body)}
    data = canonical(signed)
    if len(data) > MAX_MANIFEST_BYTES:
        raise EncodingError("Segmented manifest exceeds bound")
    _atomic_write(root, MANIFEST, data)
    fd = _open_file(root, MANIFEST, os.O_RDONLY)
    try:
        return signed, _stamp(fd)
    finally:
        os.close(fd)


def _open_segment(root, number, flags):
    try:
        return _open_file(root, _segment_name(number), flags)
    except FileNotFoundError as error:
        raise MissingHistoryError("Required authority segment is missing") from error


def _validated_stamp(fd, entry, *, allow_relocated=False):
    stamp = _stamp(fd)
    if stamp[2] != entry["stamp"][2] or (not allow_relocated and stamp != entry["stamp"]):
        raise AuthenticationError("Authority segment changed since verification")
    return stamp


def _device_moved(root, manifest):
    """Whether one new device number is the only difference from the authenticated stamps, as after a WSL restart.

    Inode, size and both times must still match for every file. The caller then replays the full history."""
    recorded = [entry["stamp"] for entry in manifest["segments"]] + [manifest["index_stamp"]]
    current = []
    for number in range(len(manifest["segments"])):
        fd = _open_segment(root,number,os.O_RDONLY)
        try:
            current.append(_stamp(fd))
        finally:
            os.close(fd)
    try:
        current.append(_file_stamp(root,INDEX))
    except OSError:
        return False                    # a missing or unusable cache is not a move; the caller's own checks decide
    moves = {(old[0],new[0]) for old,new in zip(recorded,current,strict=True)}
    return (all(old[1:] == new[1:] for old,new in zip(recorded,current,strict=True))
            and len(moves) == 1 and all(old != new for old,new in moves))


def _active_hash(root, segments):
    segment = segments[-1]
    fd = _open_segment(root, len(segments)-1, os.O_RDONLY)
    with os.fdopen(fd,"rb") as handle:
        _validated_stamp(handle.fileno(),segment)
        digest = hashlib.file_digest(handle,"sha256")
        _validated_stamp(handle.fileno(),segment)
    if digest.hexdigest() != segment["sha256"]:
        raise AuthenticationError("Active authority segment hash differs")
    return digest


def _check_inventory(root, segments):
    actual = {p.name for p in root.glob("segment-*.log")}
    if actual != {_segment_name(i) for i in range(len(segments))}:
        raise MissingHistoryError("Segment inventory differs from authenticated manifest")


def _empty_entry(first, digest, stamp):
    return dict(first=first,last=first-1,start=digest,tip=digest,sha256=_EMPTY_SHA,stamp=stamp)


def _is_full(entry, next_bytes):
    return entry["last"] - entry["first"] + 1 >= SEGMENT_RECORDS or entry["stamp"][2] + next_bytes > SEGMENT_BYTES


def _frame_auth(key, raw):
    if len(raw) > MAX_RECORD_BYTES or not raw.endswith(b"\n"):
        raise EncodingError("Incomplete or oversized authority frame")
    record = _parse(raw[:-1])
    if record_bytes(record) != raw:
        raise EncodingError("Noncanonical authority frame")
    _check_tag(key, b"DINCHARYA-JOURNAL-RECORD-v1\0",
               {k:record[k] for k in _RECORD_FIELDS - {"auth_tag"}}, record["auth_tag"])
    return record


def _scan(root, key, manifest, index, *, collect=False, relocated=False):
    """Verify all bytes and replay known semantics into a fresh cache."""
    head = manifest["head"]
    stream = head["stream_id"]
    records, stamps = [], []
    generation, epoch, previous = None, None, ZERO_DIGEST
    sequence = 0
    replay = ReplayBuild(index)
    try:
        for number, segment in enumerate(manifest["segments"]):
            fd = _open_segment(root, number, os.O_RDONLY)
            digest = hashlib.sha256()
            with os.fdopen(fd,"rb") as handle:
                stamp = _validated_stamp(handle.fileno(), segment, allow_relocated=relocated)
                for sequence in range(segment["first"],segment["last"]+1):
                    raw = handle.readline(MAX_RECORD_BYTES+1)
                    record = _frame_auth(key, raw)
                    generation, epoch = _verify_frame(record,replay,stream,sequence,previous,generation,epoch)
                    digest.update(raw)
                    previous = hashlib.sha256(raw).hexdigest()
                    if collect:
                        records.append(record)
                if handle.read(1) or digest.hexdigest() != segment["sha256"] or segment["tip"] != previous:
                    raise AuthenticationError("Sealed authority segment bytes do not match")
                if _stamp(handle.fileno()) != stamp:
                    raise AuthenticationError("Authority segment changed during full replay")
                stamps.append(stamp)
        if sequence and (generation,epoch) != (head["recovery_generation"],head["authority_epoch"]):
            raise HeadMismatchError("Full replay ended at the wrong authority epoch")
        if replay.finish().hex() != manifest["index_root"]:
            raise AuthenticationError("Full replay differs from authenticated index root")
        index.commit()
    except Exception:
        index.rollback()
        raise
    return tuple(records), stamps


@contextmanager
def _scratch_index(root=None):
    with TemporaryDirectory(prefix=".authority-index-",dir=root) as tmp:
        path = Path(tmp) / INDEX
        index = ReplayIndex(path,EMPTY_ROOT,create=True)
        try:
            yield path, index
        finally:
            index.close()


class SegmentedJournal(AuthorityJournal):
    """Opt-in format. Writes require the exact independent pin and custody port."""

    def __init__(self, root, key, lock_fd, manifest, stamp, index, active, *, independently_pinned):
        super().__init__(root,key,lock_fd,[],manifest["head"],independently_pinned=independently_pinned)
        self._manifest = manifest
        self._manifest_stamp = stamp
        self._index = index
        self._active = active

    @classmethod
    def create(cls, path, key, *, stream_id=None, authority_epoch=None, recovery_generation=1):
        root = _root(path,create=True).absolute()
        key = _key(key)
        genesis = _head(key,stream_id or str(uuid4()),recovery_generation,0,ZERO_DIGEST,authority_epoch or str(uuid4()))
        _build(root,key,genesis,(),genesis)
        return cls.open(root,key,trusted_head=genesis)

    @classmethod
    def open(cls, path, key, *, trusted_head=None):
        root, key = _root(path).absolute(), _key(key)
        lock_fd = cls._lock(root,True)
        index = None
        try:
            manifest, stamp = _read_manifest(root,key)
            if trusted_head is not None:
                cls._compare_head(root,key,manifest["head"],trusted_head)
            _check_inventory(root,manifest["segments"])
            if trusted_head is not None and _device_moved(root,manifest):
                # Same files behind a new device number: authenticate and replay everything, then record it.
                cls._scrub_locked(root,key,manifest)
                manifest, stamp = _read_manifest(root,key)
            if _file_stamp(root,INDEX) != manifest["index_stamp"]:
                raise AuthenticationError("Replay index file changed since verified publication")
            index = ReplayIndex(root/INDEX,bytes.fromhex(manifest["index_root"]))
            active = _active_hash(root,manifest["segments"])
            writer = cls(root,key,lock_fd,manifest,stamp,index,active,independently_pinned=trusted_head is not None)
            writer._refresh()
            return writer
        except Exception:
            if index is not None:
                index.close()
            os.close(lock_fd)
            raise

    def close(self):
        if os.getpid() != self._pid:
            return super().close()
        with self._mutex:
            if not self._closed:
                try:
                    self._index.close()
                finally:
                    super().close()

    def _refresh(self):
        if os.getpid() != self._pid:
            raise WriterLocked("A forked process cannot use the segmented writer")
        if self._closed or self._poisoned:
            raise AppendIndeterminate("Usable segmented journal writer required")
        fd = _open_file(self._root,MANIFEST,os.O_RDONLY)
        try:
            if _stamp(fd) != self._manifest_stamp:
                raise AuthenticationError("Segment manifest changed outside the writer")
        finally:
            os.close(fd)
        for number, entry in enumerate(self._manifest["segments"]):
            fd = _open_segment(self._root,number,os.O_RDONLY)
            try:
                _validated_stamp(fd,entry)
            finally:
                os.close(fd)
        if _file_stamp(self._root,INDEX) != self._manifest["index_stamp"]:
            raise AuthenticationError("Replay index file changed since verified publication")
        self._index._check_root()

    def require_authority_tip(self):
        super().require_authority_tip()
        with self._mutex:
            if self._tip_custodian is None:
                raise TrustedHeadRequired("Segmented journal requires independent tip advancement")
            elapsed = time_ns() - self._manifest["scrubbed_ns"]
            if not 0 <= elapsed <= SCRUB_MAX_AGE_NS:
                raise TrustedHeadRequired("Full authority history scrub is due")
            self._refresh()

    def bind_tip_custodian(self, custodian):
        # Base binding validates the independent initial tip before any
        # positive operation. It does not advance the pin.
        if not callable(getattr(custodian,"read",None)) or not callable(getattr(custodian,"advance",None)):
            raise TrustedHeadRequired("Independent durable compare-and-swap required")
        with self._mutex:
            self._refresh()
            if (not self._independently_pinned
                    or (self._tip_custodian is not None and self._tip_custodian is not custodian)
                    or custodian.read() != self._head):
                raise TrustedHeadRequired("Exact independent starting tip required")
            elapsed = time_ns() - self._manifest["scrubbed_ns"]
            if not 0 <= elapsed <= SCRUB_MAX_AGE_NS:
                raise TrustedHeadRequired("Full authority history scrub is due")
            self._tip_custodian = custodian

    def operation(self, operation_id):
        with self._mutex:
            self._refresh()
            pair = self._index.get("operation",operation_id)
            if pair is None:
                raise InvalidTransition("Unknown operation")
            return deepcopy(pair[0]), deepcopy(pair[-1])

    def require_settled_operations(self):
        """Fail startup before transport when authenticated operations remain pending."""
        with self._mutex:
            self.require_authority_tip()
            if self._index.get("counter", "unresolved", 0):
                raise InvalidTransition("Unresolved journal operations require inspection")

    def interrupted_reminder(self):
        """The intent of the reminder that a crash left open, or None when nothing is open. Only the newest entry can be it; any other
        open operation needs inspection."""
        with self._mutex:
            self.require_authority_tip()
            unresolved = self._index.get("counter", "unresolved", 0)
            if not unresolved:
                return None
            fd = _open_segment(self._root,len(self._manifest["segments"])-1,os.O_RDONLY)
            with os.fdopen(fd,"rb") as handle:
                raw = handle.read().splitlines(keepends=True)[-1]
            if hashlib.sha256(raw).hexdigest() != self._head["record_digest"]:
                raise AuthenticationError("Newest authority record differs from the verified head")
            record = _frame_auth(self._key,raw)
            if unresolved != 1 or (record["event"],record["phase"]) != ("reminder","intent"):
                raise InvalidTransition("Unresolved journal operations require inspection")
            return record

    def close_interrupted(self, operation):
        """Its result is unknown: the outcome is `uncertain`, and no later attempt is accepted."""
        self.reminder_outcome(operation,"uncertain",hashlib.sha256(canonical(dict(operation=operation,outcome="uncertain"))).hexdigest())

    def attempt_outcome(self, epoch, obj):
        """The recorded outcome of exactly this attempt, or None when it is not in the journal and would be the next one."""
        with self._mutex:
            self.require_authority_tip()
            known = self._index.get("lease", obj["attempt_lease"])
            attempt, outcome, at = self._index.get("delivery", _delivery_key(dict(object=obj)), (0, "rejected", epoch))
            if at != epoch or (attempt != obj["attempt_number"] if known else (attempt,outcome) != (obj["attempt_number"]-1,"rejected")):
                raise InvalidTransition("The interrupted reminder is not the attempt in the journal")
            return outcome if known else None

    def cutover_state(self):
        """Return the authenticated pending and committed cutover operation IDs."""
        with self._mutex:
            self.require_authority_tip()
            return (self._index.get("lifecycle", "pending_cutover"),
                    self._index.get("lifecycle", "committed_cutover"))

    def _last_checkpoint(self):
        with self._mutex:
            self._refresh()
            return self._index.get("lifecycle","last_checkpoint")

    def _append_locked(self, event, phase, operation, epoch, role, obj, evidence, generation, head_epoch):
        self.require_authority_tip()
        head = self._head
        sequence = head["sequence"]+1
        if sequence > MAX_SEGMENTED_RECORDS:
            raise EncodingError("Segmented authority history is full")
        record = _record(self._key,head["stream_id"],generation or head["recovery_generation"],
                         sequence,head["record_digest"],operation,epoch,role,event,phase,obj,evidence)
        data = record_bytes(record)
        digest = hashlib.sha256(data).hexdigest()
        target = _head(self._key,head["stream_id"],record["recovery_generation"],sequence,digest,head_epoch or epoch)
        segments = list(self._manifest["segments"])
        number = len(segments)-1
        entry = segments[-1].copy()
        rotate = _is_full(entry,len(data))
        if rotate and len(segments) >= MAX_SEGMENTS:
            raise EncodingError("Segmented authority file count exhausted")
        self._index.begin()
        try:
            verified = _verify_frame(record,self._index,head["stream_id"],sequence,head["record_digest"],
                                     head["recovery_generation"] if head["sequence"] else None,head["authority_epoch"])
            if verified != (target["recovery_generation"],target["authority_epoch"]):
                raise HeadMismatchError("Record would publish a mismatched authority epoch")
            self._index.flush()
        except Exception:
            self._index.rollback()
            raise
        self._poisoned = True
        try:
            if rotate:
                number += 1
                fd = _open_segment(self._root,number,os.O_WRONLY | os.O_CREAT | os.O_EXCL)
                entry = _empty_entry(sequence,head["record_digest"],_stamp(fd))
                segments.append(entry)
                active = hashlib.sha256()
            else:
                fd = _open_segment(self._root,number,os.O_WRONLY | os.O_APPEND)
                segments[-1] = entry
                active = self._active.copy()
            try:
                _validated_stamp(fd,entry)
                _write_all(fd,data)
                os.fsync(fd)
                active.update(data)
                entry.update(last=sequence,tip=digest,sha256=active.hexdigest(),stamp=_stamp(fd))
            finally:
                os.close(fd)
            if rotate:
                _directory_sync(self._root)
            self._index.commit()
            updated = {**self._manifest,"head":target,"segments":segments,"index_root":self._index.root.hex(),
                       "index_stamp":_file_stamp(self._root,INDEX)}
            manifest, stamp = _write_manifest(self._root,self._key,updated)
            if self._tip_custodian.advance(dict(head),dict(target)) is not True or self._tip_custodian.read() != target:
                raise AuthenticationError("Independent tip update was not confirmed")
        except Exception as error:
            self._index.rollback()
            raise AppendIndeterminate("Segment, manifest or independent tip publication is indeterminate") from error
        self._manifest, self._manifest_stamp, self._active = manifest, stamp, active
        self._head = target
        self._poisoned = False
        return deepcopy(record)

    def authority_snapshot(self):
        with self.hold_authority_tip():
            with _scratch_index(self._root) as (_,index):
                records, _ = _scan(self._root,self._key,self._manifest,index,collect=True)
            return Verification(records,dict(self._head),"trusted_tip_match")

    def verify_recovery_history(self):
        with self.hold_authority_tip():
            with _scratch_index(self._root) as (_,index):
                _scan(self._root,self._key,self._manifest,index)

    @classmethod
    def read(cls, path, key, *, trusted_head=None, trusted_checkpoint=None):
        if trusted_head is not None and trusted_checkpoint is not None:
            raise ValueError("Choose a trusted tip or checkpoint")
        root, key = _root(path).absolute(), _key(key)
        lock_fd = cls._lock(root,False)
        try:
            manifest, _ = _read_manifest(root,key)
            head = manifest["head"]
            if trusted_head is not None:
                cls._compare_head(root,key,head,trusted_head)
            _check_inventory(root,manifest["segments"])
            with _scratch_index() as (_,index):
                records, _ = _scan(root,key,manifest,index,collect=True,relocated=_device_moved(root,manifest))
            status = "trusted_tip_match" if trusted_head is not None else "authenticated_local"
            if trusted_checkpoint is not None:
                anchor = cls._compare_checkpoint(root,key,head,records,trusted_checkpoint)
                status = "authenticated_suffix" if head["sequence"] > anchor["sequence"] else "checkpoint_only"
            return Verification(records,head,status)
        finally:
            os.close(lock_fd)

    @classmethod
    def checkpoint_head(cls, path, key):
        history = cls.read(path,key)
        return cls._compare_checkpoint(path,key,history.head,history.records,history.head)

    @classmethod
    def scrub(cls, path, key, *, trusted_head, rebuild=False):
        """Authenticate every historical byte before refreshing or rebuilding the cache."""
        root, key = _root(path).absolute(), _key(key)
        lock_fd = cls._lock(root,True)
        try:
            manifest, _ = _read_manifest(root,key)
            cls._compare_head(root,key,manifest["head"],trusted_head)
            _check_inventory(root,manifest["segments"])
            cls._scrub_locked(root,key,manifest,rebuild=rebuild)
        finally:
            os.close(lock_fd)

    @staticmethod
    def _scrub_locked(root, key, manifest, *, rebuild=False):
        """Body of a scrub: the caller holds the writer lock and has compared the independent head."""
        relocated = rebuild or _device_moved(root,manifest)
        with _scratch_index(root) as (replacement,index):
            _, stamps = _scan(root,key,manifest,index,relocated=relocated)
            if rebuild:
                index.close()
                # SQLite's rollback journal should never be retained when
                # replacing its cache. Require manual inspection if it is.
                if any(os.path.lexists(str(root/INDEX)+suffix) for suffix in ("-journal","-wal","-shm")):
                    raise AuthenticationError("Interrupted replay cache needs manual inspection")
                os.replace(replacement,root/INDEX)
                _directory_sync(root)
            else:
                existing = ReplayIndex(root/INDEX,index.root)
                try:
                    existing.audit()
                finally:
                    existing.close()
        for entry, stamp in zip(manifest["segments"],stamps,strict=True):
            entry["stamp"] = stamp
        manifest["scrubbed_ns"] = time_ns()
        manifest["index_stamp"] = _file_stamp(root,INDEX)
        _write_manifest(root,key,manifest)


def _build(root, key, genesis, records, expected=None):
    """Build an offline format from verified frames; publish the manifest last."""
    lock = AuthorityJournal._lock(root,True,create=True)
    index = None
    fd = -1
    try:
        if {entry.name for entry in root.iterdir()} != {"writer.lock"}:
            raise FileExistsError("Offline conversion requires a fresh destination")
        index = ReplayIndex(root/INDEX,EMPTY_ROOT,create=True)
        replay = ReplayBuild(index)
        fd = _open_segment(root,0,os.O_WRONLY | os.O_CREAT | os.O_EXCL)
        entry = _empty_entry(1,ZERO_DIGEST,_stamp(fd))
        digest = hashlib.sha256()
        segments = []
        generation, epoch = genesis["recovery_generation"],genesis["authority_epoch"]
        sequence, previous, size = 0,ZERO_DIGEST,0
        for sequence, supplied in enumerate(records,1):
            if sequence > MAX_SEGMENTED_RECORDS:
                raise EncodingError("Offline history exceeds supported record count")
            data = record_bytes(supplied)
            record = _frame_auth(key,data)
            if sequence == 1 and (record["recovery_generation"],record["authority_epoch"]) != (generation,epoch):
                raise HeadMismatchError("Offline conversion requires the exact original genesis")
            generation, epoch = _verify_frame(record,replay,genesis["stream_id"],sequence,previous,
                                              generation if sequence > 1 else None,epoch)
            # Size is tracked without a per-frame stat or fsync on bulk import.
            if entry["last"]-entry["first"]+1 >= SEGMENT_RECORDS or size+len(data) > SEGMENT_BYTES:
                os.fsync(fd)
                entry.update(sha256=digest.hexdigest(),stamp=_stamp(fd))
                segments.append(entry)
                os.close(fd)
                fd = -1
                if len(segments) >= MAX_SEGMENTS:
                    raise EncodingError("Offline history exceeds segment count")
                fd = _open_segment(root,len(segments),os.O_WRONLY | os.O_CREAT | os.O_EXCL)
                entry = _empty_entry(sequence,previous,_stamp(fd))
                digest = hashlib.sha256()
                size = 0
            _write_all(fd,data)
            digest.update(data)
            size += len(data)
            previous = hashlib.sha256(data).hexdigest()
            entry.update(last=sequence,tip=previous)
        os.fsync(fd)
        entry.update(sha256=digest.hexdigest(),stamp=_stamp(fd))
        segments.append(entry)
        head = _head(key,genesis["stream_id"],generation,sequence,previous,epoch)
        if expected is not None and head != expected:
            raise HeadMismatchError("Offline conversion changed the independently pinned journal")
        replay.finish()
        index.commit()
        _directory_sync(root)
        _write_manifest(root,key,dict(version=1,head=head,segments=segments,index_root=index.root.hex(),
                                      index_stamp=_file_stamp(root,INDEX),scrubbed_ns=time_ns()))
        return head
    finally:
        if fd >= 0:
            os.close(fd)
        if index is not None:
            index.close()
        os.close(lock)


def migrate_offline(source, destination, key, *, trusted_head):
    """Copy an exact legacy stream into a new owner-only directory."""
    if os.path.lexists(Path(source)/MANIFEST):
        raise ValueError("Offline migration expects the original journal format")
    key = _key(key)
    history = AuthorityJournal.read(source,key,trusted_head=trusted_head)
    if history.history_status != "trusted_tip_match":
        raise TrustedHeadRequired("Offline conversion requires an exact independent tip")
    first = history.records[0] if history.records else history.head
    genesis = _head(key,history.head["stream_id"],first["recovery_generation"],0,ZERO_DIGEST,first["authority_epoch"])
    target = Path(destination).absolute()
    target.mkdir(mode=0o700)
    return _build(_root(target),key,genesis,history.records,history.head)
