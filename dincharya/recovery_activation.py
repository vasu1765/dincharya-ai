"""Exact owner-reviewed activation for the isolated recovery candidate."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import hmac

from dincharya.authority_journal import InvalidTransition, canonical, record_bytes
from dincharya.journal_operations import _idle
from dincharya.recovery_inspection import inspect_recovery


def plan_review(path, key, *, checkpoint_head, archive_sha256, database_head_sha256, trusted_tip):
    report = inspect_recovery(path,key,checkpoint_head=checkpoint_head,archive_sha256=archive_sha256,
                              database_head_sha256=database_head_sha256,trusted_tip=trusted_tip)
    if (report.history_status!="trusted_tip_match" or not report.archive_matches
            or not report.database_head_matches or report.recovery_archive!=archive_sha256):
        raise InvalidTransition("Exact independent recovery history required")
    if trusted_tip["authority_epoch"] == checkpoint_head["authority_epoch"]:
        raise InvalidTransition("Recovery epoch must have been renewed")
    burned = {r["evidence"]["request_id"] for r in
              (*report.consumed_approvals,*report.preference_decisions,*report.occurrence_decisions,
                *report.unresolved_operations)
              if r["event"] in ("approval_consumption","preference_change","occurrence_review")}
    plan = dict(withdrawals=list(report.negative_profiles),
                sent_operations=sorted(r["operation_id"] for r in report.final_deliveries),
                burned_requests=sorted(burned))
    return dict(epoch=trusted_tip["authority_epoch"],generation=trusted_tip["recovery_generation"],
                archive_sha256=archive_sha256,checkpoint_sha256=checkpoint_head["record_digest"],
                tip_sha256=trusted_tip["record_digest"],plan=plan)


def owner_tag(key, review, expires):
    """One ephemeral synthetic owner signature over exact scope and expiry."""
    if type(key) is not bytes or len(key)!=32:
        raise ValueError("Synthetic owner key must be 32 bytes")
    return hmac.new(key,b"synthetic-recovery-owner-v1\0"+canonical(
        dict(review=review,expires=expires.isoformat())),sha256).hexdigest()


def _plan_at_review(records, review):
    prior = {}
    for record in records:
        prior[record["operation_id"]] = record
    checkpoints = [r for r in records if r["phase"]=="checkpoint"
                   and sha256(record_bytes(r)).hexdigest()==review["checkpoint_sha256"]]
    renewals = [r for r in records if r["phase"]=="epoch"]
    if (len(checkpoints)!=1 or not renewals or
            checkpoints[0]["evidence"]["ciphertext_sha256"]!=review["archive_sha256"] or
            renewals[-1]["object"]["new_epoch"]!=review["epoch"] or
            renewals[-1]["recovery_generation"]!=review["generation"] or
            renewals[-1]["evidence"]["checkpoint_sha256"]!=review["checkpoint_sha256"]):
        raise InvalidTransition("Activation archive and epoch are absent from the trusted history")
    return dict(
        withdrawals=sorted({r["object"]["profile_sha256"] for r in prior.values()
                            if r["event"]=="profile_withdrawal" and r["phase"] in ("intent","commit")}),
        sent_operations=sorted(r["operation_id"] for r in prior.values() if r["event"]=="reminder"
                               and r["phase"]=="outcome" and r["evidence"]["outcome"]=="sent"),
        burned_requests=sorted({r["evidence"]["request_id"] for r in prior.values()
                                if r["event"] in ("approval_consumption","preference_change","occurrence_review")
                                and r["phase"] in ("intent","commit")}))


def stage_activation(journal, attestor, review, expires, authorization, ephemeral_owner_key):
    """Record exact journal rationale and attest it. PostgreSQL remains disabled."""
    journal.require_authority_tip()
    _idle(attestor)
    now = datetime.now(timezone.utc)
    if not now < expires <= now+timedelta(hours=1):
        raise InvalidTransition("Activation review expired or too far ahead")
    if (type(authorization) is not str or not authorization.isascii()
            or not hmac.compare_digest(owner_tag(ephemeral_owner_key,review,expires),authorization)):
        raise InvalidTransition("Exact owner activation signature required")
    snapshot = journal.authority_snapshot()
    head, records = snapshot.head, snapshot.records
    if (head["authority_epoch"],head["recovery_generation"]) != (review["epoch"],review["generation"]):
        raise InvalidTransition("Approval does not bind the current recovery epoch")
    plan = canonical(review["plan"])
    plan_sha = sha256(plan).hexdigest()
    owner_sha = sha256(authorization.encode("ascii")).hexdigest()
    typed = dict(reconciliation_sha256=plan_sha,owner_authorization_sha256=owner_sha,
                 checkpoint_sha256=review["checkpoint_sha256"])
    if head["record_digest"]==review["tip_sha256"]:
        prefix = records
        tail = ()
    else:
        # An interruption after the INTENT or ACTIVATE fsync is resumable
        # only for that exact owner review, with a separately pinned new tip.
        for length in (1,2):
            tail = records[-length:]
            if (tail and tail[0]["previous_digest"]==review["tip_sha256"]
                    and tail[0]["event"]=="recovery_activation" and tail[0]["phase"]=="intent"
                    and tail[0]["evidence"]==typed
                    and (length==1 or (tail[1]["operation_id"]==tail[0]["operation_id"]
                                       and tail[1]["phase"]=="activate"))):
                prefix = records[:-length]
                break
        else:
            raise InvalidTransition("Approval does not bind the exact current recovery history")
    if _plan_at_review(prefix,review)!=review["plan"]:
        raise InvalidTransition("Activation plan omits or changes authenticated history")
    if len(tail)==2:
        final = tail[1]
    else:
        begin = tail[0] if tail else journal.begin(
            "recovery_activation",{"recovery_epoch":review["epoch"]},typed,
            expected_tip=head["record_digest"])
        final = journal.finish(begin["operation_id"],"activate",
                               expected_tip=sha256(record_bytes(begin)).hexdigest())
    activation_sha = sha256(record_bytes(final)).hexdigest()
    with journal.hold_authority_tip(expected_tip=activation_sha):
        attestor.execute("SELECT beta.attest_recovery_activation(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                         (review["epoch"],review["generation"],review["archive_sha256"],review["checkpoint_sha256"],
                          review["tip_sha256"],activation_sha,plan.decode("ascii"),plan_sha,owner_sha,expires))
    return review["epoch"],review["generation"],activation_sha,owner_sha


def activate(journal, operator, token):
    """Consume the reviewed token only while its exact independent tip is held."""
    _idle(operator)
    epoch, generation, tip, owner = token
    with journal.hold_authority_tip(expected_tip=tip) as pinned:
        if (pinned["authority_epoch"],pinned["recovery_generation"]) != (epoch,generation):
            raise InvalidTransition("Activation token does not bind the current recovery epoch")
        journal.verify_recovery_history()
        return operator.execute("SELECT beta.activate_recovered_epoch(%s,%s,%s,%s)",
                                (epoch,generation,tip,owner)).fetchone()[0]
