#!/usr/bin/env python3
"""Take the personal data out as readable files: schedules, single-date changes, coming dates, reminders, learning, routines and bills.

Usage: personal-export.py NEW_FOLDER [CONTAINER]

NEW_FOLDER must not exist yet; it is made private and nothing is ever overwritten. Each part is written as CSV (for a
spreadsheet) and as JSON; coming-dates.ics can be opened by a calendar program. All times are IST.
The database is read once, in one READ ONLY transaction as personal_backup. The bot is not stopped and nothing is changed.
Do not run it during an upgrade. The files are not encrypted. No key, token, Telegram number or internal record is included.
Exit 0 = the files hold exactly what the database counted.
"""
import csv
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
CONTAINER = "dincharya-personal-db-1"
IST = timezone(timedelta(hours=5, minutes=30))


def ist(column):
    return f"to_char({column} AT TIME ZONE 'Asia/Kolkata','YYYY-MM-DD HH24:MI')"


# A preview that was never confirmed is not a schedule, and neither is the request to skip, move or cancel one.
COMMON = """WITH RECURSIVE saved AS (
  SELECT p.*,CASE WHEN p.state IN ('active','paused') AND p.epoch<>(SELECT epoch FROM beta.authority)
                  THEN 'ended by a restore' ELSE p.state END AS shown
  FROM beta.proposal p LEFT JOIN beta.ui_change c ON c.proposal=p.id
  WHERE coalesce(c.action,'replace')='replace' AND (p.state IN ('active','paused')
    OR EXISTS(SELECT FROM beta.occurrence o WHERE o.rule=p.id) OR EXISTS(SELECT FROM beta.ui_change t WHERE t.target=p.id))),
 planned AS (SELECT l.goal,s.id FROM adhyayan.plan l JOIN saved s ON s.id=l.proposal
  UNION SELECT q.goal,s.id FROM planned q JOIN beta.ui_change c ON c.target=q.id AND c.action='replace' JOIN saved s ON s.id=c.proposal)
"""
# name: (rows, order, independent count)
PARTS = {
    "schedules": ("""SELECT s.id AS schedule,s.title,s.shown AS state,s.frequency AS repeat,s.starts::text AS first_day,
        to_char(s.at_time,'HH24:MI') AS time,s.duration_minutes AS minutes,s.offsets AS reminders_minutes_before,
        c.target AS replaces,s.gregorian AS repeat_rule,
        coalesce((SELECT json_build_object('frequency',min(q.frequency),'month',min(q.month),'convention',min(q.convention),
                    'ordinals',json_agg(DISTINCT q.ordinal),'months',min(q.intercalation),'repeated',min(q.repeated),'basis',min(q.birth_basis))
           FROM (SELECT g.profile FROM beta.lunar_generic_rule g WHERE g.rule=s.id
                 UNION SELECT m.profile FROM beta.lunar_rule_member m WHERE m.rule=s.id) x
           JOIN beta.lunar_profile q ON q.digest=x.profile HAVING count(*)>0),
          -- before the next one: an early monthly rule has a row there too
          (SELECT json_build_object('frequency','monthly','month',NULL,'convention',d.convention,'ordinals',json_build_array(25),
                    'months',l.month_kind,'repeated',l.repeated,'basis',l.basis)
           FROM beta.monthly_dashami_rule d JOIN beta.lunar_schedule l ON l.rule=d.rule WHERE d.rule=s.id),
          (SELECT json_build_object('name',l.lunar_key,'annual',l.annual,'months',l.month_kind,'repeated',l.repeated,'basis',l.basis)
           FROM beta.lunar_schedule l WHERE l.rule=s.id)) AS lunar
        FROM saved s LEFT JOIN beta.ui_change c ON c.proposal=s.id AND c.action='replace' AND c.outcome='replaced'""",
                  "first_day,time,schedule", "SELECT count(*) FROM saved"),
    "single-date-changes": (f"""SELECT s.id AS schedule,s.title,{ist('o.starts')} AS date,
        CASE WHEN n.id IS NULL THEN 'skipped' ELSE 'moved' END AS change,{ist('n.starts')} AS moved_to
        FROM beta.gregorian_occurrence_edit e JOIN beta.occurrence o ON o.id=e.source JOIN beta.proposal s ON s.id=o.rule
        LEFT JOIN beta.occurrence n ON n.id=e.replacement WHERE e.operation IS NOT NULL
        UNION ALL SELECT s.id,s.title,{ist('r.conflict_start')},'left out because of an overlap',NULL
        FROM beta.occurrence_review r JOIN beta.proposal s ON s.id=r.rule
        WHERE r.id IN (SELECT review FROM beta.occurrence_decision WHERE decision='skipped' UNION SELECT review FROM beta.occurrence_dismissal)""",
                            "date,schedule,change",
                            """SELECT (SELECT count(*) FROM beta.gregorian_occurrence_edit WHERE operation IS NOT NULL)
        +(SELECT count(*) FROM beta.occurrence_decision WHERE decision='skipped')+(SELECT count(*) FROM beta.occurrence_dismissal)"""),
    "coming-dates": (f"""SELECT o.id AS number,s.title,{ist('o.starts')} AS starts,{ist('o.ends')} AS ends,s.id AS schedule
        FROM beta.occurrence o JOIN saved s ON s.id=o.rule WHERE s.shown='active' AND o.enabled AND o.starts>now()""",
                     "starts,number", """SELECT count(*) FROM beta.occurrence o WHERE o.enabled AND o.starts>now() AND o.rule IN
        (SELECT p.id FROM beta.proposal p JOIN beta.authority a ON a.epoch=p.epoch WHERE p.state='active')"""),
    "reminders": (f"""SELECT s.title,{ist('o.starts')} AS event,l.minutes AS minutes_before,{ist('l.due')} AS due,
        CASE l.state WHEN 'pending' THEN 'planned' WHEN 'uncertain' THEN 'may not have arrived'
             WHEN 'cancelled' THEN CASE WHEN r.shown IS NULL THEN 'not sent' ELSE 'shown on the phone' END ELSE l.state END AS state,
        {ist('r.shown')} AS shown_on_phone,(SELECT {ist('max(a.at)')} FROM beta.attempt a WHERE a.slot_id=l.id AND a.outcome='sent') AS sent,s.id AS schedule
        FROM beta.slot l JOIN beta.occurrence o ON o.id=l.occurrence JOIN beta.proposal s ON s.id=o.rule
        CROSS JOIN LATERAL (SELECT min(x.at) AS shown FROM beta.phone_receipt x WHERE x.slot=l.id) r""",
                  "due,title,minutes_before", "SELECT count(*) FROM beta.slot"),
    # Done without Later is stored with its due time equal to the press; it is no reminder.
    "later-reminders": (f"""SELECT s.title,{ist('o.starts')} AS event,{ist('n.pressed_at')} AS pressed,{ist('n.due')} AS due,
        CASE WHEN n.closed='done' THEN 'done'
             WHEN EXISTS(SELECT FROM beta.phone_receipt r WHERE r.repeat=n.phone_action) THEN 'shown on the phone'
             WHEN n.closed='covered' THEN 'replaced by another reminder' WHEN n.closed='cancelled' THEN 'not sent'
             WHEN n.started_at IS NULL THEN CASE WHEN n.epoch<>(SELECT epoch FROM beta.authority) THEN 'ended by a restore'
                  WHEN s.state='active' AND o.enabled THEN 'planned' ELSE 'not sent' END
             WHEN n.message IS NULL THEN 'may not have arrived' ELSE 'sent' END AS state,
        CASE WHEN NOT n.message IS NULL THEN {ist('n.started_at')} END AS sent,s.id AS schedule
        FROM beta.daily_notice n JOIN beta.slot l ON l.id=n.slot JOIN beta.occurrence o ON o.id=l.occurrence JOIN beta.proposal s ON s.id=o.rule
        WHERE n.due>n.pressed_at""",
                        "due,title,pressed", "SELECT count(*) FROM beta.daily_notice WHERE kind='later' AND due>pressed_at"),
    # Every press of Done, one for each reminder of an event.
    "done-marks": (f"""SELECT s.title,{ist('o.starts')} AS event,{ist('n.pressed_at')} AS pressed,s.id AS schedule
        FROM beta.daily_notice n JOIN beta.slot l ON l.id=n.slot JOIN beta.occurrence o ON o.id=l.occurrence JOIN beta.proposal s ON s.id=o.rule
        WHERE n.closed='done'""", "event,title,pressed", "SELECT count(*) FROM beta.daily_notice WHERE closed='done'"),
    "routines": (f"""SELECT r.name,r.weekly_goal AS days_a_week,r.state,{ist('r.created')} AS created,r.id AS routine
        FROM beta.routine r""", "created,routine", "SELECT count(*) FROM beta.routine"),
    "routine-steps": (f"""SELECT s.routine,r.name,r.state,s.items AS steps,{ist('s.changed')} AS changed
        FROM beta.routine_step_list s JOIN beta.routine r ON r.id=s.routine WHERE cardinality(s.items)>0""",
                      "name,routine", "SELECT count(*) FROM beta.routine_step_list WHERE cardinality(items)>0"),
    "routine-schedules": (f"""SELECT r.name,s.title,{ist('l.linked')} AS linked,l.rule AS schedule,l.routine
        FROM beta.routine_schedule l JOIN beta.routine r ON r.id=l.routine JOIN beta.proposal s ON s.id=l.rule""",
                          "name,linked,schedule", "SELECT count(*) FROM beta.routine_schedule"),
    "routine-records": (f"""SELECT x.day::text AS day,r.name,x.minutes,{ist('x.said_at')} AS said,
        CASE WHEN x.removed_at IS NULL THEN 'counts' ELSE 'undone' END AS state,x.routine
        FROM beta.routine_record x JOIN beta.routine r ON r.id=x.routine""", "day,said,routine", "SELECT count(*) FROM beta.routine_record"),
    "reflection-questions": ("""SELECT id,question,active FROM beta.reflection_question""",
                             "id", "SELECT count(*) FROM beta.reflection_question"),
    "reflection-days": ("""SELECT reflection_day::text AS day,question_id,CASE answer WHEN 'written' THEN 'Written' ELSE 'Not today' END AS choice
        FROM beta.daily_notice WHERE answer IS NOT NULL""", "day,question_id", "SELECT count(*) FROM beta.daily_notice WHERE answer IS NOT NULL"),
    "bills": (f"""SELECT name,state,{ist('created')} AS created,id AS bill FROM beta.bill""",
              "created,bill", "SELECT count(*) FROM beta.bill"),
    "bill-schedules": (f"""SELECT b.name,p.title,s.first_due::text AS first_due,{ist('s.linked')} AS linked,s.rule AS schedule,s.bill
        FROM beta.bill_schedule s JOIN beta.bill b ON b.id=s.bill JOIN beta.proposal p ON p.id=s.rule""",
                       "name,linked,schedule", "SELECT count(*) FROM beta.bill_schedule"),
    "bill-payments": (f"""SELECT b.name,(o.starts AT TIME ZONE 'Asia/Kolkata')::date::text AS due,x.paid_on::text AS paid,
        (x.amount_paise::numeric / 100)::numeric(12,2)::text AS rupees,{ist('x.said_at')} AS said,
        CASE WHEN x.removed_at IS NULL THEN 'counts' ELSE 'removed' END AS state,x.bill
        FROM beta.bill_payment x JOIN beta.bill b ON b.id=x.bill
        JOIN beta.occurrence o ON o.id=coalesce((
            SELECT e.replacement FROM beta.gregorian_occurrence_edit e WHERE e.original=x.occurrence AND e.replacement IS NOT NULL
            AND NOT EXISTS(SELECT FROM beta.gregorian_occurrence_edit n WHERE n.source=e.replacement AND n.replacement IS NOT NULL)
        ),x.occurrence)""",
                      "paid,said,bill", "SELECT count(*) FROM beta.bill_payment"),
    "learning-goals": (f"""SELECT g.id AS goal_id,g.title AS goal,g.state,g.domain_tag AS area,g.skill_level AS level,g.target_date::text AS deadline,
        g.weekly_minutes,{ist('g.created')} AS created FROM adhyayan.goal g""", "created,goal_id", "SELECT count(*) FROM adhyayan.goal"),
    "learning-topics": ("""SELECT g.title AS goal,t.position,t.title AS topic,t.state,t.estimated_minutes,t.goal AS goal_id
        FROM adhyayan.topic t JOIN adhyayan.goal g ON g.id=t.goal""", "goal,goal_id,position", "SELECT count(*) FROM adhyayan.topic"),
    "learning-resources": ("""SELECT g.title AS goal,t.title AS topic,r.kind,r.title,r.locator,r.user_note AS note,r.goal AS goal_id
        FROM adhyayan.resource r JOIN adhyayan.goal g ON g.id=r.goal LEFT JOIN adhyayan.topic t ON t.id=r.topic""",
                           "goal,goal_id,title", "SELECT count(*) FROM adhyayan.resource"),
    "learning-plans": ("""SELECT g.title AS goal,s.shown AS state,s.starts::text AS first_day,to_char(s.at_time,'HH24:MI') AS time,
        s.duration_minutes AS minutes,s.id AS schedule,q.goal AS goal_id
        FROM planned q JOIN saved s ON s.id=q.id JOIN adhyayan.goal g ON g.id=q.goal""", "goal,goal_id,first_day,schedule",
                       "SELECT count(*) FROM planned"),
    "learning-reports": (f"""SELECT e.day::text AS day,g.title AS goal,t.title AS topic,e.kind AS result,e.minutes,e.score,e.out_of,
        {ist('e.reported_at')} AS reported,e.goal AS goal_id FROM adhyayan.progress_event e JOIN adhyayan.goal g ON g.id=e.goal
        JOIN adhyayan.topic t ON t.id=e.topic""", "day,reported,topic", "SELECT count(*) FROM adhyayan.progress_event"),
    "learning-quizzes": (f"""SELECT {ist('q.created')} AS started,g.title AS goal,t.title AS topic,e.score,e.out_of,
        cardinality(q.answers) AS answered,q.items AS questions,q.answers AS chosen,q.goal AS goal_id
        FROM adhyayan.quiz_attempt q JOIN adhyayan.goal g ON g.id=q.goal JOIN adhyayan.topic t ON t.id=q.topic
        LEFT JOIN adhyayan.progress_event e ON e.attempt=q.id""", "started,topic", "SELECT count(*) FROM adhyayan.quiz_attempt"),
    "learning-cards": (f"""SELECT c.id AS card,g.title AS goal,t.title AS topic,c.question,c.answer,{ist('c.created')} AS created
        FROM adhyayan.card c JOIN adhyayan.goal g ON g.id=c.goal JOIN adhyayan.topic t ON t.id=c.topic""",
                       "goal,topic,created,card", "SELECT count(*) FROM adhyayan.card"),
    "learning-card-attempts": (f"""SELECT a.id AS attempt,a.card,{ist('a.started')} AS started,
        EXISTS(SELECT FROM beta.ui_call u WHERE u.reply_update=a.back AND u.epoch=a.epoch
               AND u.method='sendMessage' AND u.state='received') AS revealed,
        a.rating,{ist('a.rated_at')} AS rated FROM adhyayan.card_attempt a""",
                               "started,attempt", "SELECT count(*) FROM adhyayan.card_attempt"),
    "learning-revision": ("""SELECT i.due::text AS due,g.title AS goal,t.title AS topic,i.box AS step,i.last_result,i.goal AS goal_id
        FROM adhyayan.revision_item i JOIN adhyayan.goal g ON g.id=i.goal JOIN adhyayan.topic t ON t.id=i.topic""",
                          "due,goal,topic", "SELECT count(*) FROM adhyayan.revision_item"),
}


def query():
    parts = ",\n".join(f"'{name}',json_build_object('count',({count}),'rows',(SELECT coalesce(json_agg(v ORDER BY {order}),'[]') FROM ({rows}) v))"
                       for name, (rows, order, count) in PARTS.items())
    return f"{COMMON}SELECT json_build_object({parts});"


def read(container):
    try:
        run = subprocess.run(
            ["docker", "exec", "-i", container, "psql", "-XqAt", "-v", "ON_ERROR_STOP=1", "-U", "personal_backup",
             "-d", "dincharya_personal_candidate"], capture_output=True, timeout=90,
            input=("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;\nSET LOCAL statement_timeout='60s';\nSET LOCAL lock_timeout='2s';\n"
                   + query() + "\nROLLBACK;\n").encode())
    except (OSError, subprocess.TimeoutExpired):
        run = None
    if run is None or run.returncode:
        sys.exit("The database could not be read; nothing was written. Is the database container running, with the current release?")
    return json.loads(run.stdout)


def paksha(ordinals):
    return "both" if len(ordinals) == 2 else "shukla" if ordinals[0] <= 15 else "krishna"


def repeat(row):
    """The repeat of one schedule in words."""
    lunar, first = row["lunar"], datetime.fromisoformat(row["first_day"])
    if lunar and "ordinals" in lunar:
        from dincharya.daily_live import lunar_repeat
        n = lunar["ordinals"]
        return f"{lunar_repeat(lunar['frequency'], (n[0] - 1) % 15 + 1, lunar['month'], paksha=paksha(n))} ({lunar['convention'].title()} months)"
    if lunar:
        return f"{'Every year' if lunar['annual'] else 'Lunar date'}: {lunar['name'].replace('_', ' ')}"
    if row["repeat_rule"]:
        from dincharya.gregorian import GregorianRecurrence
        return GregorianRecurrence.from_payload(row["repeat_rule"]).summary()
    return {"once": "Once", "daily": "Every day", "weekly": f"Every {first:%A}", "yearly": f"Every year on {first.day} {first:%b}"}[row["repeat"]]


def calendar(dates):
    """One event for each coming date, so skipped, moved and lunar dates are right without any repeat rule."""
    def utc(text):
        return f"{datetime.fromisoformat(text).replace(tzinfo=IST).astimezone(timezone.utc):%Y%m%dT%H%M%SZ}"

    def fold(line):                             # at most 75 bytes a line, never inside a character
        out, size = "", 0
        for char in line:
            size += len(char.encode())
            if size > 74:
                out, size = out + "\r\n ", 1 + len(char.encode())
            out += char
        return out

    stamp = f"{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}"
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Dincharya//Export//EN"]
    for row in dates:
        title = "".join("\\" + c if c in "\\;," else " " if c in "\r\n" else c for c in row["title"])
        lines += ["BEGIN:VEVENT", f"UID:{row['schedule']}-{row['number']}@dincharya", f"DTSTAMP:{stamp}", f"DTSTART:{utc(row['starts'])}",
                  *([f"DTEND:{utc(row['ends'])}"] if row["ends"] else []), f"SUMMARY:{title}", "END:VEVENT"]
    return "".join(fold(line) + "\r\n" for line in [*lines, "END:VCALENDAR"])


def create(path):
    return open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8", newline="")


def write(folder, report):
    """Every part twice, then read back from the disk. Returns {part: (in the database, in the CSV, in the JSON)}."""
    folder.mkdir(mode=0o700)
    for row in report["schedules"]["rows"]:
        row["repeat"] = repeat(row)
        if row["lunar"] and "ordinals" in row["lunar"]:
            row["lunar"]["paksha"] = paksha(row["lunar"]["ordinals"])
    found = {}
    for name, part in report.items():
        rows = part["rows"]
        with create(folder / f"{name}.json") as out:
            json.dump(rows, out, ensure_ascii=False, indent=1)
        with create(folder / f"{name}.csv") as out:
            out.write("\ufeff")                 # so that a spreadsheet reads Hindi titles correctly
            sheet = csv.writer(out)
            sheet.writerow(rows[0] if rows else ["(none)"])
            sheet.writerows([json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v for v in row.values()] for row in rows)
        with open(folder / f"{name}.csv", encoding="utf-8-sig", newline="") as saved:
            in_csv = sum(1 for _ in csv.reader(saved)) - 1
        found[name] = part["count"], in_csv, len(json.loads((folder / f"{name}.json").read_text("utf-8")))
    with create(folder / "coming-dates.ics") as out:
        out.write(calendar(report["coming-dates"]["rows"]))
    return found


def main(argv):
    if not 1 <= len(argv) <= 2 or argv[0].startswith("-"):
        sys.exit(__doc__)
    folder = Path(argv[0]).expanduser().absolute()
    if os.path.lexists(folder) or not folder.parent.is_dir():
        sys.exit("Name a new folder inside an existing one. Nothing was written.")
    if folder.resolve().is_relative_to(ROOT):
        sys.exit("Name a folder outside the program's own folder, which is public. Nothing was written.")
    report = read(*argv[1:] or [CONTAINER])
    found, good = write(folder, report), True
    for name, counts in found.items():
        same = len(set(counts)) == 1
        good &= same
        print(f"{counts[0]:6}  {name}" + ("" if same else f"  DIFFERENT: {counts[1]} in the CSV, {counts[2]} in the JSON"))
    dates = report["coming-dates"]["rows"]
    print(f"Written to {folder}. " + ("Every count equals the database." if good else "WARNING: the counts differ; do not rely on these files.")
          + (f" The calendar file ends with {dates[-1]['starts'][:10]}, the last date planned so far." if dates else ""))
    print("These files are not encrypted. Keep them private.")
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
