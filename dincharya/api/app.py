"""HTTP for the app on the phone, and nothing else: routes, token, parameters and errors. The answers come from views.py.
Contract: docs/engineering/m11/API.md section 3; process: section 4. One uvicorn worker; each answer runs in a worker thread, so a slow
calendar month never holds up another request. Neither an error nor a log line carries a title, a question or a parameter's value."""
from contextlib import nullcontext
from datetime import date, datetime, timedelta, timezone
import hashlib
import hmac
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
from typing import Annotated, Literal
from uuid import UUID

from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
import psycopg
from pydantic import BeforeValidator
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse

IST = timezone(timedelta(hours=5, minutes=30))
TEXT, BODY = 1000, 16384        # characters of a question; bytes of a request, enough for 1000 escaped characters
NOWHERE = "Nothing is here under that address"
FIRST_DAY, CALENDAR, LAST_DAY = date(2020, 1, 1), date(1901, 1, 1), date(2100, 12, 31)


class Problem(Exception):
    def __init__(self, status, code, message):
        super().__init__(code)
        self.status, self.code, self.message = status, code, message


def invalid(message):
    return Problem(422, "invalid_parameter", message)


def failure(status, code, message, headers=None):
    return JSONResponse({"error": {"code": code, "message": message}}, status, {**(headers or {}), "Cache-Control": "no-store"})


def log(text):
    print(text, file=sys.stderr, flush=True)


def pattern(form, make):
    """The exact written form only: pydantic alone also takes 1735689600 as a date."""
    def read(value):
        if not isinstance(value, str) or not re.fullmatch(form, value):
            raise ValueError
        return make(value)
    return BeforeValidator(read)


Day = Annotated[date, pattern(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", date.fromisoformat)]
Year = Annotated[int, pattern(r"[0-9]{4}", int)]
Month = Annotated[date, pattern(r"[0-9]{4}-[0-9]{2}", lambda value: date.fromisoformat(value + "-01"))]
HINTS = {"from": "must be a date like 2027-02-09", "to": "must be a date like 2027-02-09", "date": "must be a date like 2027-02-09",
         "month": "must be a month like 2027-02", "year": "must be a year like 2027", "state": "must be active, paused or all"}


def known(value):
    """An id of the path. What cannot be one is as unknown as one that does not exist."""
    try:
        return UUID(value)
    except ValueError:
        raise Problem(404, "not_found", NOWHERE) from None


def within(name, value, first, last):
    if value is not None and not first <= value <= last:
        raise invalid(f"{name} must be from {first} to {last}")


async def content(request):
    """The JSON object of a POST, with a bound. Also the way in for the actions of M12."""
    raw = b""
    async for part in request.stream():
        raw += part
        if len(raw) > BODY:
            raise invalid("the request is too long")
    try:
        value = json.loads(raw)
    except (ValueError, RecursionError):
        value = None
    if not isinstance(value, dict):
        raise invalid("the request must be a JSON object")
    return value


def written(value, name, most):
    text = value.get(name)
    try:
        good = isinstance(text, str) and text.strip() and "\0" not in text and text.encode()
    except UnicodeEncodeError:                  # half of a character
        good = False
    if not good or len(text) > most:
        raise invalid(f"{name} must be a text of 1 to {most} characters")
    return text


class Gate:
    """Outermost: the token on every path, and no exception reaches the server's own log, which would print its text."""

    def __init__(self, app, token):
        self.app, self.token = app, token

    def open(self, scope):
        sent = [value for name, value in scope["headers"] if name == b"authorization"]
        try:
            wanted = self.token.read_text().strip()     # each time, so a new token counts at once
        except OSError:
            return False
        return (len(sent) == 1 and sent[0][:7].lower() == b"bearer " and len(wanted) == 64
                and hmac.compare_digest(hashlib.sha256(sent[0][7:].strip()).hexdigest().encode(), wanted.encode()))

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        if not self.open(scope):
            return await failure(401, "unauthorized", "The token is missing or wrong",
                                 {"WWW-Authenticate": "Bearer"})(scope, receive, send)
        try:
            await self.app(scope, receive, send)
        except Exception as exc:                # the answer `internal` is already sent
            log(f"internal: {type(exc).__name__}")


def create(views=None, connect=None, folder=None, documents=False, clock=lambda: datetime.now(IST)):
    """The application. Tests give invented views and a connection that fails."""
    if views is None:
        from dincharya.api import views
    if connect is None:
        from dincharya.api import reader
        connect = reader.connect
    api = FastAPI(title="Dincharya", version="1.0", redirect_slashes=False, docs_url="/docs" if documents else None, redoc_url=None,
                  openapi_url="/openapi.json" if documents else None)

    def moment():
        return clock().astimezone(IST).replace(microsecond=0)

    def answer(name, *values, database=True, **more):
        """One view in one envelope. `database=False`: the calendar works without it."""
        now = moment()
        view = getattr(views, name, None) or added[name]
        return enveloped(now, data_of(lambda source: view(source, now, *values, **more), connect if database else nullcontext))

    def data_of(read, opened):
        try:
            with opened() as source:
                data = read(source)
        except psycopg.OperationalError:        # no connection, or a statement over its limit
            raise Problem(503, "database_unavailable", "The database does not answer") from None
        except views.NotReady:
            raise Problem(503, "not_ready", "The database is not ready for this release") from None
        except views.CalendarUnavailable:
            raise Problem(503, "calendar_unavailable", "The calendar calculation is not available now") from None
        if data is None:
            raise Problem(404, "not_found", NOWHERE)
        return data

    def enveloped(now, data, status=200):
        return JSONResponse({"as_of": now.isoformat(), "today": now.date().isoformat(), "data": data}, status, {"Cache-Control": "no-store"})

    @api.exception_handler(Problem)
    async def problem(_request, exc):
        return failure(exc.status, exc.code, exc.message)

    @api.exception_handler(RequestValidationError)
    async def parameter(_request, exc):
        name = str(exc.errors()[0]["loc"][-1])
        return failure(422, "invalid_parameter", f"{name} {HINTS.get(name, 'is not valid')}")

    @api.exception_handler(HTTPException)
    async def http(_request, exc):
        if exc.status_code == 405:
            return failure(405, "method_not_allowed", "This address does not accept that method", exc.headers)
        return failure(404, "not_found", NOWHERE)

    @api.exception_handler(Exception)
    async def internal(_request, _exc):         # Gate writes the log line
        return failure(500, "internal", "This answer could not be prepared")

    @api.get("/v1/health")
    def health():
        """Also without a database, so the app can say what is wrong."""
        now = moment()
        try:
            with connect() as source:
                return enveloped(now, views.health(source, now, "ok"))
        except psycopg.OperationalError:
            state = "unavailable"
        except views.NotReady:
            state = "not_ready"
        return enveloped(now, views.health(None, now, state))

    @api.get("/v1/dashboard")
    def dashboard():
        return answer("dashboard")

    @api.get("/v1/agenda")
    def agenda(first: Annotated[Day, Query(alias="from")], last: Annotated[Day, Query(alias="to")]):
        within("from", first, FIRST_DAY, LAST_DAY)
        within("to", last, FIRST_DAY, LAST_DAY)
        if last < first:
            raise invalid("to must not be before from")
        if (last - first).days > 41:
            raise invalid("to must be at most 41 days after from")
        return answer("agenda", first, last)

    @api.get("/v1/schedules")
    def schedules(state: Literal["active", "paused", "all"] = "active"):
        return answer("schedules", state)

    @api.get("/v1/panchang/day")
    def panchang_day(day: Annotated[Day | None, Query(alias="date")] = None):
        within("date", day, CALENDAR, LAST_DAY)
        return answer("panchang_day", day, database=False)

    @api.get("/v1/panchang/month")
    def panchang_month(month: Month | None = None):
        within("month", month, CALENDAR, LAST_DAY)
        return answer("panchang_month", month, database=False)

    @api.get("/v1/festivals")
    def festivals(year: Year | None = None):
        within("year", year, 1900, 2100)
        return answer("festivals", year, database=False)

    @api.get("/v1/yesterday")
    def yesterday():
        return answer("yesterday")

    @api.get("/v1/learning")
    def learning():
        return answer("learning")

    @api.get("/v1/learning/goals/{goal}")
    def learning_goal(goal: str):
        return answer("learning_goal", known(goal))

    @api.get("/v1/routines")
    def routines():
        return answer("routines")

    @api.get("/v1/routines/{routine}")
    def routine(routine: str):
        return answer("routine", known(routine))

    @api.get("/v1/bills")
    def bills(year: Year | None = None):
        within("year", year, 2000, 2100)
        return answer("bills", year)

    @api.get("/v1/reflection")
    def reflection():
        return answer("reflection")

    @api.get("/v1/settings")
    def settings():
        return answer("settings")

    @api.post("/v1/ask")
    async def ask(request: Request):
        text = written(await content(request), "text", TEXT)
        return await run_in_threadpool(answer, "ask", text)

    # -- changes: handed to the bot, which alone carries them out -------------------------------------------------------
    def acted(read):
        from dincharya.api import acting
        now = moment()
        try:
            data = data_of(read, lambda: acting.connect(connect))
        except acting.Mismatch:
            raise Problem(409, "action_mismatch", "This id was used for another request") from None
        except acting.BotOff:
            raise Problem(503, "bot_off", "The bot does not run now, so nothing was handed in") from None
        return enveloped(now, data, 202 if data["state"] == "waiting" else 200)

    @api.post("/v1/actions")
    async def act(request: Request):
        from dincharya.api import acting
        try:
            asked = acting.read(await content(request))
        except acting.actions.Invalid as problem:
            raise invalid(str(problem)) from None
        return await run_in_threadpool(acted, lambda source: acting.submit(source, *asked))

    @api.get("/v1/actions/{action}")
    def action_result(action: str):
        from dincharya.api import acting
        return acted(lambda source, asked=known(action): acting.shown(source, asked))

    # Package N adds its reads in a file of its own.
    added = {}
    if importlib.util.find_spec("dincharya.api.notify"):
        from dincharya.api import notify
        added.update(notify.VIEWS)
        notify.add(api, answer)

    if folder is None:
        from dincharya.api.reader import FOLDER as folder
    return Gate(api, Path(folder) / "token.sha256")


if __name__ == "__main__":                      # personal-api.py status, inside the container
    from dincharya.api import reader, views as named
    try:
        with reader.connect():
            print("ok")
    except psycopg.OperationalError:
        print("does not answer")
    except named.NotReady:
        print("not ready for this release")
