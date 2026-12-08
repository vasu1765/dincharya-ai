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

NOT PROVEN OFFLINE: real Telegram acknowledgement/message ids, callback routing, restart of a real process,
real SQL. A native gateway test is required.

Pure Python, no I/O. Times are rendered in Asia/Kolkata (fixed +05:30, no DST).
"""
import hashlib
import hmac
import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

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


def render_entry(e):
    name = f" \"{_title(e.existing_title)}\"" if e.existing_title else ""
    return (f"- Proposed {_span(e.proposed_start, e.proposed_end)} ({_mins(e.proposed_start, e.proposed_end)} min), "
            f"reminders: {_offs(e.proposed_offsets)}\n"
            f"  overlaps {e.existing_id}{name} (rev {e.existing_revision}) "
            f"{_span(e.existing_start, e.existing_end)} ({_mins(e.existing_start, e.existing_end)} min), "
            f"reminders: {', '.join(str(x) for x in sorted(e.existing_offsets)) or 'none'}"
            f"{' min before' if e.existing_offsets else ''}")


def paginate(entries, *, max_items=DEFAULT_PAGE_SIZE, max_chars=PAGE_CHAR_BUDGET):
    """Return pages as lists of entries, bounded by item count and rendered character budget."""
    if not isinstance(max_items, int) or max_items < 1 or max_chars <= _HEADER_RESERVE:
        raise ValueError("page limits")
    entries = sorted(entries, key=_sort_key)
    for e in entries:
        _check(e)
    pages, cur, used = [], [], _HEADER_RESERVE
    for e in entries:
        n = len(render_entry(e)) + 1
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
        if len(text) > min(TELEGRAM_TEXT_LIMIT, limits.get("max_chars", PAGE_CHAR_BUDGET)):
            raise NotRenderable("rendered page exceeds budget")
        out.append(text)
    return out


# ---------------------------------------------------------------- retrieval adapter
def fetch_complete_conflicts(repo, *, owner_id, bot_id, proposal_id, proposal_revision, spans):
    """Consume beta.ui_conflicts_v1 (no LIMIT) for each proposed span; return every ConflictEntry.

    `repo.fetch_conflicts(owner_id, bot_id, proposal_id, proposal_revision, span_start, span_end)` must
    return an iterable of mapping rows with the columns documented in the module docstring. Rows are
    validated; duplicate (proposed_start, existing_id) pairs and spans with unrenderable rows are rejected
    rather than silently dropped, so the disclosed set is complete or the call fails.
    """
    out, seen = [], set()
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


def receipt_sha256(offer):
    """Digest for the journal `approval_consumption` evidence (reuses the authenticated journal)."""
    body = json.dumps({
        "offer": offer.offer_id, "owner": offer.owner_id, "bot": offer.bot_id, "origin": offer.origin,
        "proposal": offer.proposal_id, "revision": offer.proposal_revision, "epoch": offer.epoch,
        "digest": offer.digest, "pages": sorted(offer.page_message_ids.items())},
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
class Gateway:
    """Renders, sends and checks pages. The repository (database) decides approval."""

    def __init__(self, repo, transport):
        self.repo, self.transport = repo, transport

    def open_offer(self, *, offer_id, owner_id, bot_id, origin, proposal_id, proposal_revision, spans, expires_at,
                   max_items=DEFAULT_PAGE_SIZE, max_chars=PAGE_CHAR_BUDGET):
        epoch = self.repo.current_epoch(owner_id, bot_id)
        entries = fetch_complete_conflicts(self.repo, owner_id=owner_id, bot_id=bot_id, proposal_id=proposal_id,
                                           proposal_revision=proposal_revision, spans=spans)
        texts = render_pages(entries, max_items=max_items, max_chars=max_chars)
        offer = Offer(offer_id, owner_id, bot_id, origin, proposal_id, proposal_revision, epoch,
                      digest(entries), len(texts), expires_at)
        self.repo.create_offer(offer)
        return offer, texts

    def serve_pages(self, offer, texts, chat_id):
        """Send every page; a page counts as served only on an ack with a fresh int message_id.

        Returns the list of unserved page numbers (empty means all served)."""
        unserved = []
        for n, text in enumerate(texts, 1):
            try:
                ack = self.transport.send(chat_id, text)
                mid = ack["message_id"] if isinstance(ack, dict) else None
            except Exception:           # failure or timeout: delivery unknown, treat as unserved
                unserved.append(n)
                continue
            stored = self.repo.get_offer(offer.offer_id).page_message_ids
            if type(mid) is not int or mid in stored.values():
                unserved.append(n)      # missing, non-int, or id already belonging to another page
                continue
            self.repo.record_page_ack(offer.offer_id, n, mid)
            if self.repo.get_offer(offer.offer_id).page_message_ids.get(n) != mid:
                unserved.append(n)
        return unserved

    def approval_offered(self, offer_id):
        o = self.repo.get_offer(offer_id)
        return o is not None and all(isinstance(o.page_message_ids.get(p), int) for p in range(1, o.page_count + 1))

    def token_for(self, offer_id):
        if not self.approval_offered(offer_id):
            raise ApprovalRefused("not every page was served")
        o = self.repo.get_offer(offer_id)
        return make_token(o.offer_id, o.digest)

    def handle_approval(self, token, *, owner_id, bot_id, origin, callback_message_id, spans, request_id, now):
        oid, dg = parse_token(token)
        o = self.repo.get_offer(oid)               # restart-safe: everything comes from the row
        if o is None:
            raise ApprovalRefused("unknown offer")
        if o.consumed:
            raise ApprovalRefused("offer already consumed")
        if now >= o.expires_at:
            raise ApprovalRefused("expired")
        for k, v in (("owner_id", owner_id), ("bot_id", bot_id), ("origin", origin)):
            if getattr(o, k) != v or type(getattr(o, k)) is not type(v):
                raise ApprovalRefused(f"mismatch: {k}")
        if dg != o.digest:
            raise ApprovalRefused("mismatch: digest")
        if self.repo.current_epoch(o.owner_id, o.bot_id) != o.epoch:
            raise ApprovalRefused("authority epoch changed")
        if not self.approval_offered(oid):
            raise ApprovalRefused("not every page was served")
        if callback_message_id != o.page_message_ids[o.page_count]:
            raise ApprovalRefused("mismatch: callback message")
        current = fetch_complete_conflicts(self.repo, owner_id=o.owner_id, bot_id=o.bot_id,
                                           proposal_id=o.proposal_id, proposal_revision=o.proposal_revision,
                                           spans=spans)
        if digest(current) != o.digest:
            raise StaleSet("conflict set changed since preview; re-preview required")
        if not self.repo.consume_offer(oid, receipt_sha256(o), request_id, now):
            raise ApprovalRefused("offer already consumed")
        return True
