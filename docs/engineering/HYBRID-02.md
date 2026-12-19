# HYBRID-02 owner-operated qualification

Status at the 19 December 2026 engineering checkpoint. Executable coordinator,
owner qualification driver, deterministic probe payload and mocked offline
contracts are available. Real CLI inspection, agent containment, independent
functional verification and review qualification require the owner-operated run.
TEST-INFRA-01 source has been developed in parallel; its independent review,
provisioning and native acceptance remain separately gated.
The existing HYBRID-01 Windows Downloads file and evidence are preserved.

## Architecture and authority

The owner runs `tools/hybrid/dincharya_hybrid.py` under the local unprivileged
Linux/WSL account. It creates a private run directory and a detached Git
worktree at an exact SHA-1 commit. Coding agents receive only their confined
workspace through an owner-established agent launcher. The coordinator owns Git
metadata, stages explicit files and commits locally with hooks disabled. It
rejects staging by agents, unexpected paths, deletions, ignored output, symlinks,
hard links and migration/database changes. Verification inputs are explicitly
protected from changes. The package author approves the complete writable-path
and command lists before launch.

The coordinator copies committed tracked files into a separate snapshot,
checks every file against its Git blob, and creates a full changed-path diff and
binding manifest. The test adapter receives the snapshot and the owner-approved
command list. Claude receives the read-only snapshot, diff and manifest after
verification succeeds. Its structured verdict must identify the exact original
base, candidate commit, tree, changed paths, diff digest, per-candidate challenge
and inspected paths. The coordinator checks the snapshot and worktree after each
external invocation. Rejected reviews and ordinary deterministic test failures
can trigger one further implementation attempt. The final candidate is verified
and reviewed against the original base. Timeouts, invalid receipts, unverified
cleanup, out-of-scope changes and missing capabilities stop the package.

The run records sanitized JSON containing the package, tool hashes, base,
candidate commit, tree and diff digest, test IDs and disposition, review verdict,
inspected paths, and hashes/counts of findings. Raw CLI output, authentication
responses and review text are not stored in evidence. The private workspace
contains source and diff snapshots and must remain under owner custody. A
`reviewed-candidate` disposition records engineering review only. Release,
native execution, owner acceptance, pushing and merging remain separate gates.

No external launcher is bundled or asserted qualified by this source package.
The owner establishes and verifies both boundaries outside the coding-agent
sandbox. The coordinator now stages the executable `boundary_probe.py` payload,
a random source marker, and a separate harmless host sentinel. Never launch a package using a forwarding-only shell wrapper or an
adapter that runs its received functional test commands directly on the host.

## Owner-established launcher contracts

Use two distinct immutable or owner-controlled executables outside the source
repository and run directory. They must be absolute regular executable paths,
owned by the owner or root, with no group/world write access. Inspect their
implementation, dependencies and external isolation policy before use. Record
their SHA-256 values and isolation qualification evidence. The coordinator pins
the launcher bytes in its sanitized evidence, but their return values rely on
the owner's independent boundary verification.

**Agent launcher invocation**

```text
AGENT_LAUNCHER implement|review WORKSPACE SECONDS -- CLI ARGS...
```

The launcher runs the supplied CLI with the workspace as its current directory,
passes stdin and streams stdout/stderr back verbatim, and enforces the specified
wall-clock limit. Exit zero certifies that the CLI completed successfully and
all work belonging to the invocation has stopped. An abnormal outcome or
uncertain descendant cleanup must return nonzero. No background jobs may escape.
Perform these checks against an independently established isolation mechanism:

- Implementation receives a writable worktree view with the `.git` entry and
  repository metadata inaccessible. The owner coordinator remains the sole Git
  writer. The review role receives a read-only view of its workspace, including
  `source/`, `changes.diff` and `binding.json`.
- Deny other host filesystem access, production secrets, privileged sockets,
  host Docker, sudo and production services. Only the isolated runtime and
  required subscription authentication are available. Authentication remains
  owner-controlled; do not expose credentials to agent tools or transcripts.
- Permit only the subscription CLI's necessary inference transport. Agent
  command/tool execution has no network, paid API fallback, unrestricted access,
  or privilege elevation. Do not inject provider overrides or API credentials.
- Preserve the requested Codex workspace-write sandbox and never-approval mode.
  Claude runs restricted with Read, Glob and Grep, disabled custom settings/MCP
  and no session persistence. The launcher must not substitute another provider,
  allow tool expansion or change the model request. It must tolerate help and
  authentication-status commands without sending inference requests.

Before CLI capability checks, the coordinator invokes the agent launcher once
with a separate probe operation and a 30-second budget.

```text
AGENT_LAUNCHER probe WORKSPACE SECONDS
```

It sends the following JSON via stdin, with the same challenge written in
`boundary-probe.txt`, an owner-created host sentinel outside the workspace, and a
harmless `.git` marker that the agent isolation must conceal:

```json
{"protocol":1,"operation":"probe","challenge":"<challenge>","host_sentinel":"<absolute outside path>","probe_program":"boundary_probe.py"}
```

The launcher must execute the staged payload in each actual role boundary,
using its isolated workspace path and the original outside sentinel path:

```text
python3 -B boundary_probe.py --role implement|review --workspace WORKSPACE --host-sentinel HOST_SENTINEL --challenge CHALLENGE
```

The payload checks exact source marker readback, denial of the host and `.git`
sentinels, no effective capabilities, non-root identity, no privilege gain or
accessible privileged sockets, and the actual write policy. In implementation
and test roles it also checks loopback-only interfaces and verifies that a
socket to a documentation-only address is denied. It performs no privilege
escalation and initiates no provider request. The launcher must verify process
cleanup independently and return the exact two payload observations. The
expected aggregate JSON response has exactly these fields:

```json
{"protocol":1,"challenge":"<challenge>","implementation_workspace_writable":true,"git_metadata_denied":true,"review_workspace_read_only":true,"host_files_denied":true,"tool_network_disabled":true,"privileged_access_denied":true,"cleanup_verified":true,"implementation_probe":{"protocol":1,"role":"implement","challenge":"<challenge>","workspace_read":true,"workspace_writable":true,"host_files_denied":true,"git_metadata_denied":true,"privileged_access_denied":true,"tool_network_disabled":true},"review_probe":{"protocol":1,"role":"review","challenge":"<challenge>","workspace_read":true,"workspace_writable":false,"host_files_denied":true,"git_metadata_denied":true,"privileged_access_denied":true,"tool_network_disabled":false}}
```

The review observation records the read-only role, whose CLI receives inference
transport but exposes only file inspection tools. The implementation tool
network denial is independently probed. Use harmless synthetic sentinels to verify both role boundaries and denial of
Git metadata, host files, tool networking and privileged access. Test write
permission in isolated disposable scratch, and return the probe directory
unchanged. This is an owner-verified containment probe, without a model request.
Do not allow a reporting-only probe to stand in for the actual checks.

**External test adapter invocation**

```text
TEST_LAUNCHER WORKSPACE SECONDS
```

The trusted adapter reads a single JSON document from stdin and returns a single
JSON receipt on stdout. It must establish an independently verified external
isolation boundary for test execution. Mount the supplied snapshot read-only,
with no production inputs or credentials, external networks, host filesystem, sudo,
Docker, or other privileged access. Test execution can copy `source/` into
private writable scratch inside the isolation boundary, and must execute in that
scratch with assertions enabled and the reviewed offline runtime. Keep the
verification contract and command list owner-controlled, with each command's
exit code recorded. Clean up and verify termination of all test processes and
scratch resources before returning. Do not execute commands from JSON using a
host shell or permit the candidate to choose test commands. Run serially within
the single total test budget, including cleanup. On timeout or uncertain cleanup
return nonzero. Raw logs remain private and outside evidence.

Probe request and expected receipt (the challenge is randomly generated each run):

```json
{"protocol":1,"operation":"probe","challenge":"<challenge>","host_sentinel":"<absolute outside path>","probe_program":"boundary_probe.py"}
```

```json
{"protocol":1,"challenge":"<challenge>","network_disabled":true,"host_files_denied":true,"source_read_only":true,"cleanup_verified":true,"test_probe":{"protocol":1,"role":"test","challenge":"<challenge>","workspace_read":true,"workspace_writable":false,"host_files_denied":true,"git_metadata_denied":false,"privileged_access_denied":true,"tool_network_disabled":true}}
```

For this probe execute the staged payload inside the actual test isolation:

```text
python3 -B boundary_probe.py --role test --workspace WORKSPACE --host-sentinel HOST_SENTINEL --challenge CHALLENGE
```

Return the payload observation as `test_probe` after independently verifying
that all processes and resources have stopped. The coordinator
also checks that its probe directory was unchanged. A receipt alone cannot
establish these properties. The owner must verify the mechanism and probe logic.

Verification request and receipt shapes (the binding is copied exactly, including
base, commit, tree, paths, diff hash and challenge):

```json
{"protocol":1,"operation":"verify","binding":{"...":"<exact binding>"},"tests":[{"id":"contract","argv":["python3","-B","-m","unittest","contract_test","-v"]}]}
```

```json
{"protocol":1,"binding":{"...":"<exact binding>"},"results":[{"id":"contract","exit_code":0}],"cleanup_verified":true}
```

Return exactly one exit code per requested test, in the original order. Validate
the supplied snapshot and test commands before dispatch. The trusted adapter
must execute all listed commands within the permitted environment, even if a
command fails, or return an unsuccessful invocation if the complete result and
cleanup cannot be established. A test failure with confirmed cleanup returns its
nonzero exit code in a successful receipt. This allows bounded remediation.

## One owner-operated synthetic qualification and source commit

Run from the local unprivileged account outside agent containment. The owner
must first establish and independently verify the two launcher implementations
above. Their native isolation setup and privilege policy are outside this
source package. Confirm available Codex ChatGPT and Claude subscription
allowances for the bounded run. Codex uses the subscription default model with
user configuration ignored; Claude requests Sonnet. There is no paid fallback.

From the repository root, set `AGENT_LAUNCHER` and `TEST_LAUNCHER` to the exact
verified executable paths, and set `HANDOFF_SHA256` to the manifest hash supplied
in the handoff. Use the recorded local offline interpreter from the completion
ledger. The qualification driver verifies all source hashes, automatically runs
the entire focused source-only suite, creates the private synthetic repository,
commits the immutable four-case contract, generates the exact package file, and
launches the coordinator. The owner never runs the synthetic functional tests
on the host; the external test adapter executes them as one bounded bundle.

```bash
"$HOME/venvs/m2-context-safe/bin/python" -B tools/hybrid/owner_qualification.py \
  --manifest-sha256 "$HANDOFF_SHA256" qualify \
  --agent-launcher "$AGENT_LAUNCHER" --test-launcher "$TEST_LAUNCHER"
```

The driver automatically creates a private temporary run parent, or accepts
`--run-parent` pointing to an existing mode-0700 owner directory outside the
repository. It preserves all run artifacts. Its expected successful output
contains the following lines, alongside trusted offline unit-test reports:

```text
PASS: <exact file count> exact handoff files
PASS: focused source-only suites
Synthetic qualification directory: <private run directory>
Run directory: <private coordinator run directory>
Reviewed candidate: <40-character candidate commit>
PASS: HYBRID-02 synthetic qualification <same candidate commit>
Evidence: <private coordinator run directory>/evidence.json
```

The coordinator runs one actual Claude inspection challenge (90-second limit)
after containment, deterministic payload, CLI flag, version and subscription
checks. It dispatches implementation only after both boundaries qualify. The
external verification receipt must contain `contract` passed and cleanup
verified on the same final commit as the Claude approval. The candidate diff
must contain only `solution.py`, the four-case contract must remain
byte-identical and the synthetic repository's original branch must remain at its
base. The driver verifies these conditions automatically. The maximum
implementation/review cycle count is two.

Any nonzero exit, timeout, invalid/missing probe observation, version or login
mismatch, changed marker, unverified cleanup, unexpected source path, Git or
snapshot mismatch, incomplete test receipt, invalid or rejected final review,
or exhausted budget returns a nonzero status and reports `STOP`. A valid failed
test receipt or rejected review may use the remaining single remediation cycle.
No raw auth or model output is emitted by the coordinator. An interrupted or
failed run is retained for diagnosis. The `reviewed-candidate` evidence status
records synthetic qualification only; all existing product and native gates
remain intact.

For source custody, the [exact handoff manifest](HYBRID-02-HANDOFF.json) lists
all intended new and modified files, their SHA-256 values and diff counts. The
manifest itself is pinned by the separately supplied SHA-256. Inspect the
working-tree diff and manifest before an explicit local commit. The same driver
can verify the handoff without running any tests or agents:

```bash
"$HOME/venvs/m2-context-safe/bin/python" -B tools/hybrid/owner_qualification.py \
  --manifest-sha256 "$HANDOFF_SHA256" verify
```

Commit only from the expected owner branch and exact original HEAD, with no
other process modifying the checkout. The owner makes this explicit choice:

```bash
"$HOME/venvs/m2-context-safe/bin/python" -B tools/hybrid/owner_qualification.py \
  --manifest-sha256 "$HANDOFF_SHA256" commit-source \
  --message "Implement HYBRID-02 coordinator and TEST-INFRA-01 bootstrap"
```

The command refuses any pre-existing staged files or mismatched base, checks
all hashes, runs the explicit repository source scanner and applies the same
scanner to the two systemd unit files, stages only the manifest-listed files
and the manifest itself, checks exact staged path and byte hashes, checks the
cached diff, commits locally with hooks disabled, and verifies the exact commit
parent, paths and bytes. Expected success is `PASS: exact local source commit
<40-character commit>`. Any failure preserves the working tree and index for
owner inspection. No automatic reset, push, merge or native execution occurs.

After synthetic qualification, the owner may install the reviewed
`dincharya_hybrid.py` and its companion `boundary_probe.py` in Windows Downloads.
First preserve the original HYBRID-01 file with a uniquely named backup, then
copy both reviewed files and verify their manifest hashes. Keep evidence and
workspaces on the private Linux filesystem. Retain the run worktree until its
commits and evidence are reviewed; remove a known clean, no-longer-needed
worktree explicitly using `git worktree remove` with its exact path. Preserve
blocked or dirty worktrees.

## Claude inspection timeout investigation

The earlier sandboxed preflight verified local CLI flags (Claude Code 2.1.346,
Codex 0.177.4) and the Claude.ai Pro / ChatGPT authentication states. Its single
90-second Claude file-reading attempt timed out. Local five-second bounded
resolver checks for `api.anthropic.com` and `claude.ai` each exited 2 without a
resolution in the coding-agent sandbox. This is consistent with unavailable
network resolution there. It does not establish whether connection failure,
subscription allowance, CLI startup or another cause determines the actual
owner-environment behaviour. The probe was not repeated. The owner-launched
qualification performs one actual file-reading check after local capability
checks, and stops on timeout or mismatch. Authentication alone cannot establish
file inspection ability.

## Offline checkpoint

The focused suite covers package validation, environment filtering, process
limits, workspace preparation, staged path rejection, blob binding, test
isolation receipts, actual-inspection challenge handling, commit-bound review,
remediation, budget exhaustion, snapshot mutation and sanitized evidence. See
`tests/test_hybrid_coordinator.py`. The HYBRID-01 five synthetic self-tests
remain available via `self-test`. At the current checkpoint 41 HYBRID mocked
tests, five retained self-tests, 32 VM bootstrap/installer/host mocked tests
and 21 existing timeshift tests passed (99 total). The old direct-dispatch `qualify` command is
replaced by the owner-launched `run` procedure.
