#!/usr/bin/env python3
"""The app's service beside the bot: read only, on 127.0.0.1 of this laptop. Owner-run; docs/engineering/m11/API.md section 4.

  setup   once, and again after a restore or a release with other packages: build the local image (it downloads the pinned free
          packages), give the database login a random key, and make the first token. The database must be running.
  start   start the service now and with the bot from now on.
  stop    stop it and leave it off.
  status  read only: what runs and what is missing.
  token   a new token for the phone, shown once. The former one stops working at once.
  pair    pair https://NAME.ts.net: connects the phone. It asks the service at that address, makes a new token and shows both as a picture for
          the phone's camera. Afterwards `pair` alone is enough. The former token stops working only if the address answers.
  dev     for tests: dev CONTAINER [PORT] runs the same image on port 8788 against that disposable test database, with its own token and a
          release name that begins with `test-`. It prints one JSON line and removes everything on Ctrl+C.

personal-operate.py calls `start --auto` after the database is up, and `stop --auto` on disable and renew; both keep the owner's choice.
The bot needs nothing from here."""
from contextlib import contextmanager
from hashlib import sha256
import http.client
import json
import os
from pathlib import Path
import runpy
import re
import secrets
import signal
import subprocess
import sys
import tempfile
import time
from urllib.parse import quote

REPO = Path(__file__).resolve().parents[1]
PROJECT, PORT = "dincharya-api", 8787
WHEEL = "certifi-2025.10.5-py3-none-any.whl"
NETWORK = "dincharya-personal_private"
RECIPE = """FROM dincharya-api-base:latest
COPY api-requirements.txt /opt/api-requirements.txt
RUN python -m pip install --no-cache-dir --no-deps --only-binary :all: --require-hashes -r /opt/api-requirements.txt && python -m pip check
"""
TEST_DATABASES = ("dincharya-l2test-", "dincharya-l3test-", "dincharya-m11")


class Problem(Exception):
    """Safe to show: never a key or database output."""


def docker(*command, what, seconds=60, quiet=False, **options):
    """Its output. `what` names the step for the message; Docker's own last line follows unless `quiet`, for the step with the key."""
    try:
        return subprocess.run(["docker", *command], check=True, capture_output=True, text=True, timeout=seconds, **options).stdout.strip()
    except (OSError, subprocess.SubprocessError) as exc:
        said = "" if quiet else (getattr(exc, "stderr", None) or "")
        said = (said.decode(errors="replace") if isinstance(said, bytes) else said).strip().splitlines()
        raise Problem(f"{what} failed ({said[-1].strip() if said else type(exc).__name__})") from None


def private(path, text):
    draft = path.with_name(path.name + ".tmp")
    with open(os.open(draft, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as out:
        out.write(text)
    os.replace(draft, path)


def base(repo):
    return runpy.run_path(str(repo / "dincharya/attended_runtime.py"), run_name="personal_api")["APP"]


def image(repo):
    """The name says what is in it, so a release with other packages asks for `setup` and never runs with the old ones."""
    content = (base(repo) + RECIPE).encode() + (repo / "ops/api-requirements.txt").read_bytes()
    return f"dincharya-api:{sha256(content).hexdigest()[:12]}"


def built(repo):
    return bool(docker("image", "ls", "-q", image(repo), what="Looking for the image"))


def build(repo):
    """The name on the bot's image stays: without any name, removing the service's image could remove the bot's as well."""
    if not built(repo):
        docker("tag", base(repo), "dincharya-api-base:latest", what="Finding the image of the bot")
        docker("build", "-q", "-t", image(repo), "-f", "-", str(repo / "ops"), input=RECIPE,
               what="Building the image (it needs the internet once)", seconds=900)


def new_token(folder):
    token = secrets.token_urlsafe(32)
    private(folder / "token.sha256", sha256(token.encode()).hexdigest())
    return token


def database_key(container, folder):
    """A new random key for the read-only login, over the container's own socket."""
    key = secrets.token_hex(32)
    docker("exec", "-i", container, "psql", "-XqAt", "-v", "ON_ERROR_STOP=1", "-U", "postgres", "-d", "dincharya_personal_candidate",
           input=f"\\set key {key}\nSET log_statement='none'; SET log_min_error_statement='panic';\n"
                 "ALTER ROLE personal_observer LOGIN PASSWORD :'key';\n",
           quiet=True, what="Setting the key of the read-only login")
    private(folder / "db.key", key)


def up(repo, project, values, port):
    """Compose makes the container new whenever a value changed, for example after an upgrade."""
    if not built(repo):
        raise Problem("the image for this release is missing; run personal-api.py setup")
    for name in ("API_SOURCE", "API_STATE", "API_KERNEL", "API_WHEEL"):
        if not Path(values[name]).exists():     # Docker would make an empty folder of that name
            raise Problem(f"a needed file is missing ({name})")
    environment = dict(os.environ, **values, API_IMAGE=image(repo), API_PORT=str(port), API_USER=f"{os.getuid()}:{os.getgid()}")
    docker("compose", "-p", project, "-f", str(repo / "ops/api-compose.yaml"), "up", "-d", what="Starting the container", env=environment)
    until = time.monotonic() + 30
    while not answers(port):
        if time.monotonic() > until:
            raise Problem(f"the service does not answer on port {port}; see: docker logs {project}-api-1")
        time.sleep(0.5)


def down(project):
    """By its project name alone, so it needs neither the release nor its values."""
    if docker("ps", "-aq", "--filter", f"label=com.docker.compose.project={project}", what="Looking for the service"):
        docker("compose", "-p", project, "down", "-t", "5", what="Stopping the service")


def answers(port):
    """It is up when it refuses a request without a token."""
    line = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
    try:
        line.request("GET", "/v1/health")
        return line.getresponse().status == 401
    except (OSError, http.client.HTTPException):
        return False
    finally:
        line.close()


def reached(address):
    """Asked through Windows, where Tailscale runs, with its ordinary check of the certificate. Without a token the service says 401."""
    try:
        found = subprocess.run(["curl.exe", "-s", "-m", "15", "-o", "NUL", "-w", "%{http_code}", address + "/v1/health"], capture_output=True, text=True,
                               timeout=30, cwd="/mnt/c/Windows")
    except (OSError, subprocess.SubprocessError) as exc:
        raise Problem(f"Windows could not ask ({type(exc).__name__})") from None
    return found.stdout.strip() == "401"


def show(address, token, app="dincharya"):
    """The link opens only the app with this word; the lab app has its own."""
    link = f"{app}://connect?address={quote(address, safe='')}&token={token}"
    print("\n".join(runpy.run_path(str(REPO / "scripts/qr.py"))["lines"](link)))
    print("On the phone: open the camera, point it at the picture, tap the link, then Connect.\n"
          "The picture holds the token: no photo of it, and close this window afterwards.")


class Personal:
    """The installed release and its private folder."""

    def __init__(self):
        self.operate = runpy.run_path(str(REPO / "scripts/personal-operate.py"), run_name="personal_api")
        self.state = self.operate["STATE"]
        self.folder = self.state / "api"

    def installation(self):
        it = self.operate["Installation"]()
        if not (it.release / "ops/api-compose.yaml").exists():
            raise Problem("the installed release has no service for the app")
        return it

    def not_during_a_change(self):
        """Looks only: holding the operation lock here could keep the bot from starting."""
        lock = self.operate["take_lock"](0)
        if lock is None and (self.operate["read_json"]("operation-status.json") or {}).get("state", "stopped") == "stopped":
            raise Problem("an upgrade, renewal or another change of the bot is under way; try again afterwards")
        if lock:
            lock.close()

    def setup(self):
        self.not_during_a_change()
        it = self.installation()
        if not it.db_up():
            raise Problem("the database is not running; start the bot first")
        self.folder.mkdir(mode=0o700, exist_ok=True)
        print("Building the image. The first time takes a few minutes.")
        build(it.release)
        database_key(it.db, self.folder)
        print("Ready. Run start.")
        if not (self.folder / "token.sha256").exists():
            self.token()

    def start(self, auto=False):
        if auto and not (self.folder / "enabled").exists():
            return
        if not auto:                            # personal-operate.py holds the lock itself
            self.not_during_a_change()
        it = self.installation()
        if not all((self.folder / name).exists() for name in ("db.key", "token.sha256")):
            raise Problem("run personal-api.py setup first")
        if not auto:
            it.publish()
        source = next((line.partition("=")[2] for line in Path(it.config["env_file"]).read_text().splitlines()
                       if line.startswith("REVIEWED_SOURCE=")), "")
        up(it.release, PROJECT, dict(API_SOURCE=source, API_STATE=str(self.folder), API_KERNEL=str(it.root / "de440s.bsp"),
                                     API_WHEEL=str(it.root / WHEEL), API_NETWORK=NETWORK, API_RELEASE=it.config["revision"][:12]), PORT)
        if not auto:
            (self.folder / "enabled").touch(mode=0o600)
        print(f"The service for the app runs on 127.0.0.1:{PORT}.")

    def stop(self, auto=False):
        if not auto:
            (self.folder / "enabled").unlink(missing_ok=True)
        down(PROJECT)
        if not auto:
            print("The service for the app is off.")

    def token(self):
        if not self.folder.is_dir():
            raise Problem("run personal-api.py setup first")
        print("Token for the phone. It is not shown again:\n" + new_token(self.folder))

    def pair(self, address=None):
        """The address may be that of `tailscale serve`: https with an ordinary certificate, and nothing behind the name."""
        if not (self.folder / "token.sha256").exists():
            raise Problem("run personal-api.py setup first")
        kept = self.folder / "address"
        address = (address or (kept.read_text() if kept.exists() else "")).strip().rstrip("/")
        if not re.fullmatch(r"https://[a-z0-9-]+(\.[a-z0-9-]+)+(:[0-9]{2,5})?", address):
            raise Problem("give the address that `tailscale serve status` shows: pair https://NAME.ts.net")
        if not reached(address):
            raise Problem("the service does not answer at this address, so nothing was changed. Look at personal-api.py status and at "
                          "`tailscale serve status` in PowerShell")
        private(kept, address + "\n")
        show(address, new_token(self.folder))

    def status(self):
        def there(name):
            return (self.folder / name).exists()
        print("With the bot: " + ("starts with it." if there("enabled") else "off."))
        print("Setup: " + ("done." if there("db.key") and there("token.sha256") else "missing. Run setup."))
        running = docker("ps", "-q", "--filter", f"label=com.docker.compose.project={PROJECT}", what="Looking for the service")
        print("Service: " + ("not running." if not running else f"answers on 127.0.0.1:{PORT}." if answers(PORT) else "runs but does not answer."))
        if running:
            print("Database: " + docker("exec", running, "python", "-B", "-m", "dincharya.api.app", what="Asking for the database") + ".")
        elif there("service.log") and (last := (self.folder / "service.log").read_text().strip()):
            print("Last time with the bot: " + last.splitlines()[-1])
        if not built(self.installation().release):
            print("The image for the installed release is missing. Run setup.")


@contextmanager
def development(container, port=8788, repo=REPO, assets=None):
    """The same image, mounts and limits beside one disposable test database. Gives dict(url, token, release, container, folder)."""
    if not container.startswith(TEST_DATABASES):
        raise Problem("only a disposable test database: " + ", ".join(name + "..." for name in TEST_DATABASES))
    assets = Path(assets or os.environ.get("DINCHARYA_ASTRO_ASSETS", Path.home() / "dincharya-public-astro-assets"))
    project = f"dincharya-api-test-{port}"
    network, release = project + "-private", "test-" + secrets.token_hex(6)

    def clear():
        for step in (lambda: down(project), lambda: docker("network", "disconnect", "-f", network, container, what="x"),
                     lambda: docker("network", "rm", network, what="x")):
            try:
                step()
            except Problem:                     # not there, or the database is already gone
                pass
    clear()                                     # what a killed run left behind
    build(repo)
    with tempfile.TemporaryDirectory(prefix="dincharya-api-test-") as folder:
        folder = Path(folder)
        try:
            docker("network", "create", "--internal", network, what="Making the test network")
            docker("network", "connect", "--alias", "db", network, container, what="Joining the test database")
            database_key(container, folder)
            token = new_token(folder)
            up(repo, project, dict(API_SOURCE=str(repo), API_STATE=str(folder), API_KERNEL=str(assets / "de440s.bsp"),
                                   API_WHEEL=str(assets / "wheels" / WHEEL), API_NETWORK=network, API_RELEASE=release), port)
            yield dict(url=f"http://127.0.0.1:{port}", token=token, release=release, container=f"{project}-api-1", folder=str(folder))
        finally:
            clear()


def dev(container, port="8788"):
    def ended(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, ended)
    try:
        with development(container, int(port)) as service:
            print(json.dumps(service), flush=True)
            while docker("ps", "-q", "--filter", f"name=^{service['container']}$", what="Looking for the service"):
                time.sleep(2)
            raise Problem("the service ended by itself")
    except KeyboardInterrupt:
        pass


def main(argv):
    command, *rest = argv or [""]
    try:
        if command == "dev" and len(rest) in (1, 2) and rest[1:] == [x for x in rest[1:] if x.isdecimal()]:
            dev(*rest)
        elif command in ("start", "stop") and rest == ["--auto"]:
            getattr(Personal(), command)(auto=True)
        elif command == "pair" and len(rest) < 2:
            Personal().pair(*rest)
        elif command in ("setup", "start", "stop", "status", "token") and not rest:
            getattr(Personal(), command)()
        else:
            sys.exit("usage: personal-api.py setup | start | stop | status | token | pair [ADDRESS] | dev CONTAINER [PORT]")
    except Exception as exc:
        known = isinstance(exc, Problem) or type(exc).__name__ == "Halt"
        sys.exit(f"The service for the app, {command}: {exc if known else type(exc).__name__}.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
