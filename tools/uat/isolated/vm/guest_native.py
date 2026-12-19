"""Native guest handler factory: wires the typed control agents to injected guest adapters.

Nothing here opens a network connection, imports Telethon, or reads a credential value. The factory only checks that this
role's credential files were staged (private regular files, by name and mode) and then asks the injected adapters module for
the collaborators. When the adapters module or any staged file is absent the factory returns None and `guest_main.main`
exits 69, exactly as before. Telethon is imported lazily, and only inside `TelethonUserClient.connect` (never by the adapters module itself).
"""

import importlib
import os
from pathlib import Path
import stat
import time
from typing import Protocol

from . import ROLES, Refused, require
from .app_agent import AppAgent
from .custody import FIELDS
from .fault_controller import HandoffStatusReader, WorkerFaultController
from ..telegram import agent_client
from ..telegram.config import BOT_USERNAME
from ..telegram.userclient import UserClientAdapter

STAGE_DIR = "/run/dincharya-l2-credential"
ADAPTERS_MODULE = "tools.uat.isolated.vm.guest_adapters"
APP_COMPONENTS = frozenset({"reader", "witness", "process", "cluster", "reservations", "fencer"})


class GuestAdapters(Protocol):
    """Provided by the reviewed native guest image. Each call receives only the stage directory path."""

    def app(self, stage_dir: str) -> dict: ...      # exactly APP_COMPONENTS: evidence reader, TransportWitness,
                                                    # WorkerProcess, Cluster, Reservations, Fencer

    def client(self, stage_dir: str) -> UserClientAdapter: ...


def load_adapters(module=ADAPTERS_MODULE, importer=importlib.import_module):
    """None when the native guest adapters are not installed (the current state of this repository)."""
    try:
        loaded = importer(module)
    except ImportError:
        return None
    return getattr(loaded, "ADAPTERS", None)


def staged(role, stage_dir=STAGE_DIR):
    """True only when every field of this role's credential disk was staged as a private regular file."""
    require(role in ROLES, "invalid guest role")
    for name, limit in FIELDS[role]:
        try:
            info = os.lstat(Path(stage_dir) / name)
        except OSError:
            return False
        if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077 or not 0 < info.st_size <= limit:
            return False
    return True


def build_handler(role, adapters, *, stage_dir=STAGE_DIR, wall=time.time, monotonic=time.monotonic):
    require(role in ROLES, "invalid guest role")
    if role == "app":
        parts = adapters.app(stage_dir)
        require(type(parts) is dict and set(parts) == APP_COMPONENTS, "incomplete application guest adapters")
        hook = getattr(adapters, "teardown", None)
        probe = getattr(adapters, "probe", None)
        stop = getattr(parts["process"], "stop", None) or (lambda: False)
        controller = WorkerFaultController(parts["witness"], parts["process"], parts["cluster"],
                                           parts["reservations"], parts["fencer"], mono=monotonic, wall=wall)
        return AppAgent(reader=HandoffStatusReader(parts["reader"], controller), worker=controller,
                        wall=wall, monotonic=monotonic,
                        teardown=(lambda: hook("app", stage_dir, stop)) if callable(hook) else None,
                        cluster=parts["cluster"], probe=(lambda: probe("app", stage_dir)) if callable(probe) else None)
    adapter = adapters.client(stage_dir)
    require(isinstance(adapter, UserClientAdapter), "client guest adapter has the wrong interface")
    hook = getattr(adapters, "teardown", None)
    probe = getattr(adapters, "probe", None)
    return agent_client.ClientAgent(adapter, bot_username=BOT_USERNAME, wall=wall, monotonic=monotonic,
                                    teardown=(lambda: hook("client", stage_dir, adapter.disconnect))
                                    if callable(hook) else None,
                                    probe=(lambda: probe("client", stage_dir)) if callable(probe) else None)


def handler_for(role, *, stage_dir=STAGE_DIR, loader=load_adapters, wall=time.time, monotonic=time.monotonic):
    """The role handler, or None while adapters or staged credentials are absent (main then exits 69)."""
    if not staged(role, stage_dir):
        return None
    adapters = loader()
    if adapters is None:
        return None
    try:
        return build_handler(role, adapters, stage_dir=stage_dir, wall=wall, monotonic=monotonic)
    except (Refused, OSError, ImportError):
        return None


class ProbeOnlyAgent:
    """The credential-free boot state: answers `clock` and the typed `probe` and refuses everything else."""

    def __init__(self, role, probe, *, wall=time.time, monotonic=time.monotonic):
        self.role, self.probe, self.wall, self.monotonic = role, probe, wall, monotonic

    def handle(self, command, args, *, timeout):
        from ..telegram.l2r_protocol import ChannelValidator, ProtocolError
        validator = ChannelValidator()
        try:
            validator.validate_request(self.role, command, args)
            if command == "clock":
                result = {"wall": float(self.wall()), "mono": float(self.monotonic())}
            elif command == "probe":
                result = self.probe()
            else:
                return {"error": "refused"}
            return validator.validate_result(self.role, command, result)
        except ProtocolError:
            return {"error": "schema"}
        except Exception:
            return {"error": "uncertain"}


def probe_handler(role, *, stage_dir=STAGE_DIR, wall=time.time, monotonic=time.monotonic, probe_factory=None):
    """A `ProbeOnlyAgent` only when the stage directory exists and is positively EMPTY (no credential was staged);
    otherwise None, and `guest_main.main` keeps its exit 69 for an unavailable native handler."""
    require(role in ROLES, "invalid guest role")
    try:
        if not stat.S_ISDIR(os.lstat(stage_dir).st_mode) or os.listdir(stage_dir):
            return None
    except OSError:
        return None
    if probe_factory is None:
        from .guest_adapters import GuestProbe
        probe_factory = lambda: GuestProbe(role, stage_dir).run()
    return ProbeOnlyAgent(role, probe_factory, wall=wall, monotonic=monotonic)
