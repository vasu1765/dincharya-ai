#!/usr/bin/python3 -IB
"""HYBRID-03 owner-installed bubblewrap boundary shared by the agent and test launchers.

Python standard library only. The owner installs this directory outside the
repository and every run directory, root-owned and not group/world writable,
together with an owner-reviewed policy.json (protocol 2). Nothing here grants
privilege: bubblewrap runs unprivileged in new user, mount, PID, network, IPC,
UTS and cgroup namespaces with every capability dropped and no_new_privs set.

Controls (review findings H03-01..H03-10 of the HYBRID-03 cycle):
- Subscription state is a dedicated, owner-created login-only directory per
  CLI mounted at a fixed path; the owner's ordinary CLI homes are never
  mounted. Its structure is checked before and after every invocation and any
  API-key configuration is refused. No API key can enter through the cleared
  environment. Account-level paid overage cannot be enforced locally; see
  docs/engineering/HYBRID-04.md.
- Every executed or imported file (launchers, modules, policy, bubblewrap,
  interpreter, CLI trees) is bound by content at `binding` time and by an
  inode/ctime fingerprint on every later invocation.
- Mount sources are canonical and trusted; bind targets never overlap.
- Teardown verification walks each process's PID-namespace ancestry, so
  nested namespaces are covered; if inspection is unavailable it fails closed.
- Test completion is reported by a trusted in-sandbox runner with a nonce and
  exact case counts; a zero exit status alone never passes.
- The CONNECT filter parses strictly and bounds concurrency, idle time, bytes
  and teardown.
"""
import errno
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import resource
import selectors
import shutil
import signal
import socket
import stat
import subprocess
import sys
import sysconfig
import tempfile
import threading
import time

PROTOCOL = 1                             # coordinator <-> launcher message protocol
POLICY_PROTOCOL = 2
HERE = Path(__file__).resolve().parent
INSIDE = '/run/hybrid-launcher'          # read-only view of this installation
PROXY_DIR = '/run/hybrid-proxy'          # host CONNECT filter socket directory
AUTH_INSIDE = '/run/hybrid-auth'         # dedicated subscription state, one subdirectory per CLI
HOME_INSIDE = '/run/hybrid-home'
AUTH_MARKER = '.dincharya-hybrid-auth'
RELAY_PORT = 18443                       # loopback port inside the private netns
CHALLENGE = re.compile(r'[0-9a-f]{48}')
HOST = re.compile(r'[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)+')
EXIT_REFUSED, EXIT_TIMEOUT, EXIT_CLEANUP, EXIT_AUTH = 2, 124, 125, 126
CLEANUP_SECONDS = 3
FILE_SIZE_LIMIT = 1 << 30                # RLIMIT_FSIZE for every sandboxed process
TMPFS_BYTES = {'/tmp': 2 << 30, '/run': 16 << 20, HOME_INSIDE: 512 << 20, '/scratch': 2 << 30}
MAX_CONNECT_HEADER = 8192
MAX_HEADER_LINES = 32
MAX_CONNECTIONS = 16
IDLE_SECONDS = 120
CONNECTION_BYTES = 256 << 20
FILTER_BYTES = 4 << 30
MAX_RESULT_BYTES = 1 << 20
FINGERPRINT_ENV = 'HYBRID_BINDING_FINGERPRINT'
NS_GET_PARENT = 0xB702                   # _IO(0xb7, 0x2)
# Codex and Claude invocation shapes accepted from the owner coordinator.
# Anything else is refused: the launcher never widens tools, models, login
# methods or sandbox modes chosen by the coordinator.
CODEX_EXEC = ('--ask-for-approval', 'never', '-c', 'sandbox_workspace_write.network_access=false',
              '-c', 'forced_login_method="chatgpt"',
              'exec', '--sandbox', 'workspace-write', '--ephemeral', '--ignore-user-config',
              '--skip-git-repo-check', '-')
AUTH_DENY = ','.join(f'{tool}(/{AUTH_INSIDE}/**)' for tool in ('Read', 'Glob', 'Grep'))
CLAUDE_REVIEW = ('-p', '--model', 'sonnet', '--output-format', 'json', '--restricted',
                 '--tools', 'Read,Glob,Grep', '--allowedTools', 'Read,Glob,Grep',
                 '--disallowedTools', AUTH_DENY,
                 '--permission-mode', 'dontAsk', '--strict-mcp-config', '--mcp-config', '{"mcpServers":{}}',
                 '--setting-sources', '', '--settings', '{"forceLoginMethod":"claudeai"}',
                 '--disable-slash-commands', '--no-session-persistence')
ALLOWED_ARGS = {
    ('implement', 'codex'): {('exec', '--help'), ('--help',), ('login', 'status'), ('--version',), CODEX_EXEC},
    ('review', 'claude'): {('--help',), ('auth', 'status', '--json'), ('--version',), CLAUDE_REVIEW},
}
UNITTEST_NAME = re.compile(r'[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)*')


class Refused(RuntimeError):
    pass


class Terminated(BaseException):
    """Raised from SIGTERM/SIGINT/SIGHUP so sandbox teardown still runs and is verified."""


def require(condition, reason):
    if not condition:
        raise Refused(reason)


def install_termination_handlers():
    def terminate(signum, frame):
        raise Terminated(signum)
    for signum in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(signum, terminate)


def limit_resources():
    """Inherited by bubblewrap and everything inside it."""
    resource.setrlimit(resource.RLIMIT_FSIZE, (FILE_SIZE_LIMIT, FILE_SIZE_LIMIT))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


# ---------------------------------------------------------------- trust and policy

def _trusted_parents(path):
    for parent in path.parents:
        info = parent.stat()
        # A root-owned sticky ancestor (such as /tmp) cannot have our entries renamed by others.
        require(info.st_uid in (0, os.getuid()) and
                (not info.st_mode & 0o022 or (info.st_uid == 0 and info.st_mode & stat.S_ISVTX)),
                'trusted parent directory writable by others')
    return path


def trusted_file(path, *, executable=False):
    """Owner/root owned, not group/world writable, with the same for every parent."""
    path = Path(path)
    require(path.is_absolute() and '..' not in path.parts and path.as_posix() == str(path),
            'policy path must be absolute and normalized')
    try:
        real = path.resolve(strict=True)
    except OSError as exc:
        raise Refused('trusted file missing or unresolvable') from exc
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


def trusted_source(path):
    """A bind source: canonical (no symlink anywhere), trusted, file or directory."""
    path = Path(path)
    try:
        canonical = path.resolve(strict=True)
    except OSError as exc:
        raise Refused('bind source missing or unresolvable') from exc
    require(path.is_absolute() and canonical == path, 'bind source must be canonical')
    info = path.stat()
    require((stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode)) and info.st_uid in (0, os.getuid())
            and not info.st_mode & 0o022, 'bind source ownership or mode unsafe')
    _trusted_parents(path)
    return path


def _absolute_paths(value, label):
    require(type(value) is list and all(type(item) is str and item.startswith('/') and
                                        Path(item).as_posix() == item and '..' not in Path(item).parts
                                        for item in value), 'invalid policy ' + label)
    return tuple(value)


def _overlaps(a, b):
    a, b = Path(a), Path(b)
    return a == b or a.is_relative_to(b) or b.is_relative_to(a)


def auth_directory(path, name):
    """Dedicated login-only state: never the owner's ordinary CLI home."""
    path = trusted_source(path)
    info = path.stat()
    require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid() and not info.st_mode & 0o077,
            name + ' auth directory must be a private owner directory')
    home = Path.home().resolve()
    for ordinary in (home, home / '.codex', home / '.claude', home / '.claude.json', home / '.config', HERE):
        require(path != ordinary and not ordinary.is_relative_to(path) and
                (ordinary == home or not path.is_relative_to(ordinary)),
                name + ' auth directory overlaps an ordinary CLI location or the launcher')
    marker = path / AUTH_MARKER
    require(marker.is_file() and not marker.is_symlink() and marker.stat().st_uid == os.getuid(),
            name + ' auth directory is not marked as dedicated hybrid state')
    return path


def load_policy(path=None):
    path = trusted_file(path or HERE / 'policy.json')
    try:
        value = json.loads(path.read_text(encoding='utf-8'), object_pairs_hook=_unique)
    except ValueError as exc:
        raise Refused('invalid policy JSON') from exc
    require(type(value) is dict and set(value) == {'protocol', 'bwrap', 'python', 'system_ro_binds',
                                                    'etc_files', 'agents', 'test_programs'}, 'policy fields')
    require(value['protocol'] == POLICY_PROTOCOL and type(value['protocol']) is int, 'policy protocol')
    for key in ('bwrap', 'python'):
        trusted_file(value[key], executable=True)
    for item in _absolute_paths(value['system_ro_binds'], 'system binds'):
        trusted_source(item)
        require(Path(item).stat().st_uid == 0, 'system bind must be root-owned')
    _absolute_paths(value['etc_files'], 'etc files')
    require(all(item.startswith('/etc/') and item not in ('/etc/shadow', '/etc/gshadow', '/etc/sudoers')
                for item in value['etc_files']), 'policy etc file refused')
    agents = value['agents']
    require(type(agents) is dict and set(agents) == {'codex', 'claude'}, 'policy agents')
    for name, role in (('codex', 'implement'), ('claude', 'review')):
        agent = agents[name]
        require(type(agent) is dict and set(agent) == {'role', 'executable', 'path', 'ro_binds', 'auth_dir',
                                                       'hosts'} and agent['role'] == role, 'policy agent ' + name)
        trusted_file(agent['executable'], executable=True)
        _absolute_paths(agent['path'], name + ' path')
        for item in _absolute_paths(agent['ro_binds'], name + ' binds'):
            trusted_source(item)
        require(all(any(Path(item).is_relative_to(bind) for bind in agent['ro_binds'] + value['system_ro_binds'])
                    for item in agent['path'] + [agent['executable']]),
                'agent executable and path must be inside read-only binds')
        require(type(agent['auth_dir']) is str, 'policy auth directory')
        auth_directory(agent['auth_dir'], name)
        require(not any(_overlaps(agent['auth_dir'], bind) for bind in
                        agent['ro_binds'] + value['system_ro_binds'] + [value['bwrap'], value['python']]),
                name + ' auth directory overlaps a read-only bind')
        require(type(agent['hosts']) is list and agent['hosts'] and
                all(type(host) is str and HOST.fullmatch(host) for host in agent['hosts']), 'policy hosts')
    require(not _overlaps(agents['codex']['auth_dir'], agents['claude']['auth_dir']),
            'agents must have separate auth directories')
    programs = value['test_programs']
    require(type(programs) is dict and programs and all(
        re.fullmatch(r'[a-z][a-z0-9._-]{0,31}', name) and trusted_file(target, executable=True)
        for name, target in programs.items()), 'policy test programs')
    validate_binds(value, 'implement')
    validate_binds(value, 'review')
    validate_binds(value, 'test')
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


# ---------------------------------------------------------------- subscription state (H03-01)

API_KEY_FIELD = re.compile(r'(?i)(api[_-]?key|apikeyhelper|primaryapikey|auth[_-]?token|base[_-]?url)')


def _private_json(path):
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid() and not info.st_mode & 0o077,
            'subscription state file must be a private owner file')
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (UnicodeError, ValueError) as exc:
        raise Refused('subscription state file is not JSON') from exc


def _has_text(value, depth=0):
    if depth > 8:
        return True
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, dict):
        return any(_has_text(item, depth + 1) for item in value.values())
    if isinstance(value, list):
        return any(_has_text(item, depth + 1) for item in value)
    return False


def _api_key_fields(value, depth=0):
    """Names of fields that would configure API-key or endpoint billing and hold any text."""
    found = []
    if depth > 8:
        return ['depth']
    if isinstance(value, dict):
        for key, item in value.items():
            if API_KEY_FIELD.search(str(key)) and _has_text(item):
                found.append(str(key))
            found += _api_key_fields(item, depth + 1)
    elif isinstance(value, list):
        for item in value:
            found += _api_key_fields(item, depth + 1)
    return found


def check_subscription_state(name, directory):
    """Structure-only checks; values are never printed, logged or returned."""
    directory = Path(directory)
    if name == 'codex':
        auth = _private_json(directory / 'auth.json')
        require(type(auth) is dict and isinstance(auth.get('tokens'), dict) and auth['tokens'],
                'Codex state is not a ChatGPT subscription login')
        require(str(auth.get('auth_mode', 'chatgpt')).lower() not in ('apikey', 'api_key', 'api-key'),
                'Codex state uses API-key authentication')
        require(not _api_key_fields({k: v for k, v in auth.items() if k != 'tokens'}),
                'Codex state contains an API key')
        require(not (directory / 'config.toml').exists() or
                not re.search(r'(?im)^\s*(model_provider|model_providers|base_url|env_key|api_key)',
                              (directory / 'config.toml').read_text(encoding='utf-8', errors='replace')),
                'Codex state configures a provider or key')
    else:
        credentials = _private_json(directory / '.credentials.json')
        require(type(credentials) is dict and isinstance(credentials.get('claudeAiOauth'), dict),
                'Claude state is not a claude.ai subscription login')
        require(not _api_key_fields({k: v for k, v in credentials.items() if k != 'claudeAiOauth'}),
                'Claude state contains an API key')
        for extra in ('.claude.json', 'settings.json', 'settings.local.json'):
            if (directory / extra).exists():
                value = _private_json(directory / extra) if extra == '.claude.json' else \
                    json.loads((directory / extra).read_text(encoding='utf-8'))
                require(not _api_key_fields(value) and not (isinstance(value, dict) and value.get('env')),
                        'Claude state configures an API key, helper or environment')
    return True


# ---------------------------------------------------------------- binding (H03-02)

def _walk(path):
    path = Path(path)
    if path.is_symlink() or not path.is_dir():
        yield path
        return
    for root, dirs, files in os.walk(path, followlinks=False):
        dirs.sort()
        for name in sorted(files) + sorted(d for d in dirs if os.path.islink(os.path.join(root, d))):
            yield Path(root) / name


def binding_files(policy, kind):
    files = [('launcher', HERE / name) for name in ('agent_launcher.py', 'test_launcher.py', 'hybrid_sandbox.py')]
    files += [('policy', HERE / 'policy.json'),
              ('bwrap', Path(policy['bwrap']).resolve()), ('python', Path(policy['python']).resolve())]
    # The whole standard library (including cached bytecode, which -B still
    # reads) rather than the modules imported so far: lazily imported modules
    # are then bound as well. -I keeps user site-packages off sys.path.
    roots = sorted({Path(sysconfig.get_path(name)).resolve() for name in ('stdlib', 'platstdlib')})
    for root in roots:
        files += [('stdlib', item) for item in _walk(root)]
    for module in list(sys.modules.values()):
        location = getattr(module, '__file__', None)
        if location and not any(Path(location).resolve().is_relative_to(root) for root in roots):
            files.append(('module', Path(location).resolve()))
    if kind == 'agent':
        for name in ('codex', 'claude'):
            agent = policy['agents'][name]
            files.append((name, Path(agent['executable']).resolve()))
            for bind in agent['ro_binds']:
                files += [(name, item) for item in _walk(bind)]
    else:
        files += [('test-program', Path(target).resolve()) for target in policy['test_programs'].values()]
    seen, unique = set(), []
    for label, path in files:
        if path not in seen:
            seen.add(path)
            unique.append((label, path))
    return unique


def _fingerprint_entry(label, path):
    info = path.lstat()
    link = os.readlink(path) if stat.S_ISLNK(info.st_mode) else ''
    return [label, str(path), info.st_dev, info.st_ino, info.st_size, info.st_mode, info.st_uid,
            info.st_mtime_ns, info.st_ctime_ns, link]


def fingerprint(policy, kind):
    """Cheap per-invocation binding: any content change or utime updates ctime."""
    entries = [_fingerprint_entry(label, path) for label, path in binding_files(policy, kind)]
    return hashlib.sha256(json.dumps(entries, separators=(',', ':')).encode()).hexdigest()


def binding(policy, kind):
    content = []
    for label, path in binding_files(policy, kind):
        info = path.lstat()
        if stat.S_ISREG(info.st_mode):
            with path.open('rb') as handle:
                content.append([label, str(path), hashlib.file_digest(handle, 'sha256').hexdigest()])
        else:
            content.append([label, str(path), 'link:' + os.readlink(path)])
    return {'protocol': PROTOCOL, 'kind': kind, 'file_count': len(content),
            'content_sha256': hashlib.sha256(json.dumps(content, separators=(',', ':')).encode()).hexdigest(),
            'fingerprint_sha256': fingerprint(policy, kind)}


def verify_binding(policy, kind, environ=os.environ):
    expected = environ.get(FINGERPRINT_ENV, '')
    require(re.fullmatch(r'[0-9a-f]{64}', expected), 'launcher binding fingerprint not supplied')
    require(fingerprint(policy, kind) == expected, 'launcher, policy or execution dependency changed')


def validate_binds(policy, role, workspace=None):
    """Bind targets never overlap one another, the reserved mounts or the workspace."""
    targets = [(item, item) for item in policy['system_ro_binds']]
    targets += [(item, item) for item in policy['etc_files']]
    if role in ('implement', 'review'):
        agent = policy['agents']['codex' if role == 'implement' else 'claude']
        targets += [(item, item) for item in agent['ro_binds']]
    for _, target in targets:
        for reserved in ('/proc', '/dev', '/tmp', '/run', '/scratch', '/candidate', HOME_INSIDE):
            require(not _overlaps(target, reserved), 'bind target overlaps a reserved mount')
    for index, (_, first) in enumerate(targets):
        for _, second in targets[index + 1:]:
            require(not _overlaps(first, second), 'bind targets overlap')
    if workspace is not None:
        require(not any(_overlaps(target, workspace) for _, target in targets),
                'workspace overlaps a policy bind')
        require(not _overlaps(workspace, HERE), 'workspace overlaps the launcher installation')
    return True


# ---------------------------------------------------------------- bubblewrap profile

def base_argv(policy, status_fd, *, nested_userns):
    argv = [policy['bwrap'], '--unshare-all', '--die-with-parent', '--new-session', '--cap-drop', 'ALL',
            '--clearenv', '--json-status-fd', str(status_fd)]
    if not nested_userns:
        argv += ['--unshare-user', '--disable-userns', '--assert-userns-disabled']
    argv += ['--proc', '/proc', '--dev', '/dev', '--size', str(TMPFS_BYTES['/tmp']), '--tmpfs', '/tmp',
             '--size', str(TMPFS_BYTES['/run']), '--tmpfs', '/run']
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
    name = 'codex' if role == 'implement' else 'claude'
    agent = policy['agents'][name]
    validate_binds(policy, role, workspace)
    # Codex's own Linux sandbox uses bubblewrap and needs nested user namespaces;
    # the read-only reviewer does not.
    argv = base_argv(policy, status_fd, nested_userns=role == 'implement')
    argv += ['--size', str(TMPFS_BYTES[HOME_INSIDE]), '--tmpfs', HOME_INSIDE]
    for item in agent['ro_binds']:
        argv += ['--ro-bind', item, item]
    argv += ['--bind', agent['auth_dir'], f'{AUTH_INSIDE}/{name}']
    argv += ['--bind' if role == 'implement' else '--ro-bind', str(workspace), str(workspace)]
    if os.path.lexists(workspace / '.git'):
        # The coordinator is the sole Git writer: hide worktree metadata behind
        # an unreadable read-only file (no capability can override its mode).
        require((workspace / '.git').is_file(), 'workspace Git metadata must be a worktree file')
        argv += ['--ro-bind', str(deny_file), str(workspace / '.git')]
    argv += ['--bind', str(sock_dir), PROXY_DIR, '--chdir', str(workspace)]
    path = ':'.join(agent['path'] + ['/usr/bin', '/bin'])
    proxy = f'http://127.0.0.1:{RELAY_PORT}'
    state = ('CODEX_HOME', f'{AUTH_INSIDE}/codex') if name == 'codex' else \
        ('CLAUDE_CONFIG_DIR', f'{AUTH_INSIDE}/claude')
    for key, value in (('PATH', path), ('HOME', HOME_INSIDE), ('USER', 'hybrid'), state,
                       ('LANG', 'C.UTF-8'), ('TMPDIR', '/tmp'), ('PYTHONDONTWRITEBYTECODE', '1'),
                       ('HTTPS_PROXY', proxy), ('https_proxy', proxy), ('HTTP_PROXY', proxy),
                       ('http_proxy', proxy), ('NO_PROXY', ''), ('no_proxy', '')):
        argv += ['--setenv', key, value]
    return argv + [policy['python'], '-I', '-B', INSIDE + '/hybrid_sandbox.py', 'relay', '--', *command]


def test_argv(policy, status_fd, mounts, workdir, command):
    argv = base_argv(policy, status_fd, nested_userns=False) + mounts + [
        '--size', str(TMPFS_BYTES['/scratch']), '--tmpfs', '/scratch', '--chdir', workdir]
    for key, value in (('PATH', '/usr/bin:/bin'), ('HOME', '/scratch'), ('LANG', 'C.UTF-8'),
                       ('TMPDIR', '/tmp'), ('PYTHONDONTWRITEBYTECODE', '1')):
        argv += ['--setenv', key, value]
    return argv + command


# ---------------------------------------------------------------- teardown verification (H03-03)

class Unverifiable(RuntimeError):
    pass


def _own_pid_namespace():
    return os.stat('/proc/self/ns/pid').st_ino


def _status_fields(pid):
    uids, nspid = None, None
    with open(f'/proc/{pid}/status', encoding='ascii', errors='replace') as handle:
        for line in handle:
            if line.startswith('Uid:'):
                uids = {int(item) for item in line.split()[1:]}
            elif line.startswith('NSpid:'):
                nspid = line.split()[1:]
    return uids, nspid


def _namespace_chain(pid, limit=40):
    """Inodes of pid's PID namespace and its ancestors up to (and including) our own.

    None means the process is gone. PermissionError propagates for processes
    whose namespace link the owner may not read."""
    try:
        fd = os.open(f'/proc/{pid}/ns/pid', os.O_RDONLY | os.O_CLOEXEC)
    except (FileNotFoundError, ProcessLookupError):
        return None
    except PermissionError:
        raise
    except OSError as exc:
        raise Unverifiable('namespace link not inspectable') from exc
    own, chain = _own_pid_namespace(), []
    try:
        for _ in range(limit):
            inode = os.fstat(fd).st_ino
            chain.append(inode)
            if inode == own:
                return chain
            try:
                parent = fcntl.ioctl(fd, NS_GET_PARENT)
            except OSError as exc:
                if exc.errno == errno.EPERM:   # outside our scope: cannot contain the sandbox
                    return chain
                raise Unverifiable('namespace ancestry not inspectable') from exc
            os.close(fd)
            fd = parent
        raise Unverifiable('namespace ancestry too deep')
    finally:
        os.close(fd)


def namespace_members(inode, proc='/proc'):
    """Every process whose PID namespace is the sandbox namespace or nested inside it.

    /proc ownership is not used to filter: an undumpable process is shown as
    root-owned. The owner can read the namespace of every sandbox process,
    because each lives in a user namespace the owner created. A namespace the
    owner cannot read is excluded only when the process is in our own PID
    namespace or provably not running as the owner uid (the sandbox maps no
    other uid); anything else fails closed."""
    try:
        entries = os.listdir(proc)
    except OSError as exc:
        raise Unverifiable('process table not inspectable') from exc
    members, uid = [], os.getuid()
    for entry in entries:
        if not entry.isdigit():
            continue
        try:
            chain = _namespace_chain(entry)
        except PermissionError:
            try:
                uids, nspid = _status_fields(entry)
            except (FileNotFoundError, ProcessLookupError):
                continue
            except OSError as exc:
                raise Unverifiable('process status not inspectable') from exc
            if uids is None or nspid is None:
                raise Unverifiable('process status lacks Uid or NSpid')
            if len(nspid) == 1 or uid not in uids:
                continue
            raise Unverifiable('owner process in a nested PID namespace is not inspectable')
        if chain is not None and inode in chain:
            members.append(int(entry))
    return members


def inspection_available(child_pid, inode):
    """The sandbox root must be visible, inside the reported namespace, whose parent is ours,
    and the process table must be enumerable with the sandbox root among the members."""
    try:
        chain = _namespace_chain(child_pid)
        return (chain is not None and len(chain) >= 2 and chain[0] == inode and
                chain[1] == _own_pid_namespace() and child_pid in namespace_members(inode))
    except (OSError, Unverifiable):
        return False


def run_sandbox(argv, status_r, deadline, *, stdin=None, stdout=None, stderr=None, extra_fds=(),
                inspect=inspection_available, members=namespace_members):
    """Run bubblewrap until exit or deadline and independently verify PID-namespace teardown.

    Returns (exit_code, cleanup_verified, timed_out). exit_code is None when
    bubblewrap never reported a child exit (setup failure, kill or refusal)."""
    status_w = int(argv[argv.index('--json-status-fd') + 1])
    try:
        child = subprocess.Popen(argv, stdin=stdin, stdout=stdout, stderr=stderr,
                                 pass_fds=(status_w, *extra_fds), start_new_session=True, close_fds=True)
    finally:
        os.close(status_w)
    buffer, timed_out, inspected, inode, failure = b'', False, False, None, None
    try:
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
                if not inspected and b'\n' in buffer:
                    inspected = True
                    try:
                        first = json.loads(buffer.split(b'\n', 1)[0])
                    except ValueError:
                        first = None
                    inode = first.get('pid-namespace') if type(first) is dict else None
                    pid = first.get('child-pid') if type(first) is dict else None
                    if not (type(inode) is int and type(pid) is int and inspect(pid, inode)):
                        failure = 'inspection'
                        break
    except BaseException as exc:    # includes Terminated/KeyboardInterrupt: tear down, verify, re-raise
        failure = exc
    finally:
        os.close(status_r)
    if timed_out or failure is not None:
        try:
            os.killpg(child.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    try:
        child.wait(timeout=CLEANUP_SECONDS)
    except subprocess.TimeoutExpired:
        if isinstance(failure, BaseException):
            raise failure
        return None, False, True
    records = []
    for line in buffer.decode('utf-8', 'replace').splitlines():
        if line.strip():
            try:
                records.append(json.loads(line))
            except ValueError:
                records = None
                break
    if records is not None and inode is None:
        inode = next((r['pid-namespace'] for r in records if type(r.get('pid-namespace')) is int), None)
    exit_code = None if records is None else next(
        (r['exit-code'] for r in records if type(r.get('exit-code')) is int), None)
    verified = False
    if inode is None:
        # Setup failed before a namespace existed; bubblewrap itself was reaped.
        verified = records is not None and failure is None
    else:
        stop = time.monotonic() + CLEANUP_SECONDS
        try:
            while members(inode):
                if time.monotonic() >= stop:
                    break
                time.sleep(0.05)
            else:
                verified = True
        except Unverifiable:
            verified = False
    if isinstance(failure, BaseException):
        raise failure
    if failure == 'inspection':
        return None, False, timed_out
    return (None if timed_out else exit_code), verified, timed_out


# ---------------------------------------------------------------- host CONNECT filter (H03-10)

_TOKEN = re.compile(rb"[!#$%&'*+.^_`|~0-9A-Za-z-]+")
_REQUEST = re.compile(rb'CONNECT ([A-Za-z0-9.-]{1,253}):443 HTTP/1\.[01]')


def parse_connect(header):
    """Strict CONNECT request head (without the final blank line) -> lowercase host, or None."""
    if len(header) > MAX_CONNECT_HEADER or not header.endswith(b'\r\n'):
        return None
    lines = header[:-2].split(b'\r\n')
    if not lines or len(lines) > MAX_HEADER_LINES:
        return None
    match = _REQUEST.fullmatch(lines[0])
    if not match:
        return None
    host = match[1].decode('ascii').lower()
    if not HOST.fullmatch(host):
        return None
    for line in lines[1:]:
        if not line or line[:1] in (b' ', b'\t') or b':' not in line:
            return None
        name, value = line.split(b':', 1)
        if not _TOKEN.fullmatch(name) or any(byte < 0x20 and byte != 0x09 or byte == 0x7f for byte in value):
            return None
        if name.lower() == b'host' and value.strip().lower() not in (host.encode(), host.encode() + b':443'):
            return None
    return host


class ConnectFilter:
    """Unix-socket CONNECT proxy permitting exact allowlisted hosts on port 443 only, with bounded resources."""

    def __init__(self, directory, hosts, *, connector=None, max_connections=MAX_CONNECTIONS,
                 idle_seconds=IDLE_SECONDS, connection_bytes=CONNECTION_BYTES, total_bytes=FILTER_BYTES):
        self.hosts = frozenset(hosts)
        self.connector = connector or (lambda host: socket.create_connection((host, 443), timeout=10))
        self.idle_seconds, self.connection_bytes, self.total_bytes = idle_seconds, connection_bytes, total_bytes
        self.slots = threading.BoundedSemaphore(max_connections)
        self.lock = threading.Lock()
        self.sockets, self.threads = set(), set()
        self.transferred = 0
        self.path = directory / 's'
        self.server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.server.bind(str(self.path))
        self.server.listen(max_connections)
        self.server.settimeout(0.2)
        self.closed = threading.Event()
        self.counts = {'allowed': 0, 'refused': 0, 'limited': 0}
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    def decide(self, header):
        host = parse_connect(header)
        return host if host in self.hosts else None

    def _track(self, *sockets):
        with self.lock:
            self.sockets.update(sockets)

    def _serve(self):
        while not self.closed.is_set():
            try:
                connection, _ = self.server.accept()
            except (socket.timeout, OSError):
                continue
            if not self.slots.acquire(blocking=False):
                self.counts['limited'] += 1
                try:
                    connection.sendall(b'HTTP/1.1 503 Service Unavailable\r\nContent-Length: 0\r\n\r\n')
                except OSError:
                    pass
                connection.close()
                continue
            self._track(connection)
            thread = threading.Thread(target=self._handle, args=(connection,), daemon=True)
            with self.lock:
                self.threads.add(thread)
            thread.start()

    def _account(self, count):
        with self.lock:
            self.transferred += count
            return self.transferred <= self.total_bytes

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
            if host is None or rest:
                # Data before the tunnel is established is never forwarded.
                self.counts['refused'] += 1
                target = head.split(b' ', 2)[1][:260].decode('ascii', 'replace') if head.count(b' ') >= 2 else '?'
                print('hybrid-launcher: refused CONNECT ' + target, file=sys.stderr, flush=True)
                connection.sendall(b'HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n')
                return
            upstream = self.connector(host)
            self._track(upstream)
            self.counts['allowed'] += 1
            connection.sendall(b'HTTP/1.1 200 Connection Established\r\n\r\n')
            splice(connection, upstream, self.closed, idle=self.idle_seconds, limit=self.connection_bytes,
                   account=self._account)
        except OSError:
            return
        finally:
            for item in (connection, upstream):
                if item is not None:
                    with self.lock:
                        self.sockets.discard(item)
                    item.close()
            with self.lock:
                self.threads.discard(threading.current_thread())
            self.slots.release()

    def close(self):
        """Stop accepting, sever every tunnel and verify all handler threads ended."""
        self.closed.set()
        self.server.close()
        with self.lock:
            sockets, threads = list(self.sockets), list(self.threads)
        for item in sockets:
            try:
                item.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        deadline = time.monotonic() + 2
        for thread in threads + [self.thread]:
            thread.join(max(0, deadline - time.monotonic()))
        with self.lock:
            return not self.threads and not self.thread.is_alive()


def splice(left, right, closed, *, idle=IDLE_SECONDS, limit=CONNECTION_BYTES, account=lambda count: True):
    left.settimeout(None)
    right.settimeout(None)
    moved, last = 0, time.monotonic()
    with selectors.DefaultSelector() as selector:
        selector.register(left, selectors.EVENT_READ, right)
        selector.register(right, selectors.EVENT_READ, left)
        while not closed.is_set():
            events = selector.select(0.2)
            if not events:
                if time.monotonic() - last > idle:
                    return
                continue
            for key, _ in events:
                data = key.fileobj.recv(65536)
                if not data:
                    return
                moved += len(data)
                if moved > limit or not account(len(data)):
                    return
                key.data.sendall(data)
                last = time.monotonic()


# ---------------------------------------------------------------- in-sandbox helpers

def relay_main(command):
    """Inside the agent sandbox: bounded loopback listener forwarding to the host filter, then run the CLI."""
    require(command, 'relay command required')
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(('127.0.0.1', RELAY_PORT))
    server.listen(MAX_CONNECTIONS)
    closed = threading.Event()
    slots = threading.BoundedSemaphore(MAX_CONNECTIONS)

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
            slots.release()

    def accept():
        while True:
            try:
                client, _ = server.accept()
            except OSError:
                return
            if not slots.acquire(blocking=False):
                client.close()
                continue
            threading.Thread(target=forward, args=(client,), daemon=True).start()

    threading.Thread(target=accept, daemon=True).start()
    try:
        return subprocess.call(command)
    except OSError:
        return 127


def unittest_main(argv):
    """Trusted runner (H03-05). Reads its nonce before any candidate import and reports every case.

    The candidate shares this process, so a deliberately forging candidate
    remains possible; it is then visible in the reviewed diff. The runner makes
    a zero exit status without executed assertions insufficient."""
    require(len(argv) >= 2 and re.fullmatch(r'[3-9]|[1-9][0-9]{1,3}', argv[0]), 'runner result descriptor')
    result_fd, names = int(argv[0]), argv[1:]
    require(all(UNITTEST_NAME.fullmatch(name) for name in names), 'unittest names')
    nonce = sys.stdin.readline().strip()
    require(CHALLENGE.fullmatch(nonce), 'runner nonce')
    shutil.copytree('/candidate', '/scratch/source', symlinks=False)
    os.chdir('/scratch/source')
    sys.path.insert(0, '/scratch/source')
    import unittest

    def emit(**fields):
        os.write(result_fd, (json.dumps({'nonce': nonce, **fields}, sort_keys=True) + '\n').encode())

    class Recorder(unittest.TestResult):
        def addSuccess(self, test):
            super().addSuccess(test)
            emit(event='pass', test=test.id())

    suite = unittest.defaultTestLoader.loadTestsFromNames(names)
    planned = suite.countTestCases()
    emit(event='start', planned=planned)
    result = Recorder()
    suite.run(result)
    successes = result.testsRun - len(result.failures) - len(result.errors) - len(result.skipped) \
        - len(result.expectedFailures) - len(result.unexpectedSuccesses)
    emit(event='end', planned=planned, run=result.testsRun, successes=successes, failures=len(result.failures),
         errors=len(result.errors), skipped=len(result.skipped), expected_failures=len(result.expectedFailures),
         unexpected_successes=len(result.unexpectedSuccesses))
    return 0 if result.wasSuccessful() and result.testsRun == planned and not result.skipped else 1


def verify_unittest_report(raw, nonce, expected, names):
    """Number of verified passing cases, or None when the report is incomplete or inconsistent."""
    try:
        records = [json.loads(line) for line in raw.decode('utf-8').splitlines() if line.strip()]
    except (UnicodeError, ValueError):
        return None
    if len(records) < 2 or any(type(r) is not dict or r.get('nonce') != nonce for r in records):
        return None
    start, end, passes = records[0], records[-1], records[1:-1]
    counts = ('planned', 'run', 'successes', 'failures', 'errors', 'skipped', 'expected_failures',
              'unexpected_successes')
    if (start != {'nonce': nonce, 'event': 'start', 'planned': start.get('planned')} or
            set(end) != {'nonce', 'event', *counts} or end['event'] != 'end' or
            not all(type(end[key]) is int for key in counts)):
        return None
    ids = [r.get('test') for r in passes]
    if any(set(r) != {'nonce', 'event', 'test'} or r['event'] != 'pass' or type(r['test']) is not str
           for r in passes) or len(set(ids)) != len(ids):
        return None
    if not all(any(test == name or test.startswith(name + '.') for name in names) for test in ids):
        return None
    if not (start['planned'] == end['planned'] == end['run'] == end['successes'] == len(ids) == expected
            and end['failures'] == end['errors'] == end['skipped'] == end['expected_failures']
            == end['unexpected_successes'] == 0):
        return None
    return expected


def helper_main(argv):
    try:
        require(len(argv) >= 2 and argv[1] == '--', 'helper usage')
        if argv[0] == 'relay':
            return relay_main(argv[2:])
        if argv[0] == 'unittest-run':
            return unittest_main(argv[2:])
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
