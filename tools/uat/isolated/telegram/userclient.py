"""Dedicated test-user client driver for Level 2 (actual user messages and actual inline-button clicks).

`UserClientAdapter` is the narrow interface. `TelethonUserClient` is the reviewed runtime implementation (Telethon is
pinned in tools/uat/requirements.txt, imported lazily and NOT installed or executed under offline engineering).
`Driver` adds every safety rule on top of any adapter: identity pins and deny list, single pinned peer, bounded case
budgets, declared RetrievalPlan, serial database-anchored correlation (logic.SerialCorrelator), unique nonces, finite
timestamps, edit/deletion ledger, STOP file and run deadline before every action, and no retry after an uncertain send
or click. The driver never starts a login, never requests a code, never enumerates dialogs, and never deletes history.
"""
from dataclasses import dataclass, field
import os
import time
from uuid import uuid4

from .. import target as tgt
from . import logic
from .credentials import Pins, Secret, check_session_file, safe_error


class DriverRefused(tgt.TargetRefused):
    """Identity, budget, correlation or conversation state outside the approved plan: the run stops."""


class UncertainOutcome(Exception):
    """A send/click whose effect is unknown. Never retried; reconciled only through the independent oracle."""


class PlatformRefused(Exception):
    """Telegram definitively refused the request (e.g. DATA_INVALID for callback data not on that message): the
    update never reached the bot. Distinct from an uncertain outcome; never retried."""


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
    chat_id: int
    date: float
    text: str = ""
    buttons: tuple = ()          # ((label, data-str-or-None), ...); None data = non-callback button
    edit_date: float = None
    reply_to: int = None
    media: bool = False


class UserClientAdapter:
    """Interface. Implementations perform exactly one network operation per method and never retry."""
    live = False

    def connect(self): raise NotImplementedError
    def me(self): raise NotImplementedError
    def resolve_bot(self, username): raise NotImplementedError
    def send_text(self, text): raise NotImplementedError          # -> (message_id, unix_date)
    def click(self, message_id, data): raise NotImplementedError  # -> callback answer text or None
    def fetch(self, min_id, limit): raise NotImplementedError     # -> [Row] with id > min_id, at most `limit`
    def fetch_ids(self, ids): raise NotImplementedError           # -> [Row or None] in the same order
    def disconnect(self): raise NotImplementedError


class TelethonUserClient(UserClientAdapter):
    """Reviewed runtime adapter. NOT EXECUTED offline. Session file is owner-provisioned (one-time owner login of the
    dedicated non-personal test account); this class refuses an unauthorized session instead of logging in."""
    live = True

    def __init__(self, session_path, mtproto, bot_username, *, home, repo):
        self.session_path = check_session_file(home, repo)
        refuse(os.fspath(session_path) != os.fspath(self.session_path), "session path differs from the provisioned path")
        refuse(not isinstance(mtproto.api_hash, Secret), "api_hash must be held as a Secret")
        self.mtproto, self.bot_username = mtproto, bot_username
        self.client = self.peer = self.bot_id = None

    def connect(self):
        from telethon.sync import TelegramClient  # lazy: never imported by offline tests

        name = os.fspath(self.session_path)[:-len(".session")]
        self.client = TelegramClient(name, self.mtproto.api_id, self.mtproto.api_hash.reveal(),
                                     receive_updates=False, request_retries=0, connection_retries=0,
                                     auto_reconnect=False, flood_sleep_threshold=0, raise_last_call_error=True,
                                     device_model="Dincharya L2 acceptance")
        try:
            self.client.connect()
            if not self.client.is_user_authorized():
                raise DriverRefused("test-user session is not authorized: one-time owner login required (never automated)")
        except DriverRefused:
            self.client.disconnect()
            raise
        except Exception as exc:
            self.client.disconnect()
            raise UncertainOutcome(safe_error(exc, self.mtproto.api_hash)) from None

    def me(self):
        user = self.client.get_me()
        return Account(user.id, bool(user.bot), user.username)

    def resolve_bot(self, username):
        from telethon import functions, types

        result = self.client(functions.contacts.ResolveUsernameRequest(username))
        users = [u for u in result.users if (u.username or "") == username]
        refuse(len(users) != 1 or not isinstance(users[0], types.User) or not users[0].bot or not users[0].access_hash
               or getattr(result.peer, "user_id", None) != users[0].id, "bot resolution is not exact")
        self.peer, self.bot_id = types.InputPeerUser(users[0].id, users[0].access_hash), users[0].id
        return Account(users[0].id, True, users[0].username)

    def send_text(self, text):
        posted = self.client.send_message(self.peer, text, parse_mode=None, link_preview=False)
        return posted.id, posted.date.timestamp()

    def click(self, message_id, data):
        from telethon import errors, functions

        try:
            answer = self.client(functions.messages.GetBotCallbackAnswerRequest(
                peer=self.peer, msg_id=message_id, data=data.encode("utf-8")))
        except errors.BotResponseTimeoutError:
            raise UncertainOutcome("callback answer timed out") from None
        except (errors.DataInvalidError, errors.MessageIdInvalidError):
            raise PlatformRefused("Telegram refused the callback") from None
        return getattr(answer, "message", None)

    def _row(self, message):
        from telethon.tl.types import KeyboardButtonCallback

        if message is None:
            return None
        buttons = []
        for line in getattr(getattr(message, "reply_markup", None), "rows", None) or ():
            for button in line.buttons:
                callback = isinstance(button, KeyboardButtonCallback)
                buttons.append((button.text, button.data.decode("utf-8", "replace") if callback else None))
        return Row(message.id, bool(message.out), message.sender_id, self.bot_id, message.date.timestamp(),
                   message.raw_text or "", tuple(buttons), message.edit_date.timestamp() if message.edit_date else None,
                   message.reply_to_msg_id, bool(message.media))

    def fetch(self, min_id, limit):
        return [self._row(m) for m in self.client.get_messages(self.peer, limit=limit, min_id=min_id)]

    def fetch_ids(self, ids):
        return [self._row(m) for m in self.client.get_messages(self.peer, ids=list(ids))]

    def disconnect(self):
        if self.client is not None:
            self.client.disconnect()


@dataclass(frozen=True)
class CaseLimits:
    messages: int
    callbacks: int
    replies_per_turn: int
    turn_timeout_s: float

    def __post_init__(self):
        if not (0 <= self.messages <= 6 and 0 <= self.callbacks <= 4 and 1 <= self.replies_per_turn <= 4
                and 1 <= self.turn_timeout_s <= 120 and self.messages + self.callbacks >= 0):
            raise ValueError("case limits out of bounds")


@dataclass
class TurnRecord:
    turn: object
    edits: list = field(default_factory=list)       # ids of previously attributed bot messages edited in this turn
    deleted: list = field(default_factory=list)
    answer: str = None                               # callback answer text (answerCallbackQuery) observed by the user


class Driver:
    def __init__(self, adapter, pins: Pins, deny, *, stop_file, run_deadline, retrieval, quiet_s=4.0,
                 reply_window_s=60.0, run_messages=40, run_callbacks=20, clock=time.time, monotonic=time.monotonic,
                 sleep=time.sleep, nonce=lambda: uuid4().hex):
        pins.validate(deny)
        refuse(not isinstance(retrieval, logic.RetrievalPlan), "a RetrievalPlan must be declared before any fetch")
        self.adapter, self.pins, self.deny = adapter, pins, deny
        self.stop_file, self.run_deadline, self.retrieval = stop_file, run_deadline, retrieval
        self.quiet_s, self.clock, self.monotonic, self.sleep, self.nonce = quiet_s, clock, monotonic, sleep, nonce
        self.correlator = logic.SerialCorrelator(chat_id=pins.bot_id, bot_id=pins.bot_id, reply_window_s=reply_window_s)
        self.ledger, self.policy = logic.Ledger(), logic.SendPolicy()
        self.run_budget = {"messages": run_messages, "callbacks": run_callbacks}
        self.sent_ids, self.clicked, self.attributed = set(), set(), {}
        self.case = self.limits = None
        self.used = {}
        self.turn_no = 0
        self.opened = False
        self.records = {}

    # -- guards ---------------------------------------------------------------------------------------------------
    def guard(self):
        refuse(os.path.lexists(self.stop_file), "STOP file present")
        refuse(self.monotonic() >= self.run_deadline, "run deadline reached")

    def open(self):
        self.guard()
        self.adapter.connect()
        me = self.adapter.me()
        refuse(not isinstance(me, Account) or me.is_bot or me.id != self.pins.user_id,
               "user session identity differs from the pinned dedicated test user")
        refuse(me.id in self.deny["user_ids"] or me.id in self.deny["bot_ids"], "user session is on the deny list")
        bot = self.adapter.resolve_bot(self.pins.bot_username)
        refuse(not isinstance(bot, Account) or not bot.is_bot or bot.id != self.pins.bot_id
               or bot.username != self.pins.bot_username or bot.id in self.deny["bot_ids"],
               "resolved bot differs from the numeric bot pin")
        self.opened = True
        return {"user_id": me.id, "bot_id": bot.id, "bot_username": bot.username}

    def begin_case(self, case_id, limits):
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

    # -- actions --------------------------------------------------------------------------------------------------
    def send(self, text, expect):
        self.guard()
        refuse(not isinstance(text, str) or not 0 < len(text) <= 500 or "\n" in text, "message text out of bounds")
        self._spend("messages")
        self.turn_no += 1
        refuse(not self.policy.may_send(self.turn_no), "a turn is never re-sent")
        try:
            message_id, stamp = self.adapter.send_text(text)
        except Exception as exc:
            raise UncertainOutcome(f"send outcome unknown ({type(exc).__name__}); never retried") from None
        refuse(type(message_id) is not int or message_id <= 0, "send returned no message identity")
        stamp = logic.finite_timestamp(stamp)
        refuse(stamp is None or abs(stamp - self.clock()) > 30, "send timestamp is not finite or not current")
        self.sent_ids.add(message_id)
        turn = self.correlator.open(self.turn_no, self.nonce(), "message", message_id, stamp, expect)
        self.records[turn.number] = TurnRecord(turn)
        return turn

    CLICK_MODES = (None, "duplicate", "stale", "wrong-origin")

    def click(self, row, data, expect, *, mode=None):
        """Actual inline-button press. Default: the data must be exactly one callback control of that attributed bot
        message, pressed once, on an unedited message. Declared manifest modes only: `duplicate` repeats an earlier
        identical press; `stale` presses an original control of an edited/superseded message; `wrong-origin` presses a
        control captured from a DIFFERENT attributed message on this message."""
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
        self._spend("callbacks")
        self.turn_no += 1
        refuse(not self.policy.may_send(self.turn_no), "a turn is never re-sent")
        self.clicked.add(key)
        turn = self.correlator.open(self.turn_no, self.nonce(), "callback", self.correlator.high_water, self.clock(), expect)
        self.records[turn.number] = TurnRecord(turn)
        try:
            answer = self.adapter.click(row.id, data)
            self.records[turn.number].answer = answer if isinstance(answer, str) else None
        except PlatformRefused:
            self.records[turn.number].answer = "platform-refused"
        except Exception as exc:
            self.correlator.mark_uncertain(turn.number, "callback outcome unknown")
            raise UncertainOutcome(f"callback outcome unknown ({type(exc).__name__}); never retried") from None
        return turn

    def await_unsolicited(self, expect, window_s=None):
        """Open a turn with no outbound action (actual reminder delivery or a declared quiet wait)."""
        self.guard()
        self.turn_no += 1
        turn = self.correlator.open(self.turn_no, self.nonce(), "await", self.correlator.high_water, self.clock(), expect,
                                    window_s=window_s)
        self.records[turn.number] = TurnRecord(turn)
        return turn

    # -- observation ----------------------------------------------------------------------------------------------
    def collect(self, turn, *, timeout_s=None, watch=(), empty_ok=False):
        """Bounded polling per the declared RetrievalPlan. Returns attributed rows; any unknown bot message, foreign
        outgoing message, non-bot sender, media, overflow or deletion stops the run."""
        timeout_s = min(timeout_s or self.limits.turn_timeout_s, self.retrieval.deadline_s)
        record, start, polls, changed = self.records[turn.number], self.monotonic(), 0, None
        if turn.kind == "callback" and record.answer is not None:
            changed = start  # the callback answer is itself an observed, attributable outcome of this press
        watch = sorted(set(watch) | ({turn.sent_message_id} if turn.kind == "callback" and turn.sent_message_id in self.attributed else set()))
        while True:
            self.guard()
            polls += 1
            rows = self.adapter.fetch(turn.sent_message_id, self.retrieval.request_limit())
            verdict = self.retrieval.check(len(rows), polls, self.monotonic() - start)
            refuse(verdict == "refuse-overflow", "bounded history window overflowed")
            for row in sorted(rows, key=lambda r: r.id):
                if self._row(turn, row):
                    changed = self.monotonic()
            if watch:
                current = self.adapter.fetch_ids(watch)
                refuse(len(current) != len(watch), "short fetch of watched messages")
                gone = self.ledger.reconcile(watch, [r.id for r in current if r is not None])
                refuse(gone, "a watched bot message was deleted: evidence invalid")
                for r in current:
                    if self.ledger.observe(r.id, r.text, r.edit_date) == "edited" and r.id not in record.edits:
                        record.edits.append(r.id)
                        changed = self.monotonic()
            refuse(len(turn.replies) > self.limits.replies_per_turn, "more bot messages than the case allows")
            elapsed = self.monotonic() - start
            if changed is not None and self.monotonic() - changed >= self.quiet_s:
                return turn.replies
            if verdict == "refuse-deadline" or elapsed >= timeout_s or polls >= self.retrieval.max_polls:
                if changed is None and not empty_ok:
                    self.correlator.mark_uncertain(turn.number, "deterministic timeout: no reply")
                return turn.replies
            self.sleep(self.retrieval.poll_interval_s)

    def _row(self, turn, row):
        refuse(not isinstance(row, Row) or type(row.id) is not int, "malformed history row")
        refuse(logic.finite_timestamp(row.date) is None, "non-finite message timestamp")
        if row.out:
            refuse(row.id not in self.sent_ids, "outgoing message not sent by this run: test account in use elsewhere")
            return False
        refuse(row.sender_id != self.pins.bot_id, "unexpected sender in the pinned conversation")
        refuse(row.media, "unexpected media from the bot")
        if row.id in self.attributed:
            return False
        state = self.ledger.observe(row.id, row.text, row.edit_date)
        refuse(state != "new", "ledger inconsistency")
        got = self.correlator.observe({"chat_id": self.pins.bot_id, "from_id": row.sender_id, "is_bot": True,
                                       "message_id": row.id, "date": row.date, "reply_to": row.reply_to,
                                       "text": row.text, "buttons": [d for _, d in row.buttons]}, self.clock())
        if got is None:
            self.correlator.mark_uncertain(turn.number, "unattributable bot message (late, unknown or out of window)")
            raise DriverRefused("unattributable bot message: late/unknown reply stops the run")
        self.attributed[row.id] = (turn.number, row)
        return True

    def drain_unattributed(self, timeout_s):
        """With NO open turn, observe late bot messages: they are recorded as unresolved and never attributed."""
        refuse(any(t.state == "awaiting" for t in self.correlator.turns.values()), "a turn is still open")
        start, polls, found, changed = self.monotonic(), 0, [], None
        while True:
            self.guard()
            polls += 1
            rows = self.adapter.fetch(self.correlator.high_water, self.retrieval.request_limit())
            refuse(self.retrieval.check(len(rows), 1, 0) == "refuse-overflow", "bounded history window overflowed")
            for row in sorted(rows, key=lambda r: r.id):
                refuse(logic.finite_timestamp(row.date) is None, "non-finite message timestamp")
                if row.out:
                    refuse(row.id not in self.sent_ids, "outgoing message not sent by this run")
                    continue
                refuse(row.sender_id != self.pins.bot_id, "unexpected sender in the pinned conversation")
                if row.id in self.attributed or any(r.id == row.id for r in found):
                    continue
                self.ledger.observe(row.id, row.text, row.edit_date)
                got = self.correlator.observe({"chat_id": self.pins.bot_id, "from_id": row.sender_id, "is_bot": True,
                                               "message_id": row.id, "date": row.date, "reply_to": row.reply_to},
                                              self.clock())
                refuse(got is not None, "late message was attributed")
                found.append(row)
                changed = self.monotonic()
            if changed is not None and self.monotonic() - changed >= self.quiet_s:
                return found
            if self.monotonic() - start >= min(timeout_s, self.retrieval.deadline_s) or polls >= self.retrieval.max_polls:
                return found
            self.sleep(self.retrieval.poll_interval_s)

    def close(self, turn, settled_messages, settled_edits):
        record = self.records[turn.number]
        state = self.correlator.close(turn.number, settled_messages) if turn.state == "awaiting" else turn.state
        if state == "closed" and settled_edits != len(record.edits):
            self.correlator.mark_uncertain(turn.number, "observed edits differ from settled journal edits")
            state = "uncertain"
        return state

    def disconnect(self):
        self.adapter.disconnect()
