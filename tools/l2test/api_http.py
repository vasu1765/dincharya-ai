"""The API over HTTP beside the real worker, with a month of invented data: the app sees what Telegram shows. Run: scripts/l2test.py --suite api-http.
One answer is compared with the bot's own reply or with the database, never with the API itself."""
from datetime import datetime, timedelta
import socket
import subprocess
import time

from dincharya import telegram_ui as ui

from . import api as reads
from .api_life import installation
from .api_backend import full, parts_off, service
from .arogya import today
from .cases import IST, approve, by_title, check, confirmation, press, say
from .ux import ask, at, tag

PATHS = ("health", "dashboard", "agenda?from={day}&to={month}", "schedules?state=all", "panchang/day", "panchang/month", "festivals", "yesterday", "learning",
         "learning/goals/{goal}", "routines", "routines/{routine}", "bills", "reflection", "settings")


def paths(env, served):
    day = today()
    values = dict(day=day, month=day + timedelta(days=41), goal=env.q("SELECT id FROM adhyayan.goal")[0][0], routine=env.q("SELECT id FROM beta.routine")[0][0])
    return [path.format(**values) for path in PATHS]


def told(env, text, *expect):
    return ask(env, text, *expect)["body"]["text"]


def when(text):
    return datetime.fromisoformat(text).astimezone(IST)


def line(item):
    """One appointment as the bot writes it."""
    starts, minutes = when(item["starts"]), item["duration_minutes"]
    return ui.clock(starts) + (f" to {ui.ending(starts, minutes)}" if minutes else "") + f" · {item['title']}"


def crossover(env):
    """Today, tomorrow, a week, yesterday, the schedules and Panchang: each fact of the app stands in the bot's reply, and nothing is missing."""
    rules, served, day = full(env), service(env), today()
    board = served.get("dashboard")
    for command, items in (("/today", board["appointments"]), ("/tomorrow", served.get(f"agenda?from={day + timedelta(days=1)}&to={day + timedelta(days=1)}")["appointments"])):
        said = told(env, command)
        shown = [text for text in said.splitlines() if " · " in text and text[0].isdigit()]
        check(len(items) == len(shown) and all(text.startswith(line(item)) for text, item in zip(shown, items)), f"{command}: {said} {[line(i) for i in items]}")
    done = next(item for item in board["appointments"] if item["title"] == "Call the bank")
    check(done["done"] and [r["state"] for r in done["reminders"]] == ["sent"], f"{done}")
    past, said = served.get("yesterday"), told(env, "/yesterday")
    check(len(past["appointments"]) == 3 and all(f"{item['title']} · {state}" in said for item in past["appointments"] for state in item["reminders"]), f"{past} {said}")
    check(sorted(state for item in past["appointments"] for state in item["reminders"]) == ["missed", "sent", "unconfirmed"], f"{past}")
    month = served.get(f"agenda?from={day}&to={day + timedelta(days=41)}")["appointments"]
    yoga = [when(item["starts"]).replace(tzinfo=None) for item in month if item["schedule_id"] == str(rules["Yoga"])]
    check(at(4, 6, 30) not in yoga and at(5, 6, 30) not in yoga and at(5, 8, 15) in yoga and at(6, 6, 30) in yoga, f"skipped and moved: {yoga[:8]}")
    check(not any(item["title"] == "Evening class" for item in month) and not month[0]["cancelled"], "a paused schedule has dates")
    moon = {row["date"]: row["tithi_at_sunrise"] for name in {item["starts"][:7] for item in month} for row in served.get("panchang/month?month=" + name)["days"]}
    lunar = [item for item in month if item["lunar"]]
    check(lunar and all(moon[item["starts"][:10]]["ordinal"] == 11 for item in lunar), f"{lunar}")
    listed = served.get("schedules?state=all")["schedules"]
    known = {str(row[0]): (row[1], row[2]) for row in env.q("SELECT id,state,title FROM beta.proposal WHERE state IN ('active','paused')")
             if row[2] not in ("Call the bank", "Electricity")}                         # one date, which is over: the bot lists neither
    ask(env, "/rules Call the bank", "No active schedule matches")
    check({row["id"]: (row["state"], row["title"]) for row in listed} == known, f"{listed} {known}")
    first = told(env, "/rules")
    check(sum(row["title"] in first and row["repeat_text"] in first for row in listed if row["repeat_text"]) >= 6, f"{first} {[r['repeat_text'] for r in listed]}")
    # the API gives seconds, the bot says the nearest minute
    sky, said = served.get("panchang/day"), told(env, "/panchang")
    check(sky["tithi_at_sunrise"]["name"] in said and all(ui.clock(when(sky[name]) + timedelta(seconds=30)) in said for name in ("sunrise", "sunset")), f"{sky} {said}")
    coming, said = served.get("festivals")["festivals"], told(env, "/observance upcoming")
    check(coming and all(item["name"].lower() in said.lower() for item in coming[:3]), f"{coming[:3]} {said}")


def parts(env):
    """Each part, its line on Today and the settings against the bot's replies."""
    full(env)
    served = service(env)
    served.host_facts()
    board = served.get("dashboard")
    week, said = served.get("routines"), told(env, "/arogya")
    rows = {item["name"]: item for item in week["weeks"][0]["items"]}
    for name, item in rows.items():
        check(f"{name}: {item['marked_days']} of {item['goal_days']} days" in said, f"{item} {said}")
    check(set(rows) == {"Yoga", "Walk"} and rows["Walk"]["minutes"] == 30 and sum(item["minutes"] for w in week["weeks"] for item in w["items"]) == 70, f"{week}")
    check(served.get("routines/" + rows["Yoga"]["id"])["steps"] == ["Warm up", "Sun salutations", "Rest"], "steps")
    money, said = served.get("bills"), told(env, "/bills")
    check([item["name"] for item in money["open"]] == ["Electricity"] and money["open"] == board["bills"]["open"] and "Electricity" in said, f"{money} {said}")
    check(money["paid"]["total_paise"] == 124050 and "₹1,240.50" in said and "Internet" in said, f"{money} {said}")
    study, said = served.get("learning")["goals"], told(env, "/progress")
    goal, = study
    check((goal["title"], goal["topics_done"], goal["topics"], goal["next_topic"], goal["minutes"]) == ("Algebra", 1, 3, "Vectors", 25), f"{goal}")
    check("Algebra" in said and "1 of 3" in said and "Vectors" in said, said)
    check(when(goal["next_session"]).strftime("%H:%M") == "18:00", f"{goal}")
    one = served.get("learning/goals/" + goal["id"])
    check([(item["title"], item["state"]) for item in one["items"]] == [("Matrices", "done"), ("Vectors", "pending"), ("Determinants", "pending")]
          and [(r["topic"], r["minutes"]) for r in one["reports"]] == [("Matrices", 25)], f"{one}")
    check(board["learning"]["next"] == [dict(goal_id=goal["id"], goal="Algebra", topic_id=one["items"][1]["id"], topic="Vectors")], f"{board['learning']}")
    thoughts, said = served.get("reflection"), told(env, "/chintan")
    check(len(thoughts["questions"]) == 2 and all(q in said for q in thoughts["questions"]) and ui.clock(datetime.strptime(thoughts["time"], "%H:%M")) in said, f"{thoughts} {said}")
    chosen = served.get("settings")
    check(chosen["parts"] == dict(learning=True, routines=True, bills=True, reflection=True) and chosen["usual_minutes"] == 45
          and chosen["study_windows"] == [{"weekdays": [1, 2, 3, 4, 5], "from": "18:00", "to": "21:00"}], f"{chosen}")
    state = served.get("health")
    bot = state["bot"]
    check(bot["receiving"] and bot["sending"] and bot["telegram"]["state"] == "ok" and state["reminders"]["unconfirmed_7d"] == 1 and state["reminders"]["missed_7d"] == 1
          and state["approval_ends"] and state["backup_copy"], f"{state}")


QUESTIONS = ("/today", "What is on tomorrow?", "What did I have yesterday?", "Am I free tomorrow at 5 PM?", "When is my next Dentist?", "/rules", "/bills", "/arogya",
             "/progress", "/panchang", "/observance upcoming", "कल क्या है?", "help")
CHANGES = ("Move yoga to 8 AM tomorrow", "did yoga 40 minutes", "Paid electricity bill 900", "/settings bills off", "Remind me to call mother at 6 PM", "/quiz Algebra", "Cancel Walk")


def assistant(env):
    """The Assistant gives the bot's own words. What would change something comes back as typed, and nothing is saved."""
    full(env)
    served = service(env)
    for text in QUESTIONS:
        found, said = served.asked(text), told(env, text)
        # shortly after midnight the bot asks which day "Kal" is; then the app gets the choices
        check(found["kind"] == ("question" if found["options"] else "answer") and found["text"] == said, f"{text!r}: {found} / {said!r}")
        if found["options"]:
            told(env, "never mind")             # the bot would wait for the answer and take the next question for it
    before = reads.digests(env)[0]["beta.proposal"], env.q("SELECT count(*) FROM beta.bill_payment"), env.q("SELECT count(*) FROM beta.preference_revision")
    for text in CHANGES:
        found = served.asked(text)
        check((found["kind"], found["text"]) == ("change", text), f"{text!r}: {found}")
    check(before == (reads.digests(env)[0]["beta.proposal"], env.q("SELECT count(*) FROM beta.bill_payment"), env.q("SELECT count(*) FROM beta.preference_revision")),
          "a question changed something")


def change(env):
    """What is confirmed, paused or cancelled in Telegram is in the next answer. A reminder goes from planned to sent once, while the app keeps asking."""
    full(env)
    served, title = service(env), f"Haircut {tag()}"
    rule, _ = approve(env, f"Schedule {title} on {at(1, 0, 0):%Y-%m-%d} at 2:10 PM; at start")

    def mine():
        return [item for item in served.get(f"agenda?from={at(1, 0, 0).date()}&to={at(1, 0, 0).date()}")["appointments"] if item["title"] == title]
    item, = mine()
    check([r["state"] for r in item["reminders"]] == ["planned"] and item["schedule_id"] == str(rule), f"{item}")
    mark = env.api.mark()
    env.admin.execute("UPDATE beta.slot SET due=now()+interval '2 seconds' WHERE occurrence=%s", (int(item["id"]),))
    states, end = [], time.monotonic() + 25
    while "sent" not in states and time.monotonic() < end:
        states.append(mine()[0]["reminders"][0]["state"])
        time.sleep(0.2)
    time.sleep(3)
    sent = [e for e in env.api.since(mark, ("sendMessage",)) if e["body"]["text"].startswith(title)]
    check(states[0] == "planned" and states[-1] == "sent" and len(sent) == 1, f"{states[-3:]}, {len(sent)} messages")
    press(env, *confirmation(say(env, f"Cancel {title}")))
    check(not mine(), "a cancelled appointment is still shown")
    check(by_title(env, title)[0][1] != "active", "not cancelled")


def readonly(env):
    """With the worker stopped, every path with good and bad parameters, every other method and questions leave each row alone. No token, no answer."""
    full(env)
    served = service(env)
    env.stop_worker()
    before = reads.digests(env)
    for path in paths(env, served):
        check(served.call("/v1/" + path)[0] == 200, path)
        check(served.call("/v1/" + path, token="wrong")[0] == 401, path)
        for method in ("POST", "PUT", "PATCH", "DELETE"):
            check(served.call("/v1/" + path, method, "{}")[0] == 405, f"{method} {path}")
    day = today()
    for path in (f"agenda?from={day}&to={day + timedelta(days=42)}", "agenda", "bills?year=1", "panchang/day?date=1900-01-01", "schedules?state=x"):
        check(served.call("/v1/" + path)[0] == 422, path)
    for path in ("routines/5b0e6c1e-0000-4000-8000-000000000000", "learning/goals/x", "nothing"):
        check(served.call("/v1/" + path)[0] == 404, path)
    for text in (*QUESTIONS, *CHANGES):
        served.asked(text)
    check(reads.digests(env) == before, "an HTTP request changed a row")
    env.restart(kill=False)


def faults(env):
    """Database, service and bot away and back: the app gets the right code, the service needs no restart, the bot misses nothing."""
    full(env)
    served = service(env)
    worker = env.proc.pid
    served.switch("api", False)
    check("Today" in told(env, "/today"), "the bot needs the service")
    served.switch("api", True)
    check(env.proc.pid == worker and env.proc.poll() is None and served.get("dashboard")["appointments"], "the end of the service touched the bot")
    started = subprocess.run(["docker", "inspect", "-f", "{{.State.StartedAt}}", served.container], capture_output=True, text=True).stdout
    served.switch("database", False)
    began = time.monotonic()
    status, answer = served.call("/v1/dashboard")
    check((status, answer["error"]["code"]) == (503, "database_unavailable") and time.monotonic() - began < 9, f"{status} {answer}")
    check(served.get("health")["database"] == "unavailable" and served.get("panchang/day")["tithi_at_sunrise"], "health or the calendar needs the database")
    served.switch("database", True)
    check(served.get("dashboard")["appointments"], "not back")
    check(started == subprocess.run(["docker", "inspect", "-f", "{{.State.StartedAt}}", served.container], capture_output=True, text=True).stdout, "restarted")
    check("Today" in told(env, "/today"), "the bot did not come back")
    served.switch("bot", False)
    check(served.get("health")["bot"] == dict(receiving=False, sending=False, telegram=None) and served.get("dashboard")["appointments"], "the bot is off")
    served.switch("bot", True)
    served.until(lambda: served.get("health")["bot"]["receiving"])


def address(env):
    """Only this laptop reaches it."""
    served = service(env)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.connect(("192.0.2.1", 9))                 # sends nothing; it names the address of this machine in its network
        own = probe.getsockname()[0]
    check(not own.startswith("127."), "no network address to try")
    with socket.socket() as line:
        line.settimeout(3)
        check(line.connect_ex((own, served.port)) != 0, "reachable from the network")
    check(served.reachable(), "the service is away")


def off(env):
    """Parts off: no lists and no lines. Runs last: the parts stay off."""
    parts_off(env)
    served = service(env)
    board = served.get("dashboard")
    check([board[name]["enabled"] for name in ("routines", "bills", "learning")] == [False] * 3 and board["routines"]["items"] == board["bills"]["open"] == board["learning"]["next"] == []
          and board["reflection"]["time"] is None and board["appointments"], f"{board}")
    check((served.get("learning")["goals"], served.get("routines")["weeks"], served.get("bills")["paid"]) == ([], [], None), "a part that is off shows data")
    check(served.get("settings")["parts"] == dict(learning=False, routines=False, bills=False, reflection=False), "settings")


def empty(env):
    """Nothing planned: empty lists, never an error."""
    served, day = service(env), today()
    check(served.get(f"agenda?from={day}&to={day}")["appointments"] == served.get("schedules?state=all")["schedules"] == served.get("yesterday")["appointments"] == [], "not empty")
    # it waits two seconds for the first calculation of a day and then answers without it
    served.until(lambda: (served.get("dashboard")["panchang"] or {}).get("tithi_at_sunrise"))


CASES = [("HTTP-EMPTY", empty), ("HTTP-CROSSOVER", crossover), ("HTTP-PARTS", parts), ("HTTP-ASSISTANT", assistant), ("HTTP-CHANGE", change), ("HTTP-READONLY", readonly),
         ("HTTP-FAULTS", faults), ("HTTP-ADDRESS", address), ("HTTP-OFF", off),
         ("HTTP-INSTALLATION", installation)]
