#!/usr/bin/env python3
"""Read only: is the lunar calendar in the personal database usable now, and until when?

Usage: lunar-coverage.py [CONTAINER]

One query in a READ ONLY transaction as personal_backup. It returns counts and date ranges of the public calendar tables
only: no rule, reminder, message, identity or setting. Exit 0 = usable, 1 = not usable, 3 = usable but refresh is due.
"""
from datetime import date, timedelta
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
CONTAINER = "dincharya-personal-db-1"
INVENTORIES = ("docs/evidence/lunar-functional/incident-inventory.json",
               *sorted(p.relative_to(ROOT).as_posix() for p in ROOT.glob("docs/evidence/forecast-*/inventory.json")))
RULES = 60              # Tithi 1 to 30, Amanta and Purnimanta
REFRESH = 60            # days before the last published date

# The windows a request can use, exactly as beta.lunar_lookup_windows (e0037) filters them.
QUERY = """
WITH clock AS (SELECT now() AS at, (now() AT TIME ZONE 'Asia/Kolkata')::date AS today),
usable AS (
  SELECT p.* FROM beta.lunar_profile p JOIN beta.lunar_profile_scope s ON s.profile=p.digest AND s.scope='qualified'
  WHERE p.frequency='monthly' AND p.month IS NULL AND p.intercalation='ordinary' AND p.repeated='review'
    AND p.birth_basis='explicit_rule'
    AND NOT EXISTS(SELECT FROM beta.lunar_profile_withdrawal w WHERE w.profile=p.digest)),
windows AS (
  SELECT p.first_day,p.end_day,count(*) AS profiles,count(DISTINCT (p.convention,p.ordinal)) AS rules,
    count(*) FILTER (WHERE p.digest=ANY('{%s}'::text[])) AS reviewed,
    sum((SELECT count(*) FROM beta.lunar_forecast f WHERE f.profile=p.digest AND f.selected_day IS NOT NULL)) AS selected,
    sum((SELECT count(*) FROM beta.lunar_forecast f WHERE f.profile=p.digest AND f.selected_day IS NULL)) AS withheld,
    sum((SELECT count(*) FROM beta.lunar_forecast f,clock WHERE f.profile=p.digest AND f.selected_day>clock.today)) AS ahead,
    max((SELECT max(f.selected_day) FROM beta.lunar_forecast f WHERE f.profile=p.digest)) AS last_selected
  FROM usable p GROUP BY 1,2)
SELECT json_build_object(
 'today',(SELECT today FROM clock),
 'profiles',(SELECT count(*) FROM beta.lunar_profile),
 'usable',(SELECT count(*) FROM usable),
 'withdrawn',(SELECT count(*) FROM beta.lunar_profile_withdrawal),
 'overlapping',(SELECT count(*) FROM usable a JOIN usable b ON (a.convention,a.ordinal)=(b.convention,b.ordinal)
     AND a.digest<b.digest AND a.first_day<b.end_day AND b.first_day<a.end_day),
 'windows',(SELECT coalesce(json_agg(w ORDER BY w.first_day,w.end_day),'[]') FROM windows w),
 'grants',(SELECT json_build_object('total',count(*),'unpublished',count(*) FILTER (WHERE NOT EXISTS(
       SELECT FROM beta.lunar_profile p WHERE p.digest=g.profile_digest)),
     'authorized_from',min(authorized_at)::date,'authorized_to',max(authorized_at)::date,'last_expiry',max(expires_at))
   FROM beta.lunar_qualification_grant g),
 'adjacent_window_fix',(SELECT count(*)=2 FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace WHERE n.nspname='beta'
     AND p.proname IN ('ui_matching_lunar_profiles','draft_lunar_pair_scope_base')
     AND p.prosrc ~ 'lunar_lookup_windows|lunar_pair_profiles'));
"""


def query():
    reviewed = {digest for path in INVENTORIES for name, digest in reviewed_files(path) if name.endswith(".profile")}
    return QUERY % ",".join(sorted(reviewed))


def reviewed_files(path):
    value = json.loads((ROOT / path).read_bytes())
    return value.get("files", value).items()


def decide(report, rules=RULES):
    """(state, reason, last covered day). States: valid, refresh, stale, publish, upgrade, inspect."""
    today, end = date.fromisoformat(report["today"]), None
    for window in report["windows"]:            # walk the complete windows that follow each other from today
        first, last = date.fromisoformat(window["first_day"]), date.fromisoformat(window["end_day"])
        if last > today and first <= (end or today) and window["rules"] >= rules and window["ahead"]:
            end = max(end or last, last)
    if not report["profiles"]:
        return "publish", "No calendar is published.", None
    if end is None:
        ended = all(date.fromisoformat(w["end_day"]) <= today for w in report["windows"])
        return ("stale", "The published calendar has ended.", None) if ended else (
            "publish", "The published calendar does not cover today for every Tithi.", None)
    last = end - timedelta(days=1)
    if report["overlapping"]:
        return "inspect", "Two published calendars overlap, so requests are refused.", last
    if not report["adjacent_window_fix"]:
        return "upgrade", "The calendar is published, but this database cannot yet choose between two periods.", last
    if (end - today).days <= REFRESH:
        return "refresh", f"The calendar ends on {last:%d %b %Y}. Publish the next period.", last
    return "valid", f"The calendar is published and usable through {last:%d %b %Y}. " \
                    f"Publish the next period by {end - timedelta(days=REFRESH):%d %b %Y}.", last


def read(container):
    run = subprocess.run(["docker", "exec", "-i", container, "psql", "-XqAt", "-v", "ON_ERROR_STOP=1", "-U", "personal_backup",
                          "-d", "dincharya_personal_candidate"], capture_output=True, timeout=60,
                         input=("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;\n" + query() + "ROLLBACK;\n").encode())
    if run.returncode:
        sys.exit("The calendar could not be read. Is the database container running?")
    return json.loads(run.stdout)


def main(argv):
    if len(argv) > 1 or argv[:1] in (["-h"], ["--help"]):
        sys.exit(__doc__)
    report = read(argv[0] if argv else CONTAINER)
    for window in report["windows"]:
        print("{first_day} up to {end_day} (not included): {rules} rules, {reviewed} of {profiles} match the reviewed files, "
              "{selected} dates, {withheld} withheld, {ahead} still ahead".format(**window))
    print(json.dumps({k: v for k, v in report.items() if k != "windows"}, sort_keys=True))
    state, reason, _ = decide(report)
    print(f"{state.upper()}: {reason}")
    return {"valid": 0, "refresh": 3}.get(state, 1)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
