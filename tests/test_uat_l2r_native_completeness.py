"""L2R-NATIVE-COMPLETE-03: static completeness of the native source (no execution of any native module's effects).

AST scans fail on any stub, `NotImplementedError`, marker or missing handler in a mandatory native path. Abstract Protocol
classes are the only exception and are named explicitly.
"""
import ast
import importlib
from pathlib import Path
import re
import unittest

from tools.uat.isolated.telegram import agent_client, l2r_protocol as proto, vm_native, vmhost
from tools.uat.isolated.vm import (ROLES, app_agent, fault_controller, guest_adapters, guest_native, plan, probe, provision,
                                   supervisor)
from tests.test_uat_l2r_vm import PINS

ROOT = Path(__file__).resolve().parents[1]
NATIVE = {"tools.uat.isolated.telegram.vm_native": "telegram/vm_native.py", "tools.uat.isolated.vm.supervisor": "vm/supervisor.py",
          "tools.uat.isolated.vm.host_witness": "vm/host_witness.py",
          "tools.uat.isolated.vm.credential_removal": "vm/credential_removal.py",
          "tools.uat.isolated.vm.guest_adapters": "vm/guest_adapters.py", "tools.uat.isolated.vm.guest_witness": "vm/guest_witness.py",
          "tools.uat.isolated.vm.guest_native": "vm/guest_native.py", "tools.uat.isolated.vm.guest_guard": "vm/guest_guard.py",
          "tools.uat.isolated.vm.botapi_forwarder": "vm/botapi_forwarder.py", "tools.uat.isolated.vm.app_agent": "vm/app_agent.py",
          "tools.uat.isolated.telegram.agent_client": "telegram/agent_client.py"}
# Abstract interfaces whose methods are signatures by design (`typing.Protocol`). Nothing else may be a stub.
PROTOCOLS = {"Runner", "ProbeEnv", "GuestAdapters"}
MARKERS = re.compile(r"\b(?:TODO|FIXME|XXX|HACK)\b|not implemented|placeholder", re.IGNORECASE)
SOURCE = {name: (ROOT / "tools/uat/isolated" / rel) for name, rel in NATIVE.items()}


def trees():
    return {name: ast.parse(path.read_text(), filename=str(path)) for name, path in SOURCE.items()}


def classes(tree):
    return [node for node in ast.walk(tree) if isinstance(node, ast.ClassDef)]


def protocol_names(tree):
    return {c.name for c in classes(tree) if any(getattr(b, "id", getattr(b, "attr", "")) == "Protocol" for b in c.bases)}


def is_stub(function):
    body = list(function.body)
    if body and isinstance(body[0], ast.Expr) and isinstance(getattr(body[0], "value", None), ast.Constant) \
            and isinstance(body[0].value.value, str):
        body = body[1:]
    return all(isinstance(node, ast.Pass) or (isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)
                                               and node.value.value is Ellipsis) for node in body)


def attributes_of(function, name):
    """Names accessed as `<name>.attr` or `getattr(<name>, "attr")` inside one function."""
    found = set()
    for node in ast.walk(function):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == name:
            found.add(node.attr)
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "getattr"
                and len(node.args) >= 2 and isinstance(node.args[0], ast.Name) and node.args[0].id == name
                and isinstance(node.args[1], ast.Constant) and isinstance(node.args[1].value, str)):
            found.add(node.args[1].value)
    return found


class NoStubs(unittest.TestCase):
    def test_no_stub_function_not_implemented_or_marker_in_any_native_module(self):
        self.assertEqual(len(SOURCE), 11)
        for name, tree in trees().items():
            abstract = protocol_names(tree)
            self.assertLessEqual(abstract, PROTOCOLS, f"{name} declares an unreviewed abstract class")
            for node in ast.walk(tree):
                if isinstance(node, ast.Raise) and node.exc is not None:
                    called = node.exc.func if isinstance(node.exc, ast.Call) else node.exc
                    self.assertNotEqual(getattr(called, "id", None), "NotImplementedError", f"{name}:{node.lineno}")
            for cls in classes(tree):
                for node in cls.body:
                    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and cls.name not in abstract:
                        self.assertFalse(is_stub(node), f"{name}: {cls.name}.{node.name} is a stub")
            for node in tree.body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    self.assertFalse(is_stub(node), f"{name}: {node.name} is a stub")

    def test_no_marker_text_in_any_native_module(self):
        for name, path in SOURCE.items():
            for number, line in enumerate(path.read_text().splitlines(), 1):
                self.assertIsNone(MARKERS.search(line), f"{name}:{number}: {line.strip()}")

    def test_the_scanner_itself_detects_each_kind_of_stub(self):
        tree = ast.parse('def a():\n    pass\n\ndef b():\n    """doc"""\n\ndef c():\n    ...\n\ndef d():\n    """doc"""\n'
                         '    return 1\n')
        stubs = [is_stub(node) for node in tree.body]
        self.assertEqual(stubs, [True, True, True, False])
        self.assertTrue(MARKERS.search("# TODO later") and MARKERS.search("a Placeholder") and MARKERS.search("not implemented"))
        self.assertEqual(protocol_names(ast.parse("class Runner(Protocol):\n    def run(self): ...\n")), {"Runner"})


class OperationGraph(unittest.TestCase):
    def test_every_op_the_journey_and_drive_call_is_implemented_by_native_ops_itself(self):
        tree = ast.parse(Path(vmhost.__file__).read_text())
        functions = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                functions.setdefault(node.name, node)
        used = set()
        for function, variable in (("run", "ops"), ("_close", "ops"), ("drive", "ops")):
            used |= attributes_of(functions[function], variable)
        # the journey reaches `adapter` through `ops = self.adapter`; the calls the journey names directly:
        self.assertTrue({"media", "reserve_units", "probe", "owner_sources", "verify_storage", "boot", "verify_live",
                         "guest_utc", "preflight", "postflight", "stop", "collect_evidence", "cleanup_record",
                         "application_stack", "deny_pins", "stop_path", "host_fault_control", "database_id",
                         "verified_source", "sleep"} <= used, sorted(used))
        own = vars(vm_native.NativeVmOps)
        stub_base = vars(vmhost.NativeOps)
        for name in sorted(used):
            if name == "sleep":                         # an injected instance attribute, set in __init__
                self.assertIn("sleep", vm_native.NativeVmOps.__init__.__code__.co_names)
                continue
            self.assertIn(name, own, f"NativeVmOps does not implement {name}")
            self.assertTrue(callable(own[name]), name)
            self.assertNotIn(name, stub_base, f"{name} would be inherited from the NativeOps marker")
        self.assertEqual({n for n in stub_base if not n.startswith("__")}, set(), "NativeOps must stay a bare marker")

    def test_every_typed_command_has_a_handler_branch_in_the_agents(self):
        app, worker = ast.parse(Path(app_agent.__file__).read_text()), ast.parse(Path(fault_controller.__file__).read_text())

        def branches(tree, owner):
            cls = next(c for c in classes(tree) if c.name == owner)
            handle = next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == "handle")
            return {c.value for node in ast.walk(handle) if isinstance(node, ast.Compare)
                    for c in [node.comparators[0]] if isinstance(c, ast.Constant) and isinstance(c.value, str)}

        handled = branches(app, "AppAgent") | branches(worker, "WorkerFaultController")
        self.assertTrue(set(proto.COMMANDS["app"]) <= handled, sorted(set(proto.COMMANDS["app"]) - handled))
        for command in proto.COMMANDS["client"]:
            self.assertTrue(callable(getattr(agent_client.ClientAgent, "_" + command, None)), command)
        self.assertEqual({c for c in proto.COMMANDS["client"]},
                         {name[1:] for name in vars(agent_client.ClientAgent) if re.fullmatch(r"_[a-z]+", name)
                          and name[1:] in proto.COMMANDS["client"]})
        for role, commands in proto.COMMANDS.items():          # and the schemas: nothing is declared without both halves
            for command in commands:
                self.assertIn((role, command), proto.ARGS)
                self.assertIn((role, command), proto.RESULTS)
        self.assertEqual(set(proto.ARGS), set(proto.RESULTS))

    def test_adapters_provide_exactly_the_application_components(self):
        tree = ast.parse(Path(guest_adapters.__file__).read_text())
        cls = next(c for c in classes(tree) if c.name == "Adapters")
        app = next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == "app")
        keys = [{k.value for k in node.value.keys} for node in ast.walk(app)
                if isinstance(node, ast.Return) and isinstance(node.value, ast.Dict)]
        self.assertEqual(keys, [set(guest_native.APP_COMPONENTS)])
        self.assertTrue(isinstance(guest_adapters.ADAPTERS, guest_adapters.Adapters))
        for hook in ("app", "client", "teardown", "probe"):
            self.assertTrue(callable(getattr(guest_adapters.ADAPTERS, hook)))

    def test_every_unit_entry_names_an_executable_that_exists_in_the_source_tree(self):
        config = provision.IdentityConfig(bot_id=7000000101, bot_username="x_bot", test_user_id=7000000102, api_id=1,
                                          bot_api_host="api.telegram.org", mtproto_dc=2, bot_api_ipv4=PINS["app"],
                                          mtproto_ipv4=PINS["client"])
        launchers = {"l2r-agent": "guest_main", "l2r-guard": "guest_guard", "l2r-botapi": "botapi_forwarder"}
        seen = set()
        for role in ROLES:
            files = {spec.path: spec for spec in provision.guest_files(role, config)}
            for spec in files.values():
                for match in re.finditer(r"Exec(?:Start|StartPre)=(\S+)", spec.content):
                    binary = match.group(1)
                    if binary == "/usr/bin/mount":       # the one reviewed system utility (read-only root, TC03-A2 B-3)
                        self.assertIn(f"{binary} -o remount,ro /", spec.content)
                        continue
                    seen.add(binary.rsplit("/", 1)[1])
                    self.assertIn(binary, files, f"{binary} is not installed by guest_files({role})")
                    launcher = files[binary]
                    self.assertEqual(launcher.mode, 0o755)
                    module, attribute = re.search(r"from tools\.uat\.isolated\.vm\.(\w+) import (\w+)", launcher.content).groups()
                    self.assertEqual(module, launchers[binary.rsplit("/", 1)[1]])
                    loaded = importlib.import_module(f"tools.uat.isolated.vm.{module}")
                    self.assertTrue(callable(getattr(loaded, attribute)), f"{module}.{attribute}")
                    self.assertTrue((ROOT / "tools/uat/isolated/vm" / f"{module}.py").is_file())
        self.assertEqual(seen, set(launchers))
        # the host units: every ExecStart resolves to a launcher RENDERED by `host_files`, with an argv shape `vmhost` classifies
        host = provision.host_files(config)
        rendered = {spec.path: spec for spec in host}
        starts = [m.group(1) for spec in host for m in re.finditer(r"ExecStart=(\S+) (.*)", spec.content)]
        self.assertTrue(starts and set(starts) == {plan.LAUNCHER})
        for binary in set(starts) | {plan.CONNECTOR}:         # the QEMU guestfwd command names the connector launcher
            self.assertIn(binary, rendered, f"{binary} is not rendered by host_files")
            launcher = rendered[binary]
            self.assertEqual((launcher.mode, launcher.owner, launcher.group), (0o755, "root", "root"))
            self.assertTrue(launcher.content.startswith("#!/usr/bin/python3 -I\n"))      # one shebang argument (TC03-A1 T-01)
            module = re.search(r"runpy\.run_module\('([\w.]+)', run_name='__main__'", launcher.content).group(1)
            self.assertEqual(module, provision.HOST_LAUNCHERS[binary])
            loaded = importlib.import_module(module)
            self.assertTrue(callable(loaded.main), module)
            self.assertTrue((ROOT / (module.replace(".", "/") + ".py")).is_file())
            self.assertIn(f", '{provision.HOST_SOURCE}')", launcher.content)           # inserted, never `sys.path[:] =`
            self.assertNotIn("sys.path[:]", launcher.content)
        self.assertEqual(set(provision.HOST_LAUNCHERS), {plan.LAUNCHER, plan.CONNECTOR})
        self.assertEqual(provision.HOST_LAUNCHERS[plan.LAUNCHER], "tools.uat.isolated.telegram.vmhost")
        for argv in (qemu for role in ROLES for qemu in plan.qemu_argv(role, nonce="a" * 32, bundle="b" * 64, pin=PINS[role])
                     if "-cmd:" in qemu):
            self.assertIn(f"-cmd:{plan.CONNECTOR} ", argv)
        for spec in host:
            for match in re.finditer(r"ExecStart=\S+ (.*)", spec.content):
                argv = match.group(1).replace("%i", "a" * 64 if "--approval" in match.group(1) else "a" * 32).split()
                self.assertIn(vmhost._mode(argv), {"approval", "role"}, argv)
        self.assertTrue(callable(vmhost.main) and callable(importlib.import_module("tools.uat.isolated.vm.connector").main))
        self.assertTrue(callable(supervisor.main))
        # replaces "the immutable bin/ entries are not rendered": they ARE rendered, with this exact mode, owner and content
        for path, module in provision.HOST_LAUNCHERS.items():
            self.assertEqual(rendered[path], provision.FileSpec(path, 0o755, "root", "root",
                                                                provision.host_launcher(module, provision.HOST_SOURCE)))
        self.assertTrue(plan.LAUNCHER.endswith("/bin/vmhost") and plan.CONNECTOR.endswith("/bin/connector"))
        # a rendered launcher is credential-free and survives the installer's readback (mode, digest) like every host file
        self.assertFalse(provision.scan_for_credentials(rendered[plan.LAUNCHER].content))

    def test_probe_wiring_and_fence_are_present_in_source(self):
        source = Path(supervisor.__file__).read_text()
        self.assertIn("wired_probe_env", source)
        self.assertIn("probe_env = wired_probe_env(", source)
        self.assertIn("ProbeGuest(", source)
        self.assertIn("typed_guest_probe(", source)
        self.assertEqual(probe._DENY, tuple(supervisor.DENIALS))
        fence = Path(vmhost.__file__).read_text()
        self.assertNotIn("vm_native", fence)
        self.assertEqual(fence.count("return EXIT_BLOCKED"), 1)


if __name__ == "__main__":
    unittest.main()
