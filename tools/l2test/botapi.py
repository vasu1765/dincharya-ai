"""A local HTTPS Bot API endpoint with a scripted synthetic user. Records every request; supports fault injection."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
import time

METHODS = ("getMe", "getUpdates", "sendMessage", "editMessageText", "answerCallbackQuery")


class BotApi:
    def __init__(self, ssl_ctx, token, bot_id, username):
        self.token, self.bot_id, self.username = token, bot_id, username
        self.cond = threading.Condition()
        self.updates, self.next_update, self.next_message = [], 1000, 5000
        self.ahead = 0          # seconds by which Telegram's clock is ahead of the laptop's
        self.messages = {}          # bot-sent messages by id (latest text/markup)
        self.log = []               # every request: dict(seq, t, method, body, outcome)
        self.faults = []            # one-shot fault rules, see add_fault
        self.on_kill = None         # callable(): SIGKILL the worker (set by the runner)
        self.stopping = False
        self.last_poll = 0.0
        self.conns = set()
        self.delay_seconds = 0
        self.refusing, self.refusals = {}, []       # method or "*" -> HTTP status, until it is taken out; when it refused
        self.last_getme = 0.0
        api = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            def setup(self):
                super().setup()
                api.conns.add(self.request)
            def finish(self):
                api.conns.discard(self.request)
                super().finish()
            def log_message(self, *args):
                pass
            def do_POST(self):
                size = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(size) or b"{}")
                parts = self.path.strip("/").split("/")
                if len(parts) != 2 or parts[0] != "bot" + api.token or parts[1] not in METHODS:
                    return self.reply(404, {"ok": False, "error_code": 404, "description": "Not Found"})
                code = api.refusing.get(parts[1]) or api.refusing.get("*")
                if code:
                    api.refusals.append((time.monotonic(), parts[1]))
                    return self.reply(code, {"ok": False, "error_code": code, "description": "Refused"})
                action, payload = api.handle(parts[1], body)
                if action == "drop":
                    self.close_connection = True
                    self.connection.shutdown(2)
                    return
                self.reply(429 if action == "refuse" else 200, payload)
            def reply(self, status, payload):
                data = json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self._handler, self._ctx = Handler, ssl_ctx
        self.port = 0
        self._serve()
        self.base = f"https://localhost:{self.port}"

    def _serve(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", self.port), self._handler)
        self.server.daemon_threads = True
        self.server.handle_error = lambda *a: None   # dropped connections are deliberate faults
        self.server.socket = self._ctx.wrap_socket(self.server.socket, server_side=True)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def outage(self):
        """Disconnect: the listening socket is closed, so connections are refused until resume()."""
        self.server.shutdown()
        self.server.server_close()
        for conn in list(self.conns):   # established keep-alive connections are cut as well
            try:
                conn.shutdown(2)
            except OSError:
                pass

    def resume(self):
        """Reconnect on the same port."""
        self._serve()

    def close(self):
        with self.cond:
            self.stopping = True
            self.cond.notify_all()
        self.server.shutdown()
        self.server.server_close()

    # -- request handling -------------------------------------------------------------------------------
    def record(self, method, body, outcome, result=None):
        with self.cond:
            entry = dict(seq=len(self.log), t=time.time(), method=method, body=body, outcome=outcome, result=result)
            self.log.append(entry)
            self.cond.notify_all()
            return entry

    def handle(self, method, body):
        if method == "getMe":
            self.last_getme = time.time()
            return None, {"ok": True, "result": {"id": self.bot_id, "is_bot": True, "username": self.username,
                                                 "first_name": "L2 Test"}}
        if method == "getUpdates":
            self.last_poll = time.time()
            return None, self.get_updates(body)
        fault = self.take_fault(method, body)
        if fault == "drop":          # unknown outcome: never answered, never delivered
            self.record(method, body, "dropped-undelivered")
            return "drop", None
        if fault == "refuse":        # certainly not taken
            self.record(method, body, "refused")
            return "refuse", {"ok": False, "error_code": 429, "description": "Too Many Requests"}
        if fault in ("deliver-drop", "deliver-kill"):   # delivered to the user, but the worker never sees the answer
            self.deliver(method, body)
            self.record(method, body, fault)
            if fault == "deliver-kill" and self.on_kill:
                self.on_kill()
            return "drop", None
        if fault == "delay":         # a slow Bot API: the answer is late, but it is delivered and answered
            time.sleep(self.delay_seconds)
        result = self.deliver(method, body)
        self.record(method, body, "ok" if fault != "delay" else "delayed", result)
        return None, {"ok": True, "result": result}

    def deliver(self, method, body):
        with self.cond:
            if method == "answerCallbackQuery":
                return True
            if method == "sendMessage":
                self.next_message += 1
                message = dict(message_id=self.next_message, date=int(time.time()),
                               **{"from": {"id": self.bot_id, "is_bot": True, "username": self.username}},
                               chat={"id": body["chat_id"], "type": "private"}, text=body["text"])
                if "reply_markup" in body:
                    message["reply_markup"] = body["reply_markup"]
            else:
                message = self.messages[body["message_id"]]
                message["text"] = body["text"]
                if "reply_markup" in body:
                    message["reply_markup"] = body["reply_markup"]
                else:
                    message.pop("reply_markup", None)
            self.messages[message["message_id"]] = message
            return json.loads(json.dumps(message))

    def get_updates(self, body):
        offset, wait = body.get("offset", 0), min(float(body.get("timeout", 0)), 5)
        deadline = time.monotonic() + wait
        with self.cond:
            self.updates = [u for u in self.updates if u["update_id"] >= offset]
            while not self.updates and not self.stopping and time.monotonic() < deadline:
                self.cond.wait(max(0.01, deadline - time.monotonic()))
            batch = self.updates[:body.get("limit", 100)]
        return {"ok": True, "result": json.loads(json.dumps(batch))}

    # -- fault injection ----------------------------------------------------------------------------------
    def add_fault(self, mode, method="sendMessage", contains="", seconds=0):
        """One-shot: the next `method` whose text contains `contains` is handled per `mode`
        (drop | refuse | deliver-drop | deliver-kill | delay, which answers normally after `seconds`)."""
        with self.cond:
            self.faults.append(dict(mode=mode, method=method, contains=contains, seconds=seconds))

    def take_fault(self, method, body):
        with self.cond:
            for fault in self.faults:
                if fault["method"] == method and fault["contains"] in body.get("text", ""):
                    self.faults.remove(fault)
                    self.delay_seconds = fault["seconds"]
                    return fault["mode"]
        return None

    # -- the scripted synthetic user ------------------------------------------------------------------------
    def user_send(self, text, user=900000000101, chat=None):
        with self.cond:
            self.next_update += 1
            self.next_message += 1
            update = dict(update_id=self.next_update, message=dict(
                message_id=self.next_message, date=int(time.time() + self.ahead), text=text,
                **{"from": {"id": user, "is_bot": False, "first_name": "Tester"}},
                chat={"id": chat or user, "type": "private"}))
            self.updates.append(update)
            self.cond.notify_all()
            return update["update_id"]

    def user_press(self, message_id, data, user=900000000101):
        with self.cond:
            self.next_update += 1
            self.updates.append(dict(update_id=self.next_update, callback_query=dict(
                id=f"cb{len(self.log)}-{self.next_update}", data=data, message=json.loads(json.dumps(self.messages[message_id])),
                **{"from": {"id": user, "is_bot": False, "first_name": "Tester"}})))
            self.cond.notify_all()

    def worker_ready(self, since):
        """Both requests below were received from the worker itself after `since`."""
        return self.last_getme >= since and self.last_poll >= since

    def mark(self):
        with self.cond:
            return len(self.log)

    def since(self, mark, methods=("sendMessage", "editMessageText", "answerCallbackQuery")):
        with self.cond:
            return [e for e in self.log[mark:] if e["method"] in methods]

    def wait_for(self, mark, predicate, timeout):
        """Block until a logged entry after `mark` satisfies predicate; returns it or None."""
        deadline = time.monotonic() + timeout
        with self.cond:
            while True:
                for e in self.log[mark:]:
                    if predicate(e):
                        return e
                if time.monotonic() >= deadline:
                    return None
                self.cond.wait(min(0.5, max(0.01, deadline - time.monotonic())))

    def sent_texts(self, mark=0):
        return [e["body"]["text"] for e in self.since(mark, ("sendMessage",)) if e["outcome"] != "dropped-undelivered"]
