"""One disposable environment: PostgreSQL container, staged root, local Bot API, relay stand-in and the real worker."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

from . import pg as pgmod, stage as stg
from .botapi import BotApi

REPO = pgmod.REPO


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# The real entry point (dincharya.daily_live.main) run unchanged. The product reduces every startup or loop failure to
# "Daily release stopped: <class>" with the cause suppressed; the launcher only adds a CAUSE line from the exception that
# main() chained, so acceptance can assert the specific reason instead of the generic text.
LAUNCHER = """
import os, sys
from dincharya import daily_live
from dincharya import attended_operator, personal_history
daily_live.TEST_ENVIRON = {k: v for k, v in os.environ.items() if k.startswith("DINCHARYA_")}
attended_operator.TEST_ENVIRON = personal_history.TEST_ENVIRON = daily_live.TEST_ENVIRON
for name in [k for k in os.environ if k.startswith("DINCHARYA_PG_")]:
    del os.environ[name]   # explicit only: provision() refuses ambient PostgreSQL settings
try:
    daily_live.main(sys.argv[1:])
except SystemExit as exit_:
    cause = exit_.__context__
    if cause is not None:
        print("CAUSE " + type(cause).__module__ + "." + type(cause).__name__ + ": " + str(cause)[:300], flush=True)
    raise
"""


class Relay:
    """Stand-in for the n8n webhook: echoes the signed body back to the worker's listener and accepts it."""

    def __init__(self, echo_port):
        echo = f"http://127.0.0.1:{echo_port}/lunar"

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass
            def do_POST(self):
                body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
                request = urllib.request.Request(echo, data=body, headers={
                    "Content-Type": "application/json", "x-dincharya-signature": self.headers.get("x-dincharya-signature", "")})
                try:
                    code = urllib.request.urlopen(request, timeout=3).status
                except Exception:
                    code = 500
                data = b'{"status":"accepted"}'
                self.send_response(200 if code == 200 else 500)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.server = ThreadingHTTPServer(("127.0.0.1", free_port()), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/webhook/m2g-lunar"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class Env:
    def __init__(self, keep_on_failure=False, base_dir=None, live=None, lunar=(), pg=None, source=None,
                 prefix="l2test-", learning=False, m4=False, m5=False, m6=False, m7=False, m8=False, m9=False, m10=False, r1=False, m11=False, m12=False):
        self.live, self.lunar = live, tuple(lunar)
        self.keep, self.failed = keep_on_failure, False
        self.run_dir = Path(tempfile.mkdtemp(prefix=prefix, dir=base_dir)).resolve()
        os.chmod(self.run_dir, 0o700)
        self.pg = pg or pgmod.Postgres(learning=learning, m4=m4, m5=m5, m6=m6, m7=m7, m8=m8, m9=m9, m10=m10, r1=r1, m11=m11, m12=m12)
        self.source = Path(source or REPO)   # the checkout the worker runs from (the repository by default)
        self.api = self.relay = self.stage = None
        self.proc = None
        self.shared = {}
        self.runs = 0
        self.release = (stg.REVISION, stg.HOST)
        self._closed = False
        self.cleanup_error = None
        self._old = {s: signal.getsignal(s) for s in (signal.SIGINT, signal.SIGTERM)}
        for s in self._old:
            signal.signal(s, lambda *_: (self.close(), sys.exit(130)))

    def up(self, api=None):
        self.pg.start()
        self.pg.migrate()
        self.stage = stg.Stage(self.run_dir / "stage")
        self.start_at = stg.provision(self.pg, self.stage)
        if self.lunar:
            self.lunar_pins = stg.publish_lunar(self.pg, self.stage, self.lunar)
        if self.live:   # the stage token is replaced by the owner's dedicated test bot token
            self.stage.token = self.live["token"]
            (self.stage.root / "bot.key").write_text(self.live["token"])
            self.ca, self.api = self.live["ca"], api
        else:
            certs = stg.private_dir(self.run_dir / "certs")
            ctx, self.ca = stg.make_certs(certs)
            self.api = BotApi(ctx, self.stage.token, stg.BOT, stg.BOT_USERNAME)
        self.api.on_kill = self.kill_worker
        self.echo_port = free_port()
        self.relay = Relay(self.echo_port)
        self.admin = self.pg.connect()
        while time.time() < self.start_at + 2:     # re-read: a WSL time sync can step the wall clock back
            time.sleep(0.2)
        return self

    # -- the real worker --------------------------------------------------------------------------------------
    def worker_env(self):
        env = {"PATH": os.environ.get("PATH", ""), "HOME": str(self.run_dir), "PYTHONPATH": str(self.source),
               "PYTHONDONTWRITEBYTECODE": "1", "TZ": "UTC",
               "DINCHARYA_TELEGRAM_CA_FILE": str(self.ca),
               "DINCHARYA_RELAY_URL": self.relay.url, "DINCHARYA_RELAY_ECHO": f"127.0.0.1:{self.echo_port}"}
        if self.api.base:
            env["DINCHARYA_TELEGRAM_API_BASE"] = self.api.base
        env["DINCHARYA_ASTRO_SITE"] = str(Path(sys.executable).parents[1] / "lib" /
                                          f"python{sys.version_info.major}.{sys.version_info.minor}" / "site-packages")
        env.update(self.pg.env())
        return env

    def spawn_worker(self, log_name):
        """One more real worker process with the exact production arguments, logging to `log_name` in the run dir."""
        with open(self.run_dir / log_name, "wb") as out:
            return subprocess.Popen(
                [sys.executable, "-B", "-c", LAUNCHER, "--authorized-root", str(self.stage.root),
                 "--revision", self.release[0], "--host", self.release[1], "--custody-root", str(self.stage.custody),
                 "--custody-sha256", self.stage.launch_sha],
                env=self.worker_env(), cwd=self.source, stdout=out, stderr=subprocess.STDOUT)

    def start_worker(self):
        self.runs += 1
        self.proc = self.spawn_worker(f"worker{self.runs}.log")
        return self.proc

    def worker_log(self, n=None, tail=4000):
        path = self.run_dir / f"worker{n or self.runs}.log"
        return path.read_text(errors="replace")[-tail:] if path.exists() else ""

    def worker_cause(self, n=None):
        """The chained exception of the worker's last stop, e.g. 'dincharya.authority_journal.InvalidTransition: ...'."""
        lines = [l for l in self.worker_log(n, 20000).splitlines() if l.startswith("CAUSE ")]
        return lines[-1][6:] if lines else None

    def kill_worker(self):
        if self.proc and self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait(10)

    def stop_worker(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(15)
            except subprocess.TimeoutExpired:
                self.proc.kill()

    def wait_ready(self, timeout=40):
        """Readiness is real worker communication: the worker has identified itself (getMe) and polled (getUpdates) on
        the Bot API after this start. Never a timestamp that exists before the worker did anything."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                raise RuntimeError("worker exited early (%s): %s" % (self.proc.returncode, self.worker_log(tail=1500)))
            if self.api.worker_ready(self._t0):
                return
            time.sleep(0.2)
        raise RuntimeError("worker never confirmed communication: " + self.worker_log(tail=1500))

    def restart(self, kill=True):
        if kill:
            self.kill_worker()
        else:
            self.stop_worker()
        self._t0 = time.time()
        self.start_worker()
        self.wait_ready()

    def boot(self):
        self._t0 = time.time()
        self.start_worker()
        self.wait_ready()

    # -- independent reads ----------------------------------------------------------------------------------
    def q(self, sql, args=None):
        return self.admin.execute(sql, args).fetchall()

    def snapshot(self):
        out = {}
        for table in ("proposal", "occurrence", "slot", "ui_call", "live_release", "cutover_progress"):
            try:
                out[table] = [list(map(str, r)) for r in self.q(f"SELECT * FROM beta.{table} ORDER BY 1")]
            except Exception as exc:
                out[table] = repr(exc)
        return out

    def diagnostics(self):
        d = stg.private_dir(self.run_dir / "diagnostics")
        (d / "bot_api_traffic.json").write_text(json.dumps(self.api.log if self.api else [], indent=1, default=str))
        (d / "tables.json").write_text(json.dumps(self.snapshot(), indent=1, default=str))
        (d / "worker_tail.txt").write_text("\n".join(f"--- run {n}\n" + self.worker_log(n, 3000) for n in range(1, self.runs + 1)))
        (d / "postgres_tail.txt").write_text(self.pg.logs_tail())

    def close(self):
        if self._closed:
            return
        self._closed = True
        try:
            if self.failed:
                try:
                    self.diagnostics()
                except Exception:
                    pass
            self.stop_worker()
        finally:
            for part in (self.api, self.relay):
                try:
                    part and part.close()
                except Exception:
                    pass
            try:
                self.admin.close()
            except Exception:
                pass
            try:
                self.pg.remove()
            except pgmod.CleanupError as exc:
                self.cleanup_error = str(exc)
                self.failed = True
                print("CLEANUP FAILED:", exc, flush=True)
            if self.failed and self.keep:
                print("kept run directory:", self.run_dir, flush=True)
            else:
                shutil.rmtree(self.run_dir, ignore_errors=True)
            for s, h in self._old.items():
                signal.signal(s, h)
