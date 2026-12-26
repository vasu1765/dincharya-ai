"""Attended local checkpoint and ciphertext retention contract."""
from dataclasses import dataclass
from datetime import date, datetime, time
from hashlib import file_digest
import os
from pathlib import Path
from uuid import UUID, uuid5
from zoneinfo import ZoneInfo

from dincharya.authority_journal import InvalidTransition, _digest, _open_file, _root
from dincharya.beta_archive import seal


IST = ZoneInfo("Asia/Kolkata")


@dataclass(frozen=True, slots=True)
class SnapshotState:
    epoch: str
    database_head_sha256: str
    poller: bool
    worker: bool


@dataclass(frozen=True, slots=True)
class Retention:
    daily: tuple[str, ...]
    weekly: tuple[str, ...]
    surplus: tuple[str, ...]


def _identity(head, day):
    if type(day) is not date:
        raise ValueError("A civil checkpoint date is required")
    stream = UUID(head["stream_id"])
    return (str(uuid5(stream,"daily-checkpoint-operation:"+day.isoformat())),
            str(uuid5(stream,"daily-checkpoint-record:"+day.isoformat())))


def _known_checkpoint(journal, head, day):
    operation, checkpoint = _identity(head,day)
    try:
        _, latest = journal.operation(operation)
    except InvalidTransition:
        return None
    if latest["phase"]!="checkpoint" or latest["object"]["checkpoint_id"]!=checkpoint:
        raise InvalidTransition("Daily checkpoint identity was used out of contract")
    return latest


def _stopped(root):
    fd = _open_file(_root(root),"STOP",os.O_RDONLY)
    os.close(fd)


def _parked(state, head):
    if (type(state) is not SnapshotState or state.epoch!=head["authority_epoch"]
            or state.poller is not False or state.worker is not False):
        raise InvalidTransition("Checkpoint requires the exact parked database epoch")
    _digest(state.database_head_sha256,"database operation head")


def _ciphertext(root, digest):
    _digest(digest,"ciphertext checksum")
    fd = _open_file(root,digest+".cms",os.O_RDONLY)
    with os.fdopen(fd,"rb") as handle:
        if file_digest(handle,"sha256").hexdigest()!=digest:
            raise InvalidTransition("Local checkpoint ciphertext integrity failed")
    return digest+".cms"


def capture(journal, *, now, clock, state_root, spool, certificate, certificate_sha256, observe, dump):
    """Run one due local checkpoint while the reviewed operator is parked.

    The supplied database adapter must own the maintenance fence. Its digest
    and dump must come from the exact stable, read-only snapshot requested.
    The journal lock prevents a concurrent journal effect during capture.
    """
    if not isinstance(now,datetime) or now.utcoffset() is None or type(clock) is not time or clock.tzinfo is not None:
        raise ValueError("Use a zoned current time and a configured IST checkpoint time")
    local = now.astimezone(IST)
    if local.time() < clock:
        return None
    with journal.hold_authority_tip() as head:
        _stopped(state_root)
        spool = _root(spool)
        existing = _known_checkpoint(journal,head,local.date())
        if existing is not None:
            return _ciphertext(spool,existing["evidence"]["ciphertext_sha256"])
        state = observe()
        _parked(state,head)
        with dump(state) as source:
            digest = seal(source,spool,certificate,certificate_sha256)
        _stopped(state_root)
        if observe()!=state:
            raise InvalidTransition("Database or ownership changed during checkpoint")
        name = _ciphertext(spool,digest)
        operation, checkpoint = _identity(head,local.date())
        journal.checkpoint(checkpoint,state.database_head_sha256,digest,operation_id=operation)
        return name


def retention(journal, spool, days):
    """Plan 7 daily and 4 weekly representatives by verified journal date.

    A physical ciphertext may satisfy both policies. Only authenticated
    ciphertext appears in the surplus list. No files are removed by this API.
    """
    dates = set(days)
    if len(dates)>10000 or any(type(day) is not date for day in dates):
        raise ValueError("Supply a bounded set of explicit checkpoint dates")
    spool = _root(Path(spool))
    daily,weekly,surplus,weeks = [],[],[],set()
    with journal.hold_authority_tip() as head:
        for day in sorted(dates,reverse=True):
            record = _known_checkpoint(journal,head,day)
            if record is None:
                continue
            name = _ciphertext(spool,record["evidence"]["ciphertext_sha256"])
            week = day.isocalendar()[:2]
            keep_daily = len(daily)<7
            keep_weekly = len(weekly)<4 and week not in weeks
            if keep_daily:
                daily.append(name)
            if keep_weekly:
                weeks.add(week)
                weekly.append(name)
            if not keep_daily and not keep_weekly:
                surplus.append(name)
    retained = set(daily) | set(weekly)
    return Retention(tuple(daily),tuple(weekly),tuple(name for name in dict.fromkeys(surplus) if name not in retained))


def verify_replica(digest, read_ciphertext):
    """Verify an exact mock or separately authorized ciphertext replica."""
    _digest(digest,"ciphertext checksum")
    with read_ciphertext(digest) as handle:
        return file_digest(handle,"sha256").hexdigest()==digest
