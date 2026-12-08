"""Conflict disclosure pagination and approval receipt binding (experimental Stage 1).

SCOPE AND LIMITS
- This is a GATEWAY-SIDE receipt check. It decides whether an approval may be offered and
  whether a presented approval token still matches what the owner was actually shown.
- Database confirmation remains authoritative. Passing this check never replaces the
  database-side conflict/override validation.
- The offline tests do NOT prove real gateway behaviour (real Telegram send acknowledgement,
  message ids, callback routing, agenda LIMIT 16 interaction). A native gateway test is required.

Pure Python, no I/O. Times are rendered in Asia/Kolkata (fixed +05:30, no DST).
"""
import hashlib
import hmac
import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
DIGEST_VERSION = "dincharya.conflict-set.v1"
DEFAULT_PAGE_SIZE = 8


class ApprovalRefused(Exception):
    pass


class StaleSet(ApprovalRefused):
    pass


class PageOutOfBounds(ValueError):
    pass


class NotRenderable(ValueError):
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


def _check(e):
    for f in ("proposed_start", "proposed_end", "existing_start", "existing_end"):
        v = getattr(e, f)
        if not isinstance(v, datetime) or v.tzinfo is None:
            raise NotRenderable(f"{f} must be a timezone-aware datetime")
    if e.proposed_end < e.proposed_start or e.existing_end < e.existing_start:
        raise NotRenderable("end before start")
    if not isinstance(e.existing_id, str) or not e.existing_id or not isinstance(e.existing_revision, int):
        raise NotRenderable("bad existing id/revision")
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
                     sorted(e.existing_offsets), sorted(e.proposed_offsets)])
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


class Disclosure:
    """Tracks which pages were rendered and acknowledged-sent; gates the approval offer."""

    def __init__(self, entries, *, owner_id, bot_id, origin, proposal_id, proposal_revision, epoch,
                 page_size=DEFAULT_PAGE_SIZE):
        if not isinstance(page_size, int) or page_size < 1:
            raise ValueError("page_size")
        self.entries = sorted(entries, key=_sort_key)
        for e in self.entries:
            _check(e)
        self.page_size = page_size
        self.ctx = dict(owner_id=owner_id, bot_id=bot_id, origin=origin, proposal_id=proposal_id,
                        proposal_revision=proposal_revision, epoch=epoch)
        self.digest = digest(self.entries)
        self._rendered = set()
        self._acked = {}

    @property
    def page_count(self):
        return max(1, -(-len(self.entries) // self.page_size))

    def page_sizes(self):
        return [len(self._slice(p)) for p in range(1, self.page_count + 1)]

    def _slice(self, p):
        return self.entries[(p - 1) * self.page_size:p * self.page_size]

    def render_page(self, page):
        if type(page) is not int or not 1 <= page <= self.page_count:
            raise PageOutOfBounds(f"page must be 1..{self.page_count}")
        lines = [f"Conflicts: page {page} of {self.page_count}".replace("page", "Page", 1)
                 + f" ({len(self.entries)} total)"]
        for e in self._slice(page):
            lines.append(
                f"- Proposed {_span(e.proposed_start, e.proposed_end)} ({_mins(e.proposed_start, e.proposed_end)} min), "
                f"reminders: {_offs(e.proposed_offsets)}\n"
                f"  overlaps {e.existing_id} (rev {e.existing_revision}) "
                f"{_span(e.existing_start, e.existing_end)} ({_mins(e.existing_start, e.existing_end)} min), "
                f"reminders: {', '.join(str(x) for x in sorted(e.existing_offsets)) or 'none'}"
                f"{' min before' if e.existing_offsets else ''}")
        self._rendered.add(page)
        self._acked.pop(page, None)
        return "\n".join(lines)

    def ack_sent(self, page, message_id):
        if page not in self._rendered:
            raise ApprovalRefused("page was not rendered")
        self._acked[page] = message_id

    def send_failed(self, page):
        self._acked.pop(page, None)

    def approval_offered(self):
        return all(p in self._acked for p in range(1, self.page_count + 1))

    def issue_token(self, key, expires_at):
        if not self.approval_offered():
            raise ApprovalRefused("not every page was served")
        mid = self._acked[self.page_count]  # approval is bound to the final (confirmation) message
        fields = dict(self.ctx, preview_message_id=mid, digest=self.digest, expires=expires_at.timestamp())
        return _sign(key, fields)


def _sign(key, f):
    body = json.dumps(f, sort_keys=True, separators=(",", ":")).encode()
    mac = hmac.new(key, body, hashlib.sha256).hexdigest()
    return f"{body.hex()}.{mac}"


def verify_approval(key, token, *, owner_id, bot_id, origin, preview_message_id, proposal_id,
                    proposal_revision, epoch, current_entries, now):
    try:
        hexbody, mac = token.split(".")
        body = bytes.fromhex(hexbody)
        fields = json.loads(body)
    except Exception:
        raise ApprovalRefused("malformed token")
    if not hmac.compare_digest(hmac.new(key, body, hashlib.sha256).hexdigest(), mac):
        raise ApprovalRefused("bad signature")
    if now.timestamp() >= fields["expires"]:
        raise ApprovalRefused("expired")
    claimed = dict(owner_id=owner_id, bot_id=bot_id, origin=origin, preview_message_id=preview_message_id,
                   proposal_id=proposal_id, proposal_revision=proposal_revision, epoch=epoch)
    for k, v in claimed.items():
        if fields.get(k) != v or type(fields.get(k)) is not type(v):
            raise ApprovalRefused(f"mismatch: {k}")
    try:
        for e in current_entries:
            _check(e)
    except NotRenderable as x:
        raise ApprovalRefused(f"current set not renderable: {x}")
    if digest(current_entries) != fields["digest"]:
        raise StaleSet("conflict set changed since preview; re-preview required")
    return True
