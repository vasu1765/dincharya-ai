"""STATIC overlap check for the e0034 experimental migration sequence. Reads text only.

No PostgreSQL, no network, no database. Run:  python3 -I check_overlaps.py [directory]

It tokenises each e0034_NN_*.sql file (single-quoted strings, dollar-quoted bodies, -- and /* */ comments), finds every
CREATE FUNCTION / TABLE / TRIGGER / TYPE / INDEX / SCHEMA / VIEW / SEQUENCE statement, and reports any object defined more than once
across the whole sequence. Statements at top level and DDL built inside function bodies (EXECUTE format('CREATE ...'))
are both collected; the latter are labelled dynamic. Exit status 0 only when there are zero duplicates and the manifest matches.
This is a text check, not a SQL parser: it cannot prove the SQL is valid.
"""
import hashlib
import re
import sys
from collections import defaultdict
from pathlib import Path

NAME = r'("?[A-Za-z_][A-Za-z0-9_]*"?(?:\."?[A-Za-z_][A-Za-z0-9_]*"?)?|%I\.%I|%I)'
KINDS = r'(FUNCTION|PROCEDURE|TABLE|TRIGGER|TYPE|VIEW|SEQUENCE|SCHEMA|(?:UNIQUE\s+)?INDEX)'
STMT = re.compile(
    r'\bCREATE\s+(?P<replace>OR\s+REPLACE\s+)?(?P<kind>' + KINDS[1:-1] + r')\s+(?P<ine>IF\s+NOT\s+EXISTS\s+)?(?P<name>' + NAME[1:-1] + r')',
    re.IGNORECASE)
TRIGGER_ON = re.compile(r'\bON\s+(?P<table>' + NAME[1:-1] + r')', re.IGNORECASE)


def mask(text):
    """Return text with comments blanked, plus a list of (start,end,kind) regions for strings and dollar bodies.
    Comment characters are replaced by spaces so offsets stay valid."""
    out = list(text)
    regions = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if text.startswith('--', i):
            j = text.find('\n', i)
            j = n if j < 0 else j
            for k in range(i, j):
                out[k] = ' '
            i = j
        elif text.startswith('/*', i):
            j = text.find('*/', i + 2)
            j = n if j < 0 else j + 2
            for k in range(i, j):
                if out[k] != '\n':
                    out[k] = ' '
            i = j
        elif c == "'":
            j = i + 1
            while j < n:
                if text[j] == "'":
                    if text.startswith("''", j):
                        j += 2
                        continue
                    break
                j += 1
            regions.append((i, j + 1, 'string'))
            i = j + 1
        elif c == '$':
            m = re.match(r'\$([A-Za-z_][A-Za-z0-9_]*)?\$', text[i:])
            if m:
                tag = m.group(0)
                j = text.find(tag, i + len(tag))
                j = n if j < 0 else j + len(tag)
                regions.append((i, j, 'dollar'))
                i = j
            else:
                i += 1
        else:
            i += 1
    return ''.join(out), regions


def inside(pos, regions):
    for a, b, kind in regions:
        if a <= pos < b:
            return kind
    return None


def norm(name):
    return name.replace('"', '').lower()


def collect(path):
    raw = path.read_text(encoding='utf-8')
    text, regions = mask(raw)
    found = []
    for m in STMT.finditer(text):
        # A comment was blanked; a match inside a plain string literal (not dollar body) is data, ignore it unless it is
        # DDL passed to EXECUTE, which we recognise because it sits inside a dollar body or an EXECUTE format string.
        where = inside(m.start(), regions)
        kind = re.sub(r'\s+', ' ', m.group('kind').upper())
        name = norm(m.group('name'))
        if kind == 'TRIGGER':
            tail = TRIGGER_ON.search(text, m.end(), m.end() + 400)
            table = norm(tail.group('table')) if tail else '?'
            ident = name
            key = (kind, ident)
            detail = 'on ' + table
        else:
            key = (kind, name)
            detail = ''
        found.append({'key': key, 'file': path.name, 'line': raw.count('\n', 0, m.start()) + 1,
                      'replace': bool(m.group('replace')), 'ine': bool(m.group('ine')),
                      'dynamic': where is not None, 'detail': detail})
    return found


def main(argv):
    here = Path(argv[1]) if len(argv) > 1 else Path(__file__).resolve().parent
    files = sorted(p for p in here.glob('e0034_[0-9][0-9]_*.sql'))
    if not files:
        print('no e0034_NN_*.sql files found in', here)
        return 2
    defs = defaultdict(list)
    for p in files:
        for item in collect(p):
            # a name like %I or e.g. a placeholder is not a concrete object
            if '%' in item['key'][1]:
                continue
            defs[item['key']].append(item)
    by_kind = defaultdict(int)
    for (kind, _), items in defs.items():
        by_kind[kind] += 1
    print('files checked:', len(files))
    for p in files:
        print('  ', p.name)
    print('distinct objects by kind:', ', '.join('%s=%d' % (k, v) for k, v in sorted(by_kind.items())))
    dups = {k: v for k, v in defs.items() if len(v) > 1}
    replaces = [(k, v[0]) for k, v in sorted(defs.items()) if any(i['replace'] for i in v)]
    historical = [(k, i) for k, i in replaces if not k[1].startswith('e0034_restore.')]
    reinstall = [(k, i) for k, i in replaces if k[1].startswith('e0034_restore.')]
    print('CREATE OR REPLACE that supersede a historical definition (header must cite file:line): %d' % len(historical))
    for k, i in historical:
        print('   %s %s  %s:%d' % (k[0], k[1], i['file'], i['line']))
    print('CREATE OR REPLACE of NEW e0034_restore objects (idempotent re-install, nothing superseded): %d' % len(reinstall))
    print('duplicate definitions across the sequence: %d' % len(dups))
    for k, v in sorted(dups.items()):
        print('  DUPLICATE %s %s' % k)
        for i in v:
            print('     %s:%d%s%s' % (i['file'], i['line'], ' (dynamic)' if i['dynamic'] else '',
                                     ' (or replace)' if i['replace'] else ''))
    status = 0 if not dups else 1
    manifest = here / 'MANIFEST.txt'
    if manifest.exists():
        listed = {}
        for line in manifest.read_text(encoding='utf-8').splitlines():
            parts = line.split()
            if len(parts) == 3 and re.fullmatch(r'[0-9a-f]{64}', parts[1]):
                listed[parts[2]] = (parts[0], parts[1])
        bad = []
        for p in files:
            digest = hashlib.sha256(p.read_bytes()).hexdigest()
            if p.name not in listed or listed[p.name][1] != digest:
                bad.append(p.name)
        for name in listed:
            if not (here / name).exists():
                bad.append(name)
        print('manifest check:', 'OK' if not bad else 'MISMATCH ' + ', '.join(sorted(set(bad))))
        if bad:
            status = 1
    else:
        print('manifest check: MANIFEST.txt absent')
        status = 1
    print('RESULT:', 'zero duplicates' if status == 0 else 'FAIL')
    return status


if __name__ == '__main__':
    sys.exit(main(sys.argv))
