"""Conflict disclosure, paging and approval gating (experimental Stage 1).

AUTHORITY MODEL (PM directive)
- The DATABASE OFFER ROW is authoritative. It stores owner, bot, origin, proposal id/revision, authority
  epoch, conflict-set digest, page count, per-page Telegram message_id acknowledgements, expiry and the
  consumed flag. Approval is decided by the repository/database, never by this module alone.
- The approval token is `<offer_id>.<digest>`. It contains NO secret and no signature; it is only a lookup
  handle plus a digest the database compares with the stored one. No HMAC key is on the decision path.
- Consumption reuses the authenticated authority journal: an `approval_consumption` intent
  (object {proposal_id, revision, decision}, evidence {request_id, receipt_sha256}); the receipt digest is
  `receipt_sha256(offer)` below. Replay/duplicate is rejected by the journal dedupe on (proposal, revision)
  and request id, and by the offer row's atomic consume.
- An HMAC (`optional_gateway_mac`) exists ONLY as an optional gateway-side tamper check on callback data
  (e.g. to drop garbage before a database round trip). Its key, if used, is a deployment secret held in the
  gateway's secret store (not the repository), rotated by redeploying the gateway with a new key; tokens
  are short-lived so rotation needs no migration. It is never consulted by `Gateway.handle_approval`.

EXPECTED SQL (retrieval, no agenda display limit)
  beta.ui_conflicts_v1(actor bigint, bot_id bigint, proposal uuid, revision integer,
                       span_start timestamptz, span_end timestamptz)
  RETURNS TABLE(proposed_start timestamptz, proposed_end timestamptz, existing_id text,
                existing_revision integer, existing_title text, existing_start timestamptz,
                existing_end timestamptz, existing_offsets integer[], proposed_offsets integer[])
  Same owner/bot/epoch checks (beta.ui_owner) and filters as beta.ui_agenda_v2 (p.epoch=ep,
  p.state='active', o.enabled) but with an overlap predicate
  `o.starts < span_end AND coalesce(o.ends,o.starts) > span_start`, no day-window cap, and NO LIMIT.
  For recurring proposals it is called once per proposed occurrence span (the adapter does so) and every
  returned row is one (proposed occurrence, existing occurrence) pair.
  The agenda function ui_agenda_v2 (LIMIT 16) must never be used for disclosure.

OFFER ROW (repository contract; see `Offer`) and repository methods used here:
  create_offer(offer) / get_offer(offer_id) / record_page_ack(offer_id, page, message_id)
  current_epoch(owner_id, bot_id) / consume_offer(offer_id, receipt, now) [atomic; writes journal intent]
  fetch_conflicts(owner_id, bot_id, proposal_id, proposal_revision, span_start, span_end) [no LIMIT]

EXTENDED REPOSITORY CONTRACT (no CONTRACT.md was present; coded against this docstring):
  consume_offer(offer_id, receipt, request_id, now) -> (object, evidence) journal intent, or a falsy value if the
      offer was already consumed. ONE atomic database call: mark consumed + write the intent; any failure leaves
      the offer unconsumed.
  record_send_attempt(offer_id, page) -> new attempt number (recorded BEFORE the network send)
  record_page_ack(offer_id, page, message_id, attempt=None)   (first ack wins; attempt = acknowledged attempt)
  record_inspection(offer_id, page)     cancel_offer(offer_id, now)
  Optional: count_conflicts(owner, bot, proposal, revision, span_start, span_end) -> declared row count.
  Offer row also stores spans, page digests, truncated pages, inspected pages, send attempts.

NOT PROVEN OFFLINE: real Telegram acknowledgement/message ids, callback routing, restart of a real process,
real SQL. A native gateway test is required.

Pure Python, no I/O. Times are rendered in Asia/Kolkata (fixed +05:30, no DST).
"""
import hashlib
import hmac
import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from dincharya import conflict_sql_digest

IST = timezone(timedelta(hours=5, minutes=30))
DIGEST_VERSION = "dincharya.conflict-set.v1"
DEFAULT_PAGE_SIZE = 8
TELEGRAM_TEXT_LIMIT = 4096
PAGE_CHAR_BUDGET = 3500          # conservative: leaves headroom under Telegram's 4096
MAX_TITLE_CHARS = 200            # longer names are shown truncated with an explicit marker
_HEADER_RESERVE = 80


class ApprovalRefused(Exception):
    pass


class StaleSet(ApprovalRefused):
    pass


class PageOutOfBounds(ValueError):
    pass


class NotRenderable(ValueError):
    pass


class IncompleteRetrieval(ValueError):
    pass


@dataclass(frozen=True)
class ConflictEntry:
    proposed_start: datetime
    proposed_end: datetime
    existing_id: str
    existing_revision: int
    existing_start: datetime
    existing_end: datetime
    existing_offsets: tuple
    proposed_offsets: tuple
    existing_title: str = ""


def _check(e):
    for f in ("proposed_start", "proposed_end", "existing_start", "existing_end"):
        v = getattr(e, f)
        if not isinstance(v, datetime) or v.tzinfo is None:
            raise NotRenderable(f"{f} must be a timezone-aware datetime")
    if e.proposed_end < e.proposed_start or e.existing_end < e.existing_start:
        raise NotRenderable("end before start")
    if not isinstance(e.existing_id, str) or not e.existing_id or not isinstance(e.existing_revision, int):
        raise NotRenderable("bad existing id/revision")
    if not isinstance(e.existing_title, str):
        raise NotRenderable("bad title")
    for f in ("existing_offsets", "proposed_offsets"):
        if not all(isinstance(o, int) and not isinstance(o, bool) and o >= 0 for o in getattr(e, f)):
            raise NotRenderable(f"bad {f}")


def _ist(d):
    return d.astimezone(IST)


def _utc_text(d):
    return _ist(d).isoformat()


def _sort_key(e):
    return (_ist(e.proposed_start), e.existing_id)


def canonical_bytes(entries):
    rows = []
    for e in sorted(entries, key=_sort_key):
        rows.append([_utc_text(e.proposed_start), _utc_text(e.proposed_end), e.existing_id, e.existing_revision,
                     _utc_text(e.existing_start), _utc_text(e.existing_end),
                     sorted(e.existing_offsets), sorted(e.proposed_offsets), e.existing_title])
    return json.dumps({"v": DIGEST_VERSION, "entries": rows}, separators=(",", ":"), sort_keys=True).encode()


def digest(entries):
    return hashlib.sha256(canonical_bytes(entries)).hexdigest()


def _span(s, e):
    s, e = _ist(s), _ist(e)
    if s.date() == e.date():
        return f"{s:%d %b %Y} {s:%H:%M}-{e:%H:%M}"
    return f"{s:%d %b %Y} {s:%H:%M} - {e:%d %b %Y} {e:%H:%M}"


def _mins(s, e):
    return int((e - s).total_seconds() // 60)


def _offs(o):
    return ", ".join(str(x) for x in sorted(o)) + " min before" if o else "none"


def _title(t):
    if len(t) > MAX_TITLE_CHARS:
        return t[:MAX_TITLE_CHARS] + "...[name truncated]"
    return t


def render_entry(e, full=False):
    name = f" \"{e.existing_title if full else _title(e.existing_title)}\"" if e.existing_title else ""
    return (f"- Proposed {_span(e.proposed_start, e.proposed_end)} ({_mins(e.proposed_start, e.proposed_end)} min), "
            f"reminders: {_offs(e.proposed_offsets)}\n"
            f"  overlaps {e.existing_id}{name} (rev {e.existing_revision}) "
            f"{_span(e.existing_start, e.existing_end)} ({_mins(e.existing_start, e.existing_end)} min), "
            f"reminders: {', '.join(str(x) for x in sorted(e.existing_offsets)) or 'none'}"
            f"{' min before' if e.existing_offsets else ''}")


def render_full_entry(e):
    """Like render_entry but with the COMPLETE title (used only by the explicit inspect action)."""
    return render_entry(e, full=True)


def page_digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


INSPECT_CHUNK = 3400


def _message_units(text):
    return len(text.encode("utf-16-le")) // 2


def render_inspection(group, page, total_pages):
    """Complete (untruncated) details of one page, split into Telegram-sized chunks without losing text."""
    lines = [f"Full details: page {page} of {total_pages}"] + [render_full_entry(e) for e in group]
    pieces = []
    for ln in "\n".join(lines).split("\n"):
        begin, units = 0, 0
        for index, character in enumerate(ln):
            width = 2 if ord(character) > 0xFFFF else 1
            if units + width > INSPECT_CHUNK:
                pieces.append(ln[begin:index])
                begin, units = index, 0
            units += width
        pieces.append(ln[begin:])
    chunks, cur = [], ""
    for ln in pieces:
        if cur and _message_units(cur) + 1 + _message_units(ln) > INSPECT_CHUNK:
            chunks.append(cur)
            cur = ln
        else:
            cur = f"{cur}\n{ln}" if cur else ln
    chunks.append(cur)
    return chunks


SQL_CONFLICTS = ("SELECT proposed_start, proposed_end, existing_id, existing_revision, existing_title, "
                 "existing_start, existing_end, existing_offsets, proposed_offsets "
                 "FROM beta.ui_conflicts_v1(%s, %s, %s, %s, %s, %s)")
SQL_CONFLICT_COUNT = "SELECT beta.ui_conflicts_count_v1(%s, %s, %s, %s, %s, %s)"
SQL_FROZEN_DISCLOSURE = "SELECT * FROM beta.ui_override_disclosure(%s, %s, %s)"
_SQL_COLUMNS = ("proposed_start", "proposed_end", "existing_id", "existing_revision", "existing_title",
                "existing_start", "existing_end", "existing_offsets", "proposed_offsets")


class SqlConflictFetcher:
    """Adapter for beta.ui_conflicts_v1. `execute(sql, params)` returns an iterable of row tuples."""

    def __init__(self, execute):
        self.execute = execute

    def count_conflicts(self, owner_id, bot_id, proposal_id, proposal_revision, span_start, span_end):
        rows = list(self.execute(SQL_CONFLICT_COUNT, (owner_id, bot_id, proposal_id, proposal_revision,
                                                        span_start, span_end)))
        if len(rows) != 1 or len(rows[0]) != 1 or type(rows[0][0]) is not int or rows[0][0] < 0:
            raise IncompleteRetrieval("unexpected count from ui_conflicts_count_v1")
        return rows[0][0]

    def fetch_conflicts(self, owner_id, bot_id, proposal_id, proposal_revision, span_start, span_end):
        rows = self.execute(SQL_CONFLICTS, (owner_id, bot_id, proposal_id, proposal_revision, span_start, span_end))
        out = []
        for r in rows:
            if len(r) != len(_SQL_COLUMNS):
                raise IncompleteRetrieval("unexpected column count from ui_conflicts_v1")
            out.append(dict(zip(_SQL_COLUMNS, r)))
        return out

    def fetch_frozen(self, owner_id, bot_id, offer_id):
        """Verify the complete database-bound offer and return its digest and renderable conflicts."""
        rows = list(self.execute(SQL_FROZEN_DISCLOSURE, (owner_id, bot_id, offer_id)))
        if not rows or any(len(row) != 19 for row in rows):
            raise IncompleteRetrieval("unexpected rows from ui_override_disclosure")
        header = tuple(rows[0][:4])
        count, request, plan, expected_digest = header
        if count != len(rows) or any(tuple(row[:4]) != header for row in rows):
            raise IncompleteRetrieval("frozen disclosure count or identity differs")
        pairs, entries = [], []
        for ordinal, row in enumerate(rows, 1):
            pair = row[4:]
            (number, _, starts, ends, _, offsets, occurrence, _, _, revision, title,
             partner_starts, partner_ends, _, partner_offsets) = pair
            if number != ordinal:
                raise IncompleteRetrieval("frozen disclosure order differs")
            pairs.append(conflict_sql_digest.pair_text(*pair))
            entry = ConflictEntry(starts, ends or starts, str(occurrence), revision, partner_starts,
                                  partner_ends or partner_starts, tuple(partner_offsets), tuple(offsets), title)
            _check(entry)
            entries.append(entry)
        actual_digest = conflict_sql_digest.offer_digest(request, plan, conflict_sql_digest.pair_set_digest(pairs))
        if actual_digest != expected_digest:
            raise IncompleteRetrieval("frozen disclosure digest differs")
        return actual_digest, entries


def paginate(entries, *, max_items=DEFAULT_PAGE_SIZE, max_chars=PAGE_CHAR_BUDGET):
    """Return pages as lists of entries, bounded by item count and rendered character budget."""
    if not isinstance(max_items, int) or max_items < 1 or max_chars <= _HEADER_RESERVE:
        raise ValueError("page limits")
    entries = sorted(entries, key=_sort_key)
    for e in entries:
        _check(e)
    pages, cur, used = [], [], _HEADER_RESERVE
    for e in entries:
        n = _message_units(render_entry(e)) + 1
        if n + _HEADER_RESERVE > max_chars:
            raise NotRenderable("single entry exceeds page budget")
        if cur and (len(cur) >= max_items or used + n > max_chars):
            pages.append(cur)
            cur, used = [], _HEADER_RESERVE
        cur.append(e)
        used += n
    pages.append(cur)
    return pages


def render_pages(entries, **limits):
    pages = paginate(entries, **limits)
    total, out = len(entries), []
    for i, grp in enumerate(pages, 1):
        text = "\n".join([f"Conflicts: Page {i} of {len(pages)} ({total} total)"] + [render_entry(e) for e in grp])
        if _message_units(text) > min(TELEGRAM_TEXT_LIMIT, limits.get("max_chars", PAGE_CHAR_BUDGET)):
            raise NotRenderable("rendered page exceeds budget")
        out.append(text)
    return out


# ---------------------------------------------------------------- retrieval adapter
def fetch_complete_conflicts(repo, *, owner_id, bot_id, proposal_id, proposal_revision, spans, declared_count=None):
    """Consume beta.ui_conflicts_v1 (no LIMIT) for each proposed span; return every ConflictEntry.

    `repo.fetch_conflicts(owner_id, bot_id, proposal_id, proposal_revision, span_start, span_end)` must
    return an iterable of mapping rows with the columns documented in the module docstring. Rows are
    validated; duplicate (proposed_start, existing_id) pairs and spans with unrenderable rows are rejected
    rather than silently dropped, so the disclosed set is complete or the call fails.
    """
    spans = tuple(spans)
    out, seen = [], set()
    declared = declared_count
    if declared is None and hasattr(repo, "count_conflicts"):
        declared = sum(repo.count_conflicts(owner_id, bot_id, proposal_id, proposal_revision, s, e) for (s, e) in spans)
    for (s, e) in spans:
        for row in repo.fetch_conflicts(owner_id, bot_id, proposal_id, proposal_revision, s, e):
            try:
                ent = ConflictEntry(
                    proposed_start=row["proposed_start"], proposed_end=row["proposed_end"],
                    existing_id=row["existing_id"], existing_revision=row["existing_revision"],
                    existing_start=row["existing_start"], existing_end=row["existing_end"],
                    existing_offsets=tuple(row["existing_offsets"]), proposed_offsets=tuple(row["proposed_offsets"]),
                    existing_title=row["existing_title"])
            except (KeyError, TypeError) as x:
                raise IncompleteRetrieval(f"malformed conflict row: {x!r}")
            _check(ent)
            key = (_utc_text(ent.proposed_start), ent.existing_id)
            if key in seen:
                raise IncompleteRetrieval("duplicate conflict row")
            seen.add(key)
            out.append(ent)
    if declared is not None and len(out) != declared:
        raise IncompleteRetrieval(f"retrieved {len(out)} rows but {declared} declared; refusing to render")
    return sorted(out, key=_sort_key)


# ---------------------------------------------------------------- offer row and receipt
@dataclass
class Offer:
    """Mirror of the authoritative database offer row."""
    offer_id: str
    owner_id: int
    bot_id: int
    origin: str
    proposal_id: str
    proposal_revision: int
    epoch: int
    digest: str
    page_count: int
    expires_at: datetime
    page_message_ids: dict = field(default_factory=dict)   # page number -> acknowledged Telegram message_id
    consumed: bool = False
    spans: tuple = ()
    conflict_count: int = 0
    page_digests: dict = field(default_factory=dict)       # page -> sha256 of the exact page text
    truncated_pages: tuple = ()                            # pages whose summary shortens a title
    inspected_pages: set = field(default_factory=set)      # pages whose full details were inspected
    page_attempts: dict = field(default_factory=dict)      # page -> number of send attempts
    page_ack_attempts: dict = field(default_factory=dict)  # page -> attempt that was acknowledged
    max_items: int = DEFAULT_PAGE_SIZE
    max_chars: int = PAGE_CHAR_BUDGET
    cancelled: bool = False


def receipt_sha256(offer):
    """Digest for the journal `approval_consumption` evidence (reuses the authenticated journal)."""
    body = json.dumps({
        "offer": offer.offer_id, "owner": offer.owner_id, "bot": offer.bot_id, "origin": offer.origin,
        "proposal": offer.proposal_id, "revision": offer.proposal_revision, "epoch": offer.epoch,
        "digest": offer.digest, "pages": sorted(offer.page_message_ids.items()),
        "page_digests": sorted(offer.page_digests.items()), "inspected": sorted(offer.inspected_pages)},
        sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(body).hexdigest()


def approval_consumption_intent(offer, request_id, decision="accept"):
    """Shape accepted by authority_journal for event `approval_consumption`."""
    return ({"proposal_id": offer.proposal_id, "revision": offer.proposal_revision, "decision": decision},
            {"request_id": request_id, "receipt_sha256": receipt_sha256(offer)})


def make_token(offer_id, digest_hex):
    return f"{offer_id}.{digest_hex}"


def parse_token(token):
    if not isinstance(token, str) or token.count(".") != 1:
        raise ApprovalRefused("malformed token")
    oid, dg = token.split(".")
    if not oid or len(dg) != 64:
        raise ApprovalRefused("malformed token")
    return oid, dg


def optional_gateway_mac(key, token):
    """OPTIONAL gateway-side garbage filter only. Not authoritative; not used by handle_approval."""
    return hmac.new(key, token.encode(), hashlib.sha256).hexdigest()


# ---------------------------------------------------------------- gateway
EPOCH_MSG = "authority epoch changed; fresh review required"


class Gateway:
    """Renders, sends and checks pages. The repository (database) decides approval."""

    def __init__(self, repo, transport, *, describe_proposal=None, legacy_describe_proposal=None):
        self.repo, self.transport = repo, transport
        self.describe_proposal = describe_proposal
        # Offers issued before the Gregorian label (OD-25) were digested with the unlabelled heading.
        self.legacy_describe_proposal = legacy_describe_proposal

    def _disclosure(self, offer_id, *, owner_id, bot_id, proposal_id, proposal_revision, spans, declared_count=None):
        if hasattr(self.repo, "fetch_frozen"):
            digest_hex, entries = self.repo.fetch_frozen(owner_id, bot_id, offer_id)
            if declared_count is not None and declared_count != len(entries):
                raise IncompleteRetrieval("offer count differs from the retrieved disclosure")
            return digest_hex, entries
        entries = fetch_complete_conflicts(self.repo, owner_id=owner_id, bot_id=bot_id, proposal_id=proposal_id,
                                           proposal_revision=proposal_revision, spans=spans,
                                           declared_count=declared_count)
        return digest(entries), entries

    def open_offer(self, *, offer_id, owner_id, bot_id, origin, proposal_id, proposal_revision, spans, expires_at,
                   max_items=DEFAULT_PAGE_SIZE, max_chars=PAGE_CHAR_BUDGET, declared_count=None):
        spans = tuple(spans)
        epoch = self.repo.current_epoch(owner_id, bot_id)
        digest_hex, entries = self._disclosure(offer_id, owner_id=owner_id, bot_id=bot_id, proposal_id=proposal_id,
                                               proposal_revision=proposal_revision, spans=spans,
                                               declared_count=declared_count)
        heading = self.describe_proposal(proposal_id) if self.describe_proposal is not None else ""
        prefix = f"{heading}\n\n" if heading else ""
        max_chars -= _message_units(prefix)
        if max_chars <= _HEADER_RESERVE:
            raise NotRenderable("proposal summary exceeds disclosure budget")
        texts = [prefix + page for page in render_pages(entries, max_items=max_items, max_chars=max_chars)]
        groups = paginate(entries, max_items=max_items, max_chars=max_chars)
        for n, g in enumerate(groups, 1):       # every page must be inspectable in full, or no offer
            render_inspection(g, n, len(groups))
        truncated = tuple(n for n, g in enumerate(groups, 1) if any(len(e.existing_title) > MAX_TITLE_CHARS for e in g))
        offer = Offer(offer_id, owner_id, bot_id, origin, proposal_id, proposal_revision, epoch,
                      digest_hex, len(texts), expires_at, spans=spans, conflict_count=len(entries),
                      page_digests={n: page_digest(t) for n, t in enumerate(texts, 1)}, truncated_pages=truncated,
                      max_items=max_items, max_chars=max_chars)
        self.repo.create_offer(offer)
        return offer, texts

    # -- sending and acknowledgement
    def acknowledge_page(self, offer_id, page, message_id, page_digest_hex, attempt):
        """Bind a Telegram ack to (offer, page, message_id, page digest, attempt). Raises ApprovalRefused."""
        o = self.repo.get_offer(offer_id)
        if o is None or not isinstance(page, int) or not 1 <= page <= o.page_count:
            raise ApprovalRefused("unknown offer or page")
        if page_digest_hex != o.page_digests.get(page):
            raise ApprovalRefused("mismatch: page digest")
        if type(message_id) is not int:
            raise ApprovalRefused("mismatch: message id")
        if attempt != o.page_attempts.get(page):
            raise ApprovalRefused("acknowledgement is not for the final send attempt")
        if o.page_ack_attempts.get(page) == attempt:
            raise ApprovalRefused("attempt already acknowledged")
        if any(m == message_id for p, m in o.page_message_ids.items() if p != page):
            raise ApprovalRefused("mismatch: message id belongs to another page")
        self.repo.record_page_ack(offer_id, page, message_id, attempt=attempt)
        stored = self.repo.get_offer(offer_id)
        if stored.page_message_ids.get(page) != message_id or stored.page_ack_attempts.get(page) != attempt:
            raise ApprovalRefused("acknowledgement not stored")
        return True

    def send_page(self, offer, texts, page, chat_id, *, buttons=None):
        """Send (or re-send) one page. The attempt is recorded BEFORE the send; a timeout/failure leaves the
        page UNKNOWN (it may have been delivered). Returns True only for a matching ack of this attempt."""
        o = self.repo.get_offer(offer.offer_id)
        if o is None or o.consumed or o.cancelled:
            raise ApprovalRefused("offer not live")
        if page in o.page_ack_attempts and o.page_ack_attempts[page] == o.page_attempts.get(page):
            raise ApprovalRefused("page already acknowledged")
        text = texts[page - 1]
        attempt = self.repo.record_send_attempt(offer.offer_id, page)
        try:
            args = (chat_id, text) if buttons is None else (chat_id, text, buttons)
            ack = self.transport.send(*args)
            mid = ack["message_id"] if isinstance(ack, dict) else None
        except Exception:
            return False
        try:
            return self.acknowledge_page(offer.offer_id, page, mid, page_digest(text), attempt)
        except ApprovalRefused:
            return False

    def page_status(self, offer_id, page):
        o = self.repo.get_offer(offer_id)
        a = o.page_attempts.get(page, 0)
        if a == 0:
            return "UNSENT"
        return "ACKED" if o.page_ack_attempts.get(page) == a else "UNKNOWN"

    def serve_pages(self, offer, texts, chat_id):
        """Send every page; a page counts as served only on a matching ack of its final attempt.

        Returns the list of unserved page numbers (empty means all served)."""
        return [n for n in range(1, len(texts) + 1) if not self.send_page(offer, texts, n, chat_id)]

    def approval_offered(self, offer_id):
        o = self.repo.get_offer(offer_id)
        return (o is not None and all(
            isinstance(o.page_message_ids.get(p), int) and o.page_ack_attempts.get(p) == o.page_attempts.get(p)
            and o.page_attempts.get(p, 0) >= 1 for p in range(1, o.page_count + 1)))

    def token_for(self, offer_id):
        if not self.approval_offered(offer_id):
            raise ApprovalRefused("not every page was served")
        o = self.repo.get_offer(offer_id)
        return make_token(o.offer_id, o.digest)

    # -- live-offer checks shared by approve / inspect / page / cancel
    def _live(self, offer_id, owner_id, bot_id, origin, now, check_epoch=True):
        o = self.repo.get_offer(offer_id)
        if o is None:
            raise ApprovalRefused("unknown offer")
        if o.consumed:
            raise ApprovalRefused("offer already consumed")
        if o.cancelled:
            raise ApprovalRefused("offer cancelled")
        if now >= o.expires_at:
            raise ApprovalRefused("expired")
        for k, v in (("owner_id", owner_id), ("bot_id", bot_id), ("origin", origin)):
            if getattr(o, k) != v or type(getattr(o, k)) is not type(v):
                raise ApprovalRefused(f"mismatch: {k}")
        if check_epoch and self.repo.current_epoch(o.owner_id, o.bot_id) != o.epoch:
            raise ApprovalRefused(EPOCH_MSG)
        return o

    def check_binding(self, o, page, message_id, page_digest_hex=None):
        if not isinstance(page, int) or not 1 <= page <= o.page_count:
            raise ApprovalRefused("page out of range")
        if type(message_id) is not int or o.page_message_ids.get(page) != message_id:
            raise ApprovalRefused("mismatch: page message")
        if page_digest_hex is not None and page_digest_hex != o.page_digests.get(page):
            raise ApprovalRefused("mismatch: page digest")

    def _current_groups(self, o):
        digest_hex, current = self._disclosure(o.offer_id, owner_id=o.owner_id, bot_id=o.bot_id,
                                                proposal_id=o.proposal_id, proposal_revision=o.proposal_revision,
                                                spans=o.spans)
        if digest_hex != o.digest:
            raise StaleSet("conflict set changed since preview; re-preview required")
        return paginate(current, max_items=o.max_items, max_chars=o.max_chars)

    def inspect_page(self, offer_id, page, *, owner_id, bot_id, origin, message_id, now):
        """Explicit inspect action: returns the complete details of one page and records the inspection."""
        o = self._live(offer_id, owner_id, bot_id, origin, now)
        self.check_binding(o, page, message_id)
        groups = self._current_groups(o)
        chunks = render_inspection(groups[page - 1], page, len(groups))
        if hasattr(self.repo, "fetch_frozen"):
            for chunk in chunks:
                reply = self.transport.send(o.owner_id, chunk)
                message = reply.get("message_id") if isinstance(reply,dict) else None
                if type(message) is not int or message <= 0:
                    raise ApprovalRefused("full disclosure acknowledgement unavailable")
        self.repo.record_inspection(offer_id, page)
        return chunks

    def page_text(self, offer_id, page, *, owner_id, bot_id, origin, message_id, now):
        """Re-render one summary page (navigation); verifies the page digest."""
        o = self._live(offer_id, owner_id, bot_id, origin, now)
        if type(message_id) is not int or message_id not in o.page_message_ids.values():
            raise ApprovalRefused("mismatch: page message")
        if not isinstance(page, int) or not 1 <= page <= o.page_count:
            raise ApprovalRefused("page out of range")
        entries = [e for g in self._current_groups(o) for e in g]
        text = render_pages(entries, max_items=o.max_items, max_chars=o.max_chars)[page - 1]
        body = text
        for describe in (self.describe_proposal, self.legacy_describe_proposal):
            heading = describe(o.proposal_id) if describe is not None else ""
            text = f"{heading}\n\n{body}" if heading else body
            if page_digest(text) == o.page_digests[page]:
                return text
        raise ApprovalRefused("mismatch: page digest")

    def cancel_offer(self, offer_id, *, owner_id, bot_id, origin, message_id, now):
        o = self._live(offer_id, owner_id, bot_id, origin, now, check_epoch=False)
        if type(message_id) is not int or message_id not in o.page_message_ids.values():
            raise ApprovalRefused("mismatch: page message")
        self.repo.cancel_offer(offer_id, now)
        return True

    def handle_approval(self, token, *, owner_id, bot_id, origin, callback_message_id, spans, request_id, now):
        oid, dg = parse_token(token)
        o = self._live(oid, owner_id, bot_id, origin, now, check_epoch=False)   # restart-safe: row only
        if dg != o.digest:
            raise ApprovalRefused("mismatch: digest")
        if self.repo.current_epoch(o.owner_id, o.bot_id) != o.epoch:
            raise ApprovalRefused(EPOCH_MSG)
        if not self.approval_offered(oid):
            raise ApprovalRefused("not every page was served")
        if type(callback_message_id) is not int or callback_message_id != o.page_message_ids[o.page_count]:
            raise ApprovalRefused("mismatch: callback message")
        for p in o.truncated_pages:
            if p not in o.inspected_pages:
                raise ApprovalRefused(f"page {p} has shortened titles and was not inspected")
        if tuple(spans) != o.spans:
            raise ApprovalRefused("mismatch: disclosed spans")
        digest_hex, _ = self._disclosure(o.offer_id, owner_id=o.owner_id, bot_id=o.bot_id,
                                         proposal_id=o.proposal_id, proposal_revision=o.proposal_revision,
                                         spans=o.spans)
        if digest_hex != o.digest:
            raise StaleSet("conflict set changed since preview; re-preview required")
        try:
            intent = self.repo.consume_offer(oid, receipt_sha256(o), request_id, now)
        except ApprovalRefused:
            raise
        except Exception as x:
            raise ApprovalRefused("approval outcome requires journal reconciliation") from x
        if not intent:
            raise ApprovalRefused("offer already consumed")
        return intent
