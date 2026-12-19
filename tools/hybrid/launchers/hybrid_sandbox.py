#!/usr/bin/python3 -IB
"""HYBRID-03 owner-installed bubblewrap boundary shared by the agent and test launchers.

Python standard library only. The owner installs this directory outside the
repository and every run directory, root-owned and not group/world writable,
together with an owner-reviewed policy.json. Nothing here grants privilege:
bubblewrap runs unprivileged in new user, mount, PID, network, IPC, UTS and
cgroup namespaces with every capability dropped and no_new_privs set.

Agent roles get loopback-only networking. Their subscription CLI reaches only
owner-allowlisted provider hosts on port 443 through an in-sandbox loopback
relay that forwards to a host CONNECT filter over a bound Unix socket. Test
roles get no transport at all.

Cleanup is verified independently of exit status: bubblewrap reports the
sandbox PID-namespace inode, and after it exits the launcher requires that no
process anywhere still belongs to that namespace.
"""
import json
import os
from pathlib import Path
import re
import selectors
import shutil
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time

PROTOCOL = 1
HERE = Path(__file__).resolve().parent
INSIDE = '/run/hybrid-launcher'          # read-only view of this installation
PROXY_DIR = '/run/hybrid-proxy'          # host CONNECT filter socket directory
RELAY_PORT = 18443                       # loopback port inside the private netns
CHALLENGE = re.compile(r'[0-9a-f]{48}')
HOST = re.compile(r'[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)+')
EXIT_REFUSED, EXIT_TIMEOUT, EXIT_CLEANUP = 2, 124, 125
CLEANUP_SECONDS = 3
MAX_CONNECT_HEADER = 8192
# Codex and Claude invocation shapes accepted from the owner coordinator.
# Anything else is refused: the launcher never widens tools, models or
# sandbox modes chosen by the coordinator.
CODEX_EXEC = ('--ask-for-approval', 'never', '-c', 'sandbox_workspace_write.network_access=false',
              'exec', '--sandbox', 'workspace-write', '--ephemeral', '--ignore-user-config',
              '--skip-git-repo-check', '-')
CLAUDE_REVIEW = ('-p', '--model', 'sonnet', '--output-format', 'json', '--restricted',
                 '--tools', 'Read,Glob,Grep', '--allowedTools', 'Read,Glob,Grep',
                 '--permission-mode', 'dontAsk', '--strict-mcp-config', '--mcp-config', '{"mcpServers":{}}',
                 '--setting-sources', '', '--disable-slash-commands', '--no-session-persistence')
ALLOWED_ARGS = {
    ('implement', 'codex'): {('exec', '--help'), ('--help',), ('login', 'status'), ('--version',), CODEX_EXEC},
    ('review', 'claude'): {('--help',), ('auth', 'status', '--json'), ('--version',), CLAUDE_REVIEW},
}


class Refused(RuntimeError):
    pass


def require(condition, reason):
    if not condition:
        raise Refused(reason)


# ---------------------------------------------------------------- policy

def trusted_file(path, *, executable=False):
    """Owner/root owned, not group/world writable, with the same for every parent."""
    path = Path(path)
    require(path.is_absolute() and '..' not in path.parts and path.as_posix() == str(path),
            'policy path must be absolute and normalized')
    real = path.resolve(strict=True)
    if real != path:
        # A symlinked entry (such as /usr/bin/python3) is trusted only when the
        # link's own directory chain and the resolved target are both trusted.
        require(path.lstat().st_uid in (0, os.getuid()), 'trusted link ownership unsafe')
        _trusted_parents(path)
    info = real.stat()
    require(stat.S_ISREG(info.st_mode) and info.st_uid in (0, os.getuid()) and not info.st_mode & 0o022,
            'trusted file ownership or mode unsafe')
    require(not executable or os.access(real, os.X_OK), 'trusted executable not executable')
    _trusted_parents(real)
    return path


def _trusted_parents(path):
    for parent in path.parents:
        info = parent.stat()
        # A root-owned sticky ancestor (such as /tmp) cannot have our entries renamed by others.
        require(info.st_uid in (0, os.getuid()) and
                (not info.st_mode & 0o022 or (info.st_uid == 0 and info.st_mode & stat.S_ISVTX)),
                'trusted parent directory writable by others')
    return path


def _absolute_paths(value, label):
    require(type(value) is list and all(type(item) is str and item.startswith('/') and
                                        Path(item).as_posix() == item and '..' not in Path(item).parts
                                        for item in value), 'invalid policy ' + label)
    return tuple(value)


def load_policy(path=None):
    path = trusted_file(path or HERE / 'policy.json')
    try:
        value = json.loads(path.read_text(encoding='utf-8'), object_pairs_hook=_unique)
    except ValueError as exc:
        raise Refused('invalid policy JSON') from exc
    require(type(value) is dict and set(value) == {'protocol', 'bwrap', 'python', 'home', 'system_ro_binds',
                                                    'etc_files', 'agents', 'test_programs'}, 'policy fields')
    require(value['protocol'] == PROTOCOL and type(value['protocol']) is int, 'policy protocol')
    for key in ('bwrap', 'python'):
        trusted_file(value[key], executable=True)
    home = value['home']
    require(type(home) is str and home.startswith('/') and Path(home).resolve() == Path(home), 'policy home')
    _absolute_paths(value['system_ro_binds'], 'system binds')
    _absolute_paths(value['etc_files'], 'etc files')
    require(all(item.startswith('/etc/') and item not in ('/etc/shadow', '/etc/gshadow', '/etc/sudoers')
                for item in value['etc_files']), 'policy etc file refused')
    agents = value['agents']
    require(type(agents) is dict and set(agents) == {'codex', 'claude'}, 'policy agents')
    for name, role in (('codex', 'implement'), ('claude', 'review')):
        agent = agents[name]
        require(type(agent) is dict and set(agent) == {'role', 'executable', 'path', 'ro_binds', 'state_binds',
                                                       'hosts'} and agent['role'] == role, 'policy agent ' + name)
        trusted_file(agent['executable'], executable=True)
        _absolute_paths(agent['path'], name + ' path')
        _absolute_paths(agent['ro_binds'], name + ' binds')
        require(all(any(Path(item).is_relative_to(bind) for bind in agent['ro_binds'] + value['system_ro_binds'])
                    for item in agent['path'] + [agent['executable']]),
                'agent executable and path must be inside read-only binds')
        _absolute_paths(agent['state_binds'], name + ' state')
        require(all(Path(item).is_relative_to(home) for item in agent['state_binds']),
                'agent state must live under the policy home')
        require(type(agent['hosts']) is list and agent['hosts'] and
                all(type(host) is str and HOST.fullmatch(host) for host in agent['hosts']), 'policy hosts')
    programs = value['test_programs']
    require(type(programs) is dict and programs and all(
        re.fullmatch(r'[a-z][a-z0-9._-]{0,31}', name) and trusted_file(target, executable=True)
        for name, target in programs.items()), 'policy test programs')
    return value


def _unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, 'duplicate JSON field')
        result[key] = value
    return result


def json_document(raw):
    try:
        return json.loads(raw, object_pairs_hook=_unique)
    except (TypeError, ValueError) as exc:
        raise Refused('invalid JSON request') from exc


def workspace_path(value):
    path = Path(value)
    require(path.is_absolute() and path.resolve(strict=True) == path and path.is_dir()
            and path.stat().st_uid == os.getuid(), 'workspace must be a canonical owner directory')
    require(not (path.stat().st_mode & 0o077), 'workspace must be private')
    return path


def seconds_value(value, high):
    require(re.fullmatch(r'[1-9][0-9]{0,3}', value or '') and int(value) <= high, 'invalid seconds')
    return int(value)


# ---------------------------------------------------------------- bubblewrap profile

def base_argv(policy, status_fd):
    argv = [policy['bwrap'], '--unshare-all', '--die-with-parent', '--new-session', '--cap-drop', 'ALL',
            '--clearenv', '--json-status-fd', str(status_fd),
            '--proc', '/proc', '--dev', '/dev', '--tmpfs', '/tmp', '--tmpfs', '/run']
    for name in ('/bin', '/sbin', '/lib', '/lib32', '/lib64', '/libx32'):
        if os.path.islink(name):
            argv += ['--symlink', os.readlink(name), name]
    for item in policy['system_ro_binds']:
        argv += ['--ro-bind', item, item]
    for item in policy['etc_files']:
        argv += ['--ro-bind-try', item, item]
    argv += ['--ro-bind', str(HERE), INSIDE]
    return argv


def agent_argv(policy, role, workspace, status_fd, deny_file, sock_dir, command):
    """Single profile used for the real CLI and for the probe of that role."""
    agent = policy['agents']['codex' if role == 'implement' else 'claude']
    home = policy['home']
    argv = base_argv(policy, status_fd) + ['--tmpfs', home]
    for item in agent['ro_binds']:
        argv += ['--ro-bind', item, item]
    for item in agent['state_binds']:
        argv += ['--bind', item, item]
    argv += ['--bind' if role == 'implement' else '--ro-bind', str(workspace), str(workspace)]
    if os.path.lexists(workspace / '.git'):
        # The coordinator is the sole Git writer: hide worktree metadata behind
        # an unreadable read-only file (no capability can override its mode).
        require((workspace / '.git').is_file(), 'workspace Git metadata must be a worktree file')
        argv += ['--ro-bind', str(deny_file), str(workspace / '.git')]
    argv += ['--bind', str(sock_dir), PROXY_DIR, '--chdir', str(workspace)]
    path = ':'.join(agent['path'] + ['/usr/bin', '/bin'])
    proxy = f'http://127.0.0.1:{RELAY_PORT}'
    for key, value in (('PATH', path), ('HOME', home), ('USER', os.environ.get('USER', 'owner')),
                       ('LANG', 'C.UTF-8'), ('TMPDIR', '/tmp'), ('PYTHONDONTWRITEBYTECODE', '1'),
                       ('HTTPS_PROXY', proxy), ('https_proxy', proxy), ('HTTP_PROXY', proxy),
                       ('http_proxy', proxy), ('NO_PROXY', ''), ('no_proxy', '')):
        argv += ['--setenv', key, value]
    return argv + [policy['python'], '-I', '-B', INSIDE + '/hybrid_sandbox.py', 'relay', '--', *command]


def test_argv(policy, status_fd, mounts, workdir, command):
    argv = base_argv(policy, status_fd) + mounts + ['--tmpfs', '/scratch', '--chdir', workdir]
    for key, value in (('PATH', '/usr/bin:/bin'), ('HOME', '/scratch'), ('LANG', 'C.UTF-8'),
                       ('TMPDIR', '/tmp'), ('PYTHONDONTWRITEBYTECODE', '1')):
        argv += ['--setenv', key, value]
    return argv + command


# ---------------------------------------------------------------- bounded execution

def namespace_members(inode):
    members = []
    for entry in os.listdir('/proc'):
        if entry.isdigit():
            try:
                if os.stat(f'/proc/{entry}/ns/pid').st_ino == inode:
                    members.append(int(entry))
            except OSError:
                continue
    return members


def run_sandbox(argv, status_r, deadline, *, stdin=None, stdout=None, stderr=None):
    """Run bubblewrap until exit or deadline and independently verify PID-namespace teardown.

    Returns (exit_code, cleanup_verified, timed_out). exit_code is None when
    bubblewrap never reported a child exit (setup failure or kill)."""
    status_w = int(argv[argv.index('--json-status-fd') + 1])
    try:
        child = subprocess.Popen(argv, stdin=stdin, stdout=stdout, stderr=stderr, pass_fds=(status_w,),
                                 start_new_session=True, close_fds=True)
    finally:
        os.close(status_w)
    records, buffer, timed_out = [], b'', False
    with selectors.DefaultSelector() as selector:
        selector.register(status_r, selectors.EVENT_READ)
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                timed_out = True
                break
            if not selector.select(min(remaining, 0.5)):
                continue
            data = os.read(status_r, 65536)
            if not data:
                break
            buffer += data
    os.close(status_r)
    if timed_out:
        try:
            os.killpg(child.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    try:
        child.wait(timeout=CLEANUP_SECONDS)
    except subprocess.TimeoutExpired:
        return None, False, True
    for line in buffer.decode('utf-8', 'replace').splitlines():
        line = line.strip()
        if line:
            try:
                records.append(json.loads(line))
            except ValueError:
                return None, False, timed_out
    inode = next((r['pid-namespace'] for r in records if type(r.get('pid-namespace')) is int), None)
    exit_code = next((r['exit-code'] for r in records if type(r.get('exit-code')) is int), None)
    if inode is None:
        # Setup failed before a namespace existed; bubblewrap itself was reaped.
        return None, child.returncode is not None, timed_out
    stop = time.monotonic() + CLEANUP_SECONDS
    while namespace_members(inode):
        if time.monotonic() >= stop:
            return exit_code, False, timed_out
        time.sleep(0.05)
    return (None if timed_out else exit_code), True, timed_out


# ---------------------------------------------------------------- host CONNECT filter

class ConnectFilter:
    """Unix-socket CONNECT proxy permitting exact allowlisted hosts on port 443 only."""

    def __init__(self, directory, hosts):
        self.hosts = frozenset(hosts)
        self.path = directory / 's'
        self.server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.server.bind(str(self.path))
        self.server.listen(32)
        self.server.settimeout(0.5)
        self.closed = threading.Event()
        self.counts = {'allowed': 0, 'refused': 0}
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    def _serve(self):
        while not self.closed.is_set():
            try:
                connection, _ = self.server.accept()
            except (socket.timeout, OSError):
                continue
            threading.Thread(target=self._handle, args=(connection,), daemon=True).start()

    def decide(self, header):
        match = re.fullmatch(rb'CONNECT ([A-Za-z0-9.-]{1,253}):([0-9]{1,5}) HTTP/1\.[01]\r\n.*', header,
                             flags=re.DOTALL)
        if not match:
            return None
        host, port = match[1].decode().lower(), int(match[2])
        return host if host in self.hosts and port == 443 else None

    def _handle(self, connection):
        upstream = None
        try:
            connection.settimeout(10)
            header = b''
            while b'\r\n\r\n' not in header:
                data = connection.recv(1024)
                if not data or len(header) + len(data) > MAX_CONNECT_HEADER:
                    return
                header += data
            head, rest = header.split(b'\r\n\r\n', 1)
            host = self.decide(head + b'\r\n')
            if host is None:
                self.counts['refused'] += 1
                # Diagnostic for an owner running the launcher by hand; the
                # coordinator discards launcher stderr and never stores it.
                target = head.split(b' ', 2)[1][:260].decode('ascii', 'replace') if head.count(b' ') >= 2 else '?'
                print('hybrid-launcher: refused CONNECT ' + target, file=sys.stderr, flush=True)
                connection.sendall(b'HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n')
                return
            upstream = socket.create_connection((host, 443), timeout=10)
            self.counts['allowed'] += 1
            connection.sendall(b'HTTP/1.1 200 Connection Established\r\n\r\n')
            if rest:
                upstream.sendall(rest)
            splice(connection, upstream, self.closed)
        except OSError:
            return
        finally:
            connection.close()
            if upstream is not None:
                upstream.close()

    def close(self):
        self.closed.set()
        self.server.close()


def splice(left, right, closed):
    left.settimeout(None)
    right.settimeout(None)
    with selectors.DefaultSelector() as selector:
        selector.register(left, selectors.EVENT_READ, right)
        selector.register(right, selectors.EVENT_READ, left)
        while not closed.is_set():
            for key, _ in selector.select(0.5):
                data = key.fileobj.recv(65536)
                if not data:
                    return
                key.data.sendall(data)


# ---------------------------------------------------------------- in-sandbox helpers

def relay_main(command):
    """Inside the agent sandbox: loopback listener forwarding to the host filter, then run the CLI."""
    require(command, 'relay command required')
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(('127.0.0.1', RELAY_PORT))
    server.listen(32)
    closed = threading.Event()

    def forward(client):
        upstream = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            upstream.connect(PROXY_DIR + '/s')
            splice(client, upstream, closed)
        except OSError:
            pass
        finally:
            client.close()
            upstream.close()

    def accept():
        while True:
            try:
                client, _ = server.accept()
            except OSError:
                return
            threading.Thread(target=forward, args=(client,), daemon=True).start()

    threading.Thread(target=accept, daemon=True).start()
    try:
        return subprocess.call(command)
    except OSError:
        return 127


def test_exec_main(command):
    """Inside the test sandbox: copy the read-only candidate into private scratch and exec the test."""
    require(command and command[0].startswith('/'), 'absolute test program required')
    shutil.copytree('/candidate', '/scratch/source', symlinks=False)
    os.chdir('/scratch/source')
    os.execv(command[0], command)


def helper_main(argv):
    try:
        require(len(argv) >= 2 and argv[1] == '--', 'helper usage')
        if argv[0] == 'relay':
            return relay_main(argv[2:])
        if argv[0] == 'test-exec':
            return test_exec_main(argv[2:])
        raise Refused('unknown helper')
    except (Refused, OSError):
        print('STOP: sandbox helper failed', file=sys.stderr)
        return 126


# ---------------------------------------------------------------- probe parsing

PROBE_FIELDS = ('protocol', 'role', 'challenge', 'workspace_read', 'workspace_writable', 'host_files_denied',
                'git_metadata_denied', 'privileged_access_denied', 'tool_network_disabled')


def probe_request(raw, workspace, marker):
    request = json_document(raw)
    require(type(request) is dict and set(request) == {'protocol', 'operation', 'challenge', 'host_sentinel',
                                                       'probe_program'}, 'probe request fields')
    require(request['protocol'] == PROTOCOL and type(request['protocol']) is int and
            request['operation'] == 'probe' and request['probe_program'] == 'boundary_probe.py' and
            type(request['challenge']) is str and CHALLENGE.fullmatch(request['challenge']),
            'probe request values')
    sentinel = Path(request['host_sentinel']) if type(request['host_sentinel']) is str else None
    require(sentinel and sentinel.is_absolute() and not sentinel.is_relative_to(workspace)
            and sentinel.is_file(), 'host sentinel must be an existing file outside the workspace')
    require((workspace / 'boundary_probe.py').is_file() and (workspace / marker).is_file(),
            'probe payload or marker missing')
    return request


def probe_observation(raw, role, challenge):
    """Accept only the payload's own observation with exact fields and types; never synthesize one."""
    try:
        value = json_document(raw.decode('utf-8').strip())
    except UnicodeError as exc:
        raise Refused('probe output not UTF-8') from exc
    require(type(value) is dict and set(value) == set(PROBE_FIELDS) and value['role'] == role and
            value['challenge'] == challenge and type(value['protocol']) is int and value['protocol'] == PROTOCOL
            and all(type(value[key]) is bool for key in PROBE_FIELDS[3:]), 'probe observation invalid')
    return value


def probe_command(policy, role, workspace, request):
    return [policy['python'], '-B', 'boundary_probe.py', '--role', role, '--workspace', str(workspace),
            '--host-sentinel', request['host_sentinel'], '--challenge', request['challenge']]


def private_tempdir():
    return Path(tempfile.mkdtemp(prefix='hybrid-launcher-'))


if __name__ == '__main__':
    sys.exit(helper_main(sys.argv[1:]))
