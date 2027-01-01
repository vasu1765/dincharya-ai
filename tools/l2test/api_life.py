"""HTTP-INSTALLATION: the life of the app's service on an installation, with the real personal-api.py, personal-operate.py, Docker and database.

The "release" is a clone of this commit in a temporary HOME. Three names differ in it: the project, the port and the network. Everything runs with
a `docker` in front of the real one that refuses each name of the real installation, and without any program of Windows. Not real here: the bot's
runtime (`sleep`), the session of a renewal, the shortcut of Windows and the health state of the container (`pg_isready`)."""
import http.client
import json
import os
from hashlib import sha256
from pathlib import Path
import runpy
import shutil
import socket
import subprocess
import sys
import tempfile
import time

from .cases import check
from .pg import REPO
from .stage import ASSETS

PROJECT, PORT, NETWORK = "dincharya-m11-life", 8790, "dincharya-m11-life-private"
OTHER = {"scripts/personal-api.py": [('PROJECT, PORT = "dincharya-api", 8787', f'PROJECT, PORT = "{PROJECT}", {PORT}'),
                                     ('NETWORK = "dincharya-personal_private"', f'NETWORK = "{NETWORK}"')],
         "scripts/upgrade-session.py": [("project=dincharya-api", f"project={PROJECT}")]}
AS_MAIN = "import runpy, sys; del sys.argv[0]; runpy.run_path(sys.argv[0], run_name='__main__')"
SHIM = """#!/bin/sh
case " $* " in
  *dincharya-personal*|*dincharya_personal_pg17*|*dincharya-ai*|*"project=dincharya-api "*|*" -p dincharya-api "*) echo "refused by the test" >&2; exit 97;;
esac
case "$1 $2 $3" in
  "inspect -f {{.State.Health.Status}}") REAL exec "$4" pg_isready -q -U postgres && echo healthy; exit;;
esac
exec REAL "$@"
"""


def answer(token=None):
    """Status of /v1/health, or None when nobody listens."""
    line = http.client.HTTPConnection("127.0.0.1", PORT, timeout=5)
    try:
        line.request("GET", "/v1/health", headers={"Authorization": f"Bearer {token}"} if token else {})
        return line.getresponse().status
    except (OSError, http.client.HTTPException):
        return None
    finally:
        line.close()


def until(true, seconds=40):
    end = time.monotonic() + seconds
    while not true():
        check(time.monotonic() < end, "it did not happen in time")
        time.sleep(0.2)


def home(folder, container):
    """A release and the private files that its own release session would have written."""
    def git(*args, at=None):
        return subprocess.run(["git", *args], cwd=at, check=True, capture_output=True, text=True).stdout.strip()
    draft = folder / "draft"
    git("clone", "-q", "--shared", str(REPO), str(draft))
    for name, changes in OTHER.items():
        text = (draft / name).read_text()
        for old, new in changes:
            check(text.count(old) == 1, f"{name} no longer has {old}")
            text = text.replace(old, new)
        (draft / name).write_text(text)
    git("-c", "user.name=test", "-c", "user.email=test@invalid", "commit", "-qam", "names of the test", at=draft)
    revision = git("rev-parse", "HEAD", at=draft)
    release = draft.rename(folder / f"dincharya-release-{revision[:12]}")
    state = folder / ".local/state/dincharya-personal"
    work, root, custody = state / f"m2-release-{revision[:12]}", state / "operator", state / "session/launch-custody"
    authority = state / "m2-stage1/replacement-0031/journal-parent/authority"
    for path in (work, root, custody, authority):
        path.mkdir(mode=0o700, parents=True)
    approval = json.dumps(dict(revision=revision, start=int(time.time()) - 60, end=int(time.time()) + 6 * 86400)).encode()
    (root / "approval.json").write_bytes(approval)
    (custody / "launch.json").write_text(json.dumps(dict(approval_sha256=sha256(approval).hexdigest())))
    (custody.parent / "session.env").write_text(f"REVIEWED_SOURCE={release}\n")
    (authority / "segments.json").write_text(json.dumps(dict(scrubbed_ns=time.time_ns())))
    (work / "l3-config.json").write_text(json.dumps(dict(revision=revision, operator_root=str(root), db_container=container,
                                                         env_file=str(custody.parent / "session.env"))))
    shutil.copyfile(ASSETS / "de440s.bsp", root / "de440s.bsp")
    wheel, = (ASSETS / "wheels").glob("certifi-*.whl")
    shutil.copyfile(wheel, root / wheel.name)
    programs = folder / "bin"
    programs.mkdir()
    (programs / "docker").write_text(SHIM.replace("REAL", shutil.which("docker")))
    (programs / "docker").chmod(0o700)
    return release, state, programs


def tidy(container):
    for line in (["compose", "-p", PROJECT, "down", "-t", "3"], ["network", "disconnect", "-f", NETWORK, container], ["network", "rm", NETWORK]):
        subprocess.run(["docker", *line], capture_output=True)


def installation(env):
    env.stop_worker()                           # `disable` demands that no runtime is left
    container, before = env.pg.name, dict(os.environ)
    with tempfile.TemporaryDirectory(prefix="dincharya-m11-life-") as name:
        folder = Path(name)
        release, state, programs = home(folder, container)
        outside = dict(HOME=str(folder), PATH=f"{programs}:/usr/bin:/bin")

        def command(script, *args, code=0):
            # not as `python scripts/personal-operate.py disable`: idle-run.sh would take that for the owner's own and end the tests
            done = subprocess.run([sys.executable, "-B", "-c", AS_MAIN, str(release / "scripts" / script), *args], env=before | outside, stdin=subprocess.DEVNULL,
                                  capture_output=True, text=True, timeout=300)
            check(done.returncode == code, f"{script} {args}: {done.returncode} {done.stdout[-600:]} {done.stderr[-600:]}")
            return done.stdout
        tidy(container)                         # what a killed run left
        try:
            subprocess.run(["docker", "network", "create", "--internal", NETWORK], check=True, capture_output=True)
            subprocess.run(["docker", "network", "connect", "--alias", "db", NETWORK, container], check=True, capture_output=True)
            os.environ.update(outside)
            life(command, release, state)
            beside_the_maintenance(release, container)
        finally:
            os.environ.clear()
            os.environ.update(before)
            os.chdir(REPO)
            tidy(container)


def beside_the_maintenance(release, container):
    """A request of the app during the nightly check of the journal: it asks for no other session, and the one of the service does not count.
    The session of this test suite stays open meanwhile, so the counts are compared with those before."""
    tool = runpy.run_path(str(release / "scripts/rehearse-release-migration.py"), run_name="api_life")
    ask = tool["reader"](container, "postgres")
    before = [int(ask(tool[name])) for name in ("SESSIONS", "SCRUB_SESSIONS")]
    with subprocess.Popen(["docker", "exec", "-i", container, "psql", "-XqAt", "-U", "personal_observer", "-d", "dincharya_personal_candidate"],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as request:
        request.stdin.write("SELECT 1;\n")
        request.stdin.flush()
        check(request.stdout.readline() == "1\n", "no session of the service")
        during = [int(ask(tool[name])) for name in ("SESSIONS", "SCRUB_SESSIONS")]
        request.stdin.close()
    check(during == [before[0] + 1, before[1]], f"sessions before {before}, during a request {during}")


def life(command, release, state):
    path = list(sys.path)
    token = command("personal-api.py", "setup").strip().splitlines()[-1]
    check(answer() is None, "setup already started it")
    command("personal-api.py", "start")
    check((answer(), answer(token)) == (401, 200), "it does not answer after start")
    check((state / "api/enabled").exists() and "starts with it" in command("personal-api.py", "status"), "not remembered")

    operate = runpy.run_path(str(release / "scripts/personal-operate.py"), run_name="api_life")
    upgrade = runpy.run_path(str(release / "scripts/upgrade-session.py"), run_name="api_life")
    session = type("Session", (), dict(plan={}, t={}))()
    try:
        upgrade["Session"].source_checks(session)
        check(False, "an upgrade would begin while the service uses the database")
    except Exception as exc:
        check("Stop it first" in str(exc), f"{type(exc).__name__}: {exc}")

    command("personal-operate.py", "disable")
    check(answer() is None and (state / "api/enabled").exists(), "disable must stop it, and remember it for enable")
    try:
        upgrade["Session"].source_checks(session)
    except Exception as exc:                    # the next check needs a real session
        check("Stop it first" not in str(exc), "an upgrade is refused although the service is off")

    def background():
        """What `enable` lets Windows start, up to the runtime. Gives the seconds until the bot and until the service."""
        it = operate["Installation"]()
        it.lock, it.online, began, times = operate["take_lock"](5), lambda: True, time.monotonic(), []
        check(it.lock is not None, "the lock is not free")

        def launch():
            times.append(time.monotonic() - began)
            it.child = subprocess.Popen(["sleep", "3600"], stdin=subprocess.DEVNULL)
            until(lambda: answer(token) == 200)
            times.append(time.monotonic() - began)
            it.asked = True                     # as a signal
            it.child.terminate()
            return it.child
        it.launch = launch
        try:
            operate["operate"](it)
        except operate["Halt"]:
            pass
        it.lock.close()
        check(len(times) == 2, "the runtime was not started")
        return times
    bot, app = background()
    check(bot < app, f"the bot waited for the service: {bot:.1f} s, {app:.1f} s")
    print(f"      the bot after {bot:.1f} s, the service after {app:.1f} s", flush=True)

    it, seen = operate["Installation"](), []

    def plan(*_):
        seen.append(answer())
        raise operate["Halt"]("far enough")
    operate["renew"].__globals__["renewal_plan"] = plan
    try:
        operate["renew"](it, lambda: "")
    except operate["Halt"] as exc:
        check(str(exc) == "far enough", f"renew: {exc}")
    check(seen == [None], "a renewal began while the service used the database")
    background()                                # as after the renewal
    check(answer(token) == 200, "not back after the renewal")
    command("personal-api.py", "stop")
    check(answer() is None and not (state / "api/enabled").exists(), "stop")
    command("personal-api.py", "start", "--auto")
    check(answer() is None, "switched off by the owner, but it started with the bot")
    with socket.socket() as line:
        check(line.connect_ex(("127.0.0.1", PORT)) != 0, "the port is still open")
    sys.path[:] = path
