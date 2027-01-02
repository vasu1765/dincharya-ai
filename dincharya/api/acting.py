"""POST /v1/actions and GET /v1/actions/{id}: hand one request to the bot and read its result. Contract: docs/engineering/m12/WRITES.md.
This is the only write of the service, and it only hands in."""
from contextlib import contextmanager
from time import monotonic, sleep
from uuid import UUID

from psycopg.types.json import Jsonb

from dincharya import actions
from dincharya.api import reader

WAIT = 3                # seconds for the bot, before the app has to ask again
NAMES = {"id", "kind", "fields"}


class Mismatch(Exception):
    """This id was used for something else."""


class BotOff(Exception):
    """The bot does not run, so nothing was handed in."""


def read(value):
    """(id, kind, clean fields, lifetime) of a request, or Invalid."""
    extra = set(value) - NAMES
    if extra:
        raise actions.Invalid("the request has only id, kind and fields")
    try:
        action = UUID(value["id"])
        if str(action) != value["id"]:
            raise ValueError
    except (KeyError, TypeError, ValueError, AttributeError):
        raise actions.Invalid("id must be a UUID in lower case") from None
    name = value.get("kind")
    kind = actions.kinds().get(name) if isinstance(name, str) else None
    if kind is None:
        raise actions.Invalid("kind is not known")
    fields = value.get("fields", {})
    if not isinstance(fields, dict):
        raise actions.Invalid("fields must be an object")
    return action, name, kind.check(fields), kind.lifetime


@contextmanager
def connect(opened=None):
    with (opened or reader.connect)(hand_in=True) as source:
        if source.conn.execute("SELECT to_regprocedure('beta.app_submit(bigint,bigint,uuid,text,jsonb,integer)') IS NOT NULL").fetchone() != (True,):
            raise reader.NotReady("e0050 is missing")
        yield source


def shown(source, action):
    rows = source.rows("beta.app_result", action)
    if not rows:
        return None
    kind, state, result, refusal, closed = rows[0]
    if refusal is not None:
        refusal.setdefault("message", actions.MESSAGES.get(refusal["code"], actions.MESSAGES["internal"]))
    return dict(id=str(action), kind=kind, state=state, result=result, refusal=refusal, closed=closed)


def submit(source, action, kind, fields, lifetime, wait=WAIT):
    handed = source.value("beta.app_submit", action, kind, Jsonb(fields), lifetime)
    if handed == "off":
        raise BotOff
    if handed == "mismatch":
        raise Mismatch
    until = monotonic() + wait
    while True:
        found = shown(source, action)
        if found["state"] != "waiting" or monotonic() >= until:
            return found
        sleep(0.05)
