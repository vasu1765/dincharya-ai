#!/usr/bin/env python3
"""Owner-operated synthetic qualification and exact source handoff verification."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

if __package__:
    from .dincharya_hybrid import Package, Stop, TEST, exact_keys, json_object, require
else:
    from dincharya_hybrid import Package, Stop, TEST, exact_keys, json_object, require

REPO = Path(__file__).resolve().parents[2]
MANIFEST = 'docs/engineering/HYBRID-02-HANDOFF.json'
MANIFEST_NAME = re.compile(r'docs/engineering/HYBRID-0[2-9]-HANDOFF\.json')
HASH = re.compile(r'[0-9a-f]{64}')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def checked(argv, cwd, timeout=60, *, capture=False):
    try:
        result = subprocess.run(argv, cwd=cwd, check=True, timeout=timeout,
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE if capture else None,
                                stderr=subprocess.PIPE if capture else None)
    except (OSError, subprocess.SubprocessError) as exc:
        raise Stop('owner command failed or exceeded its deadline') from exc
    return result.stdout if capture else None


def git(repo, *argv):
    return checked(['git', '-c', 'core.hooksPath=/dev/null', '-c', 'commit.gpgsign=false', *argv],
                   repo, capture=True)


def verify_handoff(repo, manifest_sha256, manifest=MANIFEST):
    require(HASH.fullmatch(manifest_sha256), 'exact handoff manifest SHA-256 required')
    require(MANIFEST_NAME.fullmatch(manifest), 'unexpected handoff manifest path')
    raw = (repo / manifest).read_bytes()
    require(digest(raw) == manifest_sha256, 'handoff manifest hash differs')
    value = exact_keys(json_object(raw), ('base', 'branch', 'files'))
    require(type(value['base']) is str and re.fullmatch(r'[0-9a-f]{40}', value['base']) and
            type(value['branch']) is str and value['branch'].startswith('development/'), 'invalid handoff base')
    require(type(value['files']) is list and value['files'], 'invalid handoff files')
    paths = {}
    for file in value['files']:
        exact_keys(file, ('path', 'status', 'sha256', 'added', 'removed'))
        name = file['path']
        require(type(name) is str and name not in paths and name != manifest and
                re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_./-]*', name) and
                not Path(name).is_absolute() and '..' not in Path(name).parts and
                Path(name).as_posix() == name and not any(part.startswith('.') for part in Path(name).parts),
                'unsafe handoff path')
        path = repo / name
        require(path.is_file() and path.resolve() == path and not path.is_symlink() and
                path.stat().st_nlink == 1 and file['status'] in ('new', 'modified') and
                type(file['sha256']) is str and HASH.fullmatch(file['sha256']) and
                digest(path.read_bytes()) == file['sha256'], 'handoff file missing or hash differs')
        paths[name] = file['sha256']
    paths[manifest] = manifest_sha256
    return value, paths


def offline(repo):
    # These are reviewed coordinator/guest unit tests, never candidate functional tests.
    for pattern in ('test_hybrid*.py', 'test_uat_vm*.py', 'test_uat_timeshift.py'):
        checked([sys.executable, '-B', '-m', 'unittest', 'discover', '-s', 'tests', '-p', pattern, '-v'],
                repo, 120)
    checked([sys.executable, '-B', str(repo / 'tools/hybrid/dincharya_hybrid.py'), 'self-test'], repo, 60)
    print('PASS: focused source-only suites', flush=True)


def qualify(repo, run_parent, agent_launcher, test_launcher):
    require(os.geteuid() != 0, 'qualification is owner-account only')
    parent = (Path(run_parent).resolve(strict=True) if run_parent else
              Path(tempfile.mkdtemp(prefix='dincharya-hybrid02-owner-')).resolve())
    require(parent.is_dir() and parent.stat().st_uid == os.getuid() and not parent.stat().st_mode & 0o077
            and parent != repo and repo not in parent.parents, 'private run parent outside repository required')
    root = Path(tempfile.mkdtemp(prefix='hybrid02-qualification-', dir=parent))
    synthetic, runs = root / 'repo', root / 'runs'
    synthetic.mkdir(mode=0o700)
    runs.mkdir(mode=0o700)
    print('Synthetic qualification directory: ' + str(root), flush=True)
    git(synthetic, 'init', '-q', '--object-format=sha1')
    git(synthetic, 'config', 'user.name', 'Hybrid synthetic qualification')
    git(synthetic, 'config', 'user.email', 'hybrid-test@localhost')
    (synthetic / 'contract_test.py').write_text(TEST, encoding='utf-8')
    git(synthetic, 'add', '--', 'contract_test.py')
    git(synthetic, 'commit', '-qm', 'Synthetic immutable contract')
    base = git(synthetic, 'rev-parse', 'HEAD').decode().strip()
    package = {'name': 'HYBRID-02-SYNTHETIC', 'base': base, 'paths': ['solution.py'],
               'protected_paths': ['contract_test.py'],
               'task': 'Implement normalize(text) in solution.py. Require str, trim and collapse whitespace, '
                       'preserve Unicode, raise TypeError for non-string. Preserve the immutable contract.',
               'tests': [{'id': 'contract', 'program': 'python3', 'modules': ['contract_test'],
                          'expected_cases': 4}],
               'cycles': 2, 'agent_seconds': 300, 'test_seconds': 60, 'review_seconds': 180}
    config = root / 'package.json'
    config.write_text(json.dumps(package, indent=2) + '\n', encoding='utf-8')
    Package.load(config.read_text(encoding='utf-8'))
    # The qualification fixes the launcher bindings the owner then pins for real runs.
    bindings = {}
    for kind, launcher in (('agent', agent_launcher), ('test', test_launcher)):
        value = json_object(checked([launcher, 'binding'], root, 600, capture=True).decode('utf-8'))
        require(type(value) is dict and value.get('kind') == kind and type(value.get('content_sha256')) is str
                and HASH.fullmatch(value['content_sha256']), 'launcher binding invalid')
        bindings[kind] = value['content_sha256']
    # Coordinator owns all test dispatch. No functional command is called here.
    checked([sys.executable, '-B', str(repo / 'tools/hybrid/dincharya_hybrid.py'), 'run',
             '--repo', str(synthetic), '--package', str(config), '--run-root', str(runs),
             '--agent-launcher', agent_launcher, '--test-launcher', test_launcher,
             '--agent-binding', bindings['agent'], '--test-binding', bindings['test']], repo, 1800)
    runs_found = list(runs.iterdir())
    require(len(runs_found) == 1, 'unexpected number of qualification runs')
    evidence = json_object((runs_found[0] / 'evidence.json').read_text(encoding='utf-8'))
    require(evidence.get('status') == 'reviewed-candidate' and evidence.get('base') == base,
            'synthetic qualification did not finish')
    events = evidence['events']
    stages = {event['stage'] for event in events}
    require({'tool-pins', 'workspace', 'test-isolation-capability', 'agent-capability', 'commit',
             'verification', 'review'} <= stages, 'missing qualification evidence')
    review = events[-1]
    require(review['stage'] == 'review' and review['approved'] is True and
            review['inspected_paths'] == ['solution.py'], 'final review did not approve exact scope')
    commit = review['commit']
    verified = [event for event in events if event['stage'] == 'verification' and event['commit'] == commit]
    require(len(verified) == 1 and verified[0]['passed_test_ids'] == ['contract'] and
            verified[0]['failed_test_ids'] == [] and verified[0]['cleanup_verified'] is True,
            'final verification missing')
    require(git(synthetic, 'diff', '--name-only', '-z', base, commit) == b'solution.py\0' and
            git(synthetic, 'show', commit + ':contract_test.py') == TEST.encode('utf-8') and
            git(synthetic, 'rev-parse', 'HEAD').decode().strip() == base, 'synthetic base or contract changed')
    binding_event = [event for event in events if event['stage'] == 'launcher-binding']
    require(len(binding_event) == 1 and binding_event[0]['agent_binding_sha256'] == bindings['agent'] and
            binding_event[0]['test_binding_sha256'] == bindings['test'], 'launcher binding evidence missing')
    print('PASS: HYBRID-02 synthetic qualification ' + commit, flush=True)
    print('Qualified agent launcher binding: ' + bindings['agent'], flush=True)
    print('Qualified test launcher binding: ' + bindings['test'], flush=True)
    print('Evidence: ' + str(runs_found[0] / 'evidence.json'), flush=True)


def commit_source(repo, value, paths, message):
    require(git(repo, 'branch', '--show-current').decode().strip() == value['branch'] and
            git(repo, 'rev-parse', 'HEAD').decode().strip() == value['base'], 'repository base or branch differs')
    require(git(repo, 'diff', '--cached', '--name-only', '-z') == b'', 'pre-existing staged changes')
    require(message.strip(), 'explicit commit message required')
    unit_paths = [name for name in paths if name.endswith('.service')]
    source_paths = [name for name in paths if name not in unit_paths]
    checked([sys.executable, '-B', 'scripts/check-safe-source.py', *source_paths], repo, 120)
    if unit_paths:
        require(all(name.startswith('tools/uat/isolated/vm_bootstrap_install/') for name in unit_paths),
                'unexpected unit path')
        checked([sys.executable, '-B', '-c',
                 'import sys; from pathlib import Path; from scripts.source_sync import scan_text; '
                 '[scan_text(Path(p).read_text(encoding="utf-8")) for p in sys.argv[1:]]',
                 *unit_paths], repo, 30)
    git(repo, 'add', '--', *paths)
    staged = set(git(repo, 'diff', '--cached', '--name-only', '-z').decode().split('\0')) - {''}
    require(staged == set(paths), 'staged files differ from exact handoff')
    for name, expected in paths.items():
        require(digest(git(repo, 'show', ':' + name)) == expected, 'staged file hash differs')
    git(repo, 'diff', '--cached', '--check')
    git(repo, 'commit', '-m', message)
    commit = git(repo, 'rev-parse', 'HEAD').decode().strip()
    require(git(repo, 'rev-parse', 'HEAD^').decode().strip() == value['base'] and
            set(git(repo, 'diff', '--name-only', '-z', value['base'], commit).decode().split('\0')) - {''}
            == set(paths), 'committed source scope differs')
    for name, expected in paths.items():
        require(digest(git(repo, 'show', commit + ':' + name)) == expected, 'committed source hash differs')
    print('PASS: exact local source commit ' + commit)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest-sha256', required=True)
    parser.add_argument('--manifest', default=MANIFEST, help='docs/engineering/HYBRID-0N-HANDOFF.json')
    modes = parser.add_subparsers(dest='mode', required=True)
    modes.add_parser('verify')
    qualification = modes.add_parser('qualify')
    qualification.add_argument('--run-parent')
    qualification.add_argument('--agent-launcher', required=True)
    qualification.add_argument('--test-launcher', required=True)
    commit = modes.add_parser('commit-source')
    commit.add_argument('--message', required=True)
    args = parser.parse_args()
    os.umask(0o077)
    value, paths = verify_handoff(REPO, args.manifest_sha256, args.manifest)
    print(f'PASS: {len(paths)} exact handoff files', flush=True)
    if args.mode == 'qualify':
        offline(REPO)
        qualify(REPO, args.run_parent, args.agent_launcher, args.test_launcher)
    elif args.mode == 'commit-source':
        commit_source(REPO, value, paths, args.message)
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (Stop, OSError, ValueError, KeyError, TypeError):
        print('STOP: owner qualification or source handoff failed; preserve run and index for inspection',
              file=sys.stderr)
        sys.exit(1)
