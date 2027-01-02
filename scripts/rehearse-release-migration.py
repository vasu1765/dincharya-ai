"""Capture the parked schema-0032 database and rehearse the M2 release migrations on a disposable restore of it.

``capture``: with STOP present, fingerprints every beta table of the parked personal database in a read-only
REPEATABLE READ transaction as ``personal_backup``, seals a fresh archive with the existing ``daily-backup.sh --spool``,
fingerprints again and requires both to match. It writes ``<archive>.capture.json`` binding the archive digest to the
live inventory. It also writes ``<archive>.rollback-capture.json``, the legacy record that the unchanged
``restore-rem01-rollback.py`` consumes (baseline, table fingerprints, retained journal tip, epoch, database head), read
only from the database, the authenticated journal manifest and the retained tip. It changes nothing in the database.

``rehearse``: restores the owner-approved archive into a networkless tmpfs PG17 scratch with NOLOGIN roles (the same
isolation as the pre-0033 restore runner), requires the restored inventory to equal the capture, and applies the exact
pinned bytes of 0033, e0034_00..09 and e0035_00..09 to that unfenced state, exactly as production will. It requires
every pre-existing row to be unchanged, the added columns to default, every constraint to validate and the conflict
router to attach for the gateway. It never connects to the personal database, never reads a signing key and emits no
signing payload.

``migrate``: the production apply of the same pinned chain to the parked personal database, only for an owner-approved
plan whose rehearsal passed and whose live database still equals the archive. ``verify-restore``: after ``migrate`` and a ``capture --schema release``, restores that archive with no migration and
writes the ``restore-review.json`` the planned cutover requires. ``scrub``: host-side full journal integrity scrub of the parked database (never rebuilds). ``custody``: read-only current-epoch
custody verification (STOP, container, epoch, journal head against the retained tip, scrub age, passfile modes).

A plan's scope selects its stage. The original scopes upgrade schema 0032 through e0035_09. The ``e0035`` scopes
upgrade that installed release through e0036_00, e0036_01 and e0037_00, from a ``capture --schema release``. The steps
and refusals are the same, and the capture's archive is the rollback point.
"""
import argparse
from collections import namedtuple
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import runpy
import secrets
import shutil
import signal
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

from dincharya.authority_journal import JournalError, _open_file, _read_json, canonical
from dincharya.checkpoint_pg import PG_HEAD, _LOCKS, bind_checkpoint_history
from dincharya.cms_restore import decrypt
from dincharya.daily_checkpoint import _ciphertext, _stopped
from dincharya.operational_custody import FileHeadCustody, private_bytes, private_root
from dincharya.segmented_journal import SCRUB_MAX_AGE_NS, SegmentedJournal, _read_manifest
from rem01_rollback_verify import DB, HEX, LABEL, PG, Scratch, fingerprint_query, require

_RESTORE = runpy.run_path(str(Path(__file__).with_name("restore-rem01-rollback.py")))
ROLES, command, protected, remaining, exclusive = (
    _RESTORE[name] for name in ("ROLES", "command", "protected", "remaining", "exclusive"))
SCOPE = "schema-0032 migration rehearsal"
FIELDS = {
    "scope", "revision", "host", "opens", "expires", "operator_root", "archive_root", "archive_sha256",
    "capture_sha256", "recipient_pem", "recipient_sha256", "recovery_key", "recovery_key_sha256", "output",
}
IDENTIFIER = re.compile(r"[a-z_][a-z0-9_]*")
MIGRATE_SCOPE = "personal release migration"
MIGRATE_FIELDS = {
    "scope", "revision", "host", "opens", "expires", "operator_root", "container", "archive_root", "archive_sha256",
    "capture_sha256", "rehearsal", "rehearsal_sha256", "output",
}
PINS = "database/experimental/stage1/archive_lifecycle/MIGRATION_PINS.txt"
UNIFIED = "database/experimental/unified"
STAGING = Path("/dev/shm")  # daily-backup.sh stages its plaintext dump here
PERSONAL_DB = ("sha256:ff87138949ad9a46f32ff23bd6852b52ce024a13dffe9b4087be98292cdd3b4f", "dincharya-personal", "db")
# LiveReview.configure_conflict_router attaches when these exist for the gateway connection (asserted equal offline).
ROUTER_FUNCTIONS = (
    "beta.occurrence_offer_lookup(bigint,bigint,uuid,uuid)",
    "beta.occurrence_notice_origin(bigint,bigint,uuid)",
    "beta.ui_paused_conflict_rules(bigint,bigint,integer)",
    "beta.series_override_revision(bigint,bigint,uuid)",
    "beta.initial_lunar_plan(beta.proposal)",
)
# The gateway calls the first four; initial_lunar_plan is an internal helper (public access revoked in e0035_08).
GATEWAY_ENTRY_POINTS = ROUTER_FUNCTIONS[:4]
SETTINGS = ("SET TIME ZONE 'UTC'; SET DateStyle TO 'ISO, YMD'; SET IntervalStyle TO 'postgres';"
            " SET extra_float_digits TO 3; SET bytea_output TO 'hex';\n")
SCHEMA_0032 = (
    "SELECT current_setting('server_version_num')::int/10000=17"
    " AND to_regclass('beta.journal_grant_abort') IS NOT NULL"
    " AND to_regprocedure('beta.ui_decision_reminders(bigint,bigint,uuid)') IS NULL"
    " AND to_regclass('beta.override_offer') IS NULL;"
)
SCHEMA_RELEASE = (
    "SELECT current_setting('server_version_num')::int/10000=17 AND to_regclass('beta.override_offer') IS NOT NULL AND "
    "to_regclass('beta.occurrence_dismissal') IS NOT NULL AND to_regclass('beta.occurrence_dismissal_prompt') IS NOT NULL AND "
    + " AND ".join(f"to_regprocedure('{f}') IS NOT NULL" for f in ROUTER_FUNCTIONS) + ";"
)
# Everything the e0035 stage adds must be absent before it, and present after it.
ADDED = ("to_regclass('beta.gregorian_occurrence_edit') IS {0} NULL",
         "to_regprocedure('beta.gregorian_dates(jsonb,date,date,integer)') IS {0} NULL",
         "to_regprocedure('beta.lunar_window_first(text,date,date,time,timestamptz)') IS {0} NULL")
SCHEMA_E0035, SCHEMA_CURRENT = (SCHEMA_RELEASE.rstrip(";") + "".join(" AND " + a.format(n) for a in ADDED) + ";"
                                for n in ("", "NOT"))
LEARNING = (" AND to_regclass('adhyayan.goal') IS {0} NULL AND to_regprocedure('beta.valid_learning(jsonb)') IS {0} NULL"
            " AND (SELECT prosrc LIKE '%3024000%' FROM pg_proc WHERE oid='beta.review_cutover(uuid,text,text,text)'::regprocedure)={1};")
SCHEMA_E0037, SCHEMA_LEARNING = (SCHEMA_CURRENT.rstrip(";") + LEARNING.format(*n) for n in (("", "false"), ("NOT", "true")))
M4 = (" AND to_regclass('beta.lunar_continuation') IS {0} NULL AND to_regprocedure('beta.has_single_dates(beta.proposal)') IS {0} NULL"
      " AND to_regprocedure('beta.ui_single_date_changes(bigint,bigint,uuid)') IS {0} NULL;")
SCHEMA_E0038, SCHEMA_M4 = (SCHEMA_LEARNING.rstrip(";") + M4.format(n) for n in ("", "NOT"))
M5 = " AND to_regclass('beta.daily_notice') IS {0} NULL AND to_regprocedure('beta.press_reminder(bigint,bigint,bigint,text)') IS {0} NULL;"
SCHEMA_E0039, SCHEMA_M5 = (SCHEMA_M4.rstrip(";") + M5.format(n) for n in ("", "NOT"))
M6 = " AND to_regclass('beta.trouble') IS {0} NULL AND to_regprocedure('beta.take_trouble(bigint,bigint)') IS {0} NULL;"
SCHEMA_E0040, SCHEMA_M6 = (SCHEMA_M5.rstrip(";") + M6.format(n) for n in ("", "NOT"))
M7 = " AND to_regclass('beta.routine') IS {0} NULL AND to_regprocedure('beta.routine_days(bigint,bigint,date,date)') IS {0} NULL;"
SCHEMA_E0041, SCHEMA_M7 = (SCHEMA_M6.rstrip(";") + M7.format(n) for n in ("", "NOT"))
M8 = " AND to_regclass('beta.bill') IS {0} NULL AND to_regprocedure('beta.bills(bigint,bigint)') IS {0} NULL;"
SCHEMA_E0042, SCHEMA_M8 = (SCHEMA_M7.rstrip(";") + M8.format(n) for n in ("", "NOT"))
M9 = (" AND to_regclass('beta.reflection_question') IS {0} NULL AND to_regclass('beta.reflection_setting') IS {0} NULL"
      " AND to_regprocedure('beta.reserve_reflection(bigint,bigint,uuid[])') IS {0} NULL;")
SCHEMA_E0043, SCHEMA_M9 = (SCHEMA_M8.rstrip(";") + M9.format(n) for n in ("", "NOT"))
M10 = (" AND to_regclass('adhyayan.card') IS {0} NULL AND to_regclass('adhyayan.card_attempt') IS {0} NULL"
       " AND to_regprocedure('adhyayan.turn_card(bigint,bigint,bigint,uuid,bigint,text)') IS {0} NULL"
       " AND to_regprocedure('beta.yesterday(bigint,bigint)') IS {0} NULL AND to_regclass('beta.routine_step_list') IS {0} NULL"
       " AND to_regprocedure('beta.set_routine_steps(bigint,bigint,uuid,integer,text[])') IS {0} NULL;")
SCHEMA_E0044, SCHEMA_M10 = (SCHEMA_M9.rstrip(";") + M10.format(n) for n in ("", "NOT"))
R1 = (" AND to_regclass('beta.poll_receipt') IS {0} NULL AND to_regprocedure('beta.poll_reserve(bigint,bigint,bigint,bigint,bytea)') IS {0} NULL"
      " AND to_regprocedure('beta.poll_finish(bigint,bigint,bigint)') IS {0} NULL;")
SCHEMA_E0047, SCHEMA_R1 = (SCHEMA_M10.rstrip(";") + R1.format(n) for n in ("", "NOT"))
M11 = (" AND to_regprocedure('beta.reading()') IS {0} NULL AND to_regprocedure('beta.reader_scope()') IS {0} NULL"
       " AND to_regprocedure('beta.calendar(bigint,bigint,date,date)') IS {0} NULL;")
SCHEMA_E0048, SCHEMA_M11 = (SCHEMA_R1.rstrip(";") + M11.format(n) for n in ("", "NOT"))
SCHEMA_E0047_M11 = SCHEMA_E0047.rstrip(";") + M11.format("")         # Milestone 10 without R1
M12 = (" AND to_regclass('beta.app_action') IS {0} NULL AND to_regclass('beta.app_card') IS {0} NULL"
       " AND to_regprocedure('beta.app_submit(bigint,bigint,uuid,text,jsonb,integer)') IS {0} NULL"
       " AND to_regclass('beta.phone_choice') IS {0} NULL AND to_regclass('beta.phone_receipt') IS {0} NULL"
       " AND to_regprocedure('beta.phone_feed(bigint,bigint,uuid)') IS {0} NULL;")
SCHEMA_E0049, SCHEMA_M12 = (SCHEMA_M11.rstrip(";") + M12.format(n) for n in ("", "NOT"))
SCOPE_0032, SCOPE_RELEASE = "parked schema-0032 capture", "parked release capture"
VERIFY_SCOPE = "release restore verification"
NOLOGIN = "SELECT NOT EXISTS (SELECT FROM pg_roles WHERE left(rolname,9)='personal_' AND rolcanlogin);"
# Tables of the learning schema are named adhyayan.<table>; those of beta keep their bare names, as in earlier captures.
NAMED = "CASE WHEN {0}='beta' THEN '' ELSE {0}||'.' END||"
COLUMNS = (
    "SELECT " + NAMED.format("c.table_schema") + "c.table_name||' '||string_agg(c.column_name,' ' ORDER BY c.ordinal_position)"
    " FROM information_schema.columns c JOIN information_schema.tables t USING (table_schema,table_name)"
    " WHERE c.table_schema IN ('beta','adhyayan') AND t.table_type='BASE TABLE' GROUP BY c.table_schema,c.table_name;"
)
SEQUENCES = (
    "SELECT " + NAMED.format("schemaname") + "sequencename||'|'||CASE WHEN has_sequence_privilege(format('%I.%I',schemaname,sequencename),'SELECT')"
    " THEN coalesce(last_value::text,'not called') ELSE 'denied' END FROM pg_sequences WHERE schemaname IN ('beta','adhyayan');"
)
DEFAULTS = "SELECT count(*) FILTER (WHERE generation<>1 OR override_offer IS NOT NULL) FROM beta.occurrence;"
# The installed release has legitimate later generations and offers; only the column e0036_00 adds must default.
DEFAULTS_E0035 = "SELECT count(*) FROM beta.proposal WHERE gregorian IS NOT NULL;"
# e0038 keeps every stored preference at version one and creates empty learning tables.
DEFAULTS_E0037 = "SELECT (SELECT count(*) FROM beta.preference_revision WHERE schema_version<>1)+(SELECT count(*) FROM adhyayan.goal);"
# e0039 changes checks and functions; its two tables start empty.
DEFAULTS_E0038 = "SELECT (SELECT count(*) FROM beta.lunar_continuation)+(SELECT count(*) FROM beta.lunar_notice);"
# e0040 adds one table, which starts empty, and one optional setting that no row has.
DEFAULTS_E0039 = ("SELECT (SELECT count(*) FROM beta.daily_notice)"
                  "+(SELECT count(*) FROM beta.preference_revision WHERE settings ? 'morning_message');")
# e0041 adds two tables, which start empty.
DEFAULTS_E0040 = "SELECT (SELECT count(*) FROM beta.trouble)+(SELECT count(*) FROM beta.last_look);"
# e0042 adds three tables, which start empty, and one more optional part in the settings that no row has.
DEFAULTS_E0041 = ("SELECT (SELECT count(*) FROM beta.routine)+(SELECT count(*) FROM beta.routine_schedule)+(SELECT count(*) FROM beta.routine_record)"
                  "+(SELECT count(*) FROM beta.preference_revision WHERE settings->'enabled_domains' ? 'arogya');")
DEFAULTS_E0042 = ("SELECT (SELECT count(*) FROM beta.bill)+(SELECT count(*) FROM beta.bill_schedule)+(SELECT count(*) FROM beta.bill_payment)"
                  "+(SELECT count(*) FROM beta.preference_revision WHERE settings->'enabled_domains' ? 'vittiya');")
DEFAULTS_E0043 = ("SELECT (SELECT count(*) FROM beta.reflection_setting)+(SELECT count(*) FROM beta.reflection_question)"
                  "+(SELECT count(*) FROM beta.daily_notice WHERE reflection_day IS NOT NULL OR question_id IS NOT NULL OR answer IS NOT NULL);")
DEFAULTS_E0044 = ("SELECT (SELECT count(*) FROM adhyayan.card)+(SELECT count(*) FROM adhyayan.card_attempt)"
                  "+(SELECT count(*) FROM beta.routine_step_list);")
DEFAULTS_E0047 = "SELECT count(*) FROM beta.poll_receipt;"
# e0049 adds no table and no column. What must hold instead: the observer still reads no table.
DEFAULTS_E0048 = ("SELECT count(*) FROM pg_class WHERE relnamespace IN ('beta'::regnamespace,'adhyayan'::regnamespace) AND relkind IN ('r','v','p')"
                       " AND has_table_privilege('personal_observer',oid,'SELECT,INSERT,UPDATE,DELETE');")
DEFAULTS_E0047_M11 = f"SELECT ({DEFAULTS_E0047[:-1]})+({DEFAULTS_E0048[:-1]});"
DEFAULTS_E0049 = ("SELECT (SELECT count(*) FROM beta.app_number)+(SELECT count(*) FROM beta.app_action)+(SELECT count(*) FROM beta.app_card)+(SELECT count(*) FROM beta.telegram_state)"
                  "+(SELECT count(*) FROM beta.phone_choice)+(SELECT count(*) FROM beta.phone_receipt)"
                  f"+({DEFAULTS_E0048[:-1]});")
UNVALIDATED = ("SELECT count(*) FROM pg_constraint WHERE connamespace IN (SELECT oid FROM pg_namespace WHERE nspname IN ('beta','adhyayan'))"
               " AND NOT convalidated;")
SENDING = "SELECT NOT EXISTS (SELECT FROM beta.slot WHERE state='sending');"
SESSIONS = ("SELECT count(*) FROM pg_stat_activity WHERE datname=current_database() AND backend_type='client backend'"
            " AND pid<>pg_backend_pid();")
# The app's service stays up at night. Its login only reads, so the journal check does not mind it; a migration does.
SCRUB_SESSIONS = SESSIONS[:-1] + " AND usename IS DISTINCT FROM 'personal_observer';"
AUTHORITY = "SELECT jsonb_build_object('epoch',epoch::text,'enabled',enabled) FROM beta.authority WHERE singleton;"


def _advisory(key):
    """pg_locks columns of an advisory lock: (int,int) keys use objsubid 2; a bigint key splits across classid/objid."""
    if len(key) == 2:
        return f"(classid={key[0]} AND objid={key[1]} AND objsubid=2)"
    return f"(classid={key[0] >> 32} AND objid={key[0] & 0xffffffff} AND objsubid=1)"


LOCKS = ("SELECT count(*) FROM pg_locks WHERE locktype='advisory' AND granted AND ("
         + " OR ".join(_advisory(key) for key in _LOCKS) + ");")


def release_chain(checkout):
    """0033, then e0034_00..09, then e0035_00..09: the exact pinned bytes, read and checked once."""
    ordered = []
    for line in (checkout / PINS).read_text().splitlines():
        if line.strip() and not line.startswith("#"):
            _, kind, digest, name = line.split("\t")
            if kind == "personal" and name.startswith("0033_"):
                ordered.append((checkout / "database/personal" / name, digest))
            elif kind == "experimental":
                ordered.append((checkout / "database/experimental/stage1/migration" / name, digest))
    for line in (checkout / UNIFIED / "MANIFEST.sha256").read_text().splitlines():
        digest, name = line.split("  ", 1)
        ordered.append((checkout / UNIFIED / name, digest))
    expected = ["0033_"] + [f"e0034_{n:02d}" for n in range(10)] + [f"e0035_{n:02d}" for n in range(10)]
    require([path.name[:len(prefix)] for (path, _), prefix in zip(ordered, expected)] == expected
            and len(ordered) == 21, "release chain is 0033, e0034_00..09, e0035_00..09")
    chain = []
    for path, digest in ordered:
        data = path.read_bytes()
        require(HEX.fullmatch(digest) and sha256(data).hexdigest() == digest, "pinned release migration")
        chain.append((path.name, digest, data))
    return chain


def suffix_chain(checkout, directories, expected):
    chain = []
    for directory in directories:
        root = checkout / "database/experimental" / directory
        for line in (root / "MANIFEST.sha256").read_text().splitlines():
            digest, name = line.split("  ", 1)
            data = (root / name).read_bytes()
            require(HEX.fullmatch(digest) and sha256(data).hexdigest() == digest, "pinned release migration")
            chain.append((name, digest, data))
    require([name[:8] for name, _, _ in chain] == expected, "the chain is " + ", ".join(expected))
    return chain


def current_chain(checkout):
    """The exact pinned bytes the e0035 release lacked."""
    return suffix_chain(checkout, ("gregorian", "panchang"), ["e0036_00", "e0036_01", "e0037_00"])


def learning_chain(checkout):
    """The exact pinned bytes the installed Milestone 2 release lacks."""
    return suffix_chain(checkout, ("adhyayan",), ["e0038_00", "e0038_01", "e0038_02"])


def m4_chain(checkout):
    """The exact pinned bytes the installed Milestone 3 release lacks."""
    return suffix_chain(checkout, ("m4",), ["e0039_00", "e0039_01", "e0039_02", "e0039_03"])


def m5_chain(checkout):
    """The exact pinned bytes the installed Milestone 4 release lacks."""
    return suffix_chain(checkout, ("m5",), ["e0040_00"])


def m6_chain(checkout):
    """The exact pinned bytes the installed Milestone 5 release lacks."""
    return suffix_chain(checkout, ("m6",), ["e0041_00"])


def m7_chain(checkout):
    """The exact pinned bytes the installed Milestone 6 release lacks."""
    return suffix_chain(checkout, ("m7",), ["e0042_00"])


def m8_chain(checkout):
    return suffix_chain(checkout, ("m8",), ["e0043_00"])


def m9_chain(checkout):
    return suffix_chain(checkout, ("m9",), ["e0044_00"])


def m10_chain(checkout):
    """Study cards, yesterday and routine steps, in one step."""
    return suffix_chain(checkout, ("m10",), ["e0045_00", "e0045_01", "e0046_00", "e0047_00"])


def r1_chain(checkout):
    """Each message recognized by itself."""
    return suffix_chain(checkout, ("poll_order",), ["e0048_00"])


def m11_chain(checkout):
    """The reads of the app's service."""
    return suffix_chain(checkout, ("m11",), ["e0049_00"])


def m10_to_m11_chain(checkout):
    """R1 and M11 in one step, for an installation that never had R1."""
    return suffix_chain(checkout, ("poll_order", "m11"), ["e0048_00", "e0049_00"])


def m12_chain(checkout):
    """Everything that the manifest of Milestone 12 lists: the changes from the app, then the reminders on the phone."""
    listed = (checkout / "database/experimental/m12/MANIFEST.sha256").read_text().split()[1::2]
    require(listed and listed[0].startswith("e0050_00") and listed == sorted(listed), "the order of the Milestone 12 files")
    return suffix_chain(checkout, ("m12",), [name[:8] for name in listed])


# One migration step: its approval scopes, the capture and schema it starts from, its files, and its column defaults.
Stage = namedtuple("Stage", "rehearsal migration capture schema name chain defaults result")
STAGES = (
    Stage(SCOPE, MIGRATE_SCOPE, SCOPE_0032, SCHEMA_0032, "0032", release_chain, DEFAULTS, SCHEMA_RELEASE),
    Stage("schema-e0035 migration rehearsal", "personal e0035 release migration", SCOPE_RELEASE, SCHEMA_E0035, "e0035",
          current_chain, DEFAULTS_E0035, SCHEMA_CURRENT),
    Stage("schema-e0037 migration rehearsal", "personal e0037 release migration", SCOPE_RELEASE, SCHEMA_E0037, "e0037",
          learning_chain, DEFAULTS_E0037, SCHEMA_LEARNING),
    Stage("schema-e0038 migration rehearsal", "personal e0038 release migration", SCOPE_RELEASE, SCHEMA_E0038, "e0038",
          m4_chain, DEFAULTS_E0038, SCHEMA_M4),
    Stage("schema-e0039 migration rehearsal", "personal e0039 release migration", SCOPE_RELEASE, SCHEMA_E0039, "e0039",
          m5_chain, DEFAULTS_E0039, SCHEMA_M5),
    Stage("schema-e0040 migration rehearsal", "personal e0040 release migration", SCOPE_RELEASE, SCHEMA_E0040, "e0040",
          m6_chain, DEFAULTS_E0040, SCHEMA_M6),
    Stage("schema-e0041 migration rehearsal", "personal e0041 release migration", SCOPE_RELEASE, SCHEMA_E0041, "e0041",
          m7_chain, DEFAULTS_E0041, SCHEMA_M7),
    Stage("schema-e0042 migration rehearsal", "personal e0042 release migration", SCOPE_RELEASE, SCHEMA_E0042, "e0042",
          m8_chain, DEFAULTS_E0042, SCHEMA_M8),
    Stage("schema-e0043 migration rehearsal", "personal e0043 release migration", SCOPE_RELEASE, SCHEMA_E0043, "e0043",
          m9_chain, DEFAULTS_E0043, SCHEMA_M9),
    Stage("schema-e0044 migration rehearsal", "personal e0044 release migration", SCOPE_RELEASE, SCHEMA_E0044, "e0044",
          m10_chain, DEFAULTS_E0044, SCHEMA_M10),
    Stage("schema-e0047 migration rehearsal", "personal e0047 release migration", SCOPE_RELEASE, SCHEMA_E0047, "e0047",
          r1_chain, DEFAULTS_E0047, SCHEMA_R1),
    Stage("schema-e0048 migration rehearsal", "personal e0048 release migration", SCOPE_RELEASE, SCHEMA_E0048, "e0048",
          m11_chain, DEFAULTS_E0048, SCHEMA_M11),
    Stage("schema-e0047 to e0049 migration rehearsal", "personal e0047 to e0049 release migration", SCOPE_RELEASE, SCHEMA_E0047_M11, "e0047",
          m10_to_m11_chain, DEFAULTS_E0047_M11, SCHEMA_M11),
    Stage("schema-e0049 migration rehearsal", "personal e0049 release migration", SCOPE_RELEASE, SCHEMA_E0049, "e0049",
          m12_chain, DEFAULTS_E0049, SCHEMA_M12),
)


def stage_of(plan):
    return next(stage for stage in STAGES if plan["scope"] in (stage.rehearsal, stage.migration))


def fingerprint_sql(columns):
    """Per table: row count and an order-independent digest over the given (pre-migration) columns only."""
    require(columns, "beta table inventory")
    parts = []
    for table in sorted(columns):
        names = columns[table]
        schema, _, bare = table.rpartition(".")
        require(schema in ("", "adhyayan") and IDENTIFIER.fullmatch(bare) and names and all(IDENTIFIER.fullmatch(c) for c in names),
                "table and column identifiers")
        row = ",".join(f'"{c}"' for c in names)
        parts.append(f"SELECT '{table}',count(*),encode(sha256(convert_to(coalesce(string_agg(r,E'\\n' ORDER BY r COLLATE \"C\"),''),"
                     f"'UTF8')),'hex') FROM (SELECT ROW({row})::text AS r FROM {schema or 'beta'}.\"{bare}\") s")
    return "\nUNION ALL\n".join(parts) + ";"


def router_sql():
    exists = " AND ".join(f"to_regprocedure('{f}') IS NOT NULL" for f in ROUTER_FUNCTIONS)
    execute = " AND ".join(f"has_function_privilege('{f}','EXECUTE')" for f in GATEWAY_ENTRY_POINTS)
    return f"SET SESSION AUTHORIZATION personal_gateway; SELECT {exists} AND {execute};"


def parse_columns(raw):
    return {name: cols for name, *cols in (line.split() for line in raw.splitlines() if line.strip())}


def parse_fingerprints(raw):
    rows = (line.split("|") for line in raw.splitlines() if line)
    return {name: [int(count), value] for name, count, value in rows}


def inventory(sql):
    """Columns, row fingerprints and sequence positions through one ``sql(statement) -> str`` reader."""
    columns = parse_columns(sql(COLUMNS))
    require(len(columns) > 50, "beta table inventory")
    sequences = dict(line.split("|", 1) for line in sql(SEQUENCES).splitlines() if line)
    require(sequences and "denied" not in sequences.values(), "readable beta sequence positions")
    return columns, parse_fingerprints(sql(SETTINGS + fingerprint_sql(columns))), sequences


def backup(checkout, container, spool, certificate, certificate_sha256):
    """Run the existing daily-backup.sh; on timeout stop its whole process group and remove its plaintext staging."""
    staged = set(STAGING.glob("dincharya-daily.*"))
    process = subprocess.Popen(
        ["bash", str(checkout / "scripts/daily-backup.sh"), "--spool", container, str(spool), str(certificate),
         certificate_sha256], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        start_new_session=True)
    try:
        out, _ = process.communicate(timeout=600)
        if process.returncode:
            raise subprocess.CalledProcessError(process.returncode, "daily-backup.sh")
        return out
    finally:
        if process.poll() is None:
            for sig, grace in ((signal.SIGTERM, 10), (signal.SIGKILL, 30)):
                try:
                    os.killpg(process.pid, sig)
                    process.wait(timeout=grace)
                    break
                except (ProcessLookupError, subprocess.TimeoutExpired):
                    pass
        for leftover in set(STAGING.glob("dincharya-daily.*")) - staged:
            if leftover.is_dir() and not leftover.is_symlink() and leftover.stat().st_uid == os.getuid():
                shutil.rmtree(leftover, ignore_errors=True)


# ---------------------------------------------------------------- capture of the parked personal database

def parked_container(container):
    """The pinned personal database container of the parked compose project, with no application service running."""
    require(HEX.fullmatch(container), "container identity")
    labels = '{{.Image}} {{index .Config.Labels "com.docker.compose.project"}} {{index .Config.Labels "com.docker.compose.service"}}'
    require(tuple(command("docker", "inspect", "-f", labels, container).decode().split()) == PERSONAL_DB,
            "pinned parked personal database container")
    services = command("docker", "ps", "--format", '{{.Label "com.docker.compose.service"}}',
                       "--filter", "label=com.docker.compose.project=dincharya-personal").decode().split()
    require(set(services) <= {"db", "relay"}, "parked: no application container is running")


def reader(container, role="personal_backup"):
    def live(statement):
        # Read-only snapshot; nothing is committed.
        return command("docker", "exec", "-i", container, "psql", "-XqAt", "-v", "ON_ERROR_STOP=1",
                       "-U", role, "-d", DB,
                       data=("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY; SET LOCAL TIME ZONE 'UTC';\n" + statement.rstrip().rstrip(";")
                             + ";\nROLLBACK;\n").encode(), timeout=120).decode()
    return live


class Rows:
    """The ``execute(sql).fetchone()`` surface of bind_checkpoint_history, over a read-only reader."""

    def __init__(self, live):
        self.live = live

    def execute(self, statement):
        raw = self.live(statement)
        self.row = (None if not raw else raw == "t" if raw in ("t", "f") else json.loads(raw),)
        return self

    def fetchone(self):
        return self.row


def journal_head(journal, tip, custody):
    """Authenticated manifest and retained tip, read only: nothing is opened for writing, scrubbed or advanced."""
    key = private_bytes(private_root(custody), "journal.key", 32)
    require(len(key) == 32, "journal key size")
    manifest, _ = _read_manifest(private_root(journal), key)
    retained = _read_json(private_root(tip), "head.json")
    require(manifest["head"] == retained, "authenticated journal head equals the retained tip")
    return manifest, retained


def legacy_state(live, journal, tip, custody):
    """Everything the legacy rollback verifier binds, from one reader; compared before and after the archive."""
    baseline = json.loads(live("SELECT beta.cutover_baseline();"))
    names = live("SELECT tablename FROM pg_tables WHERE schemaname='beta';").splitlines()
    tables = json.loads(live(fingerprint_query(set(names))))
    epoch, raw = live(PG_HEAD).split("|")
    database_head = bind_checkpoint_history(Rows(live), raw)
    _, retained = journal_head(journal, tip, custody)
    require(set(tables) == set(names) and retained["authority_epoch"] == epoch == baseline["epoch"],
            "journal tip, live epoch and baseline agree")
    return dict(baseline=baseline, tables=tables, journal_head=retained, epoch=epoch, database_head=database_head)


# ---------------------------------------------------------------- capture of the parked personal database

def capture(container, spool, certificate, certificate_sha256, operator_root, checkout, journal=None, tip=None,
            journal_custody=None, schema="0032", migration=None):
    """Archive the parked database. ``0032`` also writes the legacy rollback capture; ``release`` (after the
    release migrations) records the inventory and baseline only, for the restore verification."""
    require(HEX.fullmatch(container) and HEX.fullmatch(certificate_sha256) and schema in ("0032", "release"),
            "capture identities")
    require(schema == "release" or None not in (journal, tip, journal_custody), "journal locations for schema 0032")
    require(schema == "0032" or migration is not None, "migration record for the release capture")
    _stopped(private_root(operator_root))
    revision = command("git", "-C", checkout, "rev-parse", "HEAD").decode()
    require(not command("git", "-C", checkout, "--no-optional-locks", "status", "--porcelain"), "exact clean source")
    parked_container(container)
    migration_sha256 = None
    if schema == "release":
        raw = protected(Path(migration), 1 << 20)
        done = json.loads(raw)
        stage = next((s for s in STAGES if s.migration == done["scope"]), None)
        require(stage is not None, "production migration record scope")
        pins = [[name, digest] for name, digest, _ in stage.chain(checkout)]
        require(canonical(done) == raw and done["changed_tables"] == []
                and done["defaults_violations"] == 0 and done["unvalidated_constraints"] == 0
                and done["router_attaches"] is True and done["applied"] == pins
                # Only the 0032 records written before this field existed may lack it; a recorded false never passes.
                and done.get("schema_complete", stage.name == "0032") is True,
                "passed production migration of the full release chain")
        migration_sha256 = sha256(raw).hexdigest()
    live = reader(container)
    installed = SCHEMA_0032 if schema == "0032" else {"0032": SCHEMA_E0035, "e0035": SCHEMA_CURRENT}.get(stage.name, stage.result)
    require(live(installed) == "t", f"parked database is PG17 schema {schema}")
    require(live(SENDING) == "t", "no delivery attempt is in flight")

    def state():
        legacy = legacy_state(live, journal, tip, journal_custody) if schema == "0032" else None
        baseline = legacy["baseline"] if legacy else json.loads(live("SELECT beta.cutover_baseline();"))
        return inventory(live), baseline, legacy

    (columns, before, sequences), baseline, legacy = first = state()
    sealed = backup(checkout, container, spool, certificate, certificate_sha256)
    digest = json.loads(sealed.decode().strip().splitlines()[-1])["ciphertext_sha256"]
    _ciphertext(private_root(spool), digest)
    require(inventory(live) == (columns, before, sequences), "parked database changed during the archive")
    require(state() == first, "rollback evidence (baseline, head, epoch or journal) changed during the archive")
    _stopped(private_root(operator_root))
    record = canonical(dict(scope=SCOPE_0032 if schema == "0032" else SCOPE_RELEASE, revision=revision,
                            container=container, archive_sha256=digest, captured_ns=time.time_ns(), columns=columns,
                            fingerprints=before, sequences=sequences, baseline=baseline,
                            **({"migration_sha256": migration_sha256} if migration_sha256 else {})))
    exclusive(Path(spool) / f"{digest}.capture.json", record)
    rollback = None
    if legacy:
        # Exactly the fields scripts/rem01_rollback_verify.py consumes; restore-rem01-rollback.py reads it unchanged.
        rollback = canonical(dict(artifact=digest + ".cms", schema=32, **legacy))
        require(len(rollback) <= 65536, "rollback capture within the verifier bound")
        exclusive(Path(spool) / f"{digest}.rollback-capture.json", rollback)
    return (digest, sha256(record).hexdigest(), sum(count for count, _ in before.values()),
            sha256(rollback).hexdigest() if rollback else None)


# ---------------------------------------------------------------- rehearsal on a disposable restore

def read_plan(path, pin, checkout, scope=SCOPE, fields=FIELDS, label="rehearsal", tmpfs=True):
    raw = protected(path, 8192)
    plan = json.loads(raw)
    require(
        HEX.fullmatch(pin) and sha256(raw).hexdigest() == pin and canonical(plan) == raw
        and set(plan) == fields and plan["scope"] in (scope if type(scope) is tuple else (scope,))
        and type(plan["opens"]) is int and type(plan["expires"]) is int
        and 0 < plan["expires"] - plan["opens"] <= 7200,
        f"exact owner-approved {label} plan",
    )
    revision = command("git", "-C", checkout, "rev-parse", "HEAD").decode()
    require(
        re.fullmatch("[0-9a-f]{40}", revision) and revision == plan["revision"]
        and not command("git", "-C", checkout, "--no-optional-locks", "status", "--porcelain"),
        f"exact clean {label} source",
    )
    remaining(plan)
    require(command("docker", "info", "--format", "{{.ID}}").decode() == plan["host"], "exact Acer daemon")
    require(not tmpfs or command("findmnt", "-n", "-M", "/dev/shm", "-o", "FSTYPE") == b"tmpfs", "protected tmpfs")
    return plan


def read_capture(plan, scope=SCOPE_0032):
    source = private_root(plan["archive_root"])
    raw = protected(Path(source) / f"{plan['archive_sha256']}.capture.json", 1 << 20)
    record = json.loads(raw)
    require(sha256(raw).hexdigest() == plan["capture_sha256"] and canonical(record) == raw
            and record["scope"] == scope and record["archive_sha256"] == plan["archive_sha256"],
            "exact capture of the approved archive")
    return record


def remove_scratch(nonce, name, container):
    """Remove only the labelled scratch; retry until it is confirmed absent or report its exact identity."""
    residual, until = [container or "unknown"], time.monotonic() + 180      # also when Docker hangs
    for attempt in range(6):
        if time.monotonic() > until:
            break
        try:
            found = set(command("docker", "ps", "-aq", "--no-trunc", "--filter", f"label={LABEL}={nonce}", timeout=30).decode().split())
            found |= set(command("docker", "ps", "-aq", "--no-trunc", "--filter", f"name=^/{name}$", timeout=30).decode().split())
        except subprocess.SubprocessError:
            time.sleep(1)
            continue
        if not found:
            if attempt:
                return
            time.sleep(1)  # a timed-out creation may still be completing on the daemon
            continue
        residual = sorted(found)
        for disposable in residual:
            try:
                require(HEX.fullmatch(disposable) and (container is None or disposable == container),
                        "cleanup container identity")
                label = command("docker", "inspect", "-f", '{{ index .Config.Labels "' + LABEL + '" }}', disposable, timeout=30)
                require(label.decode() == nonce, "cleanup container label")
                command("docker", "rm", "-f", disposable, timeout=30)
            except (subprocess.SubprocessError, ValueError):
                pass
        time.sleep(1)
    raise RuntimeError(f"scratch cleanup incomplete: {name} " + " ".join(residual))


@contextmanager
def restored_scratch(plan, passphrase, capture_scope, schema_sql, schema_name):
    """Restore the approved archive into a labelled networkless scratch (isolation, key pinning, bounded decrypt),
    require its inventory to equal the capture, and yield ``sql`` over the scratch superuser. The scratch is always
    removed, even when STOP or the owner's window expires."""
    def run(*argv, stdin=None, data=None):
        return command(*argv, stdin=stdin, data=data, timeout=min(remaining(plan), 120))

    source = private_root(plan["archive_root"])
    digest = plan["archive_sha256"]
    filename = _ciphertext(source, digest)
    captured = read_capture(plan, capture_scope)
    nonce = secrets.token_hex(12)
    name = f"m2-rehearsal-{nonce}"
    container = None
    with TemporaryDirectory(prefix="m2-rehearsal-", dir="/dev/shm") as temp:
        tmp = Path(temp)
        sealed = tmp / filename
        fd = _open_file(source, filename, os.O_RDONLY)
        with os.fdopen(fd, "rb") as original, sealed.open("xb") as copy:
            shutil.copyfileobj(original, copy)
        _ciphertext(tmp, digest)
        pinned_cert, pinned_key = tmp / "recipient.pem", tmp / "recovery.pem"
        certificate = protected(Path(plan["recipient_pem"]), 8192)
        require(sha256(certificate).hexdigest() == plan["recipient_sha256"], "exact CMS recipient")
        exclusive(pinned_cert, certificate)
        key = protected(Path(plan["recovery_key"]), 16384)
        require(sha256(key).hexdigest() == plan["recovery_key_sha256"], "exact approved recovery key")
        exclusive(pinned_key, key)
        del key
        dump = tmp / "dump"
        require(remaining(plan) > 120, "allow the bounded CMS decrypt within the approved window")
        with dump.open("xb") as sink:
            decrypt(sealed, pinned_cert, pinned_key, passphrase, sink)
        pinned_key.unlink()
        bootstrap = tmp / "bootstrap"
        exclusive(bootstrap, secrets.token_hex(32).encode())

        def sql(statement):
            return run("docker", "exec", "-i", container, "psql", "-XqAt", "-v", "ON_ERROR_STOP=1",
                       "-U", "postgres", "-d", DB, data=statement.encode()).decode()

        try:
            container = run(
                "docker", "run", "--name", name, "--pull", "never", "--network", "none", "--tmpfs",
                "/var/lib/postgresql/data", "--mount",
                f"type=bind,src={bootstrap},dst=/run/restore-bootstrap,readonly",
                "--label", f"{LABEL}={nonce}", "-d", "-e",
                "POSTGRES_PASSWORD_FILE=/run/restore-bootstrap", "-e", f"POSTGRES_DB={DB}", PG,
            ).decode()
            Scratch(container, nonce)
            for _ in range(40):
                try:
                    if run("docker", "exec", container, "cat", "/proc/1/comm") == b"postgres" and sql("SELECT 1;") == "1":
                        break
                except subprocess.CalledProcessError:
                    pass
                time.sleep(0.3)
            else:
                raise RuntimeError("disposable PostgreSQL readiness")
            sql(" ".join(f'CREATE ROLE "{role}" NOLOGIN;' for role in ROLES))
            with dump.open("rb") as stream:
                run("docker", "exec", "-i", container, "pg_restore", "-e", "-1", "-U", "postgres", "-d", DB, stdin=stream)
            require(sql(schema_sql) == "t" and sql(NOLOGIN) == "t",
                    f"restored archive is PG17 schema {schema_name} with NOLOGIN roles")
            # No fence: production migrates the parked, unfenced state, so the scratch is unfenced too. It stays
            # networkless with NOLOGIN roles and is destroyed afterwards.
            columns, before, sequences = inventory(sql)
            require((columns, before, sequences) == (captured["columns"], captured["fingerprints"], captured["sequences"]),
                    "restored archive equals the captured parked database")
            yield sql, run, container, nonce, captured, (columns, before, sequences)
        finally:
            remove_scratch(nonce, name, container)


def rehearse(plan, chain, output, passphrase):
    digest = plan["archive_sha256"]
    stage = stage_of(plan)
    with restored_scratch(plan, passphrase, stage.capture, stage.schema, stage.name) as (
            sql, run, container, nonce, captured, state):
        columns, before, sequences = state
        applied = []
        for filename_, pin, data in chain:
            Scratch(container, nonce)
            try:
                run("docker", "exec", "-i", container, "psql", "-XqAt", "-v", "ON_ERROR_STOP=1",
                    "-U", "postgres", "-d", DB, data=data)
            except subprocess.CalledProcessError:
                raise RuntimeError(f"release migration {filename_} failed") from None
            applied.append([filename_, sha256(data).hexdigest()])
        after = parse_fingerprints(sql(SETTINGS + fingerprint_sql(columns)))
        changed = sorted(table for table in before if after.get(table) != before[table])
        result = dict(
            scope=stage.rehearsal, revision=plan["revision"], archive_sha256=digest, capture_sha256=plan["capture_sha256"],
            tables=len(before), rows=sum(count for count, _ in before.values()), applied=applied,
            changed_tables=changed, defaults_violations=int(sql(stage.defaults)),
            unvalidated_constraints=int(sql(UNVALIDATED)), router_attaches=sql(router_sql()) == "t",
            schema_complete=sql(stage.result) == "t",
            fingerprints_after=after,
        )
    remaining(plan)
    exclusive(output / "rehearsal.json", canonical(result))
    require(
        not result["changed_tables"] and result["defaults_violations"] == 0
        and result["unvalidated_constraints"] == 0 and result["router_attaches"] and result["schema_complete"],
        "release migrations preserved every row, defaulted, validated and attach the conflict router",
    )
    return result


def verify_restore(plan, output, passphrase):
    """Restore the post-migration archive and prove it equals the capture; applies no migration."""
    with restored_scratch(plan, passphrase, SCOPE_RELEASE, SCHEMA_RELEASE, "release") as (sql, _, _, _, captured, state):
        restored = json.loads(sql("SET SESSION AUTHORIZATION personal_backup; SELECT beta.cutover_baseline();"))
        expected = captured["baseline"]["history_sha256"]
        result = dict(scope=VERIFY_SCOPE, revision=plan["revision"], archive_sha256=plan["archive_sha256"],
                      capture_sha256=plan["capture_sha256"], tables=len(state[1]),
                      rows=sum(count for count, _ in state[1].values()), inventory_equal=True,
                      restored_history_sha256=restored["history_sha256"], captured_history_sha256=expected,
                      history_equal=restored["history_sha256"] == expected)
    remaining(plan)
    exclusive(output / "restore-verification.json", canonical(result))
    require(result["history_equal"], "restored baseline history equals the captured baseline history")
    exclusive(output / "restore-review.json", canonical(
        {"archive_sha256": plan["archive_sha256"], "history_sha256": expected, "restored": True}))
    return result


# ---------------------------------------------------------------- production apply to the parked personal database

def read_rehearsal(plan, chain):
    raw = protected(Path(plan["rehearsal"]), 1 << 20)
    record = json.loads(raw)
    require(
        sha256(raw).hexdigest() == plan["rehearsal_sha256"] and canonical(record) == raw
        and record["scope"] == stage_of(plan).rehearsal and record["revision"] == plan["revision"]
        and record["archive_sha256"] == plan["archive_sha256"] and record["capture_sha256"] == plan["capture_sha256"]
        and record["changed_tables"] == [] and record["defaults_violations"] == 0
        and record["unvalidated_constraints"] == 0 and record["router_attaches"] is True
        and record.get("schema_complete") is True
        and record["applied"] == [[name, sha256(data).hexdigest()] for name, _, data in chain],
        "passed rehearsal of exactly this archive and release chain",
    )
    return record


def atomic(path, data):
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("wb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


def migrate(plan, chain, output):
    def run(*argv, data=None):
        return command(*argv, data=data, timeout=min(remaining(plan), 600))

    stage = stage_of(plan)
    container = plan["container"]
    parked_container(container)
    captured = read_capture(plan, stage.capture)
    read_rehearsal(plan, chain)
    live = reader(container)
    admin = reader(container, "postgres")  # backend_type of other roles' sessions is hidden from personal_backup

    def quiet():
        remaining(plan)  # window and STOP
        require(admin(SESSIONS) == "0", "no other client session on the parked database")
        require(live(LOCKS) == "0", "no checkpoint or authority advisory lock is held")

    require(live(stage.schema) == "t", f"parked database is PG17 schema {stage.name}")
    require(inventory(live) == (captured["columns"], captured["fingerprints"], captured["sequences"]),
            "parked database equals the archived capture, so the archive is an exact rollback point")
    _ciphertext(private_root(plan["archive_root"]), plan["archive_sha256"])
    require(container == captured["container"], "the captured container is the one being migrated")
    require(json.loads(live("SELECT beta.cutover_baseline();")) == captured["baseline"],
            "live baseline equals the captured baseline")
    quiet()
    applied, in_flight = [], None
    progress = output / "migration-progress.json"

    def record():
        atomic(progress, canonical(dict(applied=applied, in_flight=in_flight)))

    record()
    name = None
    try:
        for name, _, data in chain:
            quiet()
            in_flight = [name, sha256(data).hexdigest()]
            record()
            run("docker", "exec", "-i", container, "psql", "-XqAt", "-v", "ON_ERROR_STOP=1",
                "-U", "postgres", "-d", DB, data=data)
            applied.append(in_flight)
            in_flight = None
            record()
        quiet()  # a session that appeared during the chain
    except Exception as exc:
        unknown = (f"the outcome of {in_flight[0]} is UNKNOWN (it may have committed); " if in_flight else "")
        raise RuntimeError(
            f"release migration {name} failed or was refused ({type(exc).__name__}); {len(applied)} earlier files are "
            f"committed (migration-progress.json); {unknown}never retry; STOP must stay and the Phase A archive is the "
            "rollback point"
        ) from None
    check = reader(container, "postgres")
    after = parse_fingerprints(check(SETTINGS + fingerprint_sql(captured["columns"])))
    before = captured["fingerprints"]
    changed = sorted(table for table in before if after.get(table) != before[table])
    result = dict(
        scope=plan["scope"], revision=plan["revision"], archive_sha256=plan["archive_sha256"],
        capture_sha256=plan["capture_sha256"], database="personal", tables=len(before),
        rows=sum(count for count, _ in before.values()), applied=applied, changed_tables=changed,
        defaults_violations=int(check(stage.defaults)), unvalidated_constraints=int(check(UNVALIDATED)),
        router_attaches=check(router_sql()) == "t",
        schema_complete=check(stage.result) == "t", fingerprints_after=after,
    )
    exclusive(output / "migration.json", canonical(result))
    require(
        not result["changed_tables"] and result["defaults_violations"] == 0
        and result["unvalidated_constraints"] == 0 and result["router_attaches"] and result["schema_complete"],
        "release migrations preserved every row, defaulted, validated and attach the conflict router",
    )
    return result


# ---------------------------------------------------------------- read-only custody verification

PASSFILES = ("personal_journal_attestor.pgpass", "personal_lunar_reviewer.pgpass", "personal_lunar_publisher.pgpass")


def custody(container, operator_root, journal, tip, journal_custody, passfiles):
    _stopped(private_root(operator_root))
    parked_container(container)
    authority = json.loads(reader(container)(AUTHORITY))
    manifest, retained = journal_head(journal, tip, journal_custody)
    scrub_age = time.time_ns() - manifest["scrubbed_ns"]
    files = {}
    for path in passfiles:
        info = os.lstat(path)  # never opened: contents stay unread
        files[str(path)] = (stat.S_ISREG(info.st_mode) and stat.S_IMODE(info.st_mode) == 0o600
                            and info.st_uid == os.geteuid() and info.st_nlink == 1)
    scrub_required = not 0 <= scrub_age <= SCRUB_MAX_AGE_NS
    checks = {"tip_epoch_is_live_epoch": retained["authority_epoch"] == authority["epoch"],
              "passfiles_private": bool(files) and all(files.values()),
              "passfiles_complete": set(PASSFILES) <= {Path(path).name for path in files},
              "scrub_current": not scrub_required}
    return dict(container=container, epoch=authority["epoch"], enabled=authority["enabled"],
                journal_head_equals_tip=True, scrub_age_ns=scrub_age,
                scrub_required=scrub_required, passfiles=files, checks=checks,
                ok=all(checks.values()))


def scrub(container, operator_root, journal, tip, journal_custody):
    """Host-side full integrity scrub of the parked journal; never rebuilds, never advances the tip."""
    _stopped(private_root(operator_root))
    parked_container(container)
    live, admin = reader(container), reader(container, "postgres")

    def quiet():
        require(admin(SCRUB_SESSIONS) == "0", "no other client session on the parked database")
        require(live(LOCKS) == "0", "no checkpoint or authority advisory lock is held")

    quiet()
    key = private_bytes(private_root(journal_custody), "journal.key", 32)
    require(len(key) == 32, "journal key size")
    custodian = FileHeadCustody(private_root(tip))
    before = custodian.read()
    epoch = json.loads(live(AUTHORITY))["epoch"]
    require(epoch == before["authority_epoch"], "retained tip is for the live authority epoch")
    SegmentedJournal.scrub(private_root(journal), key, trusted_head=before, rebuild=False)
    require(custodian.read() == before, "Independent tip changed during integrity scrub")
    quiet()
    manifest, retained = journal_head(journal, tip, journal_custody)
    require(retained == before, "authenticated journal head equals the retained tip")
    return dict(epoch=epoch, scrubbed_ns=manifest["scrubbed_ns"], head_sha256=sha256(canonical(before)).hexdigest())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    cap = sub.add_parser("capture")
    for name in ("container", "spool", "certificate", "certificate_sha256", "operator_root"):
        cap.add_argument(name)
    for name in ("journal", "tip", "journal_custody"):
        cap.add_argument("--" + name.replace("_", "-"), dest=name, type=Path)  # required for schema 0032
    cap.add_argument("--schema", choices=("0032", "release"), default="0032")
    cap.add_argument("--migration", type=Path)  # migration.json, required for schema release
    ver = sub.add_parser("verify-restore")
    ver.add_argument("plan", type=Path)
    ver.add_argument("owner_approved_plan_sha256")
    mig = sub.add_parser("migrate")
    mig.add_argument("plan", type=Path)
    mig.add_argument("owner_approved_plan_sha256")
    cus = sub.add_parser("custody")
    cus.add_argument("--container", required=True)
    cus.add_argument("--operator-root", required=True, type=Path)
    for name in ("journal", "tip", "journal_custody"):
        cus.add_argument("--" + name.replace("_", "-"), dest=name, required=True, type=Path)
    cus.add_argument("--passfile", action="append", default=[], type=Path)
    scr = sub.add_parser("scrub")
    scr.add_argument("--container", required=True)
    scr.add_argument("--operator-root", required=True, type=Path)
    for name in ("journal", "tip", "journal_custody"):
        scr.add_argument("--" + name.replace("_", "-"), dest=name, required=True, type=Path)
    reh = sub.add_parser("rehearse")
    reh.add_argument("plan", type=Path)
    reh.add_argument("owner_approved_plan_sha256")
    args = parser.parse_args()
    os.umask(0o077)
    checkout = Path(__file__).resolve().parents[1]
    os.chdir(checkout)
    if args.action == "capture":
        digest, record, rows, rollback = capture(
            args.container, Path(args.spool), Path(args.certificate), args.certificate_sha256,
            Path(args.operator_root), checkout, args.journal, args.tip, args.journal_custody, args.schema, args.migration)
        print(json.dumps({"archive_sha256": digest, "capture_sha256": record, "rows": rows,
                          **({"rollback_capture_sha256": rollback} if rollback else {})}))
        return
    if args.action == "custody":
        summary = custody(args.container, args.operator_root, args.journal, args.tip, args.journal_custody,
                          args.passfile)
        print(canonical(summary).decode())
        raise SystemExit(0 if summary["ok"] else 1)
    if args.action == "scrub":
        print(canonical(scrub(args.container, args.operator_root, args.journal, args.tip,
                              args.journal_custody)).decode())
        return
    if args.action == "migrate":
        plan = read_plan(args.plan, args.owner_approved_plan_sha256, checkout,
                         tuple(stage.migration for stage in STAGES), MIGRATE_FIELDS,
                         "migration", tmpfs=False)
        chain = stage_of(plan).chain(checkout)
        output = Path(plan["output"])
        private_root(output.parent)
        require(not output.resolve().is_relative_to(checkout), "separate migration output directory")
        output.mkdir(mode=0o700)
        result = migrate(plan, chain, output)
        print(f"PASS personal release migration: {result['tables']} tables and {result['rows']} rows unchanged across "
              f"{len(result['applied'])} release migrations; conflict router attaches; STOP is untouched")
        return
    verifying = args.action == "verify-restore"
    plan = (read_plan(args.plan, args.owner_approved_plan_sha256, checkout, VERIFY_SCOPE, FIELDS, "restore verification")
            if verifying else read_plan(args.plan, args.owner_approved_plan_sha256, checkout,
                                        tuple(stage.rehearsal for stage in STAGES)))
    chain = None if verifying else stage_of(plan).chain(checkout)
    output = Path(plan["output"])
    private_root(output.parent)
    require(not output.resolve().is_relative_to(checkout), "separate rehearsal output directory")
    output.mkdir(mode=0o700)
    # The recovery custodian supplies one passphrase on stdin, never in argv or an environment variable.
    require(not sys.stdin.isatty(), "protected recovery input pipe")
    passphrase = sys.stdin.buffer.readline(4097).removesuffix(b"\n")
    require(passphrase and len(passphrase) <= 4096, "protected recovery input pipe")
    if verifying:
        result = verify_restore(plan, output, passphrase)
        print(f"PASS release restore verification: restored archive equals the capture ({result['tables']} tables, "
              f"{result['rows']} rows) and its baseline history; scratch removed")
        return
    result = rehearse(plan, chain, output, passphrase)
    print(f"PASS {plan['scope']}: restored archive equals the capture; {result['tables']} tables and "
          f"{result['rows']} rows unchanged across {len(result['applied'])} release migrations; conflict router "
          "attaches; scratch removed")


def interrupted(signum, _frame):
    # The guarded finally path still owns scratch cleanup.
    raise RuntimeError(f"interrupted by signal {signum}")


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, interrupted)
    signal.signal(signal.SIGHUP, interrupted)
    signal.signal(signal.SIGINT, interrupted)
    try:
        main()
    except (ValueError, OSError, RuntimeError, KeyError, TypeError, JournalError, subprocess.SubprocessError) as exc:
        raise SystemExit(f"STOP: release capture or rehearsal failed ({type(exc).__name__}: {exc})") from None
