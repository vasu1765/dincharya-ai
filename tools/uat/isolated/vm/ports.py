"""Bridge the VM guest control channels to the host-side Telegram executor."""

from ..telegram import agent_client, e2e, l2r_protocol, logic, userclient
from ..telegram.config import BOT_USERNAME
from ..telegram.credentials import Pins
from .. import lunar_fixture
from . import Refused, require
from .channel import GuestPort


class ClientPort(userclient.UserClientAdapter):
    def __init__(self, call, pins):
        self.call, self.pins = call, pins
        self.identity = None

    def connect(self, timeout):
        self.identity = self.call("client", "identity", {}, timeout)
        if self.identity != {"bot_id": self.pins.bot_id, "user_id": self.pins.user_id,
                             "bot_username": self.pins.bot_username}:
            raise userclient.DriverRefused("client identity differs from the exact run")

    def me(self, timeout):
        return userclient.Account(self.identity["user_id"], False)

    def resolve_bot(self, username, timeout):
        if self.identity["bot_username"] != username:
            raise userclient.DriverRefused("wrong bot selection")
        return userclient.Account(self.identity["bot_id"], True, username)

    def send_text(self, text, timeout):
        sent = self.call("client", "send", {"text": text}, timeout)
        return sent["message_id"], sent["date"]

    def click(self, message_id, data, timeout):
        result = self.call("client", "press", {"message_id": message_id, "data": data}, timeout)
        if result["platform_refused"]:
            raise userclient.PlatformRefused
        return result["answer"]

    def fetch(self, min_id, limit, timeout):
        result = self.call("client", "fetch", {"min_id": min_id, "limit": limit}, timeout)
        if len(result["rows"]) > limit or any(row is None or row["id"] <= min_id for row in result["rows"]):
            raise userclient.DriverRefused("fetch result differs from its bounds")
        return [agent_client.fact_to_row(row) for row in result["rows"]]

    def fetch_ids(self, ids, timeout):
        ids = list(ids)
        result = self.call("client", "fetch", {"ids": ids, "limit": len(ids)}, timeout)
        rows = result["rows"]
        if len(rows) != len(ids) or any(row is not None and row["id"] != i for i, row in zip(ids, rows)):
            raise userclient.DriverRefused("id fetch result differs from its request")
        return [agent_client.fact_to_row(row) for row in rows]

    def disconnect(self):
        self.identity = None
        # The outer orchestrator owns guest/session shutdown and verifies exit.


class VmPorts(e2e.Ports):
    strict_journal = True

    def __init__(self, guest, admission, *, stack, faults, clocks, deadline, deny, stop_file, sleep):
        require(type(guest) is GuestPort, "executor requires the validated guest channel")
        self.guest, self.admission = guest, admission
        self.clock, self.deadline = clocks.monotonic, deadline
        record = admission.binding
        ids = record["identities"]
        self.pins = Pins(BOT_USERNAME, ids["bot_id"], ids["test_user_id"])
        bounds = e2e.RUN_BOUNDS
        driver = userclient.Driver(
            ClientPort(self.call, self.pins), self.pins, deny, stop_file=stop_file, run_deadline=deadline,
            retrieval=logic.RetrievalPlan(**bounds["retrieval"]), await_plan=userclient.AwaitPlan(**bounds["await"]),
            quiet_s=bounds["quiet_s"], reply_window_s=bounds["reply_window_s"], run_messages=bounds["messages"],
            run_callbacks=bounds["callbacks"], rpc_timeout_s=bounds["rpc_timeout_s"],
            clock=lambda: clocks.sample().utc, monotonic=self.clock, sleep=sleep,
        )
        super().__init__(stack, driver, self, faults, facts=self.status)

    def call(self, role, command, args, timeout):
        try:
            return self.guest.call(role, command, args, min(self.deadline, self.clock() + timeout))
        except l2r_protocol.GuestOutcome as exc:
            if exc.code in {"timeout", "uncertain"}:
                raise userclient.UncertainOutcome("guest operation outcome is indeterminate") from None
            raise userclient.DriverRefused("guest refused the operation") from None
        except Refused:
            raise userclient.DriverRefused("guest channel could not be verified") from None

    def snapshot(self):
        result = self.call("app", "snapshot-sql", {"statement": "snapshot"}, e2e.RUN_BOUNDS["rpc_timeout_s"])
        if result["statement"] != "snapshot":
            raise userclient.DriverRefused("snapshot statement differs from the request")
        return result["value"]

    def status(self):
        result = self.call("app", "status", {}, e2e.RUN_BOUNDS["rpc_timeout_s"])
        return {key: result[key] for key in ("app", "worker", "cursor", "updates", "sent")}

    def execute(self, manifest, repo, *, clocks, sleep):
        record = self.admission.binding
        expected = lunar_fixture.expected_inputs(repo)
        binding = {key: record[key] for key in ("candidate", "manifest_sha256", "run")}
        binding["approval_digest"] = self.admission.selector
        executor = e2e.Executor(manifest, self, self.pins, tag="L2" + self.admission.nonce[:6],
                                clock=lambda: clocks.sample().utc, monotonic=self.clock, sleep=sleep,
                                deadline=self.deadline, binding=binding,
                                expected_dates=expected["expected_first_dates"])
        return executor.run(record["run"])
