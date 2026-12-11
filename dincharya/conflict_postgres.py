"""Explicit Stage 1 gateway repository for a separately provisioned journal gateway session."""

from dataclasses import asdict
from datetime import datetime
import json
from uuid import uuid4

from dincharya.conflict_disclosure_receipt import ApprovalRefused, Offer, SqlConflictFetcher, receipt_sha256
from dincharya.conflict_sql_digest import override_receipt


class PostgresConflictRepository(SqlConflictFetcher):
    def __init__(self, connection, operations, owner, bot):
        if operations.operation_connection is not connection or not connection.autocommit:
            raise ValueError("Conflict gateway requires the journal's owned autocommit connection")
        super().__init__(connection.execute)
        self.connection, self.operations = connection, operations
        self.owner, self.bot = owner, bot

    def current_epoch(self, owner, bot):
        if (owner, bot) != (self.owner, self.bot):
            raise ApprovalRefused("gateway authority mismatch")
        row = self.execute("SELECT beta.journal_runtime_epoch()").fetchone()
        if row is None or row[0] is None:
            raise ApprovalRefused("gateway authority is disabled")
        return str(row[0])

    def reserve_offer(self, proposal):
        """Return the authoritative offer ID, count, digest and expiry."""
        return self.execute("SELECT * FROM beta.offer_override(%s,%s,%s)",
                            (self.owner,self.bot,proposal)).fetchone()

    def _stored(self, offer_id):
        row = self.execute("SELECT * FROM beta.ui_override_delivery(%s,%s,%s)", (self.owner,self.bot,offer_id)).fetchone()
        if row is None:
            return None
        version, data, state, preview = row
        data["expires_at"] = datetime.fromisoformat(data["expires_at"])
        data["spans"] = tuple(tuple(map(datetime.fromisoformat, span)) for span in data["spans"])
        data["truncated_pages"] = tuple(data["truncated_pages"])
        data["inspected_pages"] = set(data["inspected_pages"])
        for key in ("page_message_ids","page_digests","page_attempts","page_ack_attempts"):
            data[key] = {int(page): value for page,value in data[key].items()}
        data["consumed"] = state == "consumed"
        data["cancelled"] = state == "cancelled"
        return Offer(**data), version, preview

    def get_offer(self, offer_id):
        stored = self._stored(offer_id)
        return stored[0] if stored else None

    def _require_offer(self, offer_id):
        stored = self._stored(offer_id)
        if stored is None:
            raise ApprovalRefused("unknown offer")
        return stored

    def _save(self, offer, version, final_message=None):
        data = asdict(offer)
        data["expires_at"] = offer.expires_at.isoformat()
        data["spans"] = [[start.isoformat(),end.isoformat()] for start,end in offer.spans]
        data["inspected_pages"] = sorted(offer.inspected_pages)
        saved = self.execute("SELECT beta.ui_save_override_delivery(%s,%s,%s,%s,%s::jsonb,%s)",
                             (self.owner,self.bot,offer.offer_id,version,json.dumps(data),final_message)).fetchone()
        if saved != (True,):
            raise ApprovalRefused("disclosure state changed")

    def create_offer(self, offer):
        self._save(offer,0)

    def record_send_attempt(self, offer_id, page):
        offer, version, _ = self._require_offer(offer_id)
        if page not in offer.page_digests:
            raise ApprovalRefused("unknown disclosure page")
        current = offer.page_attempts.get(page,0)
        if offer.page_ack_attempts.get(page) == current:
            raise ApprovalRefused("page already acknowledged")
        offer.page_attempts[page] = current+1
        self._save(offer,version)
        return current+1

    def record_page_ack(self, offer_id, page, message_id, attempt=None):
        offer, version, _ = self._require_offer(offer_id)
        if (type(message_id) is not int or message_id<=0 or attempt != offer.page_attempts.get(page)
                or offer.page_ack_attempts.get(page) == attempt or message_id in offer.page_message_ids.values()):
            raise ApprovalRefused("conflicting disclosure acknowledgement")
        offer.page_message_ids[page], offer.page_ack_attempts[page] = message_id,attempt
        self._save(offer,version,message_id if page == offer.page_count else None)

    def record_inspection(self, offer_id, page):
        with self.connection.transaction():
            offer, version, _ = self._require_offer(offer_id)
            self.execute("SELECT beta.record_inspection(%s,%s,%s,%s)", (self.owner,self.bot,offer_id,page))
            offer.inspected_pages.add(page)
            self._save(offer,version)

    def cancel_offer(self, offer_id, now):
        cancelled = self.execute("SELECT beta.cancel_offer(%s,%s,%s)", (self.owner,self.bot,offer_id)).fetchone()
        if cancelled != (True,):
            raise ApprovalRefused("offer is terminal")

    def consume_offer(self, offer_id, receipt, request_id, now):
        """Submit the exact stored preview receipt through the existing journal authority."""
        offer, _, preview = self._require_offer(offer_id)
        if now >= offer.expires_at or receipt_sha256(offer) != receipt:
            raise ApprovalRefused("approval disclosure changed")
        origin = offer.page_message_ids.get(offer.page_count)
        if origin is None or type(request_id) is not int or request_id<=0:
            raise ApprovalRefused("approval callback receipt is incomplete")
        row = self.execute("SELECT beta.journal_override_binding(%s,%s,%s,%s)",
                           (self.owner,self.bot,offer_id,origin)).fetchone()
        expected = override_receipt(preview,self.owner,origin,offer_id,offer.digest)
        if not row or row[0]["evidence"]["receipt_sha256"] != expected:
            raise ApprovalRefused("database approval receipt differs")
        binding = row[0]
        return self.operations.execute("approval_consumption",binding["object"],binding["evidence"],
                                       (self.owner,self.bot,offer.proposal_id,origin,True),operation_id=str(uuid4()))
