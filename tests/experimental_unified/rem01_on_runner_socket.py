"""Run the original seven REM-01 assertions on the unified runner's fresh PG17 socket."""

from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
import unittest

import psycopg


def main(socket_arg):
    socket = Path(socket_arg)
    if (os.environ.get("STAGE1_NATIVE_ALLOW") != "disposable-only"
            or not re.fullmatch(r"/tmp/dincharya-stage1-native\.[A-Za-z0-9]+/gateway-socket", socket_arg)
            or not (socket / ".s.PGSQL.5432").is_socket()):
        raise SystemExit("Native REM-01 requires the isolated Stage 1 runner socket")

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "integration"))
    from rem01_confirmation_native import ConfirmationAgainstPostgresTest, DATABASE, MARKER, SEED, _phase

    class UnifiedConfirmationTest(ConfirmationAgainstPostgresTest):
        @classmethod
        def setUpClass(cls):
            with psycopg.connect(host=socket_arg, port=5432, user="postgres", dbname=DATABASE, autocommit=True) as conn:
                allowed, = conn.execute("""
                    SELECT current_setting('server_version_num')::int=170011
                      AND inet_server_addr() IS NULL
                      AND NOT EXISTS(SELECT FROM beta.authority)
                      AND NOT EXISTS(SELECT FROM beta.proposal)
                      AND to_regclass('beta.occurrence_review_notice') IS NOT NULL
                      AND has_function_privilege('personal_gateway',
                          'beta.ui_decision_reminders(bigint,bigint,uuid)','EXECUTE')
                """).fetchone()
                if allowed is not True:
                    raise RuntimeError("Fresh unified schema with the 0033 reminder API is required")
                conn.execute(SEED)
            capture = StringIO()
            with TemporaryDirectory(prefix="rem01-", dir=socket.parent) as scratch, redirect_stdout(capture):
                _phase(socket_arg, journal_dir=Path(scratch) / "journal")
            lines = [line[len(MARKER):] for line in capture.getvalue().splitlines() if line.startswith(MARKER)]
            if len(lines) != 1:
                raise RuntimeError("Missing or duplicate REM-01 result")
            cls.observed = json.loads(lines[0])
            # The inherited assertions select the reminder-enabled 0033
            # contract. The unified overlay retains that installed API.
            cls.migrations = 33

    suite = unittest.defaultTestLoader.loadTestsFromTestCase(UnifiedConfirmationTest)
    if suite.countTestCases() != 7:
        raise SystemExit("Expected exactly seven REM-01 assertions")
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() and result.testsRun == 7 and not result.skipped else 1


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: rem01_on_runner_socket.py /absolute/runner/socket")
    sys.exit(main(sys.argv[1]))
