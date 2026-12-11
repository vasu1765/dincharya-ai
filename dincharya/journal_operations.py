"""Offline integration interface for scoped PostgreSQL authority operations."""
from hashlib import sha256

from dincharya.authority_journal import InvalidTransition, canonical, record_bytes

_SQL = {
    "grant_authorization": "SELECT beta.journal_authorize_lunar(%s,%s,%s,%s,%s)",
    "profile_publication": "SELECT beta.journal_publish_lunar(%s,%s,%s,%s,%s)",
    "profile_withdrawal": "SELECT beta.journal_withdraw_lunar(%s,%s,%s)",
    "approval_consumption": "SELECT * FROM beta.journal_decide(%s,%s,%s,%s,%s,%s)",
    "preference_change": "SELECT beta.journal_decide_preference(%s,%s,%s,%s,%s,%s)",
    "occurrence_review": "SELECT * FROM beta.journal_decide_occurrence(%s,%s,%s,%s,%s,%s,%s)",
    "occurrence_dismissal": "SELECT * FROM beta.journal_dismiss_occurrence(%s,%s,%s,%s,%s,%s)",
}


def _idle(connection):
    # An outer transaction could make a savepoint look like a durable commit.
    if not connection.autocommit or connection.info.transaction_status != 0:
        raise ValueError("Journal operation requires an idle autocommit connection")


def _binding(intent):
    return canonical({key:intent[key] for key in ("object","evidence")}).decode("ascii")


def _digest(data):
    return sha256(data).hexdigest()


class JournalOperations:
    """Separate attestor and application-role connections. No transport or startup.

    Keep exclusive journal ownership through each call. Incomplete operations
    are inspected by exact UUID, original epoch and authenticated intent hash.
    """

    def __init__(self, journal, attestor, operation_connection):
        if attestor is operation_connection:
            raise ValueError("Attestor must use a separate connection")
        self.journal = journal
        self.attestor = attestor
        self.operation_connection = operation_connection

    def execute(self, event, object_identity, evidence, parameters, *, operation_id):
        if event not in _SQL:
            raise ValueError("Unsupported journal-bound database event")
        self.journal.require_authority_tip()
        _idle(self.attestor)
        _idle(self.operation_connection)
        intent = self.journal.begin(event, object_identity, evidence, operation_id=operation_id)
        identity = self._attest(intent)
        result = self._apply(event, operation_id, parameters)
        self._finish_committed(identity)
        return result

    def _attest(self, intent):
        binding = _binding(intent)
        intent_sha = _digest(record_bytes(intent))
        identity = (intent["operation_id"], intent["authority_epoch"], intent_sha)
        # Autocommit makes the attestation durable before the mutation starts.
        self.attestor.execute("SELECT beta.attest_journal_intent(%s,%s,%s,%s,%s,%s)",
                              (identity[0],intent["event"],identity[1],intent_sha,binding,
                               _digest(binding.encode("ascii"))))
        return identity

    def _apply(self, event, operation_id, parameters):
        with self.operation_connection.transaction():
            return self.operation_connection.execute(_SQL[event], (operation_id,*parameters)).fetchone()

    def _finish_committed(self, identity):
        # An exception at any boundary leaves the INTENT and any committed
        # marker for inspection. Nothing here retries, aborts, or repairs it.
        outcome = self._outcome(identity)
        if outcome is None:
            raise InvalidTransition("Committed operation marker missing")
        self.journal.finish(identity[0],"commit")
        return outcome

    def recover_approval(self, operation_id, actor, bot, *, resume=None):
        """Reconcile an authenticated current-epoch intent. Resume requires an explicit callback origin."""
        _idle(self.attestor)
        _idle(self.operation_connection)
        with self.journal.hold_authority_tip() as head:
            original, latest = self.journal.operation(operation_id)
            if (original["event"] != "approval_consumption" or original["authority_epoch"] != head["authority_epoch"]
                    or latest["phase"] not in ("intent", "commit")):
                raise InvalidTransition("Exact current-epoch approval intent required")
            marker = self.reconcile_committed(operation_id)
            if marker is not None:
                return marker
            if resume is not None and (type(resume) is not int or resume <= 0):
                raise ValueError("Resume requires the received preview message ID")
            # Idempotent attestation also covers a crash after file append and before the attestor replied.
            identity = self._attest(original)
            if resume is None:
                with self.operation_connection.transaction():
                    self.operation_connection.execute("SELECT beta.recover_approval_intent(%s,%s,%s)",
                                                      (operation_id, actor, bot))
            else:
                obj = original["object"]
                self._apply("approval_consumption", operation_id,
                            (actor, bot, obj["proposal_id"], resume, obj["decision"] == "accept"))
            return self._finish_committed(identity)

    def recover_occurrence_review(self, operation_id, actor, bot, *, resume=None):
        """Reconcile an authenticated current-epoch occurrence_review intent without discarding it.

        The database closes an undecidable orphan with a marker; `resume` (the received preview message) explicitly
        replays a still-decidable decision from the ORIGINAL attested bytes. Nothing here retries or aborts.
        """
        _idle(self.attestor)
        _idle(self.operation_connection)
        with self.journal.hold_authority_tip() as head:
            original, latest = self.journal.operation(operation_id)
            if (original["event"] != "occurrence_review" or original["authority_epoch"] != head["authority_epoch"]
                    or latest["phase"] not in ("intent", "commit")):
                raise InvalidTransition("Exact current-epoch occurrence review intent required")
            marker = self.reconcile_committed(operation_id)
            if marker is not None:
                return marker
            if resume is not None and (type(resume) is not int or resume <= 0):
                raise ValueError("Resume requires the received preview message ID")
            identity = self._attest(original)
            if resume is None:
                with self.operation_connection.transaction():
                    self.operation_connection.execute("SELECT * FROM beta.recover_occurrence_intent(%s,%s,%s)",
                                                      (operation_id, actor, bot))
            else:
                obj = original["object"]
                self._apply("occurrence_review", operation_id,
                            (actor, bot, obj["offer_id"], resume, obj["decision"], original["evidence"]["request_id"]))
            return self._finish_committed(identity)

    def recover_occurrence_dismissal(self, operation_id, actor, bot):
        """Reconcile an authenticated current-epoch occurrence_dismissal intent without discarding it.

        A committed marker is returned; otherwise the database closes the orphan with marker 'orphaned' and never
        dismisses. The owner may dismiss again with a new request.
        """
        _idle(self.attestor)
        _idle(self.operation_connection)
        with self.journal.hold_authority_tip() as head:
            original, latest = self.journal.operation(operation_id)
            if (original["event"] != "occurrence_dismissal" or original["authority_epoch"] != head["authority_epoch"]
                    or latest["phase"] not in ("intent", "commit")):
                raise InvalidTransition("Exact current-epoch occurrence dismissal intent required")
            marker = self.reconcile_committed(operation_id)
            if marker is not None:
                return marker
            identity = self._attest(original)
            with self.operation_connection.transaction():
                self.operation_connection.execute("SELECT * FROM beta.recover_occurrence_dismissal(%s,%s,%s)",
                                                  (operation_id, actor, bot))
            return self._finish_committed(identity)

    def _outcome(self, identity):
        _idle(self.attestor)
        row = self.attestor.execute("SELECT beta.journal_operation_outcome(%s,%s,%s)",identity).fetchone()
        return row[0]

    def reconcile_committed(self, operation_id):
        """Report or finalize an independently matched current-epoch marker."""
        self.journal.require_authority_tip()
        original, latest = self.journal.operation(operation_id)
        if original["event"] not in _SQL or original["authority_epoch"] != self.journal.head["authority_epoch"]:
            raise InvalidTransition("Only current-epoch authority operations can be finalized")
        identity = (operation_id, original["authority_epoch"], _digest(record_bytes(original)))
        outcome = self._outcome(identity)
        if outcome is not None and latest["phase"] == "intent":
            self.journal.finish(operation_id,"commit")
        elif latest["phase"] == "commit" and outcome is None:
            raise InvalidTransition("Journal commit has no matching database marker")
        return outcome

    def resolve_failed_grant(self, operation_id, review_digest, state_root):
        """Commit an exact existing marker or durably abandon this one grant.

        PostgreSQL serializes cancellation against grant execution. An
        interrupted call may be resumed with the same reviewed bytes.
        """
        from dincharya.authority_journal import _digest as require_digest
        from dincharya.daily_checkpoint import _stopped

        require_digest(review_digest,"grant-abort review digest")
        _stopped(state_root)
        _idle(self.operation_connection)
        with self.journal.hold_authority_tip() as head:
            original,latest = self.journal.operation(operation_id)
            if (original["event"]!="grant_authorization" or original["authority_epoch"]!=head["authority_epoch"]
                    or latest["phase"] not in ("intent","abort","commit")):
                raise InvalidTransition("Exact current-epoch grant intent required")
            if self.reconcile_committed(operation_id) is not None:
                if latest["phase"]=="abort":
                    raise InvalidTransition("Aborted grant has a database commit")
                return "committed"
            if latest["phase"]=="commit":
                raise InvalidTransition("Grant commit marker unavailable")
            identity=(operation_id,original["authority_epoch"],_digest(record_bytes(original)))
            _stopped(state_root)
            self.operation_connection.execute("SELECT beta.abandon_lunar_grant(%s,%s,%s,%s)",(*identity,review_digest))
            if latest["phase"]=="intent":
                self.journal.finish(operation_id,"abort")
            return "aborted"
