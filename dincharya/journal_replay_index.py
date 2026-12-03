"""Authenticated replay cache for the segmented authority journal.

SQLite manages pages and transactions. An authenticated manifest supplies the
Merkle root. Every accessed bucket proves membership or absence against it.
"""
from hashlib import sha256
from itertools import groupby
import os
from pathlib import Path
import sqlite3

from dincharya.authority_journal import AuthenticationError, EncodingError, _open_file, _parse, canonical


_BUCKET_BITS = 18
_BUCKET_BASE = 1 << _BUCKET_BITS
_MAX_BUCKET_BYTES = 8 * 1024 * 1024


def _branch(left, right):
    return sha256(b"dincharya-index-node-v1\0" + left + right).digest()


def _leaf(payload):
    return sha256(b"dincharya-index-leaf-v1\0" + payload).digest()


_EMPTY = [_leaf(b"{}")]
for _ in range(_BUCKET_BITS):
    _EMPTY.append(_branch(_EMPTY[-1], _EMPTY[-1]))
EMPTY_ROOT = _EMPTY[-1]


class ReplayIndex:
    """Writable cache under the exclusive journal lock, one batch at a time."""

    def __init__(self, path, root, *, create=False):
        path = Path(path)
        flags = os.O_RDWR | (os.O_CREAT | os.O_EXCL if create else 0)
        # Validate SQLite and its possible interrupted rollback file before
        # letting SQLite open them below the private, locked directory.
        os.close(_open_file(path.parent, path.name, flags))
        recovery_file = path.name + "-journal"
        try:
            os.close(_open_file(path.parent, recovery_file, os.O_RDONLY))
        except FileNotFoundError:
            pass
        for suffix in ("-wal", "-shm"):
            if os.path.lexists(str(path) + suffix):
                raise AuthenticationError("Unexpected replay index side file")
        self._db = sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, isolation_level=None)
        try:
            self._db.execute("PRAGMA trusted_schema=OFF")
            if create:
                self._db.execute("CREATE TABLE bucket (pos INTEGER PRIMARY KEY, payload BLOB NOT NULL)")
                self._db.execute("CREATE TABLE node (pos INTEGER PRIMARY KEY, digest BLOB NOT NULL)")
            if self._db.execute("PRAGMA journal_mode").fetchone() != ("delete",):
                raise AuthenticationError("Replay index requires an atomic rollback journal")
            self._db.execute("PRAGMA synchronous=FULL")
            schema = dict(self._db.execute("SELECT name,sql FROM sqlite_schema"))
            if schema != {"bucket":"CREATE TABLE bucket (pos INTEGER PRIMARY KEY, payload BLOB NOT NULL)",
                          "node":"CREATE TABLE node (pos INTEGER PRIMARY KEY, digest BLOB NOT NULL)"}:
                raise AuthenticationError("Unexpected replay index schema")
            self.root = root
            self._committed = root
            self._cache = {}
            self._dirty = set()
            self._check_root()
        except Exception:
            self._db.close()
            raise

    def _check_root(self):
        row = self._db.execute("SELECT digest FROM node WHERE pos=1").fetchone()
        observed = _EMPTY[-1] if row is None else row[0]
        if observed != self.root:
            raise AuthenticationError("Replay index root differs from the authenticated manifest")

    @staticmethod
    def _coordinate(namespace, identity):
        key = canonical([namespace, identity])
        bucket = int.from_bytes(sha256(key).digest()[:3], "big") >> (24-_BUCKET_BITS)
        return key.decode("ascii"), _BUCKET_BASE + bucket

    def _prove(self, pos, payload):
        siblings = [(pos >> depth) ^ 1 for depth in range(_BUCKET_BITS)]
        markers = ",".join("?" for _ in siblings)
        stored = dict(self._db.execute(f"SELECT pos,digest FROM node WHERE pos IN ({markers})", siblings))
        path = tuple(stored.get(sibling, _EMPTY[level]) for level, sibling in enumerate(siblings))
        if any(type(digest) is not bytes or len(digest) != 32 for digest in path):
            raise AuthenticationError("Malformed replay index proof")
        if self._path(pos, _leaf(payload), path)[-1][1] != self.root:
            raise AuthenticationError("Replay index membership or absence proof failed")
        return path

    @staticmethod
    def _path(pos, digest, siblings):
        nodes = [(pos, digest)]
        for sibling in siblings:
            digest = _branch(sibling, digest) if pos & 1 else _branch(digest, sibling)
            pos >>= 1
            nodes.append((pos, digest))
        return nodes

    def _read_bucket(self, pos):
        # Enforce a size bound before handing SQLite's payload to the decoder.
        row = self._db.execute("SELECT length(payload) FROM bucket WHERE pos=?", (pos,)).fetchone()
        if row is None:
            return b"{}"
        if row[0] is None or not 2 <= row[0] <= _MAX_BUCKET_BYTES:
            raise EncodingError("Replay index bucket size exceeds bound")
        return self._db.execute("SELECT payload FROM bucket WHERE pos=?", (pos,)).fetchone()[0]

    def _bucket(self, pos):
        if pos not in self._cache:
            original = self._read_bucket(pos)
            if type(original) is not bytes:
                raise AuthenticationError("Malformed replay index bucket")
            self._prove(pos, original)
            bucket = _parse(original)
            if type(bucket) is not dict or canonical(bucket) != original:
                raise AuthenticationError("Noncanonical replay index bucket")
            self._cache[pos] = (original, bucket)
        return self._cache[pos][1]

    def get(self, namespace, identity, default=None):
        key, pos = self._coordinate(namespace, identity)
        value = self._bucket(pos).get(key, default)
        # Readers outside a transaction do not keep proofs across statements
        # or use a mutable object returned by another operation.
        if not self._db.in_transaction:
            self._cache.clear()
        return value

    def put(self, namespace, identity, value):
        key, pos = self._coordinate(namespace, identity)
        self._bucket(pos)[key] = value
        self._dirty.add(pos)

    def remove(self, namespace, identity):
        key, pos = self._coordinate(namespace, identity)
        del self._bucket(pos)[key]
        self._dirty.add(pos)

    def begin(self):
        self._db.execute("BEGIN IMMEDIATE")

    def flush(self):
        """Make staged index writes part of the open SQLite transaction."""
        if not self._db.in_transaction:
            raise ValueError("Replay index publication requires a write transaction")
        for pos in sorted(self._dirty):
            original, bucket = self._cache[pos]
            path = self._prove(pos, original)
            payload = canonical(bucket)
            if len(payload) > _MAX_BUCKET_BYTES:
                raise EncodingError("Replay index bucket size exceeds bound")
            if payload == original:
                continue
            self._db.execute("INSERT OR REPLACE INTO bucket VALUES (?,?)", (pos, payload))
            nodes = self._path(pos, _leaf(payload), path)
            self._db.executemany("INSERT OR REPLACE INTO node VALUES (?,?)", nodes)
            self.root = nodes[-1][1]
        self._cache.clear()
        self._dirty.clear()

    def commit(self):
        self.flush()
        self._db.execute("COMMIT")
        self._committed = self.root

    def rollback(self):
        if self._db.in_transaction:
            self._db.execute("ROLLBACK")
        self.root = self._committed
        self._cache.clear()
        self._dirty.clear()

    def audit(self):
        """Recompute the complete index tree from its stored bucket bytes."""
        level = {}
        if self._db.execute("SELECT 1 FROM bucket WHERE length(payload)>? LIMIT 1",(_MAX_BUCKET_BYTES,)).fetchone():
            raise AuthenticationError("Oversized replay bucket in complete audit")
        for pos, size, payload in self._db.execute("SELECT pos,length(payload),payload FROM bucket"):
            if (type(pos) is not int or not _BUCKET_BASE <= pos < 2*_BUCKET_BASE
                    or type(payload) is not bytes or not 2 <= size <= _MAX_BUCKET_BYTES):
                raise AuthenticationError("Malformed replay bucket in complete audit")
            level[pos] = _leaf(payload)
        observed = dict(self._db.execute("SELECT pos,digest FROM node"))
        for depth in range(_BUCKET_BITS):
            branch = {}
            for pos,digest in level.items():
                if observed.pop(pos,None) != digest:
                    raise AuthenticationError("Replay index node differs in complete audit")
                parent = pos >> 1
                if parent not in branch:
                    branch[parent] = _branch(level.get(parent*2,_EMPTY[depth]),
                                             level.get(parent*2+1,_EMPTY[depth]))
            level = branch
        if level.get(1,_EMPTY[-1]) != self.root or observed != level:
            raise AuthenticationError("Replay index does not match its authenticated root")

    def close(self):
        self._db.close()


class ReplayBuild:
    """Stream replay into a new scratch table and construct its Merkle tree once."""

    def __init__(self, index):
        if index.root != EMPTY_ROOT or index._db.in_transaction:
            raise ValueError("Bulk replay needs a fresh index")
        self._index = index
        self._db = index._db
        index.begin()
        self._db.execute("CREATE TABLE staged (pos INTEGER, name TEXT, value BLOB, PRIMARY KEY(pos,name)) WITHOUT ROWID")

    def get(self, namespace, identity, default=None):
        name, pos = ReplayIndex._coordinate(namespace,identity)
        row = self._db.execute("SELECT value FROM staged WHERE pos=? AND name=?",(pos,name)).fetchone()
        return _parse(row[0]) if row is not None else default

    def put(self, namespace, identity, value):
        name, pos = ReplayIndex._coordinate(namespace,identity)
        self._db.execute("INSERT OR REPLACE INTO staged VALUES (?,?,?)",(pos,name,canonical(value)))

    def remove(self, namespace, identity):
        name, pos = ReplayIndex._coordinate(namespace,identity)
        self._db.execute("DELETE FROM staged WHERE pos=? AND name=?",(pos,name))

    def finish(self):
        """Build the canonical bucket representation and all nonempty paths."""
        level = {}
        rows = self._db.execute("SELECT pos,name,value FROM staged ORDER BY pos,name")
        for pos, group in groupby(rows,key=lambda row:row[0]):
            pieces = []
            size = 2
            for _,name,value in group:
                piece = canonical(name)+b":"+value
                size += bool(pieces)+len(piece)
                if size > _MAX_BUCKET_BYTES:
                    raise EncodingError("Replay index bucket size exceeds bound")
                pieces.append(piece)
            payload = b"{" + b",".join(pieces) + b"}"
            level[pos] = _leaf(payload)
            self._db.execute("INSERT INTO bucket VALUES (?,?)",(pos,payload))
        self._db.execute("DROP TABLE staged")
        for depth in range(_BUCKET_BITS):
            self._db.executemany("INSERT INTO node VALUES (?,?)",level.items())
            level = {parent: _branch(level.get(parent*2,_EMPTY[depth]),level.get(parent*2+1,_EMPTY[depth]))
                     for parent in {pos>>1 for pos in level}}
        self._db.executemany("INSERT INTO node VALUES (?,?)",level.items())
        self._index.root = level.get(1,EMPTY_ROOT)
        return self._index.root
