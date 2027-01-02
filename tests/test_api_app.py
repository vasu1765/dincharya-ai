"""The HTTP layer of the app's service with invented views: token, parameters, errors and what never appears in them.

FastAPI is only in the service's image. There (`scripts/personal-api.py dev` or `setup` builds it):
  docker run --rm --network none -v "$PWD:/repo:ro" -w /repo $(docker image ls -q dincharya-api | head -1) \
    python -B -m unittest tests.test_api_app"""
import asyncio
import contextlib
from datetime import date, datetime, timedelta, timezone
import hashlib
import io
import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.parse import urlsplit
from uuid import UUID

try:
    import fastapi  # noqa: F401
except ImportError:
    raise unittest.SkipTest("FastAPI is only in the image of the app's service; the command is in this file") from None
import psycopg

from dincharya.api import app as service

FIXTURES = Path(__file__).parent / "fixtures/api-v1"
INDEX = json.loads((FIXTURES / "index.json").read_bytes())
NOW = datetime(2027, 2, 9, 7, 5, 0, 999, tzinfo=timezone(timedelta(hours=5, minutes=30)))
TOKEN, ID = "invented", "5b0e6c1e-0000-4000-8000-000000000004"
PATHS = ["/v1/health", "/v1/dashboard", "/v1/agenda", "/v1/schedules", "/v1/panchang/day", "/v1/panchang/month", "/v1/festivals",
         "/v1/yesterday", "/v1/learning", f"/v1/learning/goals/{ID}", "/v1/routines", f"/v1/routines/{ID}", "/v1/bills", "/v1/reflection",
         "/v1/settings"]


class Views:
    """Every view gives `data`, raises it, or runs it; `seen` has the calls."""
    class NotReady(Exception):
        pass

    class CalendarUnavailable(Exception):
        pass

    def __init__(self):
        self.data, self.seen = {}, []

    def __getattr__(self, name):
        def view(reader, now, *values, **more):
            self.seen.append((name, reader, *values))
            if isinstance(self.data, Exception):
                raise self.data
            return self.data(name) if callable(self.data) else self.data
        return view


class AppTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder, self.views = Path(folder.name), Views()
        self.token(TOKEN)
        self.app = service.create(self.views, lambda: contextlib.nullcontext("reader"), self.folder, clock=lambda: NOW)

    def token(self, value):
        (self.folder / "token.sha256").write_text(hashlib.sha256(value.encode()).hexdigest())

    async def call(self, method, target, body=b"", headers=None):
        """One request straight into the application: (status, headers, text)."""
        url, sent = urlsplit(target), []
        headers = {"Authorization": "Bearer " + TOKEN} if headers is None else headers
        scope = dict(type="http", asgi={"version": "3.0"}, http_version="1.1", method=method, scheme="http", path=url.path,
                     raw_path=url.path.encode(), query_string=url.query.encode(), root_path="", client=("127.0.0.1", 1),
                     server=("127.0.0.1", 8787), headers=[(k.lower().encode(), v.encode()) for k, v in headers.items()])
        parts = [dict(type="http.request", body=body, more_body=False)]

        async def receive():
            return parts.pop() if parts else await asyncio.Event().wait()

        async def send(message):
            sent.append(message)
        await self.app(scope, receive, send)
        return (sent[0]["status"], {k.decode(): v.decode() for k, v in sent[0]["headers"]},
                b"".join(m.get("body", b"") for m in sent[1:]).decode())

    def ask(self, method, target, body=b"", headers=None):
        status, answered, text = asyncio.run(self.call(method, target, body, headers))
        self.assertEqual(answered["cache-control"], "no-store")
        self.assertEqual(answered["content-type"], "application/json")
        return status, json.loads(text)

    def refused(self, file, *request, **more):
        self.assertEqual(self.ask(*request, **more)[1], json.loads((FIXTURES / file).read_bytes()), request)

    def test_every_example_of_the_contract_passes_through_unchanged(self):
        reached = set()
        for example in INDEX:
            if example["status"] != 200:
                continue
            with self.subTest(example["file"]):
                wanted = json.loads((FIXTURES / example["file"]).read_bytes())
                self.views.data = wanted["data"]
                body = json.dumps(dict(text="What is on today?")).encode() if example["method"] == "POST" else b""
                self.assertEqual(self.ask(example["method"], example["path"], body), (200, wanted))
                reached.add(self.views.seen[-1][0])
        self.assertEqual(len(reached), len(PATHS) + 1)

    def test_the_views_get_values_and_not_text(self):
        for target, wanted in (("/v1/agenda?from=2027-02-08&to=2027-03-21", ("agenda", "reader", date(2027, 2, 8), date(2027, 3, 21))),
                               ("/v1/schedules", ("schedules", "reader", "active")),
                               ("/v1/panchang/day", ("panchang_day", None, None)),
                               ("/v1/panchang/month?month=2027-03", ("panchang_month", None, date(2027, 3, 1))),
                               ("/v1/festivals?year=2028", ("festivals", None, 2028)),
                               (f"/v1/learning/goals/{ID}", ("learning_goal", "reader", UUID(ID))),
                               ("/v1/bills", ("bills", "reader", None))):
            self.assertEqual(self.ask("GET", target)[0], 200)
            self.assertEqual(self.views.seen[-1], wanted)

    def test_the_token_stands_before_everything(self):
        for headers in ({}, {"Authorization": "Bearer wrong"}, {"Authorization": TOKEN}, {"Authorization": "Basic " + TOKEN},
                        {"Authorization": "Bearer "}, {"Authorization": "Bearer \u00e9"}):
            for target in (*PATHS, "/v1/nothing", "/docs", "/openapi.json", "/"):
                self.refused("error.unauthorized.json", "GET", target, headers=headers)
        self.refused("error.unauthorized.json", "POST", "/v1/ask", b"{}", headers={})
        self.assertEqual(self.views.seen, [])

    def test_a_new_token_counts_at_once_and_without_a_file_nobody_enters(self):
        self.assertEqual(self.ask("GET", "/v1/health")[0], 200)
        self.token("another")
        self.assertEqual(self.ask("GET", "/v1/health")[0], 401)
        for value in ("", hashlib.sha256(b"").hexdigest()[:10]):
            (self.folder / "token.sha256").write_text(value)
            self.assertEqual(self.ask("GET", "/v1/health", headers={"Authorization": "Bearer "})[0], 401)
        (self.folder / "token.sha256").unlink()
        self.assertEqual(self.ask("GET", "/v1/health")[0], 401)

    def test_methods_and_paths_that_do_not_exist(self):
        for target in PATHS:
            for method in ("POST", "PUT", "PATCH", "DELETE", "OPTIONS"):
                self.refused("error.method.json", method, target)
        self.refused("error.method.json", "GET", "/v1/ask")
        self.refused("error.method.json", "GET", "/v1/actions")
        self.refused("error.method.json", "POST", f"/v1/actions/{ID}")
        for target in ("/", "/v1", "/v1/", "/v1/health/", "/v2/health", "/docs", "/openapi.json", "/v1/actions/not-an-id", "/v1/routines/not-an-id"):
            self.refused("error.not-found.json", "GET", target)
        self.assertEqual(self.views.seen, [])
        self.views.data = None
        self.refused("error.not-found.json", "GET", f"/v1/routines/{ID}")

    def test_bad_parameters_are_named_and_never_repeated(self):
        for target, name in (("/v1/agenda", "from"), ("/v1/agenda?from=2027-02-08", "to"), ("/v1/agenda?from=secret&to=2027-02-08", "from"),
                             ("/v1/agenda?from=2027-02-30&to=2027-03-01", "from"), ("/v1/agenda?from=1735689600&to=2027-03-01", "from"),
                             ("/v1/agenda?from=2027-02-08T00:00&to=2027-03-01", "from"), ("/v1/agenda?from=2019-12-31&to=2020-01-01", "from"),
                             ("/v1/agenda?from=2027-02-08&to=2027-02-07", "to"), ("/v1/agenda?from=2100-12-31&to=2101-01-01", "to"),
                             ("/v1/schedules?state=secret", "state"), ("/v1/schedules?state=", "state"),
                             ("/v1/panchang/day?date=1900-12-31", "date"), ("/v1/panchang/month?month=1900-12", "month"), ("/v1/panchang/day?date=", "date"),
                             ("/v1/panchang/month?month=2027-13", "month"), ("/v1/panchang/month?month=2027-02-01", "month"),
                             ("/v1/panchang/month?month=2101-01", "month"), ("/v1/festivals?year=27", "year"), ("/v1/festivals?year=2101", "year"),
                             ("/v1/bills?year=1999", "year"), ("/v1/bills?year=%D9%A2%D9%A0%D9%A2%D9%A7", "year")):
            with self.subTest(target):
                status, answer = self.ask("GET", target)
                self.assertEqual((status, answer["error"]["code"]), (422, "invalid_parameter"))
                self.assertTrue(answer["error"]["message"].startswith(name + " must "), answer)
                self.assertNotIn("secret", str(answer))
        self.refused("error.parameter.json", "GET", "/v1/agenda?from=2027-02-08&to=2027-03-22")
        self.assertEqual(self.views.seen, [])

    def test_a_question_has_bounds(self):
        def sent(value):
            return self.ask("POST", "/v1/ask", value if isinstance(value, bytes) else json.dumps(value).encode())
        longest = "\u0906" * 1000
        self.assertEqual(sent(dict(text=longest, later="ignored"))[0], 200)
        self.assertEqual(self.views.seen.pop(), ("ask", "reader", longest))
        for bad in (b"", b"text", b"[1]", b"\xff", b"[" * 9000, b"{" + b" " * 17000 + b"}", {}, dict(text=""), dict(text="  "), dict(text=5),
                    dict(text="x" * 1001), dict(text="a\0b"), dict(text="\ud800")):
            status, answer = sent(bad)
            self.assertEqual((status, answer["error"]["code"]), (422, "invalid_parameter"), str(bad)[:40])
        self.assertEqual(self.views.seen, [])

    def test_an_action_is_checked_handed_in_and_read(self):
        """Its own connection, the codes of the contract, and the same id again."""
        kinds, opened = dict(kind="schedule.pause", fields=dict(schedule_id=ID, revision=1)), []

        class Source:
            handed, row = "new", ("schedule.pause", "done", dict(type="preview"), None, None)

            def __init__(self):
                self.conn = self

            def execute(self, statement):
                return self

            def fetchone(self):
                return (self.installed,)
            installed = True

            def value(self, call, action, *values):
                opened.append(action)
                return Source.handed

            def rows(self, call, action):
                return [Source.row] if Source.row else []

        def connect(hand_in=False):
            self.assertTrue(hand_in)
            return contextlib.nullcontext(Source())
        self.app = service.create(self.views, connect, self.folder, clock=lambda: NOW)

        def act(**change):
            return self.ask("POST", "/v1/actions", json.dumps(dict(id=ID, **kinds) | change).encode())
        status, answer = act()
        self.assertEqual((status, answer["data"]), (200, dict(id=ID, kind="schedule.pause", state="done", result=dict(type="preview"), refusal=None, closed=None)))
        self.assertEqual(self.ask("GET", f"/v1/actions/{ID}"), (200, answer))
        for change in (dict(id="1"), dict(kind="secret"), dict(fields=dict(schedule_id=ID)), dict(more=1)):
            status, answer = act(**change)
            self.assertEqual((status, answer["error"]["code"]), (422, "invalid_parameter"))
            self.assertNotIn("secret", str(answer))
        self.assertEqual(opened, [UUID(ID)])                  # nothing wrong reached the database
        for handed, status, code in (("off", 503, "bot_off"), ("mismatch", 409, "action_mismatch")):
            Source.handed = handed
            self.assertEqual((act()[0], act()[1]["error"]["code"]), (status, code))
        Source.row = ("schedule.pause", "waiting", None, None, None)
        self.assertEqual(self.ask("GET", f"/v1/actions/{ID}")[0], 202)
        Source.row = None
        self.refused("error.not-found.json", "GET", f"/v1/actions/{ID}")
        from dincharya.api.reader import NotReady
        Source.installed, self.views.NotReady = False, NotReady        # as the real views name it
        self.assertEqual((act()[0], act()[1]["error"]["code"]), (503, "not_ready"))
        self.assertEqual(self.ask("POST", "/v1/actions", b"{}", headers={})[0], 401)

    def test_faults_have_their_codes_and_no_content(self):
        for fault, file in ((psycopg.OperationalError("secret"), "error.database.json"),
                            (psycopg.errors.QueryCanceled("secret"), "error.database.json"),
                            (self.views.NotReady("secret"), "error.not-ready.json"),
                            (self.views.CalendarUnavailable("secret"), "error.calendar.json"),
                            (ValueError("secret"), "error.internal.json")):
            self.views.data, said = fault, io.StringIO()
            with contextlib.redirect_stderr(said), self.subTest(file):
                self.refused(file, "GET", "/v1/dashboard")
                self.refused(file, "POST", "/v1/ask", b'{"text": "secret"}')
            self.assertEqual(said.getvalue(), "internal: ValueError\n" * 2 if file == "error.internal.json" else "")
        statuses = {e["file"]: e["status"] for e in INDEX}
        self.assertEqual((statuses["error.database.json"], statuses["error.internal.json"]), (503, 500))

    def test_the_calendar_works_without_the_database(self):
        def away():
            raise psycopg.OperationalError("secret")
        self.app = service.create(self.views, away, self.folder, clock=lambda: NOW)
        for target in ("/v1/panchang/day", "/v1/panchang/month", "/v1/festivals"):
            self.assertEqual(self.ask("GET", target)[0], 200)
        for target in ("/v1/dashboard", "/v1/settings", "/v1/yesterday"):
            self.assertEqual(self.ask("GET", target)[0], 503)

    def test_health_answers_also_without_a_database(self):
        for fault, wanted in ((None, ("health", "reader", "ok")), (psycopg.OperationalError, ("health", None, "unavailable")),
                              (self.views.NotReady, ("health", None, "not_ready"))):
            @contextlib.contextmanager
            def connect():
                if fault:
                    raise fault
                yield "reader"
            self.app = service.create(self.views, connect, self.folder, clock=lambda: NOW)
            self.assertEqual(self.ask("GET", "/v1/health")[0], 200)
            self.assertEqual(self.views.seen[-1], wanted)

    def test_a_slow_calendar_month_holds_up_nobody(self):
        """The month ends only after another request was answered."""
        other = threading.Event()
        self.views.data = lambda name: dict(waited=other.wait(20)) if name == "panchang_month" else {}

        async def both():
            slow = asyncio.create_task(self.call("GET", "/v1/panchang/month"))
            while not self.views.seen:
                await asyncio.sleep(0.01)
            self.assertEqual((await self.call("GET", "/v1/dashboard"))[0], 200)
            other.set()
            return json.loads((await slow)[2])["data"]
        self.assertEqual(asyncio.run(both()), dict(waited=True))


if __name__ == "__main__":
    unittest.main()
