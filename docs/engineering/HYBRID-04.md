# HYBRID-04 — HYBRID-03 remediation (TEST-INFRA-COMPLETION-02, Track A)

Base: HYBRID-03 `13238f5a7a25209cbb4f7c2801a31457e979d0a2`. This is the one
remaining authorized HYBRID-03 remediation cycle. All findings below are
addressed together before the consolidated Codex review. State: **source-complete**,
not independently reviewed, not owner-qualified, not native-accepted.

Changed paths: `tools/hybrid/dincharya_hybrid.py`, `tools/hybrid/owner_qualification.py`,
`tools/hybrid/launchers/{hybrid_sandbox,agent_launcher,test_launcher,make_policy}.py`,
`tests/test_hybrid_{launchers,coordinator,owner_qualification}.py`,
`tests/fixtures/hybrid_fake_cli/fake_{codex,claude}.py`, this record.

Every counterexample is reproduced by a regression test before the corrected
behaviour is asserted. Where the old code no longer exists, the test either
includes the old rule inline (CONNECT pattern, exact-inode scan) or switches the
hardening off and shows the failure (`HostGitExecutionTests`: with the
hardening patched out, three of its four tests fail; with it, all pass).

## Findings and disposition

| Finding | Disposition | Regression tests |
| --- | --- | --- |
| H03-01 subscription credentials and billing | Partly enforced; residual limitation documented below. **Autonomous dispatch stays blocked.** | `SubscriptionState.*`, `CoordinatorShapes.*`, `RealBoundary.test_api_key_in_launcher_environment_never_reaches_cli` |
| H03-02 binding of launchers, modules, policy and dependencies; mount sources and overlaps | Fixed | `Policy.test_bind_sources_resolved_and_overlaps_refused`, `RealBoundary.test_changed_dependency_or_missing_fingerprint_refused`, `LauncherBindingTests.*` |
| H03-03 fail closed without namespace inspection; nested namespaces; abnormal termination | Fixed | `Teardown.*`, `RealBoundary.test_nested_pid_namespace_members_are_found`, `..._sigkill_and_sigterm_...`, `..._unavailable_inspection_...` |
| H03-04 host-side Git execution from agent-controlled attributes, config, replacements | Fixed | `HostGitExecutionTests.*` (real Git), `GitTests.test_pinned_worktree_uses_explicit_git_dir` |
| H03-05 independently verified completion and case counts | Fixed (with the in-process limit stated below) | `RunnerReport.*`, `RealBoundary.test_verify_requires_runner_verified_complete_cases`, `AdapterTests.test_zero_exit_without_verified_complete_cases_fails` |
| H03-10 CONNECT parsing and bounded proxy resources | Fixed | `ConnectDecisions.*`, `FilterResources.*` |

### H03-01 — subscription-only boundary

Enforced locally:

1. **No ordinary CLI home is mounted.** Policy protocol 2 replaces `home` and
   `state_binds` with one `auth_dir` per CLI. Each must be:
   - a private (0700) owner directory containing the `.dincharya-hybrid-auth` marker;
   - disjoint from `~`, `~/.codex`, `~/.claude`, `~/.claude.json` and `~/.config`;
   - disjoint from every read-only bind, the launcher installation and the other CLI's directory.

   `make_policy.py init-auth` creates the two empty marked directories. Inside the
   sandbox only that CLI's directory is mounted, at `/run/hybrid-auth/<cli>`,
   through `CODEX_HOME` or `CLAUDE_CONFIG_DIR`. HOME is a size-bounded tmpfs, and
   USER is `hybrid`.
2. **The state is checked by structure before and after every CLI run.** Values
   are never printed or returned.
   - Codex: `auth.json` must hold ChatGPT `tokens` with no populated API-key
     field and no `apikey` mode. `config.toml` must not configure a provider,
     base URL or key.
   - Claude: `.credentials.json` must hold `claudeAiOauth`. `.claude.json` and
     the settings files must hold no API key, `apiKeyHelper`, endpoint or `env`.
   - A change to a refused form during a run makes the launcher exit 126.
3. **Forced login methods.**
   - Codex runs with `-c forced_login_method="chatgpt"`.
   - Claude runs with `--settings {"forceLoginMethod":"claudeai"}` and
     `--setting-sources ''`, so no user or project setting can add a key helper.
   - The reviewer's own tools are denied the auth mount
     (`--disallowedTools Read/Glob/Grep(//run/hybrid-auth/**)`), in addition to
     the read-only, networkless boundary.
   - The launcher allowlist refuses any other login argument.
4. **The environment is cleared.** bubblewrap `--clearenv` applies, and
   `owner_environment()` refuses to start while billing variables are present.
   A real-boundary test sets `OPENAI_API_KEY` and `CODEX_API_KEY` in the launcher
   environment, and the fake CLI confirms that neither arrives.
5. **The paid OpenAI API host is not allowlisted.** `api.openai.com` was removed
   from the drafted Codex hosts.
6. **The capability stage still requires subscription logins.** `codex login status`
   must report ChatGPT. `claude auth status --json` must report a `claude.ai`
   subscription with a first-party provider.

Exact limitation, which cannot be enforced with the available CLI mechanisms:

- Claude subscription inference and paid Anthropic API use share
  `api.anthropic.com`. Hostname filtering cannot separate them and is not
  claimed to.
- Subscription accounts can enable paid overage at account level (Claude extra
  usage, ChatGPT credits). Neither CLI exposes a flag or a status field that
  proves overage is disabled, so local controls cannot stop usage beyond the plan
  from being billed.
- Codex 0.179 contains `forced_login_method`, and Claude 2.1.353 contains
  `forceLoginMethod`. Offline, only the argument shape and the presence of these
  strings in the binary were verified, not refusal behaviour against a live
  API-key login.
- The CLI process necessarily holds its own OAuth tokens. A prompt-injected
  implementer could disclose them only to an allowlisted provider host. They are
  never exposed to the reviewer's tools, the test boundary or evidence files.

Consequence: **autonomous (unattended or scheduled) dispatch remains blocked.**
The coordinator has no scheduler and runs only when the owner starts it. Each
owner-attended run requires the owner's recorded confirmation that paid overage
is disabled on both subscription accounts. That confirmation is step A0 of the
consolidated procedure.

### H03-02 — execution binding

- `agent_launcher.py binding` and `test_launcher.py binding` hash the following:
  - the three launcher files and `policy.json`;
  - the resolved bubblewrap and interpreter;
  - the **entire** standard library (`stdlib` and `platstdlib`, including
    `__pycache__`, which `-B` still reads), so lazily imported modules are
    covered;
  - any imported module outside it;
  - for agents, every file of both CLIs' read-only binds;
  - for tests, the pinned interpreters.
- They print a `content_sha256` and an inode/size/mode/mtime/ctime
  `fingerprint_sha256`.
- `owner_qualification.py qualify` records both content digests and prints them.
- `dincharya_hybrid.py run` requires `--agent-binding` and `--test-binding`. It
  runs each launcher's `binding`, refuses a different content digest, records the
  digests in `launcher-binding` evidence, and passes the fingerprint to every
  later call through `HYBRID_BINDING_FINGERPRINT`.
- Every launcher operation except `binding` refuses when the fingerprint is
  missing or differs. Rewriting the same bytes still changes ctime, which an
  unprivileged process cannot reset.
- Claude is bound to its exact version file, so auto-updates elsewhere neither
  change the binding nor expose other versions.
- Measured on this host: content binding takes 3.5 s for 6,034 files, and each
  invocation fingerprint takes about 0.25 s.
- Mount sources (system and agent read-only binds) must:
  - resolve canonically, with no symlink in the path;
  - exist;
  - be owner- or root-owned and not group- or world-writable, with trusted parents;
  - be root-owned, for system binds.
- Bind targets must not be nested or equal to one another, the reserved mounts
  (`/proc /dev /tmp /run /scratch /candidate`, the HOME tmpfs), the workspace or
  the launcher installation.
- The test and review roles additionally get `--unshare-user --disable-userns
  --assert-userns-disabled`. The implementer keeps nested user namespaces because
  Codex's own bubblewrap needs them.
- Every sandbox gets size-limited tmpfs mounts and inherits `RLIMIT_FSIZE` = 1 GiB
  and `RLIMIT_CORE` = 0.

### H03-03 — teardown verification

- Membership is no longer an exact-inode match. Each process's PID-namespace
  ancestry is walked with `NS_GET_PARENT` up to the launcher's own namespace, so
  processes in nested namespaces count. The smoke run found 6 members where the
  old scan found 5.
- `/proc` ownership is not used as a filter, because an undumpable process is
  shown as root-owned.
- A process whose namespace cannot be read is excluded only in two cases:
  - its `NSpid` shows it in our own PID namespace;
  - its `Uid` set excludes the owner uid, which is the only uid the sandbox maps.

  Any other unreadable process, an unreadable process table, or a status without
  `Uid` or `NSpid` raises `Unverifiable`. Verification then fails, and the
  launcher returns 125.
- Before the sandbox may run, the launcher confirms that:
  - the reported child is visible;
  - it is in the reported namespace;
  - its parent namespace is ours;
  - it appears in the member scan.

  Otherwise the process group is killed and the result is
  `(None, False, False)`.
- SIGTERM, SIGINT and SIGHUP raise `Terminated` inside the launcher, so
  teardown runs and is verified before it exits 125.
- SIGKILL of the launcher relies on `--die-with-parent`. The real-boundary test
  kills an owner process holding a sandbox whose child daemonizes in its own
  session, and confirms no process survives.

### H03-04 — host-side Git

The coordinator's Git invocations carry the following:

- **Environment:** `GIT_CONFIG_NOSYSTEM=1`, `GIT_CONFIG_GLOBAL=/dev/null`,
  `GIT_NO_REPLACE_OBJECTS=1`, `GIT_ATTR_NOSYSTEM=1`, no terminal prompt and no
  optional locks.
- **Options:**
  - `--no-replace-objects`;
  - `--attr-source=<empty tree>`, so no worktree, base or info attributes ever
    select a clean or smudge filter, textconv, diff driver or EOL conversion;
  - `core.attributesFile=/dev/null`, `core.hooksPath=/dev/null`,
    `core.fsmonitor=false`, `core.untrackedCache=false` and an empty
    `diff.external`;
  - no submodule recursion, `diff.ignoreSubmodules=all` and no signing;
  - a fixed non-personal committer identity, and `commit --no-verify`.
- `status` also uses `--ignore-submodules=all`. Diffs use `--no-ext-diff --no-textconv`.

The regression tests use real Git with a driver defined in the owner's global
configuration, as git-lfs does. They cover three cases:

- an agent-written `.gitattributes` with a same-size content change that forces
  `status` to hash the file;
- a base-tracked `.gitattributes` that `worktree add` would smudge;
- a `refs/replace` substitution of the candidate commit.

### H03-05 — verified completion

- A package test is now `{id, program, modules, expected_cases}`. The arbitrary
  argv form is refused.
- The test launcher runs the owner-pinned interpreter on the in-sandbox
  `unittest-run` helper from the read-only launcher mount.
- The helper reads a 48-hex nonce from stdin before any candidate import. It
  writes nonce-bound `start`, per-case `pass` and `end` records to a
  launcher-owned result file, passed in as an inherited descriptor and bounded
  at 1 MiB.
- A test is complete only when all of the following hold:
  - planned, run and successes equal the owner's `expected_cases`, and equal the
    distinct passing case identifiers;
  - there are no failures, errors, skips, expected failures or unexpected
    successes;
  - every case lies inside a declared module;
  - the exit status is 0.
- The coordinator independently requires `exit_code == 0`, `complete is true`
  and `verified_cases == expected_cases`.
- Counterexamples now fail: `os._exit(0)` at import, skipped cases, fewer cases
  than declared, a forged report without the nonce, and a failing case.
- Limit: unittest executes candidate code in the runner's process. A candidate
  written specifically to scrape the nonce and forge records is therefore not
  excluded by the runner. It is visible in the reviewed diff. Assertions stay
  enabled because the runner is started without `-O`.

### H03-10 — CONNECT filter

- Parsing is strict:
  - exactly one `CONNECT host:443 HTTP/1.x` request line, with port 443 only and
    no leading zeros;
  - RFC 7230 header-name tokens, no obs-fold, no control bytes and at most 32
    header lines;
  - any `Host` header must name the same host.
- Bytes sent before the tunnel is established are refused (403) and never
  forwarded. Before this fix they were forwarded upstream.
- Resources are bounded:
  - a `BoundedSemaphore` of 16 concurrent tunnels, with a 503 beyond that;
  - a 120 s idle timeout;
  - 256 MiB per tunnel and 4 GiB per filter;
  - the same 16-connection bound in the in-sandbox relay.
- `close()` shuts down every tracked socket, joins every handler thread and
  reports whether teardown completed.

## Tests

```
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest tests.test_hybrid_launchers \
    tests.test_hybrid_coordinator tests.test_hybrid_owner_qualification
```

- The command above runs 98 tests, and all pass. The real bubblewrap boundary
  tests use the deterministic fake CLIs and are skipped when unprivileged
  bubblewrap is unavailable.
- The real Codex 0.179.0 and Claude Code 2.1.353 `--version` ran inside the
  protocol-2 profile, drafted from this host, with synthetic auth placeholders.
- No inference and no network access were used.

## Remaining native gates (owner)

1. Run `init-auth` and complete a subscription-only login into each dedicated
   directory: `CODEX_HOME=<dir> codex login`, and `CLAUDE_CONFIG_DIR=<dir> claude`
   then `/login` with the claude.ai account. Confirm that paid overage is
   disabled on both accounts.
2. Install the launchers root-owned with the reviewed protocol-2 policy. Run
   `owner_qualification.py qualify` with the real CLIs, which runs live
   subscription inference under exact owner approval. Record the two binding
   digests and pass them to every later `run`.
3. Confirm with the live CLIs that Codex's internal bubblewrap works inside the
   implementer boundary, and that the forced login options refuse an API-key
   login.
