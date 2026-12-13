"""Independent oracle: raw read-only SQL over the beta schema, never the application's own read helpers.

`snapshot(cursor)` takes any DB-API cursor-like object. Offline tests exercise the diff/assert logic with
recorded snapshots; execution of these queries against PostgreSQL is NOT verified under UAT-ISOLATED-01
(no database access is permitted), so real-persistence cases stay blocked.
"""
import json

QUERIES = {
    "proposals": "SELECT id::text, state, revision, title, frequency, starts::text, at_time::text, offsets "
                 "FROM beta.proposal ORDER BY id",
    "occurrences": "SELECT id, rule::text, starts::text, enabled FROM beta.occurrence ORDER BY id",
    "slots": "SELECT id, occurrence, minutes, state, attempts, chat, message FROM beta.slot ORDER BY id",
    "operations": "SELECT count(*) FROM beta.journal_operation",
}
READ_ONLY = ("SELECT",)


def snapshot(cursor):
    out = {}
    for name, statement in QUERIES.items():
        assert statement.lstrip().upper().startswith(READ_ONLY), "oracle statements are read-only"
        cursor.execute(statement)
        out[name] = [list(map(_plain, row)) for row in cursor.fetchall()]
    return out


def _plain(value):
    return value if isinstance(value, (int, str, bool, type(None))) else str(value)


def diff(before, after):
    return {name: (before[name], after[name]) for name in before if before[name] != after[name]}


def assert_no_mutation(before, after, label="before confirm"):
    changes = diff(before, after)
    if changes:
        raise AssertionError(f"mutation {label}: {sorted(changes)}")


def assert_exact_binding(snapshot_after, proposal_id, expected_state):
    rows = [r for r in snapshot_after["proposals"] if r[0] == proposal_id]
    if len(rows) != 1 or rows[0][1] != expected_state:
        raise AssertionError(f"proposal {proposal_id} not in state {expected_state}: {rows}")
    return rows[0]


def assert_clean(snapshot_after, baseline):
    """Cleanup verified by the oracle: the state returns to the pre-test baseline exactly."""
    if snapshot_after != baseline:
        raise AssertionError("cleanup left residue: " + ",".join(sorted(diff(baseline, snapshot_after))))


def assert_preview_only(before, after):
    """A preview may add only 'pending' proposal rows: no occurrence, slot, journal operation or state change."""
    for name in ("occurrences", "slots", "operations"):
        if before[name] != after[name]:
            raise AssertionError(f"mutation before confirm: {name}")
    key = lambda r: json.dumps(r, sort_keys=True, default=str)  # rows contain lists (offsets): not hashable as tuples
    old = {key(r) for r in before["proposals"]}
    if not old <= {key(r) for r in after["proposals"]}:
        raise AssertionError("mutation before confirm: existing proposal changed")
    extra = [r for r in after["proposals"] if key(r) not in old]
    if any(r[1] != "pending" for r in extra):
        raise AssertionError("mutation before confirm: a new proposal is not pending")


class _Adapter:
    def __init__(self, connection):
        self.connection, self.rows = connection, []

    def execute(self, statement):
        self.rows = self.connection.execute(statement).fetchall()

    def fetchall(self):
        return self.rows


def snapshot_connection(connection):
    """Snapshot through a psycopg connection that is NOT the application's gateway session (independent SQL)."""
    return snapshot(_Adapter(connection))


SMOKE_TABLES = {
    "proposal": "id", "occurrence": "id", "slot": "id", "ui_call": "id", "ui_change": "proposal",
    "change_review": "id", "proposal_preference": "proposal", "journal_intent": "operation",
    "journal_operation": "operation",
}


def smoke_snapshot(connection, tables_to_read=SMOKE_TABLES):
    """Full rows for the exercised tables and a stable fingerprint of all other beta tables."""
    from psycopg import sql

    snapshot = {}
    with connection.transaction():
        connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        tables = connection.execute("""
            SELECT tablename FROM pg_tables WHERE schemaname='beta' ORDER BY tablename
        """).fetchall()
        for (table,) in tables:
            source = sql.Identifier("beta", table)
            if table in tables_to_read:
                rows = connection.execute(sql.SQL("SELECT to_jsonb(t) FROM {} t").format(source)).fetchall()
                key = tables_to_read[table]
                if callable(key):
                    keyed = {key(row): row for (row,) in rows}
                else:
                    keyed = {r[key] if isinstance(key, str) else tuple(r[k] for k in key): r for (r,) in rows}
                if len(keyed) != len(rows):
                    raise AssertionError("SQL oracle key is not unique")
                snapshot[table] = keyed
            else:
                snapshot[table], = connection.execute(sql.SQL("""
                    SELECT encode(sha256(convert_to(coalesce(string_agg(j, E'\\n' ORDER BY j COLLATE "C"),''),
                        'UTF8')),'hex') FROM (SELECT to_jsonb(t)::text AS j FROM {} t) rows
                """).format(source)).fetchone()
    return snapshot


class SqlDeltaMismatch(AssertionError):
    """Functional evidence contains counts and fixed identifiers only."""

    def __init__(self, substep, kind, *, table=None, expected=None, observed=None):
        super().__init__("SQL delta mismatch")
        self.evidence = {"substep": substep, "kind": kind, "table": table,
                         "expected": expected, "observed": observed}


def _delta_counts(old, new):
    return {"insert": len(new.keys() - old.keys()),
            "update": sum(old[key] != new[key] for key in old.keys() & new.keys()),
            "delete": len(old.keys() - new.keys())}


def smoke_delta(before, after, additions, updates=None, tables_to_read=SMOKE_TABLES, *, substep=None):
    """Require exactly the listed inserts and field changes, with all other rows identical."""
    updates = updates or {}
    if before.keys() != after.keys():
        if substep is not None:
            raise SqlDeltaMismatch(substep, "table-inventory")
        raise AssertionError("SQL table inventory changed")
    inserted = {}
    for table, old in before.items():
        new = after[table]
        if table not in tables_to_read:
            if old != new:
                if substep is not None:
                    # The fallback oracle stores fingerprints only. It cannot
                    # report reliable row counts or disclose an unlisted name.
                    raise SqlDeltaMismatch(substep, "unlisted-fingerprint",
                                           expected={"insert": 0, "update": 0, "delete": 0})
                raise AssertionError(f"unrelated SQL changes in {table}")
            continue
        expected = {key: row | updates.get(table, {}).get(key, {}) for key, row in old.items()}
        extras = new.keys() - old.keys()
        expected_inserts = additions.get(table, 0)
        if len(extras) != expected_inserts:
            kind, message = "insert-count", f"unexpected new rows in {table}"
        elif {key: row for key, row in new.items() if key not in extras} != expected:
            kind, message = "existing-rows", f"unexpected changes in {table}"
        else:
            inserted[table] = [new[key] for key in extras]
            continue
        if substep is not None:
            expected_counts = _delta_counts(old, expected) | {"insert": expected_inserts}
            raise SqlDeltaMismatch(substep, kind, table=table, expected=expected_counts,
                                   observed=_delta_counts(old, new))
        raise AssertionError(message)
    return inserted
