"""One-time replacement of an unused journal, anchored in database evidence."""
from hashlib import file_digest, sha256
import json
import os

from dincharya.authority_journal import InvalidTransition, _digest, _open_file, canonical
from dincharya.journal_operations import _idle
from dincharya.operational_custody import _exact_uuid


class PreActivationReplacement:
    def __init__(self, cutover, raw, approved_sha):
        _digest(approved_sha, "reviewed replacement digest")
        incident = json.loads(raw)
        if (canonical(incident)!=raw or sha256(raw).hexdigest()!=approved_sha
                or set(incident)!={"old_final","old_stream","pre_archive","post_archive",
                                   "new_stream","plan_sha256","operation"}):
            raise InvalidTransition("Exact replacement review required")
        for name in ("old_final","pre_archive","post_archive"):
            _digest(incident[name], "incident evidence digest")
        for name in ("old_stream","new_stream"):
            _exact_uuid(incident[name])
        if (incident["old_stream"]==incident["new_stream"]
                or incident["pre_archive"]==incident["post_archive"]
                or incident["new_stream"]!=cutover.journal.head["stream_id"]
                or incident["post_archive"]!=cutover.plan["archive_sha256"]
                or (incident["plan_sha256"],incident["operation"])!=(cutover.digest,str(cutover.operation))):
            raise InvalidTransition("Replacement and cutover evidence differ")
        self.cutover,self.raw,self.incident=cutover,raw,incident

    def prepare(self, reviewer):
        _idle(reviewer)
        self.cutover._check()
        journal=self.cutover.journal
        pending,committed=journal.cutover_state()
        if (committed is not None or journal.head["sequence"]>1
                or pending not in (None,str(self.cutover.operation))):
            raise InvalidTransition("Replacement requires a new journal and the first reviewed operation")
        with os.fdopen(_open_file(self.cutover.archive,self.incident["pre_archive"]+".cms",os.O_RDONLY),"rb") as src:
            if file_digest(src,"sha256").hexdigest()!=self.incident["pre_archive"]:
                raise InvalidTransition("Original pre-migration recovery point differs")
        self.cutover.prepare(reviewer,replacement=True)
        intent,_=self.cutover._record()
        reviewer.execute("SELECT beta.review_key_replacement(%s,%s,%s,%s)",
                         (self.cutover.operation,self.cutover.digest,intent,self.raw.decode()))


def assert_replacement_stream(connection, journal):
    if connection.execute("SELECT to_regprocedure('beta.replacement_stream_binding(uuid)') IS NOT NULL"
                          ).fetchone()==(True,) and connection.execute(
            "SELECT beta.replacement_stream_binding(%s)",(journal.head["stream_id"],)).fetchone()!=(True,):
        raise InvalidTransition("Journal stream is fenced by the replacement decision")
