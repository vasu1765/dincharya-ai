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
    def __init__(self, keep_on_failure=False, base_dir=None, live=None):
        self.live = live
        self.keep, self.failed = keep_on_failure, False
        self.run_dir = Path(tempfile.mkdtemp(prefix="l2test-", dir=base_dir)).resolve()
        os.chmod(self.run_dir, 0o700)
        self.pg = pgmod.Postgres()
        self.api = self.relay = self.stage = None
        self.proc = None
        self.shared = {}
        self.runs = 0
        self._closed = False
        self._old = {s: signal.getsignal(s) for s in (signal.SIGINT, signal.SIGTERM)}
        for s in self._old:
            signal.signal(s, lambda *_: (self.close(), sys.exit(130)))

    def up(self, api=None):
        self.pg.start()
        self.pg.migrate()
        self.stage = stg.Stage(self.run_dir / "stage")
        self.start_at = stg.provision(self.pg, self.stage)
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
        time.sleep(max(0, self.start_at - time.time() + 0.5))
        return self

    # -- the real worker --------------------------------------------------------------------------------------
    def worker_env(self):
        env = {"PATH": os.environ.get("PATH", ""), "HOME": str(self.run_dir), "PYTHONPATH": str(REPO),
               "PYTHONDONTWRITEBYTECODE": "1", "TZ": "UTC",
               "DINCHARYA_TELEGRAM_CA_FILE": str(self.ca),
               "DINCHARYA_RELAY_URL": self.relay.url, "DINCHARYA_RELAY_ECHO": f"127.0.0.1:{self.echo_port}"}
        if self.api.base:
            env["DINCHARYA_TELEGRAM_API_BASE"] = self.api.base
        env["DINCHARYA_ASTRO_SITE"] = str(Path(sys.executable).parents[1] / "lib" /
                                          f"python{sys.version_info.major}.{sys.version_info.minor}" / "site-packages")
        env.update(self.pg.env())
        return env

    def start_worker(self):
        self.runs += 1
        out = open(self.run_dir / f"worker{self.runs}.log", "wb")
        self.proc = subprocess.Popen(
            [sys.executable, "-B", "-m", "dincharya.daily_live", "--authorized-root", str(self.stage.root),
             "--revision", stg.REVISION, "--host", stg.HOST, "--custody-root", str(self.stage.custody),
             "--custody-sha256", self.stage.launch_sha],
            env=self.worker_env(), cwd=REPO, stdout=out, stderr=subprocess.STDOUT)
        return self.proc

    def worker_log(self, n=None, tail=4000):
        path = self.run_dir / f"worker{n or self.runs}.log"
        return path.read_text(errors="replace")[-tail:] if path.exists() else ""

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
        """The worker has verified its identity (getMe) and is polling."""
        mark = 0
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                raise RuntimeError("worker exited early (%s): %s" % (self.proc.returncode, self.worker_log(tail=1500)))
            if self.api.last_poll >= self._t0:
                return
            time.sleep(0.2)
        raise RuntimeError("worker never polled: " + self.worker_log(tail=1500))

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
            self.pg.remove()
            if self.failed and self.keep:
                print("kept run directory:", self.run_dir, flush=True)
            else:
                shutil.rmtree(self.run_dir, ignore_errors=True)
            for s, h in self._old.items():
                signal.signal(s, h)
