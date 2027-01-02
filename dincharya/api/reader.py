"""Where the answers of the API come from: one read-only picture of the database for each request, and the Panchang calculation.
See docs/engineering/m11/API.md, sections 2 and 4. Nothing here writes; the
requests that are handed to the bot go through acting.py."""
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from threading import Lock

import psycopg

from dincharya.schedule_reads import ScheduleReads

FOLDER, ASTRO = Path("/run/api"), Path("/run/astro")
KEPT = 64               # calculated days and months in memory
LIMIT = 20              # seconds for one calculation


class NotReady(RuntimeError):
    """The database has no reads for the app, or its authority is switched off."""


class CalendarUnavailable(RuntimeError):
    pass


class Reader(ScheduleReads):
    """What the classes of the parts expect of a review: a connection and whose data it is."""
    gregorian_recurrence = True
    daily_notices = True
    study = None

    def __init__(self, conn, owner, bot):
        self.conn, self.owner, self.bot = conn, owner, bot

    def rows(self, call, *args):
        return self.conn.execute(f"SELECT * FROM {call}({','.join(['%s'] * (len(args) + 2))})", (self.owner, self.bot, *args)).fetchall()

    def forms(self):
        """Every active and paused schedule in fields, by its id. Empty before e0050."""
        if self.conn.execute("SELECT to_regprocedure('beta.app_rules(bigint,bigint,uuid)') IS NOT NULL").fetchone() != (True,):
            return {}
        return {row["id"]: row for row, in self.rows("beta.app_rules", None)}

    def telegram(self):
        if self.conn.execute("SELECT to_regprocedure('beta.app_telegram_state(bigint,bigint)') IS NOT NULL").fetchone() != (True,):
            return None
        return next(iter(self.rows("beta.app_telegram_state")), None)

    def value(self, call, *args):
        return self.rows(call, *args)[0][0]


@contextmanager
def connect(hand_in=False):
    """A Reader for one request. All its reads see the same moment. `hand_in`: for dincharya/api/acting.py, where each statement stands alone."""
    try:
        key = (FOLDER / "db.key").read_text().strip()
    except OSError:
        raise NotReady("no key") from None
    with psycopg.connect(host="db", dbname="dincharya_personal_candidate", user="personal_observer", password=key, connect_timeout=3,
                         options="-c statement_timeout=3000 -c lock_timeout=1000 -c TimeZone=UTC") as conn:
        if hand_in:
            conn.autocommit = True
        else:
            conn.isolation_level, conn.read_only = psycopg.IsolationLevel.REPEATABLE_READ, True
        if conn.execute("SELECT to_regprocedure('beta.reader_scope()') IS NOT NULL").fetchone() != (True,):
            raise NotReady("e0049 is missing")
        who = conn.execute("SELECT * FROM beta.reader_scope()").fetchone()
        if who is None:
            raise NotReady("no authority")
        yield Reader(conn, *who)


class Calendar:
    """One calculation at a time, each in its own process. The newest results stay in memory; whoever asks for the same one waits for it."""

    def __init__(self, values=None, lookup=None):
        self._values, self._lookup = values, lookup
        self.worker, self.lock, self.jobs = ThreadPoolExecutor(1), Lock(), OrderedDict()

    def _run(self, name, *args):
        from dincharya import personal_history
        from dincharya.attended_runtime import WHEEL
        mine = {"values": self._values, "lookup": self._lookup}[name]
        if mine:
            return mine(*args)
        where = ASTRO / "de440s.bsp", ASTRO / WHEEL
        if name == "values":
            return personal_history.calendar_values(*args, *where, seconds=LIMIT)
        return personal_history.lookup(*args, *where, structured=True, seconds=LIMIT)

    def _get(self, wait, *asked):
        with self.lock:
            job = self.jobs.get(asked)
            if job is None or job.done() and job.exception():
                job = self.jobs[asked] = self.worker.submit(self._run, *asked)
            self.jobs.move_to_end(asked)
            while len(self.jobs) > KEPT:
                self.jobs.popitem(last=False)
        try:
            return job.result(wait)
        except Exception as error:
            raise CalendarUnavailable(type(error).__name__) from None

    def values(self, asked, wait=2 * LIMIT):
        """Of a day, "2027-02-09", or a month, "2027-02"."""
        return self._get(wait, "values", asked)

    def lookup(self, question, detailed):
        """The bot's own answer to a Panchang question."""
        return self._get(2 * LIMIT, "lookup", question, detailed)


calendar = Calendar()
