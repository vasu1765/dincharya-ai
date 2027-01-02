"""The front door of the disposable service for the phone (api_backend.py): one port for the app and for the commands of the tests.

Everything except POST /control goes to the service behind it as it came, and its answer goes back as it came. While the service is away the
connection just ends, and the commands still arrive. It can lose the answer about a change after the service has taken it."""
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hmac
import json
import queue
import threading
import time

KEPT = ("Authorization", "Content-Type", "Accept")
LIMIT = 64 * 1024


class Front:
    """`loses`: the kind of the next action whose answer is lost; `lost`: it happened, and no answer about actions comes back."""

    def __init__(self, port, behind, token):
        self.token, self.behind, self.loses, self.lost, self.commands = token, behind, None, None, queue.Queue()
        front = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            timeout = 130

            def log_message(self, *_):
                pass

            def do_GET(self):
                front.handle(self, None)

            def do_POST(self):
                size = int(self.headers.get("Content-Length") or 0)
                if size > LIMIT:
                    return front.end(self)
                front.handle(self, self.rfile.read(size))
        self.server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.server.daemon_threads = True
        self.server.handle_error = lambda *_: None                       # a phone that went away
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def handle(self, request, body):
        if request.path == "/control":
            return self.control(request, body or b"")
        try:
            line = HTTPConnection("127.0.0.1", self.behind, timeout=60)
            line.request(request.command, request.path, body, {name: request.headers[name] for name in KEPT if name in request.headers})
            answer = line.getresponse()
            data = answer.read()
            line.close()
        except ConnectionRefusedError:
            return self.reply(request, 502, b"", [])                     # as tailscale serve says it
        except (OSError, HTTPException):
            return self.end(request)
        if self.loses and request.command == "POST" and request.path == "/v1/actions" and json.loads(body).get("kind") == self.loses:
            self.loses, self.lost = None, self.loses
        if self.lost and request.path.startswith("/v1/actions"):
            return self.end(request)
        self.reply(request, answer.status, data, [(name, value) for name, value in answer.getheaders()
                                                 if name.lower() not in ("content-length", "connection", "date", "server", "transfer-encoding")])

    def control(self, request, body):
        if request.command != "POST" or not hmac.compare_digest((request.headers.get("Authorization") or "").encode(), b"Bearer " + self.token.encode()):
            return self.end(request)
        back = queue.Queue()
        self.commands.put((body.decode().strip(), back))
        try:
            answer = back.get(timeout=120)
        except queue.Empty:
            return self.end(request)
        self.reply(request, 200, answer.encode(), [("Content-Type", "text/plain; charset=utf-8")])

    @staticmethod
    def reply(request, status, data, headers):
        request.send_response(status)
        for name, value in headers:
            request.send_header(name, value)
        request.send_header("Content-Length", str(len(data)))
        request.end_headers()
        request.wfile.write(data)

    @staticmethod
    def end(request):
        request.close_connection = True
        request.connection.shutdown(2)

    def serve(self, obey, seconds):
        """Commands one after another in this thread, which owns the database connection, until `stop`, a signal or the time limit."""
        until = time.monotonic() + seconds
        while (left := until - time.monotonic()) > 0:
            try:
                command, back = self.commands.get(timeout=min(left, 1))
            except queue.Empty:
                continue
            back.put(obey(command))
            if command == "stop":
                time.sleep(0.5)                                          # its answer goes out first
                return

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def ask_front(port, token, command, timeout=120):
    line = HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        line.request("POST", "/control", command.encode(), {"Authorization": "Bearer " + token})
        return line.getresponse().read().decode().strip()
    finally:
        line.close()
