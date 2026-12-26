#!/usr/bin/env python3
"""Rehearse a lunar calendar publication on a disposable database: rehearse-lunar-publication.py BUNDLE

BUNDLE is the private directory of 120 generated files. The real publisher (scripts/publish-lunar-inventory.py) and the real
worker run against a throwaway PostgreSQL and a fake Telegram. Nothing here can reach the personal installation: the
publisher's connections are redirected to the throwaway server. docs/engineering/LUNAR-PUBLICATION.md has the procedure.

Order: worker runs under its approval; publishing without STOP is refused; STOP; publish 60 rules; run again (nothing new);
STOP lifted; the worker continues under the same approval; the PAN-15 requests pass.
"""
from hashlib import sha256
import json
import os
from pathlib import Path
import runpy
import secrets
import sys
import time
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main(bundle):
    import psycopg
    from psycopg import sql
    from dincharya.authority_journal import canonical
    from tools.l2test import cases, stage as stg
    from tools.l2test.runner import Env

    publisher = runpy.run_path(str(ROOT / "scripts/publish-lunar-inventory.py"), run_name="rehearsal")
    coverage = runpy.run_path(str(ROOT / "scripts/lunar-coverage.py"), run_name="rehearsal")
    env = Env(lunar=cases.PAN15[:2])            # the current period; the publisher adds the next one
    real, attempt = psycopg.connect, 0
    try:
        env.up()
        env.boot()
        env.admin.execute("ALTER ROLE personal_backup LOGIN")
        custody = stg.private_dir(env.run_dir / "publication-custody")
        output = stg.private_dir(env.run_dir / "publication-output")
        stg.private_file(custody / "journal.key", (env.stage.custody / "journal.key").read_bytes())
        for role in publisher["ROLES"]:
            key = env.stage.keys.get(role) or secrets.token_hex(32)
            env.admin.execute(sql.SQL("ALTER ROLE {} LOGIN PASSWORD {}").format(sql.Identifier(role), sql.Literal(key)))
            stg.private_file(custody / f"{role}.pgpass", f"127.0.0.1:{env.pg.port}:*:{role}:{key}\n")

        def publish():
            """The real command with one fresh plan. Returns its exit reason, or its result counts."""
            nonlocal attempt
            attempt += 1
            now = int(time.time())
            plan = dict(scope=publisher["SCOPE"], revision="1" * 40, opens=now - 1, expires=now + 3600,
                        operator_root=str(env.stage.root), inventory=str(ROOT / publisher["INVENTORY"]),
                        inventory_sha256=sha256((ROOT / publisher["INVENTORY"]).read_bytes()).hexdigest(),
                        bundle=str(bundle), journal=str(env.stage.journal), tip=str(env.stage.tip), custody=str(custody),
                        socket="db", output=str(output / f"result-{attempt}"),
                        manifest_sha256=sha256((ROOT / publisher["MANIFEST"]).read_bytes()).hexdigest())
            path, raw = output / f"plan-{attempt}.json", canonical(plan)
            stg.private_file(path, raw)
            redirect = lambda **kw: real(**{**kw, "host": "127.0.0.1", "port": env.pg.port})  # noqa: E731
            with mock.patch.object(psycopg, "connect", redirect), \
                    mock.patch.object(sys, "argv", ["publish", str(path), sha256(raw).hexdigest()]):
                try:
                    publisher["main"]()
                except (OSError, ValueError) as exc:
                    return type(exc).__name__
            return json.loads((output / f"result-{attempt}").read_bytes())["counts"]

        def windows():
            report = coverage["read"](env.pg.name)
            return [w["rules"] for w in report["windows"]], report["grants"]["unpublished"]

        def expect(got, want, what):
            cases.check(got == want, f"{what}: {got}, expected {want}")
            print("ok", what, flush=True)

        expect(publish(), "FileNotFoundError", "refused while STOP is absent")
        expect(windows(), ([2], 0), "nothing was published")
        env.stop_worker()
        stg.private_file(env.stage.root / "STOP", b"")
        started = time.monotonic()
        expect(publish(), {"published": 60, "already-published": 0}, "60 rules published under STOP")
        print(f"   {time.monotonic() - started:.0f} seconds", flush=True)
        expect(publish(), {"published": 0, "already-published": 60}, "a second run changes nothing")
        expect(windows(), ([2, 60], 0), "both periods are in the database, no open grant")
        (env.stage.root / "STOP").unlink()
        env.boot()
        print("ok the worker continues under the same approval and journal", flush=True)
        cases.pan15_journey(env)
        print("ok PAN-15: one request for every Ekadashi, then Shukla and Krishna separately", flush=True)
    finally:
        env.close()
    if env.cleanup_error:
        raise SystemExit(env.cleanup_error)
    print("PASS")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    os.umask(0o077)
    main(Path(sys.argv[1]).resolve())
