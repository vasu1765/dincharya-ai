"""M9. Disposable database and synthetic Telegram only. Move the invented day, never the system clock."""
import time

from .cases import check
from .companion import make
from .ux import ask, one, tap

FIRST = "What went well today?"
SECOND = "What made me smile?"


def confirm(env, command, expected="Saved."):
    entry = ask(env, f"/chintan {command}")
    replies = tap(env, entry, "Confirm")
    got = one([e for e in replies if not e["body"].get("text", "").endswith("Only press a button here.")])
    check(expected in got["body"]["text"], got["body"]["text"])


def prompts(env, mark, wait=20):
    def found():
        return [e for e in env.api.since(mark, ("sendMessage",)) if "Only press a button here." in e["body"]["text"]]
    until = time.monotonic() + wait
    while time.monotonic() < until and not found():
        time.sleep(0.3)
    time.sleep(1.5)
    return found()


def reset(env):
    env.admin.execute("DELETE FROM beta.daily_notice WHERE kind='reflection'")
    env.admin.execute("DELETE FROM beta.reflection_setting")
    env.admin.execute("DELETE FROM beta.reflection_question")


def journey(env):
    """Prompts need explicit opt-in, rotate once a day, and survive a restart. An old button never answers the next question."""
    reset(env)
    env.admin.execute("UPDATE beta.slot SET due=due+interval '1 hour' WHERE state='pending' AND due<now()+interval '30 minutes'")
    ask(env, "/chintan", "off", "notebook")
    confirm(env, "time 00:00", "Add a question first")
    confirm(env, f"add {FIRST}")
    confirm(env, f"add {SECOND}")
    ask(env, "/chintan", "off", "1. " + FIRST, "2. " + SECOND)
    mark = env.api.mark()
    confirm(env, "time 00:00")
    first = one(prompts(env, mark))
    check(first["body"]["text"].startswith(FIRST), first["body"]["text"])
    env.restart(kill=True)
    tap(env, first, "Written")
    tap(env, first, "Not today")
    ask(env, "/chintan", "Written on 1 of 7", "Not today: 0")
    check(len(prompts(env, mark)) == 1, "a second prompt after restart")
    mark = env.api.mark()
    env.admin.execute("UPDATE beta.daily_notice SET reflection_day=reflection_day-1 WHERE kind='reflection'")
    second = one(prompts(env, mark))
    check(second["body"]["text"].startswith(SECOND), second["body"]["text"])
    tap(env, first, "Not today")
    check(env.q("SELECT answer FROM beta.daily_notice WHERE message=%s", (second["result"]["message_id"],)) == [(None,)], "old button")
    tap(env, second, "Not today")
    ask(env, "/chintan", "Written on 1 of 7", "Not today: 1")
    # The API got the message but killed the worker before replying. Advance only the two fixture dates.
    mark = env.api.mark()
    env.api.add_fault("deliver-kill", contains="Only press a button here.")
    for days in (-1000, 999):       # avoid collisions on the unique daily key
        env.admin.execute("UPDATE beta.daily_notice SET reflection_day=reflection_day+%s WHERE kind='reflection'", (days,))
    env.proc.wait(45)
    env.restart(kill=False)
    check([e["outcome"] for e in prompts(env, mark, 8)] == ["deliver-kill"], "retry after lost receipt")
    check(env.q("SELECT started_at IS NOT NULL,message,answer FROM beta.daily_notice WHERE kind='reflection' "
                "ORDER BY reflection_day DESC LIMIT 1") == [(True, None, None)], "unknown delivery lost its start or got a mark")
    ask(env, "/status", "Daily messages and later reminders that may not have arrived (last 7 days): 1")
    confirm(env, "off", "off.")
    confirm(env, "time 00:00")
    check(len(prompts(env, mark, 7)) == 1, "off and on repeated an unknown delivery")
    ask(env, "/chintan", "Written on 1 of 7", "Not today: 1")
    env.admin.execute("UPDATE beta.reflection_setting SET epoch=gen_random_uuid()")
    env.admin.execute("UPDATE beta.daily_notice SET epoch=gen_random_uuid() WHERE kind='reflection'")
    mark = env.api.mark()
    ask(env, "/chintan", "off", "Written on 1 of 7")
    confirm(env, "time 00:00")
    check(not prompts(env, mark, 7), "a second prompt after epoch change")
    confirm(env, "off", "off.")
    ask(env, "/chintan", "off", "Written on 1 of 7")
    check(env.q("SELECT kind,reason FROM e0034_restore.violations('beta')") == [], "restore check")
    check(env.q("SELECT has_sequence_privilege('personal_backup','beta.reflection_question_id_seq','SELECT')") == [(True,)], "backup sequence")
    active = env.q("SELECT question FROM beta.reflection_question WHERE active ORDER BY id")
    check(active == [(FIRST,), (SECOND,)], "unexpected saved text")


def delivery(env):
    """Unconfirmed delivery stays started. A confirmed refusal can be retried. Off cancels an existing ticket.
    Roll back the gateway writes and the date change of a disposable priority reminder."""
    reset(env)
    env.admin.execute("UPDATE beta.slot SET due=due+interval '1 hour' WHERE state='pending' AND due<now()+interval '30 minutes'")
    _, rule = make(env, "Priority", 8)
    env.stop_worker()
    with env.pg.connect() as conn, conn.transaction(force_rollback=True):
        # Exercise the 45-second priority window without changing the real clock.
        conn.execute("UPDATE beta.slot s SET due=now()+interval '30 seconds' FROM beta.occurrence o "
                     "WHERE s.occurrence=o.id AND o.rule=%s AND s.state='pending'", (rule,))
        who = conn.execute("SELECT recipient,bot FROM beta.authority").fetchone()
        conn.execute("SET SESSION AUTHORIZATION personal_gateway")
        conn.execute("SELECT beta.acquire()")

        def sql(call, *args):
            params = (*who, *args)
            return conn.execute(f"SELECT * FROM beta.{call}({','.join(['%s'] * len(params))})", params).fetchall()

        def edit(action, value=None):
            check(sql("change_reflection", action, value) == [("saved",)], f"change: {action}")

        def reserve(skip=()):
            return sql("reserve_reflection", list(skip))

        edit("add", FIRST)
        edit("add", SECOND)
        check(not reserve(), "on before time confirmed")
        edit("time", "00:00")
        check(not reserve(), "ordinary reminder did not take priority")
        conn.execute("RESET SESSION AUTHORIZATION")
        conn.execute("UPDATE beta.slot s SET due=now()+interval '1 hour' FROM beta.occurrence o "
                     "WHERE s.occurrence=o.id AND o.rule=%s AND s.state='pending'", (rule,))
        conn.execute("SET SESSION AUTHORIZATION personal_gateway")
        ticket = reserve()[0][0]
        edit("off")
        check(sql("start_daily_notice", ticket) == [(False,)] and not reserve(), "started after off")
        edit("time", "00:00")
        ticket = reserve()[0][0]
        check(sql("start_daily_notice", ticket) == [(True,)], "start")
        check(sql("finish_daily_notice", ticket, None) == [(True,)], "known refusal")
        check(not reserve([ticket]) and reserve()[0][0] == ticket, "retry time")
        check(sql("start_daily_notice", ticket) == [(True,)] and not reserve(), "second send after unknown result")
        check(sql("start_daily_notice", ticket) == [(False,)], "duplicate start")
        with conn.transaction(force_rollback=True):
            edit("off")
            edit("time", "00:00")
            check(not reserve() and sql("unconfirmed_daily_notices") == [(1,)], "off lost uncertain delivery")
        check(sql("answer_reflection", 1234, "written") == [(None,)], "no receipt")
        check(sql("finish_daily_notice", ticket, 1234) == [(True,)], "message number")
        check(sql("answer_reflection", 1234, "arbitrary text") == [(None,)], "free text")
        # Isolate both reopenings without moving today or losing the real receipt.
        for action in ("off", "remove"):
            with conn.transaction(force_rollback=True):
                if action == "off":
                    edit("off")
                    edit("time", "00:00")
                else:
                    edit("remove", FIRST)
                    edit("add", FIRST)
                check(not reserve(), f"second prompt after {action}")
                check(sql("answer_reflection", 1234, "written") == [(None,)], f"reopened button after {action}")
        check(sql("answer_reflection", 1234, "skip") == [("skip",)], "skip")
        check(sql("answer_reflection", 1234, "written") == [("skip",)], "second button")
        edit("remove", FIRST)
        edit("remove", SECOND)
        check(sql("reflection_status") == [(None, [], 0, 1)], "automatic off or history")
    check(env.q("SELECT count(*) FROM beta.reflection_question") == [(0,)], "questions after rollback")
    check(env.q("SELECT count(*) FROM beta.daily_notice WHERE kind='reflection'") == [(0,)], "delivery after rollback")
    env.restart(kill=False)


CASES = [("CH-JOURNEY", journey), ("CH-DELIVERY", delivery)]
