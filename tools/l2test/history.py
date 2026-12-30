"""A14 read-only request through the local Telegram adapter against synthetic PG17."""
from .cases import check
from .reliability import make
from .ux import ask, proposals


def yesterday(env):
    """At midnight in India distinguish a receipt, an uncertain attempt, a late skip and deliberate cancellation."""
    ask(env, "/yesterday", "No retained appointments")
    records = []
    for hour, name in enumerate(("Violin", "Reading", "Yoga", "Garden", "Tea"), start=6):
        records.append(make(env, name, hour))
    midnight = "((now() AT TIME ZONE 'Asia/Kolkata')::date::timestamp AT TIME ZONE 'Asia/Kolkata')"
    with env.admin.transaction():
        for (title, pid), minute, state in zip(records, (-1440, -3, -1, -2, 0),
                                               ("sent", "uncertain", "cancelled", "cancelled", "cancelled")):
            event, = env.admin.execute(f"INSERT INTO beta.occurrence(rule,starts,enabled) "
                                       f"VALUES (%s,{midnight}+%s*interval '1 minute',%s) RETURNING id",
                                       (pid, minute, title != records[3][0])).fetchone()
            slot, = env.admin.execute("INSERT INTO beta.slot(occurrence,minutes,due,state,chat,message) "
                                      "SELECT id,0,starts,%s,CASE WHEN %s THEN (SELECT recipient FROM beta.authority) END, "
                                      "CASE WHEN %s THEN 9310001 END FROM beta.occurrence WHERE id=%s RETURNING id",
                                      (state, state == "sent", state == "sent", event)).fetchone()
            if state == "uncertain" or title == records[2][0]:
                kind = "held" if state == "uncertain" else "late"
                env.admin.execute("INSERT INTO beta.trouble(epoch,kind,slot,ticket) "
                                  "SELECT epoch,%s,%s,gen_random_uuid() FROM beta.authority", (kind, slot))
    before = proposals(env)
    slots = env.q("SELECT id,state,attempts FROM beta.slot ORDER BY id")
    for command in ("/yesterday", "What did I have yesterday?", "कल क्या था?"):
        answer = ask(env, command, "Yesterday", "IST", "unconfirmed", "missed", "sent")["body"]["text"]
        for (title, _), state in zip(records, ("sent", "unconfirmed", "missed")):
            check(f"{title} · {state}" in answer, answer)
        check(all(title not in answer for title, _ in records[3:]), "included cancelled or next day")
    check(env.q("SELECT id,state,attempts FROM beta.slot ORDER BY id") == slots, "history changed a reminder")
    check(proposals(env) == before, "history created a proposal")
    ask(env, "/tomorrow", "Tomorrow")


CASES = [("NL-YESTERDAY", yesterday)]
