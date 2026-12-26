"""Private local custody ports for attended provisioning and synthetic rehearsal."""
import fcntl
from hashlib import sha256
import hmac
import os
from pathlib import Path
from uuid import UUID, uuid4

from dincharya.authority_journal import InvalidTransition, JournalError, _atomic_write, _open_file, _read_json, _root, canonical
from dincharya.journal_delivery import DeliveryEvidence


def private_root(value):
    path = Path(value)
    if not path.is_absolute() or path.resolve() != path:
        raise ValueError("Private custody directory must be an exact absolute Linux path")
    return _root(path)


def private_bytes(root, name, maximum):
    with os.fdopen(_open_file(root,name,os.O_RDONLY),"rb") as handle:
        data = handle.read(maximum+1)
    if not 1 <= len(data) <= maximum:
        raise ValueError("Invalid private custody input size")
    return data


def _exact_uuid(value):
    if type(value) is not str or str(UUID(value)) != value:
        raise ValueError("Noncanonical custody identity")
    return value


class FileHeadCustody:
    """Durable local compare-and-swap, backed by a separately provided volume."""
    def __init__(self, root):
        self.root = private_root(root)
        if not os.access(self.root,os.W_OK):
            raise PermissionError("Independent tip directory must be writable")
        os.close(_open_file(self.root,"custody.lock",os.O_RDWR))

    def read(self):
        return _read_json(self.root,"head.json")

    def advance(self, expected, updated):
        fd = _open_file(self.root,"custody.lock",os.O_RDWR)
        try:
            fcntl.flock(fd,fcntl.LOCK_EX | fcntl.LOCK_NB)
            if self.read()!=expected or updated["stream_id"]!=expected["stream_id"] \
                    or updated["sequence"]!=expected["sequence"]+1:
                return False
            _atomic_write(self.root,"head.json",canonical(updated))
            return self.read()==updated
        finally:
            os.close(fd)


class FileReceiptCustody:
    """Append-only authenticated positive receipts in a separate private vault."""
    def __init__(self, root, key):
        self.root = private_root(root)
        if not os.access(self.root,os.W_OK):
            raise PermissionError("Receipt vault must be writable")
        if type(key) is not bytes or len(key)!=32:
            raise ValueError("Invalid receipt authentication key")
        self._key = key

    def _binding(self, claim, operation, payload):
        return dict(operation=_exact_uuid(operation),epoch=claim.epoch,claim=claim.journal_object(),
                    outcome="sent",payload_sha256=sha256(payload).hexdigest())

    def _tag(self, binding):
        return hmac.new(self._key,b"dincharya-receipt-vault-v1\0"+canonical(binding),"sha256").hexdigest()

    def record(self, claim, operation, payload):
        if type(payload) is not bytes or not 1<=len(payload)<=4096:
            raise ValueError("Invalid positive receipt")
        binding=self._binding(claim,operation,payload)
        evidence=DeliveryEvidence("sent",payload,self._tag(binding))
        raw=canonical(dict(binding=binding,payload=payload.hex(),tag=evidence.tag))
        temporary=f".{operation}.{uuid4().hex}.tmp"
        final=operation+".json"
        _atomic_write(self.root,temporary,raw)
        try:
            # A no-replace link prevents rewriting an already recorded receipt.
            os.link(self.root/temporary,self.root/final)
            (self.root/temporary).unlink()
            fd=os.open(self.root,os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        finally:
            (self.root/temporary).unlink(missing_ok=True)
        if not self.authenticate(claim,operation,evidence):
            raise InvalidTransition("Durable receipt could not be independently read back")
        return evidence

    def authenticate(self, claim, operation, evidence):
        if (not isinstance(evidence,DeliveryEvidence) or evidence.outcome!="sent" or type(evidence.payload) is not bytes
                or not 1<=len(evidence.payload)<=4096 or type(evidence.tag) is not str or not evidence.tag.isascii()):
            return False
        try:
            binding=self._binding(claim,operation,evidence.payload)
            value=_read_json(self.root,operation+".json")
            return (value==dict(binding=binding,payload=evidence.payload.hex(),tag=evidence.tag)
                    and hmac.compare_digest(evidence.tag,self._tag(binding)))
        except (JournalError, OSError, ValueError):
            return False
