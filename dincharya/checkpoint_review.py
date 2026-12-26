"""Restore-qualified retention planning. The decryption and signing key stay separate."""
from datetime import date
from hashlib import sha256
import json
import re
import subprocess
from tempfile import TemporaryDirectory

from dincharya.authority_journal import InvalidTransition, _digest, canonical, record_bytes
from dincharya.daily_checkpoint import _ciphertext, _known_checkpoint, retention
from dincharya.operational_custody import private_bytes, private_root


class RestoreReviews:
    def __init__(self, root, public_key_sha256):
        self.root=private_root(root)
        _digest(public_key_sha256,"archive recovery reviewer key pin")
        self.public_key=private_bytes(self.root,"reviewer.pem",4096)
        if not self.public_key.startswith(b"-----BEGIN PUBLIC KEY-----\n") or sha256(self.public_key).hexdigest()!=public_key_sha256:
            raise InvalidTransition("Archive recovery reviewer key pin mismatch")

    def verified(self, day, record):
        digest=record["evidence"]["ciphertext_sha256"]
        try:
            raw=private_bytes(self.root,digest+".json",4096)
            signature=private_bytes(self.root,digest+".sig",128)
        except FileNotFoundError:
            return False
        value=json.loads(raw)
        expected=dict(version=1,day=day.isoformat(),ciphertext_sha256=digest,
                      checkpoint_sha256=sha256(record_bytes(record)).hexdigest(),
                      database_head_sha256=record["evidence"]["database_head_sha256"],
                      epoch=record["authority_epoch"],restore_fenced=True)
        if (type(value) is not dict or value.keys()!=expected.keys()|{"origin_cluster","restore_cluster"}
                or canonical(value)!=raw or canonical({k:value[k] for k in expected})!=canonical(expected)
                or any(type(value[k]) is not str or not re.fullmatch(r"[1-9][0-9]{0,19}",value[k])
                       for k in ("origin_cluster","restore_cluster"))
                or value["origin_cluster"]==value["restore_cluster"] or len(signature)!=64):
            raise InvalidTransition("Archive restore review does not bind the exact checkpoint")
        with TemporaryDirectory() as temp:
            from pathlib import Path
            scratch=Path(temp)
            for name,data in (("public.pem",self.public_key),("record",raw),("signature",signature)):
                (scratch/name).write_bytes(data)
            result=subprocess.run(["openssl","pkeyutl","-verify","-pubin","-inkey",scratch/"public.pem",
                         "-rawin","-in",scratch/"record","-sigfile",scratch/"signature"],
                         stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=10)
        if result.returncode!=0:
            raise InvalidTransition("Archive restore review signature verification failed")
        return True


def verified_retention(journal, spool, days, reviews):
    """Plan retention only across verified restores. Keep unreviewed copies intact."""
    dates=set(days)
    if len(dates)>10000 or any(type(day) is not date for day in dates):
        raise ValueError("Supply bounded checkpoint dates")
    verified=[]
    with journal.hold_authority_tip() as head:
        root=private_root(spool)
        for day in dates:
            record=_known_checkpoint(journal,head,day)
            if record is not None:
                _ciphertext(root,record["evidence"]["ciphertext_sha256"])
                if reviews.verified(day,record):
                    verified.append(day)
        return retention(journal,spool,verified)
