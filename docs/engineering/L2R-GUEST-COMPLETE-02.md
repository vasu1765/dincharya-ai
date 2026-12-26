# L2R-GUEST-COMPLETE-02: Bot API forwarder, privileged guest guard and typed guest commands

Offline only (fakes, temporary directories, socketpair for SO_PEERCRED). No network, systemd, PostgreSQL, QEMU, Docker, TLS
handshake or Telegram was executed; nothing here is Level 2 evidence. Telethon is never imported by any new module.
Baseline on 73123ab: 290 `test_uat_l2r*` tests. Now 351 (61 new in `tests/test_uat_l2r_guest_complete.py`), 128 isolated-telegram.

## 1. Bot API forwarder (`vm/botapi_forwarder.py`)

`worker --TLS(per-boot local certificate)--> 127.0.0.1:443 [forwarder] --TLS(pinned CA)--> guest virtual address --> slirp -->
host connector --> the one pinned Bot API IPv4`. The upstream leg reuses the reviewed operator design (hostname and SNI
`api.telegram.org`, TLS 1.2 minimum, trust only from `attended_runtime.telegram_tls()`, the certifi PEM authenticated through the
image RECORD); the pinned-destination relay is the existing `connector.py`. No new gateway design.

* Unit `dincharya-l2-botapi.service` (user `dincharya-l2-botapi`, caps empty, `IPAddressAllow=127.0.0.1/32 <virtual>/32`),
  socket unit `ListenStream=127.0.0.1:443`, `ExecStartPre=l2r-botapi prepare` (per-boot `openssl` leaf, fixed argv; the key file is
  unlinked after loading, only the public certificate `/run/dincharya-l2-botapi/ca.pem` is published).
* The worker drop-in now allows only `127.0.0.1/32`, sets `SSL_CERT_FILE=<that certificate>`, orders after the forwarder, and
  `/etc/hosts` maps the Bot API host to loopback.
* Per request: bounded head (8 KiB, 32 headers), POST body at most 16 KiB with Content-Length, no chunked/encoded/Expect/Upgrade
  request, host and path regex, method allow-list (`sendMessage`, `editMessageText`, `getUpdates`, `getMe`, `answerCallbackQuery`,
  `deleteWebhook`). The upstream request and the worker reply are rebuilt (no header crosses). Upstream reply bounded at 512 KiB
  (Content-Length, chunked or close-delimited).
* Sends: `observe_request` BEFORE forwarding; the whole bounded reply is read (wall instant of its FIRST byte recorded and passed
  as `observe_response(..., at=)`); `True` holds the reply until the agent reports released (hold bound 300 s; a vanished worker or a
  timeout drops the reply, none is ever delivered). Error or malformed replies call `observe_failure` (new, clears the pending send).
  `getUpdates` results go to `observe_update` (typed facts, strictly increasing, message and callback kinds only).
* Witness bridge: the witness lives in the agent process, so `BridgeServer` (agent runtime directory socket
  `/run/dincharya-l2-agent/witness.sock`, SO_PEERCRED uid must be the forwarder) serves one JSON line per call to `AgentBridge`.
* The token appears only in the request path: never stored, logged, sent over the bridge or returned. Texts and facts are checked
  with the credential shape patterns; diagnostics use `credentials.redact`/`safe_error`; failures are the fixed `502`.
* Wired into `ADAPTERS.app` through `bridge_factory=serve_witness_bridge` and into `provision.guest_files("app")`.

## 2. Privileged guest guard (`vm/guest_guard.py`, units in `provision.py`)

Root, `PrivateNetwork=yes`, `IPAddressDeny=any`, `AF_UNIX` only, caps `DAC_OVERRIDE DAC_READ_SEARCH FOWNER SYS_PTRACE`,
`ReadWritePaths=<stage dir>`, socket-activated `Accept=yes` (`/run/dincharya-l2-guard.sock`, mode 0600, agent-owned) and
`SO_PEERCRED` uid must equal the agent uid (else the fixed refusal, nothing parsed or run). One request line per connection (512 B).

| Command | Effect |
| --- | --- |
| `start-worker` / `worker-state` | `systemctl start|show dincharya-l2-worker.service` (fixed argv); returns exact pid and `/proc` start ticks |
| `kill-worker {pid, start_ticks}` | refused unless MainPID and start ticks equal the request; `systemctl kill --kill-whom=main --signal=SIGKILL`; proves `/proc/<pid>` gone |
| `stop-worker` | `systemctl stop`; `stopped` only if the unit is inactive/failed with MainPID 0 |
| `unstage` | overwrite-zero, fsync, truncate, unlink exactly this role's staged files, lstat readback, empty directory |
| `witness` | root `/proc` fd scan (the requesting agent pid is the allowed self), tmpfs and persistent-root scans, core settings, and a read-only credential-file absence readback; returns the six item records |

`stop-worker` and `worker-state` extend the task's list; they are fixed-argv, argument-free. No caller value reaches an argv.
Agent side: `GuardClient` (fixed error codes), `GuardedWorker` (replaces the child-process worker in production), and
`guest_witness.GuardedTeardown`: stop role, `unstage`, `witness`; `credential_files` is `removed` only if both calls agree;
any guard failure or malformed item is `uncertain` with `scanned` 0. Without a `guard` the legacy in-process
`ReminderWorker`/`GuestTeardown` remain (offline tests). The agent unit keeps its hardening (adds the guard socket dependency, and
for the application a `RuntimeDirectory` for the bridge socket). `provision.verify_guest_unit_readback(role, config, kind, show)`
checks `systemctl show` of agent, guard, forwarder and worker (with drop-in) against the rendered text; `guest_enable(role)` lists
units to enable.

## 3. New typed commands (`l2r_protocol`; `AppAgent`, `ClientAgent`)

* `("app","cluster")`: args `{}` -> `{"system_identifier": "<[1-9][0-9]{0,19}>"}` via `PostgresCluster.system_id` (read-only
  evidence login, `pg_control_system()`).
* `("app","probe")`, `("client","probe")`: args `{}` -> `{"booted": bool, "credentials_absent": bool, "denials": {...}}`; `denials`
  has exactly the keys `off-pin, cross-role, host, lan, dns, ipv6, docker, dbus, interop, proxy, abstract-unix` (equal to
  `supervisor.DENIALS` and `probe._DENY`), each `"denied"` or `"unproven"`. The host side still maps `denied` to its
  `verified-denied` (not in this task's files).
* `GuestProbe`: real connection attempts from the agent process; `denied` only for EACCES, EPERM, ENETUNREACH, EHOSTUNREACH,
  EAFNOSUPPORT, EADDRNOTAVAIL (Unix paths also ENOENT, as in the supervisor); ECONNREFUSED, timeouts, a reached peer, a configured
  proxy variable, or an abstract scan with nothing to dial are `unproven`. `booted` = PID 1 `systemd`, `/run/systemd/system`,
  uptime; `credentials_absent` = stage directory empty or missing.
* Credential-free boot: `guest_main.main` falls back to `guest_native.probe_handler` (only `clock` and `probe`) when no native
  handler exists and the stage directory is positively empty; otherwise exit 69 as before.

## Native-only facts still unverified

* systemd behaviour of every new unit (socket activation, `Accept=yes` with `StandardInput=socket`, `SO_PEERCRED` over the socket,
  `ExecStartPre` ordering before the worker, `RuntimeDirectory` modes) and `systemctl show` property formatting for the readback.
* The base `dincharya-l2-worker.service` unit and its `ExecStart`/`MainPID`; whether the worker's HTTP client honours
  `SSL_CERT_FILE` and `/etc/hosts` loopback mapping; `/usr/bin/openssl` and the EC leaf accepted as trust anchor.
* The `dincharya` package, certifi 2026.10.23 and `attended_runtime.telegram_tls` present under `/opt/dincharya-uat-input`.
* Real Bot API reply framing (header set, chunking) and the first-byte timing; hold behaviour under a real worker kill.
* Root `/proc/<pid>/fd` visibility with the listed capabilities and `hidepid`; real tmpfs/persistent roots and core settings.
* Guard probe from the application guest evidences only the agent's own network namespace (`PrivateNetwork`), not the worker's
  cgroup filter; loopback `host` denial there is ECONNREFUSED (`unproven`). In-memory secrets cannot be zeroized in CPython.

## Blockers

None for the offline scope. The host-side `guest_probe` wiring (mapping `denied`), `database_id` from `cluster`, and the
single native run belong to the parallel supervisor/vm_native work and the owner gate.
