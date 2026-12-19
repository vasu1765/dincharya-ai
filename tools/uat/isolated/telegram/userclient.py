"""Dedicated test-user client driver for Level 2 (actual user messages and actual inline-button presses).

`UserClientAdapter` is the narrow interface; every method takes an explicit `timeout` bounded by the remaining turn
deadline. `TelethonUserClient` is the reviewed runtime implementation: Telethon (pinned, NOT installed or executed
offline) is imported lazily, the owner-provisioned session is deserialized into a MemorySession (never reopened by
path, never written), its data-centre endpoint must be one of the approved MTProto destinations, and an unauthorized
session is refused instead of starting a login.

`Driver` applies every safety rule on top of any adapter: identity pins and deny list; the ACTUAL chat and sender of
every row; reconciliation from the previous high-water mark before every action (anything unattributed stops the
run); per-case and per-run budgets; one cumulative retrieval budget and hard deadline per turn, each RPC bounded by
the remaining time and a late return discarded; a full quiet period before a turn may close; finite, non-future
timestamps (edits too); an edit/deletion ledger with a final recheck of every evidence-bearing id; unique nonces; no
retry after an uncertain send or press; STOP file and run deadline before every action.
"""
import asyncio
from dataclasses import dataclass, field
import os
import time
from uuid import uuid4

from .. import target as tgt
from . import logic
from .credentials import MTProtoCredentials, Pins, Secret, SessionMaterial, fixed_error


class DriverRefused(tgt.TargetRefused):
    """Identity, budget, correlation or conversation state outside the approved plan: the run stops."""


class UncertainOutcome(Exception):
    """A send/press/fetch whose effect is unknown. Never retried; reconciled only through the independent oracle."""


class PlatformRefused(Exception):
    """Telegram definitively refused the request (e.g. DATA_INVALID): the update never reached the bot."""


def refuse(condition, message):
    if condition:
        raise DriverRefused(message)


@dataclass(frozen=True)
class Account:
    id: int
    is_bot: bool
    username: str = None


@dataclass(frozen=True)
class Row:
    id: int
    out: bool
    sender_id: int
    chat_id: int                 # ACTUAL peer of the message (the private chat with the bot is identified by its id)
    date: float
    text: str = ""
    buttons: tuple = ()          # ((label, data-str-or-None), ...); None data = non-callback button
    edit_date: float = None
    reply_to: int = None
    media: bool = False


class UserClientAdapter:
    """Interface. One network operation per call, bounded by `timeout`, never retried."""
    live = False

    def connect(self, timeout): raise NotImplementedError
    def me(self, timeout): raise NotImplementedError
    def resolve_bot(self, username, timeout): raise NotImplementedError
    def send_text(self, text, timeout): raise NotImplementedError          # -> (message_id, unix_date)
    def click(self, message_id, data, timeout): raise NotImplementedError  # -> callback answer text or None
    def fetch(self, min_id, limit, timeout): raise NotImplementedError     # -> [Row] id > min_id, at most `limit`
    def fetch_ids(self, ids, timeout): raise NotImplementedError           # -> [Row or None] in the same order
    def disconnect(self): raise NotImplementedError


class TelethonUserClient(UserClientAdapter):
    """Reviewed runtime adapter. NOT EXECUTED offline."""
    live = True

    def __init__(self, session, mtproto, bot_username, approved_dcs):
        refuse(not isinstance(session, SessionMaterial) or not isinstance(mtproto, MTProtoCredentials)
               or not isinstance(mtproto.api_hash, Secret), "session and MTProto credentials must be boundary-read")
        refuse(approved_dcs.get(session.dc_id) != session.server_address,
               "session data-centre endpoint is not an approved MTProto destination")
        self.session, self.mtproto, self.bot_username, self.approved = session, mtproto, bot_username, dict(approved_dcs)
        self.client = self.peer = self.bot_id = self.loop = None

    def _run(self, coro, timeout):
        return self.loop.run_until_complete(asyncio.wait_for(coro, timeout))

    def connect(self, timeout):
        from telethon import TelegramClient  # lazy: never imported by offline tests
        from telethon.crypto import AuthKey
        from telethon.sessions import MemorySession

        memory = MemorySession()
        memory.set_dc(self.session.dc_id, self.session.server_address, self.session.port)
        memory.auth_key = AuthKey(data=self.session.auth_key.reveal())
        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)
        self.client = TelegramClient(memory, self.mtproto.api_id, self.mtproto.api_hash.reveal(), loop=self.loop,
                                     receive_updates=False, request_retries=0, connection_retries=0,
                                     auto_reconnect=False, flood_sleep_threshold=0, raise_last_call_error=True,
                                     device_model="Dincharya L2 acceptance")
        try:
            self._run(self.client.connect(), timeout)
            if not self._run(self.client.is_user_authorized(), timeout):
                raise DriverRefused("test-user session is not authorized: one-time owner login required (never automated)")
            refuse(self.client.session.server_address not in self.approved.values(),
                   "connected data centre is not an approved MTProto destination")
        except DriverRefused:
            self.disconnect()
            raise
        except Exception as exc:
            self.disconnect()
            raise UncertainOutcome(fixed_error("connect", exc)) from None

    def me(self, timeout):
        user = self._run(self.client.get_me(), timeout)
        return Account(user.id, bool(user.bot), user.username)

    def resolve_bot(self, username, timeout):
        from telethon import functions, types

        result = self._run(self.client(functions.contacts.ResolveUsernameRequest(username)), timeout)
        users = [u for u in result.users if (u.username or "") == username]
        refuse(len(users) != 1 or not isinstance(users[0], types.User) or not users[0].bot or not users[0].access_hash
               or getattr(result.peer, "user_id", None) != users[0].id, "bot resolution is not exact")
        self.peer, self.bot_id = types.InputPeerUser(users[0].id, users[0].access_hash), users[0].id
        return Account(users[0].id, True, users[0].username)

    def send_text(self, text, timeout):
        posted = self._run(self.client.send_message(self.peer, text, parse_mode=None, link_preview=False), timeout)
        return posted.id, posted.date.timestamp()

    def click(self, message_id, data, timeout):
        from telethon import errors, functions

        try:
            answer = self._run(self.client(functions.messages.GetBotCallbackAnswerRequest(
                peer=self.peer, msg_id=message_id, data=data.encode("utf-8"))), timeout)
        except (errors.DataInvalidError, errors.MessageIdInvalidError):
            raise PlatformRefused("Telegram refused the callback") from None
        return getattr(answer, "message", None)

    def _row(self, message):
        from telethon.tl.types import KeyboardButtonCallback, PeerUser

        if message is None:
            return None
        buttons = []
        for line in getattr(getattr(message, "reply_markup", None), "rows", None) or ():
            for button in line.buttons:
                callback = isinstance(button, KeyboardButtonCallback)
                buttons.append((button.text, button.data.decode("utf-8", "replace") if callback else None))
        chat = message.peer_id.user_id if isinstance(message.peer_id, PeerUser) else None
        return Row(message.id, bool(message.out), message.sender_id, chat, message.date.timestamp(),
                   message.raw_text or "", tuple(buttons), message.edit_date.timestamp() if message.edit_date else None,
                   message.reply_to_msg_id, bool(message.media))

    def fetch(self, min_id, limit, timeout):
        return [self._row(m) for m in self._run(self.client.get_messages(self.peer, limit=limit, min_id=min_id), timeout)]

    def fetch_ids(self, ids, timeout):
        return [self._row(m) for m in self._run(self.client.get_messages(self.peer, ids=list(ids)), timeout)]

    def disconnect(self):
        """True ONLY after the connection is verified closed: the Telethon client reports `is_connected() is False` and the
        event loop is closed. A client that never connected has nothing to close. Any failure (a raising disconnect, a
        client that still reports itself connected, a loop that will not close) returns False and keeps the handles so the
        teardown can retry; it never reports an unproven closure."""
        try:
            if self.client is not None:
                if self.loop is None:
                    return False
                self._run(self.client.disconnect(), 10)
                if self.client.is_connected() is not False:
                    return False
            if self.loop is not None:
                self.loop.close()
                if not self.loop.is_closed():
                    return False
                self.loop = None
            self.client = None
            return True
        except Exception:
            return False


@dataclass(frozen=True)
class CaseLimits:
    messages: int
    callbacks: int
    replies_per_turn: int
    turn_timeout_s: float

    def __post_init__(self):
        if not (0 <= self.messages <= 6 and 0 <= self.callbacks <= 4 and 1 <= self.replies_per_turn <= 4
                and 1 <= self.turn_timeout_s <= 120):
            raise ValueError("case limits out of bounds")


@dataclass(frozen=True)
class AwaitPlan:
    """Declared before any fetch for unsolicited deliveries (reminders): one cumulative budget."""
    max_polls: int
    deadline_s: float
    poll_interval_s: float

    def __post_init__(self):
        if not (1 <= self.max_polls <= 60 and 0 < self.deadline_s <= 1000 and 5 <= self.poll_interval_s <= self.deadline_s):
            raise ValueError("unbounded or invalid await plan")


@dataclass
class TurnRecord:
    turn: object
    deadline: float
    max_polls: int
    interval: float
    floor: int = 0          # high-water mark BEFORE the action: fetches start here, so nothing across the send is lost
    opened: float = 0.0     # host-monotonic instant the turn opened: the ONE clock every window is judged on
    polls: int = 0
    edits: list = field(default_factory=list)
    answer: str = None
    changed: float = None


class Driver:
    def __init__(self, adapter, pins: Pins, deny, *, stop_file, run_deadline, retrieval, await_plan, quiet_s=4.0,
                 reply_window_s=60.0, run_messages=40, run_callbacks=30, rpc_timeout_s=10.0, clock=time.time,
                 monotonic=time.monotonic, sleep=time.sleep, nonce=lambda: uuid4().hex, window_start=None):
        pins.validate(deny)
        refuse(not isinstance(retrieval, logic.RetrievalPlan) or not isinstance(await_plan, AwaitPlan),
               "retrieval plans must be declared before any fetch")
        self.adapter, self.pins, self.deny = adapter, pins, deny
        self.stop_file, self.run_deadline, self.retrieval, self.await_plan = stop_file, run_deadline, retrieval, await_plan
        self.case_deadline = run_deadline
        self.quiet_s, self.rpc_timeout_s = quiet_s, rpc_timeout_s
        self.clock, self.monotonic, self.sleep, self.nonce = clock, monotonic, sleep, nonce
        self.correlator = logic.SerialCorrelator(chat_id=pins.bot_id, bot_id=pins.bot_id, reply_window_s=reply_window_s)
        self.ledger, self.policy = logic.Ledger(), logic.SendPolicy()
        self.run_budget = {"messages": run_messages, "callbacks": run_callbacks}
        self.sent_ids, self.clicked, self.attributed, self.records = set(), set(), {}, {}
        self.case = self.limits = None
        self.used, self.turn_no, self.opened = {}, 0, False
        self.window_start, self.baseline = window_start, None
        self.late_ids = set()

    # -- guards -----------------------------------------------------------------------------------------------------
    @property
    def deadline(self):
        return min(self.case_deadline, self.run_deadline)

    def guard(self):
        refuse(os.path.lexists(self.stop_file), "STOP file present")
        refuse(self.monotonic() >= self.deadline, "case or run deadline reached")

    def _rpc(self, fn, *args, deadline=None):
        deadline = min(deadline or self.deadline, self.deadline)
        remaining = deadline - self.monotonic()
        if remaining <= 0:
            raise TimeoutError("turn deadline reached before the request")
        try:
            result = fn(*args, timeout=min(self.rpc_timeout_s, remaining))
        except (DriverRefused, PlatformRefused):
            raise
        except Exception as exc:
            raise UncertainOutcome(fixed_error(getattr(fn, "__name__", "rpc"), exc)) from None
        if self.monotonic() > deadline:
            raise TimeoutError("request returned after the turn deadline: result discarded")
        return result

    def open(self):
        self.guard()
        self._rpc(self.adapter.connect)
        me = self._rpc(self.adapter.me)
        refuse(not isinstance(me, Account) or me.is_bot or me.id != self.pins.user_id,
               "user session identity differs from the pinned dedicated test user")
        refuse(me.id in self.deny["user_ids"] or me.id in self.deny["bot_ids"], "user session is on the deny list")
        bot = self._rpc(self.adapter.resolve_bot, self.pins.bot_username)
        refuse(not isinstance(bot, Account) or not bot.is_bot or bot.id != self.pins.bot_id
               or bot.username != self.pins.bot_username or bot.id in self.deny["bot_ids"],
               "resolved bot differs from the numeric bot pin")
        self.opened = True
        self.baseline = self.establish_baseline()
        self.reconcile()  # everything ABOVE the starting high-water mark must be empty of unknown activity
        return {"user_id": me.id, "bot_id": bot.id, "bot_username": bot.username, "baseline": self.baseline}

    def establish_baseline(self):
        """Bounded, read-only starting high-water mark of this profile's chat. Earlier history (a drained /start, an
        earlier profile's messages) stays below the mark and is neither attributed nor reused; ONE bounded fetch of the
        newest rows is read, never more than the declared retrieval limit, and nothing is sent. Every visible row must
        belong to the pinned chat and to the user or the bot, and no bot row may be dated inside this run's window."""
        rows = self._rpc(self.adapter.fetch, 0, self.retrieval.request_limit())
        now = self.clock()
        newest = 0
        for row in rows:
            refuse(not isinstance(row, Row) or type(row.id) is not int or row.id <= 0, "malformed baseline row")
            refuse(row.chat_id != self.pins.bot_id, "baseline history holds a chat other than the pinned bot chat")
            stamp = logic.finite_timestamp(row.date)
            refuse(stamp is None or stamp > now, "baseline timestamp is not finite or lies in the future")
            expected = self.pins.user_id if row.out else self.pins.bot_id
            refuse(row.sender_id != expected, "baseline history holds an unexpected sender")
            refuse(not row.out and self.window_start is not None and stamp >= self.window_start,
                   "bot activity inside this run's window before the stack was armed")
            newest = max(newest, row.id)
        self.correlator.high_water = max(self.correlator.high_water, newest)
        return {"high_water": newest, "rows_seen": len(rows)}

    def begin_case(self, case_id, limits, *, deadline=None):
        self.case_deadline = self.run_deadline if deadline is None else min(deadline, self.run_deadline)
        refuse(not self.opened, "driver not opened")
        refuse(any(t.state == "awaiting" for t in self.correlator.turns.values()), "previous turn still open")
        refuse(not isinstance(limits, CaseLimits), "case limits required")
        self.case, self.limits, self.used = case_id, limits, {"messages": 0, "callbacks": 0}

    def _spend(self, kind):
        refuse(self.case is None, "no active case")
        refuse(self.used[kind] >= getattr(self.limits, kind), f"case {kind} budget exhausted")
        refuse(self.run_budget[kind] <= 0, f"run {kind} budget exhausted")
        self.used[kind] += 1
        self.run_budget[kind] -= 1

    def _check_row(self, row, now):
        refuse(not isinstance(row, Row) or type(row.id) is not int, "malformed history row")
        refuse(row.chat_id != self.pins.bot_id, "message from a chat other than the pinned bot chat")
        stamp = logic.finite_timestamp(row.date)
        refuse(stamp is None or stamp > now, "message timestamp is not finite or lies in the future")
        if row.edit_date is not None:
            edited = logic.finite_timestamp(row.edit_date)
            refuse(edited is None or edited < stamp or edited > now, "edit timestamp invalid")
        if row.out:
            refuse(row.sender_id != self.pins.user_id or row.id not in self.sent_ids,
                   "outgoing message not sent by this run: test account in use elsewhere")
            return False
        refuse(row.sender_id != self.pins.bot_id, "unexpected sender in the pinned conversation")
        refuse(row.media, "unexpected media from the bot")
        return True

    def reconcile(self):
        """Before every action: nothing new may exist above the high-water mark (late or unknown messages stop)."""
        rows = self._rpc(self.adapter.fetch, self.correlator.high_water, self.retrieval.request_limit())
        refuse(len(rows) > self.retrieval.max_rows, "bounded history window overflowed")
        now = self.clock()
        for row in rows:
            if self._check_row(row, now) and row.id not in self.attributed and row.id not in self.late_ids:
                self.correlator.unresolved.append({"message_id": row.id})
                raise DriverRefused("unattributed bot message found before the next action: run stops")

    # -- actions ----------------------------------------------------------------------------------------------------
    def _record(self, turn, kind, floor):
        """ONE cumulative budget per turn, fixed when the turn opens: hard deadline, poll count and interval."""
        if kind == "await":
            timeout = turn.window_s or self.await_plan.deadline_s
            polls = self.await_plan.max_polls
            interval = max(self.await_plan.poll_interval_s, timeout / polls)
        else:
            timeout = min(self.limits.turn_timeout_s, self.retrieval.deadline_s)
            polls, interval = self.retrieval.max_polls, self.retrieval.poll_interval_s
        opened = self.monotonic()
        record = TurnRecord(turn, opened + timeout, polls, interval, floor=floor, opened=opened)
        self.records[turn.number] = record
        return record

    def send(self, text, expect):
        self.guard()
        refuse(not isinstance(text, str) or not 0 < len(text) <= 500 or "\n" in text, "message text out of bounds")
        self.reconcile()
        floor = self.correlator.high_water          # reconcile up to HERE; the post-send fetch starts here too
        self._spend("messages")
        self.turn_no += 1
        refuse(not self.policy.may_send(self.turn_no), "a turn is never re-sent")
        try:
            message_id, stamp = self._rpc(self.adapter.send_text, text)
        except (UncertainOutcome, TimeoutError) as exc:
            raise UncertainOutcome(f"send outcome unknown ({type(exc).__name__}); never retried") from None
        refuse(type(message_id) is not int or message_id <= 0, "send returned no message identity")
        stamp = logic.finite_timestamp(stamp)
        refuse(stamp is None or stamp > self.clock() or self.clock() - stamp > 30, "send timestamp is not finite or current")
        self.sent_ids.add(message_id)
        turn = self.correlator.open(self.turn_no, self.nonce(), "message", message_id, stamp, expect)
        self._record(turn, "message", floor)
        return turn

    CLICK_MODES = (None, "duplicate", "stale", "wrong-origin")

    def click(self, row, data, expect, *, mode=None):
        """Actual inline-button press. Default: exactly one original callback control of that attributed bot message,
        pressed once, on an unedited message. Declared manifest modes only: `duplicate` repeats an earlier identical
        press; `stale` presses an original control of an edited/superseded message; `wrong-origin` presses a control
        captured from a DIFFERENT attributed message on this message."""
        self.guard()
        refuse(mode not in self.CLICK_MODES, "undeclared click mode")
        refuse(not isinstance(row, Row) or self.attributed.get(row.id) is None, "click target is not an attributed bot message")
        original = self.attributed[row.id][1]
        own = [d for _, d in original.buttons if d is not None]
        foreign = {d for i, (_, r) in self.attributed.items() if i != row.id for _, d in r.buttons if d is not None}
        key = (row.id, data)
        if mode == "wrong-origin":
            refuse(data in own or data not in foreign, "wrong-origin step must use another attributed message's control")
        else:
            refuse(data not in own, "callback data is not an original control of that message")
        refuse(mode is None and not self.ledger.verdict_valid(row.id), "click target was edited or deleted")
        refuse(mode == "duplicate" and key not in self.clicked, "declared duplicate requires an earlier identical press")
        refuse(mode != "duplicate" and key in self.clicked, "a callback is never pressed twice unless declared duplicate")
        self.reconcile()
        self._spend("callbacks")
        self.turn_no += 1
        refuse(not self.policy.may_send(self.turn_no), "a turn is never re-sent")
        self.clicked.add(key)
        turn = self.correlator.open(self.turn_no, self.nonce(), "callback", self.correlator.high_water, self.clock(), expect)
        record = self._record(turn, "callback", self.correlator.high_water)
        try:
            answer = self._rpc(self.adapter.click, row.id, data, deadline=record.deadline)
            record.answer = answer if isinstance(answer, str) else None
        except PlatformRefused:
            record.answer = "platform-refused"
        except (UncertainOutcome, TimeoutError):
            self.correlator.mark_uncertain(turn.number, "callback outcome unknown")
            raise UncertainOutcome("callback outcome unknown; never retried") from None
        if record.answer is not None:
            record.changed = self.monotonic()  # the answer is an observed, attributable outcome of this press
        return turn

    def await_unsolicited(self, expect, window_s=None, *, floor=None, since=None):
        """Open a turn with no outbound action (actual reminder delivery or a declared quiet observation).
        `floor`: the observation floor taken BEFORE the action that may cause a delivery (a fault injection). The
        reconcile is then skipped: a delivery that arrived between the action and this call is part of THIS turn's
        evidence, not a surprise that stops the run."""
        self.guard()
        if floor is None:
            self.reconcile()
        else:
            refuse(type(floor) is not int or floor > self.correlator.high_water, "observation floor is not a pre-action mark")
        start = self.correlator.high_water if floor is None else floor
        self.turn_no += 1
        stamp = self.clock() if since is None else since    # the turn begins at the pre-action instant
        refuse(logic.finite_timestamp(stamp) is None or stamp > self.clock(), "observation start is not a past instant")
        turn = self.correlator.open(self.turn_no, self.nonce(), "await", start, stamp, expect, window_s=window_s)
        self._record(turn, "await", start)
        return turn

    # -- observation ------------------------------------------------------------------------------------------------
    def collect(self, turn, *, watch=(), empty_ok=False, full_window=False):
        """One cumulative retrieval budget and hard deadline per turn (repeated calls continue the same budget).
        Returns when a full quiet period has elapsed after the last change; otherwise the turn becomes uncertain.
        `full_window` (declared no-duplicate observations) keeps observing for the WHOLE window and never returns
        early after a reply; a change inside the final quiet period leaves the turn uncertain."""
        record = self.records[turn.number]
        watch = sorted(set(watch))
        limit = self.retrieval.request_limit()
        while record.polls < record.max_polls and self.monotonic() < min(record.deadline, self.deadline):
            self.guard()
            record.polls += 1
            try:
                rows = self._rpc(self.adapter.fetch, record.floor, limit, deadline=record.deadline)
                current = self._rpc(self.adapter.fetch_ids, watch, deadline=record.deadline) if watch else []
            except TimeoutError:
                break
            refuse(len(rows) > self.retrieval.max_rows, "bounded history window overflowed")
            now = self.clock()
            for row in sorted(rows, key=lambda r: r.id):
                if self._attribute(turn, row, now, record):
                    record.changed = self.monotonic()
            if watch:
                refuse(len(current) != len(watch), "short fetch of watched messages")
                refuse(self.ledger.reconcile(watch, [r.id for r in current if r is not None]),
                       "a watched bot message was deleted: evidence invalid")
                for r in current:
                    self._check_row(r, now)
                    if self.ledger.observe(r.id, r.text, r.edit_date) == "edited":
                        refuse(r.id in record.edits, "a message was edited twice within one turn")
                        record.edits.append(r.id)
                        record.changed = self.monotonic()
            refuse(len(turn.replies) > self.limits.replies_per_turn, "more bot messages than the case allows")
            if (not full_window and record.changed is not None
                    and self.monotonic() - record.changed >= self.quiet_s):
                return turn.replies
            wait = min(record.interval, max(0.0, min(record.deadline, self.deadline) - self.monotonic()))
            if wait <= 0:
                break
            self.sleep(wait)
        if full_window and turn.state == "awaiting":
            if self.monotonic() < record.deadline:
                self.correlator.mark_uncertain(turn.number, "poll budget exhausted before observation ended")
            else:
                self._closing_sample(turn, record, limit, watch)
                if turn.state == "awaiting" and empty_ok:
                    return turn.replies
        if turn.state == "awaiting":
            if full_window and record.changed is not None and self.monotonic() - record.changed >= self.quiet_s:
                return turn.replies   # the whole window elapsed and the last change is older than the quiet period
            if record.changed is not None:
                self.correlator.mark_uncertain(turn.number, "quiet period not completed before the turn deadline")
            elif not empty_ok:
                self.correlator.mark_uncertain(turn.number, "deterministic timeout: no reply")
        return turn.replies

    def _closing_sample(self, turn, record, limit, watch):
        """ONE bounded closing fetch taken at (not before) the end of the declared wait: the last ordinary poll may have
        been a full interval earlier, so the final part of the window is sampled here. It may overrun the turn deadline
        by at most one request timeout and never the run deadline."""
        self.guard()
        end = min(self.deadline, self.monotonic() + self.rpc_timeout_s)
        try:
            rows = self._rpc(self.adapter.fetch, record.floor, limit, deadline=end)
            current = self._rpc(self.adapter.fetch_ids, sorted(set(watch)), deadline=end) if watch else []
        except TimeoutError:
            self.correlator.mark_uncertain(turn.number, "closing sample did not complete")
            return
        refuse(len(rows) > self.retrieval.max_rows, "bounded history window overflowed")
        now = self.clock()
        for row in sorted(rows, key=lambda r: r.id):
            # the closing fetch may run up to one request timeout after the window: an in-window message first seen
            # here is judged on the host-monotonic clock plus its own date, never rejected for the fetch being late
            if self._attribute(turn, row, now, record, grace=self.rpc_timeout_s + 1.0):
                record.changed = self.monotonic()
        for r in current:
            if r is not None:
                self._check_row(r, now)
                if self.ledger.observe(r.id, r.text, r.edit_date) == "edited":
                    record.edits.append(r.id)
                    record.changed = self.monotonic()
        refuse(len(turn.replies) > self.limits.replies_per_turn, "more bot messages than the case allows")

    def _attribute(self, turn, row, now, record, grace=0.0):
        if not self._check_row(row, now) or row.id in self.attributed:
            return False
        refuse(self.ledger.observe(row.id, row.text, row.edit_date) != "new", "ledger inconsistency")
        got = self.correlator.observe({"chat_id": row.chat_id, "from_id": row.sender_id, "is_bot": True,
                                       "message_id": row.id, "date": row.date, "reply_to": row.reply_to,
                                       "text": row.text, "buttons": [d for _, d in row.buttons]}, now,
                                      elapsed=self.monotonic() - record.opened, grace=grace)
        if got is None:
            self.correlator.mark_uncertain(turn.number, "unattributable bot message (late, unknown or out of window)")
            raise DriverRefused("unattributable bot message: late/unknown reply stops the run")
        self.attributed[row.id] = (turn.number, row)
        return True

    def verify_evidence(self, ids):
        """Final recheck of every evidence-bearing message id: present, unchanged since its verdict, valid dates."""
        ids, size = sorted(set(ids)), self.retrieval.max_rows
        for chunk in (ids[i:i + size] for i in range(0, len(ids), size)):  # bounded requests, every id rechecked
            self.guard()
            rows = self._rpc(self.adapter.fetch_ids, chunk)
            refuse(len(rows) != len(chunk), "short evidence recheck")
            refuse(self.ledger.reconcile(chunk, [r.id for r in rows if r is not None]), "evidence message deleted")
            now = self.clock()
            for row in rows:
                self._check_row(row, now)
                refuse((row.text, row.edit_date) != self.ledger.versions[row.id][-1],
                       "evidence message changed after its verdict")
        return True

    def close(self, turn, receipt_ids, edit_receipt_ids):
        record = self.records[turn.number]
        state = self.correlator.close(turn.number, receipt_ids) if turn.state == "awaiting" else turn.state
        if state == "closed" and set(record.edits) != set(edit_receipt_ids):
            self.correlator.mark_uncertain(turn.number, "observed edits differ from the bound edit receipts")
            state = "uncertain"
        return state

    def drain_unattributed(self, timeout_s):
        """With NO open turn, observe late bot messages: recorded as unresolved, never attributed."""
        refuse(any(t.state == "awaiting" for t in self.correlator.turns.values()), "a turn is still open")
        deadline, polls, found, changed = self.monotonic() + min(timeout_s, self.retrieval.deadline_s), 0, [], None
        while polls < self.retrieval.max_polls and self.monotonic() < deadline:
            self.guard()
            polls += 1
            try:
                rows = self._rpc(self.adapter.fetch, self.correlator.high_water, self.retrieval.request_limit(),
                                 deadline=deadline)
            except TimeoutError:
                break
            refuse(len(rows) > self.retrieval.max_rows, "bounded history window overflowed")
            now = self.clock()
            for row in sorted(rows, key=lambda r: r.id):
                if not self._check_row(row, now) or row.id in self.attributed or any(r.id == row.id for r in found):
                    continue
                self.ledger.observe(row.id, row.text, row.edit_date)
                got = self.correlator.observe({"chat_id": row.chat_id, "from_id": row.sender_id, "is_bot": True,
                                               "message_id": row.id, "date": row.date, "reply_to": row.reply_to}, now)
                refuse(got is not None, "late message was attributed")
                found.append(row)
                self.late_ids.add(row.id)   # observed and recorded as unresolved; never attributed, never a surprise
                changed = self.monotonic()
            if changed is not None and self.monotonic() - changed >= self.quiet_s:
                return found
            self.sleep(min(self.retrieval.poll_interval_s, max(0.0, deadline - self.monotonic())))
        return found

    def disconnect(self):
        self.adapter.disconnect()
