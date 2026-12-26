"""Attended, journal-bound daily release transitions within one authority epoch."""
from hashlib import file_digest, sha256
import json
import os
import time
from uuid import UUID

from dincharya.authority_journal import InvalidTransition, _digest, _open_file, canonical, record_bytes
from dincharya.daily_checkpoint import _stopped
from dincharya.daily_live import Approval
from dincharya.operational_custody import private_root
from dincharya.journal_operations import _idle


APPROVAL_SECONDS = (7*86400, 35*86400)     # the same two lengths as beta.review_cutover since e0038_02


def plan_bytes(baseline, approval, revision, host, archive_sha256, restore_proof, expires, *, clock=time.time):
    a = Approval.read(approval, revision, host, lambda: json.loads(approval)["start"])
    _digest(archive_sha256, "verified archive digest")
    if (a.profile != "daily" or a.end-a.start not in APPROVAL_SECONDS
            or type(expires) is not int or not clock() < expires <= a.start
            or (a.owner,a.bot)!=(baseline["owner"],baseline["bot"])):
        raise InvalidTransition("Cutover requires the matching future 7 or 35-day daily approval")
    proof = json.loads(restore_proof)
    if proof != {"archive_sha256":archive_sha256,"history_sha256":baseline["history_sha256"],"restored":True} \
            or proof["restored"] is not True or canonical(proof)!=restore_proof:
        raise InvalidTransition("Reviewed restore evidence does not match the archive and baseline")
    return canonical(dict(baseline=baseline, archive_sha256=archive_sha256,
                          restore_proof_sha256=sha256(restore_proof).hexdigest(),
                          approval_sha256=sha256(approval).hexdigest(), revision=revision,
                          opens=a.start, closes=a.end, expires=expires))


class PlannedCutover:
    def __init__(self, journal, state_root, archive_root, raw, approved_digest, operation, restore_proof):
        _digest(approved_digest, "reviewed cutover plan digest")
        self.plan = json.loads(raw)
        if canonical(self.plan)!=raw or sha256(raw).hexdigest()!=approved_digest:
            raise InvalidTransition("Cutover plan bytes differ from reviewed digest")
        proof = json.loads(restore_proof)
        if (self.plan["restore_proof_sha256"]!=sha256(restore_proof).hexdigest() or proof!={"archive_sha256":self.plan["archive_sha256"],
                "history_sha256":self.plan["baseline"]["history_sha256"],"restored":True} or proof["restored"] is not True):
            raise InvalidTransition("Exact verified restore evidence required")
        self.journal = journal
        self.root, self.archive = private_root(state_root), private_root(archive_root)
        self.raw, self.digest, self.operation = raw, approved_digest, UUID(operation)
        if str(self.operation)!=operation or not self.operation.int:
            raise InvalidTransition("Noncanonical cutover operation")
        self.object = {"plan_sha256":approved_digest}
        self.evidence = dict(archive_sha256=self.plan["archive_sha256"],
                             history_sha256=self.plan["baseline"]["history_sha256"],
                             approval_sha256=self.plan["approval_sha256"])
        _digest(self.evidence["archive_sha256"], "verified archive digest")

    def _check(self):
        _stopped(self.root)
        self.journal.require_authority_tip()
        if self.journal.head["authority_epoch"]!=self.plan["baseline"]["epoch"]:
            raise InvalidTransition("Cutover journal belongs to a different authority epoch")

    def _record(self):
        first, last = self.journal.operation(str(self.operation))
        if (first["event"],first["object"],first["evidence"])!=("planned_cutover",self.object,self.evidence):
            raise InvalidTransition("Journal intent differs from reviewed plan")
        return sha256(record_bytes(first)).hexdigest(), last

    def _verify_archive(self):
        with os.fdopen(_open_file(self.archive, self.evidence["archive_sha256"]+".cms", os.O_RDONLY), "rb") as fd:
            if file_digest(fd,"sha256").hexdigest()!=self.evidence["archive_sha256"]:
                raise InvalidTransition("Cutover archive digest mismatch")

    def prepare(self, reviewer, *, replacement=False):
        _idle(reviewer)
        self._check()
        if not replacement:
            from dincharya.journal_replacement import assert_replacement_stream
            assert_replacement_stream(reviewer,self.journal)
        self._verify_archive()
        if (time.time()>=self.plan["expires"]
                or reviewer.execute("SELECT beta.cutover_baseline()").fetchone()!=(self.plan["baseline"],)):
            raise InvalidTransition("Cutover plan expired or database baseline drifted")
        pending,_ = self.journal.cutover_state()
        if pending is None:
            self.journal.begin("planned_cutover",self.object,self.evidence,operation_id=str(self.operation))
        intent,last = self._record()
        if last["phase"]!="intent":
            raise InvalidTransition("Cutover operation already resolved")
        self._check()
        reviewer.execute("SELECT beta.review_cutover(%s,%s,%s,%s)",
                         (self.operation,self.raw.decode(),self.digest,intent))

    def commit(self, executor):
        _idle(executor)
        self._check()
        intent,last = self._record()
        if last["phase"]!="intent":
            raise InvalidTransition("Cutover operation already resolved")
        self._verify_archive()
        executor.execute("SELECT beta.commit_cutover(%s,%s,%s)",(self.operation,self.digest,intent))

    def cancel(self, reviewer):
        _idle(reviewer)
        self._check()
        intent,last = self._record()
        if last["phase"] not in ("intent","abort"):
            raise InvalidTransition("Committed cutover cannot be cancelled")
        reviewer.execute("SELECT beta.cancel_cutover(%s,%s,%s,%s)",
                         (self.operation,self.raw.decode(),self.digest,intent))
        if last["phase"]=="intent":
            self.journal.finish(str(self.operation),"abort")

    def finish(self, reviewer):
        """Resolve only an exact durable commit. Absence never means safe to retry."""
        _idle(reviewer)
        self._check()
        intent,last = self._record()
        args = self.operation,self.digest,intent
        if reviewer.execute("SELECT beta.cutover_committed(%s,%s,%s)",args).fetchone()!=(True,):
            raise InvalidTransition("Exact database commit unavailable. Keep STOP and inspect.")
        self._verify_archive()
        if last["phase"]=="intent":
            last = self.journal.finish(str(self.operation),"commit")
        if last["phase"]!="commit":
            raise InvalidTransition("Cutover journal does not record a commit")
        self._check()
        reviewer.execute("SELECT beta.finalize_cutover(%s,%s,%s,%s)",
                         (*args,sha256(record_bytes(last)).hexdigest()))


def assert_daily_binding(gateway, journal, approval_digest):
    if gateway.execute("SELECT to_regprocedure('beta.cutover_runtime_binding(text,uuid,text)')"
                       " IS NOT NULL").fetchone()!=(True,):
        return
    from dincharya.journal_replacement import assert_replacement_stream
    assert_replacement_stream(gateway,journal)
    if gateway.execute("SELECT to_regclass('beta.journal_grant_abort') IS NOT NULL").fetchone()==(True,):
        journal.require_settled_operations()
    pending,committed = journal.cutover_state()
    if pending or not committed:
        raise InvalidTransition("Daily launch requires a resolved planned cutover")
    _,last = journal.operation(committed)
    if (last["event"]!="planned_cutover" or last["phase"]!="commit"
            or last["evidence"]["approval_sha256"]!=approval_digest
            or gateway.execute("SELECT beta.cutover_runtime_binding(%s,%s,%s)",
                (approval_digest,UUID(committed),sha256(record_bytes(last)).hexdigest())).fetchone()!=(True,)):
        raise InvalidTransition("Daily release does not match the finalized journal cutover")
