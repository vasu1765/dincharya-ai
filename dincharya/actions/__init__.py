"""What the app can ask for. Contract: docs/engineering/m12/WRITES.md. Each module of this folder with `KINDS` adds kinds: `check` runs
in the service and sees no database, `run` runs in the bot. The service hands a request in; the bot carries it out, one at a time."""
from collections import namedtuple
from functools import lru_cache
from importlib import import_module
from pathlib import Path
import sys

MINUTE = 60
ATTEMPTS = 3
PAUSES, LONG_PAUSES = (1, 3), (15, 300)         # seconds after an error, before the second and the third attempt: the app waits, or a receipt may take days
MESSAGES = {
    "changed": "This changed in the meantime.",
    "expired": "This preview is older than 15 minutes.",
    "superseded": "This preview was replaced.",
    "declined": "This preview was closed without saving.",
    "saved": "This preview was already saved.",
    "mismatch": "This is not the preview that was shown.",
    "not_found": "This is not there any more.",
    "not_executed": "The bot did not run in time, so nothing was changed.",
    "internal": "An error on the laptop. It may have been saved, so look first.",
}

# `once`: it can save at once and cannot be recognised when it comes again, so it never runs a second time.
# `look`: for a request whose time is over and that may have been carried out already. It only reads and returns the result, or None.
Kind = namedtuple("Kind", "check run lifetime look once", defaults=(MINUTE, None, False))
# `request`: a number for this action that no Telegram update can have; the same again if the bot ended before its answer was stored.
Do = namedtuple("Do", "conn owner bot now action request review fresh")


class Invalid(ValueError):
    """Fields that no one can use. The message names the field and says what it must be."""


class Refused(Exception):
    """Nothing was changed. `preview`: a new one in the place of the old."""

    def __init__(self, code, message=None, preview=None):
        super().__init__(code)
        self.code, self.message, self.preview = code, message or MESSAGES.get(code, MESSAGES["internal"]), preview


@lru_cache(maxsize=1)
def kinds():
    found = {}
    for path in sorted(Path(__file__).parent.glob("*.py")):
        if path.stem != "__init__":
            found.update(getattr(import_module(f"{__name__}.{path.stem}"), "KINDS", {}))
    return found


def log(text):
    print(text, file=sys.stderr, flush=True)


class Inbox:
    """The bot's side: every waiting request, oldest first, on the bot's own connection and under its lock."""

    def __init__(self, review, clock):
        self.review, self.conn, self.clock = review, review.conn, clock
        self.who, self.cleaned = (review.owner, review.bot), 0

    @staticmethod
    def installed(conn):
        return conn.execute("SELECT to_regprocedure('beta.app_take(bigint,bigint)') IS NOT NULL").fetchone() == (True,)

    def number(self):
        return self.conn.execute("SELECT beta.app_number(%s,%s)", self.who).fetchone()[0]

    def serve(self, stopped=lambda: False):
        """Work off what waits. An error of one request ends nothing else; only one that leaves the journal open ends the runtime."""
        from psycopg.types.json import Jsonb
        now = self.clock()
        if now.timestamp() > self.cleaned + 3600:
            self.cleaned = now.timestamp()
            self.conn.execute("SELECT beta.app_clean(%s,%s)", self.who)
        while not stopped():
            row = self.conn.execute("SELECT * FROM beta.app_take(%s,%s)", self.who).fetchone()
            if row is None:
                return
            action, kind, body, request, attempt, late = row
            result, refusal, known = None, None, kinds().get(kind)
            try:
                if known and known.once and attempt > 1:
                    raise Refused("internal")
                result = self.carry_out(known, Do(self.conn, *self.who, self.clock(), action, request, self.review, self.number), body, late)
            except Refused as refused:
                refusal = dict(code=refused.code, message=refused.message, **({"preview": refused.preview} if refused.preview else {}))
            except Exception as error:
                log(f"operation=app_action exception={type(error).__name__}")
                journal = getattr(self.review, "journal_application", None)
                if journal is not None:
                    journal.operations.journal.require_settled_operations()
                if attempt < ATTEMPTS and not known.once:       # it stays open and comes again after a pause; the others go on
                    seconds = (PAUSES if known.lifetime <= MINUTE else LONG_PAUSES)[attempt - 1]
                    self.conn.execute("SELECT beta.app_later(%s,%s,%s,%s)", (*self.who, action, seconds))
                    continue
                refusal = dict(code="internal", message=MESSAGES["internal"])
            self.conn.execute("SELECT beta.app_done(%s,%s,%s,%s,%s)", (*self.who, action, result and Jsonb(result), refusal and Jsonb(refusal)))

    @staticmethod
    def carry_out(kind, do, body, late):
        if kind is None:
            raise Refused("unsupported", "This version of the bot does not know that.")
        if not late:
            return kind.run(do, body)
        found = kind.look(do, body) if kind.look else None
        if found is None:
            raise Refused("not_executed")
        return found
