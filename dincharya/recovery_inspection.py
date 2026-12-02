"""Read-only inspection for the manual journal recovery barrier."""
from dataclasses import dataclass

from dincharya.authority_journal import AuthorityJournal, JournalError, TrustedHeadError, _verified_head


@dataclass(frozen=True, slots=True)
class RecoveryReport:
    archive_matches: bool = False
    database_head_matches: bool = False
    history_status: str = "unverified"
    checkpoint_identity: str | None = None
    stream_identity: str | None = None
    authority_epoch: str | None = None
    consumed_grants: tuple[dict, ...] = ()
    consumed_approvals: tuple[dict, ...] = ()
    preference_decisions: tuple[dict, ...] = ()
    negative_profiles: tuple[str, ...] = ()
    final_deliveries: tuple[dict, ...] = ()
    unresolved_operations: tuple[dict, ...] = ()
    quarantined_reminders: tuple[dict, ...] = ()
    future_schedules_require_fresh_approval: bool = True
    blockers: tuple[str, ...] = ()


def _identity(record):
    return dict(operation_id=record["operation_id"], epoch=record["authority_epoch"],
                event=record["event"], object=record["object"], evidence=record["evidence"])


def inspect_recovery(path, key, *, checkpoint_head, archive_sha256, database_head_sha256, trusted_tip=None):
    """Return evidence for review. Inputs identify the externally verified archive.

    The returned data cannot enable an authority epoch. In particular an
    authentic suffix does not prove that there was no later history.
    """
    if path is None:
        return RecoveryReport(blockers=("missing_history",))
    if checkpoint_head is None:
        return RecoveryReport(blockers=("trusted_head_required",))
    try:
        history = AuthorityJournal.read(path,key,trusted_checkpoint=checkpoint_head)
        checkpoint = history.records[checkpoint_head["sequence"]-1]
        status = history.history_status
        if trusted_tip is not None:
            if _verified_head(key,trusted_tip) != history.head:
                raise TrustedHeadError("Current history does not match independent trusted tip")
            status = "trusted_tip_match"
    except (JournalError,OSError,TypeError,ValueError) as exc:
        return RecoveryReport(blockers=(exc.code if isinstance(exc,JournalError) else "history_unavailable",))

    matches_archive = checkpoint["evidence"]["ciphertext_sha256"] == archive_sha256
    matches_db = checkpoint["evidence"]["database_head_sha256"] == database_head_sha256
    blockers = []
    if not matches_archive:
        blockers.append("archive_mismatch")
    if not matches_db:
        blockers.append("database_operation_head_mismatch")
    if status != "trusted_tip_match":
        blockers.append("tip_not_independently_proven")
    # A mismatched archive must not acquire operational meaning from a good journal.
    if not (matches_archive and matches_db):
        return RecoveryReport(matches_archive,matches_db,history_status=status,blockers=tuple(blockers))

    operations = {record["operation_id"]:record for record in history.records}
    grants, approvals, preferences, deliveries, unresolved, quarantine = [], [], [], [], [], []
    negatives = set()
    for record in operations.values():
        phase, event = record["phase"], record["event"]
        if phase == "intent":
            unresolved.append(_identity(record))
        if event == "profile_withdrawal" and phase in ("intent","commit"):
            negatives.add(record["object"]["profile_sha256"])
        if phase == "commit":
            if event == "profile_publication":
                grants.append(_identity(record))
            elif event == "approval_consumption":
                approvals.append(_identity(record))
            elif event == "preference_change":
                preferences.append(_identity(record))
        if event == "reminder":
            if phase == "intent" or record["evidence"]["outcome"] == "uncertain":
                quarantine.append(_identity(record))
            elif record["evidence"]["outcome"] == "sent":
                deliveries.append(_identity(record))
    if unresolved:
        blockers.append("unresolved_operations")
    if quarantine:
        blockers.append("delivery_quarantine_required")
    blockers.append("activation_review_required")
    return RecoveryReport(
        archive_matches=True, database_head_matches=True, history_status=status,
        checkpoint_identity=checkpoint["object"]["checkpoint_id"],
        stream_identity=history.head["stream_id"], authority_epoch=history.head["authority_epoch"],
        consumed_grants=tuple(grants), consumed_approvals=tuple(approvals),
        preference_decisions=tuple(preferences), negative_profiles=tuple(sorted(negatives)),
        final_deliveries=tuple(deliveries), unresolved_operations=tuple(unresolved),
        quarantined_reminders=tuple(quarantine), blockers=tuple(blockers))
