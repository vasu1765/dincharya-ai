"""The whole service with invented data, for the phone and for `l2test.py --suite api-http`: disposable PostgreSQL, the real worker, the
simulated Telegram and the API in its own container. One command, through idle-run.sh:

  PYTHON -B -m tools.l2test.api_backend [--state full|parts-off|empty] [--off bot,database,api] [--port 8788] [--file PRIVATE]

It writes url, port, token and release to a 0600 file, prints `ready` and runs until Ctrl+C or its time limit. Everything is removed at
the end, also when it is killed. The phone talks to a small front door on that port, which hands everything to the service behind it (the
port after it). So one address, also an https one, is enough for the app and for the tests: `... api_backend send COMMAND` in another
terminal, or POST /control with the token and the command as text, gives one line back.

  api off | api on            the laptop cannot be reached, and again
  database off | database on  the service runs, its database does not answer
  bot off | bot on            no worker: no reminders
  say TEXT                    the owner writes to the bot in Telegram; its answer comes back in one line
  confirm TEXT                the same, and presses the button that confirms, also in spite of an overlap
  saved TITLE                 each schedule of this name in the database: state, rule, origin, and its next dates
  mark                        from here on `sent` and `press` look at Telegram
  sent TEXT                   the messages with TEXT that the bot sent since then, as they look now, with their buttons
  press BUTTON, TEXT          presses it on the newest of them
  reminder TITLE              what the database knows of the reminders of this name that are due or were
  lose KIND                   the service gets the next action of this KIND and does it, but no answer about actions comes back any more
  found                       answers come back again
  stop                        end"""
import argparse
from contextlib import contextmanager
from datetime import date, datetime, time as clock_time, timedelta
import json
import os
from pathlib import Path
import runpy
import signal
import subprocess
import sys
import sysconfig
import time
from uuid import UUID

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.l2test import arogya, chintan, companion, lunar, study, vittiya  # noqa: E402
from tools.l2test.cases import IST, approve, buttons, by_title, check, confirmation, press, say, texts  # noqa: E402
from tools.l2test.front import Front, ask_front  # noqa: E402
from tools.l2test.pg import REPO  # noqa: E402
from tools.l2test.stage import ASSETS  # noqa: E402
from tools.l2test.ux import ask, at, change_date, tap  # noqa: E402

STATES = ("full", "parts-off", "empty")
FILE = Path.home() / "dincharya-android-out/backend.json"
CLOCKS = ("06:15", "06:30", "09:00", "09:50", "17:30", "18:00", "21:30")      # when something in `full` is due
SWEEP = """read dir; read database; read project; read folder; read file; cat >/dev/null
pkill -f -- "$dir"
for name in "$database" $(docker ps -aq --filter "label=com.docker.compose.project=$project"); do docker rm -f "$name"; done
docker network rm "${project}-private" "${project}_reach"; rm -rf -- "$dir" ${folder:+"$folder"} ${file:+"$file"}"""


def docker(*command):
    return subprocess.run(["docker", *command], capture_output=True, text=True, timeout=60)


def sweeper(env, port):
    """A shell that waits for the end of this process, however it comes, and then removes what is left. Nothing is left after a normal end."""
    if "sweeper" not in env.shared:
        env.shared["sweeper"] = shell = subprocess.Popen(["sh", "-c", SWEEP], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                                         stderr=subprocess.DEVNULL, text=True, start_new_session=True)
        tell(shell, f"{env.run_dir}\n{env.pg.name}\ndincharya-api-test-{port}")
    return env.shared["sweeper"]


def tell(shell, line):
    shell.stdin.write(line + "\n")
    shell.stdin.flush()


# -- the service --------------------------------------------------------------------------------------------------------
class Service:
    """The API beside one Env. env.close() ends it as well."""

    def __init__(self, env, port=8788):
        self.env, self.port = env, port
        tool = runpy.run_path(str(REPO / "scripts/personal-api.py"), run_name="api_backend")
        self.sweeper = sweeper(env, port)
        self.manager = tool["development"](env.pg.name, port, assets=ASSETS)
        self.facts = self.manager.__enter__()
        self.url, self.token, self.release, self.container = (self.facts[k] for k in ("url", "token", "release", "container"))
        self.close_env, env.close = env.close, self.close
        tell(self.sweeper, self.facts["folder"])

    def host_facts(self, **changed):
        """What the host script tells the service every night."""
        now = time.time()
        facts = dict(maintenance=now - 9 * 3600, check=now - 2 * 86400, passed=now - 2 * 86400, copy=dict(at=now - 8 * 3600, passed=now - 8 * 3600),
                     approval_end=now + 29 * 86400)
        (Path(self.facts["folder"]) / "host-status.json").write_text(json.dumps(facts | changed))

    def call(self, path, method="GET", body=None, token=None, timeout=30):
        """(status, JSON) over HTTP as the app asks. OSError when the service is away."""
        import http.client
        line = http.client.HTTPConnection("127.0.0.1", self.port, timeout=timeout)
        try:
            line.request(method, path, body, {"Authorization": "Bearer " + (self.token if token is None else token)})
            answer = line.getresponse()
            return answer.status, json.loads(answer.read() or b"{}")
        except http.client.HTTPException as exc:
            raise OSError(type(exc).__name__) from None
        finally:
            line.close()

    def get(self, path):
        status, answer = self.call("/v1/" + path)
        check(status == 200, f"{path}: {status} {answer}")
        return answer["data"]

    def asked(self, text):
        status, answer = self.call("/v1/ask", "POST", json.dumps(dict(text=text)))
        check(status == 200, f"{text!r}: {status} {answer}")
        return answer["data"]

    def switch(self, what, on):
        if what == "api":
            done = docker("start" if on else "stop", *(() if on else ("-t", "3")), self.container)
            check(done.returncode == 0, done.stderr)
            self.until(lambda: self.reachable() == on)
        elif what == "database":
            check(docker("unpause" if on else "pause", self.env.pg.name).returncode == 0, "docker pause")
            if on and self.env.proc.poll() is not None:
                self.env.restart(kill=False)
        elif on:
            self.env.restart(kill=False)
        else:
            self.env.stop_worker()
            self.until(lambda: not self.get("health")["bot"]["receiving"])

    def reachable(self):
        try:
            return self.call("/v1/health", timeout=5)[0] == 200
        except OSError:
            return False

    @staticmethod
    def until(true, seconds=30):
        end = time.monotonic() + seconds
        while not true():
            check(time.monotonic() < end, "it did not happen in time")
            time.sleep(0.3)

    def close(self):
        """Also in the middle of a switch: a paused database could not be removed cleanly."""
        docker("unpause", self.env.pg.name)
        try:
            self.manager.__exit__(None, None, None)
        finally:
            self.env.close = self.close_env
            self.close_env()
            try:
                self.sweeper.stdin.close()
            except OSError:
                pass
            self.sweeper.wait(60)


def service(env, port=8788):
    if "service" not in env.shared:
        env.shared["service"] = Service(env, port)
    return env.shared["service"]


# -- invented data ------------------------------------------------------------------------------------------------------
def quiet_minute(now=None):
    """Seconds to wait: shortly after midnight, and until no reminder of `full` comes while the data is made: it would stand between a question and its answer."""
    now = now or datetime.now(IST)
    minutes = now.hour * 60 + now.minute + now.second / 60
    if minutes < 17:                            # one appointment of today must be over already
        return int((17 - minutes) * 60) + 1
    for text in CLOCKS:
        due = int(text[:2]) * 60 + int(text[3:])
        if due - 5 < minutes < due + 1:
            return int((due + 1 - minutes) * 60) + 1
    return 0


def tithi_days(ordinal, first, last):
    """Real dates, so a lunar schedule stands on the day whose moon it names."""
    from dincharya import personal_history
    from dincharya.attended_runtime import WHEEL
    personal_history.TEST_ENVIRON = {"DINCHARYA_ASTRO_SITE": sysconfig.get_path("purelib")}
    months = sorted({f"{first + timedelta(days=n):%Y-%m}" for n in range((last - first).days + 1)})
    days = [row for month in months for row in personal_history.calendar_values(month, ASSETS / "de440s.bsp", ASSETS / "wheels" / WHEEL)["days"]]
    return [(date.fromisoformat(row["date"]) - arogya.today()).days for row in days
            if row["sunrise"] == ordinal and first <= date.fromisoformat(row["date"]) <= last]


@contextmanager
def free_hand(env):
    """The past cannot be made through Telegram: only the administrator without triggers can."""
    env.admin.execute("SET session_replication_role=replica")
    try:
        yield env.admin.execute
    finally:
        env.admin.execute("RESET session_replication_role")


def past(env, rule, start, state, minutes=None):
    """One earlier date of a schedule with its reminder."""
    with free_hand(env) as sql:
        event, = sql("INSERT INTO beta.occurrence(rule,starts,duration_minutes,ends) VALUES(%s,%s,%s,%s) RETURNING id",
                     (rule, start, minutes, start + timedelta(minutes=minutes) if minutes else None)).fetchone()
        env.shared["receipt"] = number = env.shared.get("receipt", 8_000_000) + 1
        slot, = sql("INSERT INTO beta.slot(occurrence,minutes,due,state,chat,message) SELECT %s,0,%s,%s,CASE WHEN %s THEN a.recipient END,"
                    "CASE WHEN %s THEN %s::bigint END FROM beta.authority a RETURNING id",
                    (event, start, state, state == "sent", state == "sent", number)).fetchone()
        if state != "sent":
            sql("INSERT INTO beta.trouble(epoch,kind,slot,ticket) SELECT epoch,%s,%s,gen_random_uuid() FROM beta.authority",
                ("held" if state == "uncertain" else "late", slot))


def earlier(env, rule, start):
    """Moves the only date of a single appointment, and its reminders with it."""
    with free_hand(env) as sql:
        sql("UPDATE beta.slot SET due=%s-minutes*interval '1 minute' WHERE occurrence IN (SELECT id FROM beta.occurrence WHERE rule=%s)", (start, rule))
        sql("UPDATE beta.occurrence SET ends=%s+(ends-starts),starts=%s WHERE rule=%s", (start, start, rule))
        sql("UPDATE beta.proposal SET starts=%s WHERE id=%s", (start.astimezone(IST).date(), rule))


def free_before(env, latest, minutes):
    """The latest free start of today until `latest`. Two active dates cannot overlap."""
    start = latest.replace(minute=latest.minute // 5 * 5, second=0, microsecond=0)
    while env.q("SELECT EXISTS(SELECT FROM beta.occurrence WHERE enabled AND tstzrange(starts,coalesce(ends,starts),'[]') && tstzrange(%s,%s,'[]'))",
                (start, start + timedelta(minutes=minutes))) != [(False,)]:
        start -= timedelta(minutes=5)
    check(start.date() == arogya.today(), "no free time today")
    return start


def parts(env):
    """All parts on, and something in each."""
    day, now = arogya.today(), datetime.now(IST)
    study.on(env)
    press(env, *study.button(ask(env, "/settings study window Mon-Fri 18:00-21:00"), "pref/yes/"))
    arogya.switch(env)
    vittiya.switch(env)
    for name, goal in (("Yoga", 5), ("Walk", 3)):
        arogya.track(env, name, goal)
    tap(env, ask(env, "/steps Yoga | Warm up | Sun salutations | Rest", "Save your steps"), "Save")
    ask(env, "did yoga 40 minutes yesterday", "Saved:")
    ask(env, "did walk 30 minutes", "Saved:")
    for title, paid in (("Internet", "1,240.50"), ("Electricity", None)):
        rule, _ = approve(env, f"Schedule {title} on {companion.tomorrow(9):%Y-%m-%d} at 9:{'30' if paid else '45'} AM; none")
        vittiya.link(env, title)
        if paid:
            ask(env, f"Paid {title} bill {paid}", "Saved:", "₹" + paid)
        else:
            due = datetime.combine(day - timedelta(days=2), clock_time(9, 45), IST)
            earlier(env, rule, due)
            env.admin.execute("UPDATE beta.bill_schedule SET first_due=%s WHERE rule=%s", (due.date(), rule))
    vittiya.link(env, "Rent")
    study.make(env, "Algebra", "Matrices", "Vectors", "Determinants", options=f"by {day + timedelta(days=120):%Y-%m-%d}, beginner, 4 hours a week")
    press(env, *study.plan(env, f"/plan Algebra Mon Wed Fri 6pm 45 min until {day + timedelta(days=60):%Y-%m-%d}", "Study: Algebra"))
    study.save(env, study.ask(env, "/done Matrices 25 min"), "Report saved")
    for question in ("What went well today?", "What made me smile?"):
        chintan.confirm(env, "add " + question)
    chintan.confirm(env, "time " + ("9:30 PM" if now.hour < 21 else "11:55 PM"))


def full(env):
    """A month of an invented owner. Returns {name: schedule id}."""
    if "rules" in env.shared:
        return env.shared["rules"]
    time.sleep(quiet_minute())
    day, now = arogya.today(), datetime.now(IST)
    for text in ("Yoga every day at 6:30 AM for 45 minutes; 15 minutes before and at start", "Walk every day at 5:30 PM for 30 minutes; at start",
                 "Team meeting every Monday at 10 AM for 1 hour; 10 minutes before", "Library every 2 weeks on Saturday at 11 AM; none",
                 "Rent on the 5th of every month at 9 AM; at start", f"School reunion every year on {at(40, 0, 0):%m-%d} at 1 PM; 1 day before",
                 "Evening class every Tuesday at 7 PM for 1 hour; at start", f"Dentist on {at(1, 0, 0):%Y-%m-%d} at 4:15 PM for 45 minutes; 1 hour before",
                 f"Night bus on {at(2, 0, 0):%Y-%m-%d} at 11:40 PM for 90 minutes; 2 hours before"):
        try:
            approve(env, "Schedule " + text)
        except Exception as exc:
            raise type(exc)(f"{text}: {exc}") from None
    names = ("Yoga", "Walk", "Team meeting", "Library", "Rent", "School reunion", "Evening class", "Dentist", "Night bus")
    rules = {name: by_title(env, name)[0][0] for name in names}
    change_date(env, rules["Yoga"], at(4, 6, 30))
    change_date(env, rules["Yoga"], at(5, 6, 30), at(5, 8, 15))
    press(env, *confirmation(say(env, "Pause Evening class")))
    days = tithi_days(11, day + timedelta(days=1), day + timedelta(days=74))
    lunar.publish(env, 11, -5, 75, days)
    rules["Puja at home"] = UUID(lunar.make(env, "Puja at home", 11, "5:15 AM"))
    # Today, already over: its reminder came and Done was pressed. Then yesterday with the three states a reminder can have.
    call, _ = approve(env, f"Schedule Call the bank on {at(1, 0, 0):%Y-%m-%d} at 11:05 AM for 15 minutes; at start")
    companion.pressed(env, companion.remind(env, "Call the bank", call), "Done", "Done.")
    earlier(env, call, free_before(env, max(now - timedelta(hours=1), datetime.combine(day, clock_time(), IST)), 15))
    rules["Call the bank"] = call
    for name, clock, state, minutes in (("Yoga", (6, 30), "sent", 45), ("Walk", (17, 30), "uncertain", 30), ("Library", (11, 0), "cancelled", None)):
        past(env, rules[name], datetime.combine(day - timedelta(days=1), clock_time(*clock), IST), state, minutes)
    parts(env)
    press(env, *study.button(ask(env, "/settings set default_duration 45"), "pref/yes/"))
    check(env.q("SELECT kind,reason FROM e0034_restore.violations('beta')") == [], "the invented data breaks a rule of the database")
    env.shared["rules"] = rules
    return rules


def parts_off(env):
    """The same calendar and the same records, with every part switched off."""
    full(env)
    for part, words in (("arogya", "Routines: on → off"), ("vittiya", "Bills: on → off")):
        press(env, *study.button(ask(env, f"/settings {part} off", words), "pref/yes/"))
        env.shared[part] = False
    press(env, *study.button(ask(env, "/settings study off"), "pref/yes/"))
    env.shared["study"] = False
    chintan.confirm(env, "off", "Daily reflection is off.")


FILL = {"full": full, "parts-off": parts_off, "empty": lambda env: None}


# -- the command --------------------------------------------------------------------------------------------------------
def saved(env, title):
    """A change makes a new schedule and ends the old one; only the one that counts has dates."""
    rows = env.q("SELECT id,state,frequency,to_char(at_time,'HH24:MI'),coalesce(duration_minutes::text,'-'),offsets,beta.origin_of(request_id) FROM beta.proposal "
                 "WHERE title=%s ORDER BY request_id", (title,))
    return " | ".join(f"{state} {' '.join(map(str, rule))} {[f'{when[0].astimezone(IST):%m-%d %H:%M}' for when in env.q(DATES, (key,))]}" for key, state, *rule in rows)


DATES = "SELECT starts FROM beta.occurrence WHERE rule=%s AND enabled AND starts>now() ORDER BY starts LIMIT 8"


def shown(env, text):
    """The newest state of each message with this text, sent since `mark`."""
    ids = [e["result"]["message_id"] for e in env.api.since(env.shared.get("mark", 0), ("sendMessage",)) if e["result"] and text in e["body"]["text"]]
    return [(key, env.api.messages[key]) for key in ids]


def as_line(message):
    names = "".join(f" [{b['text']}]" for b in buttons(dict(body=message)))
    return " / ".join(message["text"].splitlines()) + names


def reminder(env, title):
    rows = env.q("SELECT s.id,s.state,(SELECT count(*) FROM beta.daily_notice n WHERE n.slot=s.id AND n.closed='done'),"
                 "(SELECT string_agg(r.what,',' ORDER BY r.at) FROM beta.phone_receipt r WHERE r.slot=s.id) "
                 "FROM beta.slot s JOIN beta.occurrence o ON o.id=s.occurrence JOIN beta.proposal p ON p.id=o.rule WHERE p.title=%s ORDER BY s.due LIMIT 3", (title,))
    return " | ".join(f"{state} done={done} phone={receipts or '-'}" for _, state, done, receipts in rows)


def obey(env, served, line, front=None):
    """One command of `send`."""
    word, _, rest = line.partition(" ")
    if word in ("api", "database", "bot") and rest in ("on", "off"):
        served.switch(word, rest == "on")
    elif word == "say" and rest:
        return " | ".join(texts(say(env, rest))[0].splitlines())
    elif word == "confirm" and rest:
        found = say(env, rest)
        anyway = [(e["result"]["message_id"], b["callback_data"]) for e in found for b in buttons(e) if b["text"] == "Save anyway"]
        return texts(press(env, *(anyway or [confirmation(found)])[0]))[0].splitlines()[0]
    elif word == "saved" and rest:
        return saved(env, rest) or "nothing"
    elif word == "mark":
        env.shared["mark"] = env.api.mark()
    elif word == "sent" and rest:
        return " | ".join(as_line(message) for _, message in shown(env, rest)) or "nothing"
    elif word == "press" and ", " in rest:
        name, text = rest.split(", ", 1)
        key, message = shown(env, text)[-1]
        data = next(b["callback_data"] for b in buttons(dict(body=message)) if b["text"] == name)
        return " | ".join(filter(None, (" / ".join(e["body"].get("text", "").splitlines()) for e in press(env, key, data))))
    elif word == "reminder" and rest:
        return reminder(env, rest) or "nothing"
    elif word == "lose" and rest and front:
        front.loses = rest
    elif word == "found" and front:
        front.loses = front.lost = None
    elif word != "stop":
        raise ValueError("unknown command")
    return "done"


def answered(env, served, line, front=None):
    try:
        return obey(env, served, line, front)
    except Exception as exc:
        return f"FAILED {type(exc).__name__}: {exc}".splitlines()[0]


def send(facts, command, timeout=120):
    answer = ask_front(facts["port"], facts["token"], command, timeout)
    if not answer or answer.startswith("FAILED"):
        raise RuntimeError(f"{command.split()[0]}: {answer or 'the backend ended'}")
    return answer


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--file", type=Path, default=FILE)
    parser.add_argument("--state", choices=STATES, default="full")
    parser.add_argument("--off", default="", help="bot, database, api: away from the start; several with commas")
    parser.add_argument("--port", type=int, default=8788)
    parser.add_argument("--minutes", type=int, default=30, help="it ends by itself after this time")
    parser.add_argument("send", nargs="*", help="send COMMAND")
    args = parser.parse_args(argv)
    if args.send:
        if args.send[0] != "send" or len(args.send) < 2:
            parser.error("send COMMAND")
        print(send(json.loads(args.file.read_text()), " ".join(args.send[1:])))
        return 0
    off = [word for word in args.off.split(",") if word]
    if set(off) - {"bot", "database", "api"} or args.port in (8786, 8787):
        parser.error("--off knows bot, database and api; 8787 is the port of the personal service")
    from tools.l2test.runner import Env
    args.file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    env, front = Env(m12=True), None
    try:
        sweeper(env, args.port + 1)
        env.up()
        env.boot()
        FILL[args.state](env)
        served = service(env, args.port + 1)
        served.host_facts()
        front = Front(args.port, args.port + 1, served.token)
        with open(os.open(args.file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as out:
            os.fchmod(out.fileno(), 0o600)
            json.dump(dict(url=front.url, port=args.port, token=served.token, release=served.release), out)
        tell(served.sweeper, str(args.file.resolve()))
        for word in off:
            served.switch(word, False)
        print(f"ready {front.url} state={args.state} away={','.join(off) or 'nothing'}; token and release in {args.file}", flush=True)
        front.serve(lambda line: answered(env, served, line, front), args.minutes * 60)
    finally:
        args.file.unlink(missing_ok=True)
        if front:
            front.close()
        env.close()
    return 1 if env.cleanup_error else 0


if __name__ == "__main__":
    raise SystemExit(main())
