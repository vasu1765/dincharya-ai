"""A13 owner cards. Disposable PG17 after e0045, offline Telegram adapter, synthetic identity only."""
import json
import subprocess
import sys

from . import study
from .cases import check, press, tag, texts
from .pg import REPO
from .ux import tap

QUESTION = "Which case marks the direct object?"
ANSWER = "द्वितीया २"


def enable(env):
    if not env.shared.get("study"):
        entry = study.ask(env, "/settings study on, quiz 3", "Learning settings · on")
        press(env, *study.button(entry, "pref/yes/"))
        env.shared["study"] = True


def journey(env):
    """Preview, cancel, repeated save, private reveal, stale receipt, restart and two opposed votes."""
    enable(env)
    usage = study.one(env, "SELECT count(*) FROM adhyayan.model_usage")
    name = f"Cases {tag()}"
    topic = f"Accusative {tag()}"
    goal = study.make(env, name, topic)
    command = f"/card {name} / {topic} | {QUESTION} | {ANSWER}"
    study.ask(env, f"/quiz {name} / {topic}", "No practice questions")
    recall = f"/recall {name} / {topic}"
    study.ask(env, recall, "No cards yet")
    preview = study.ask(env, command, QUESTION, ANSWER)
    check("Nothing saved." in texts(tap(env, preview, "Discard")), "cancel")
    study.ask(env, recall, "No cards yet")
    preview = study.ask(env, command, QUESTION, ANSWER)
    check(any("Card saved." in s for s in texts(tap(env, preview, "Save"))), "save")
    check(any("already has" in s for s in texts(tap(env, study.ask(env, command), "Save"))), "duplicate")
    front = study.ask(env, recall, QUESTION)
    check(ANSWER not in json.dumps(front["body"], ensure_ascii=False), "answer leaked in the question")
    msg, reveal = study.button(front, "ad/reveal/")
    # A forged rating on the original question cannot stand in for a reveal.
    check(any("closed" in text for text in texts(press(env, msg, reveal.replace("/reveal/", "/again/")))), "rated the front")
    env.restart(kill=True)
    back = press(env, msg, reveal)[-1]
    check(ANSWER in back["body"]["text"], "reveal")
    env.restart(kill=True)
    check(any("Rated: Recalled" in s for s in texts(tap(env, back, "Recalled"))), "first rating")
    env.restart(kill=True)
    check(any("Already rated: Recalled" in s for s in texts(tap(env, back, "Again"))), "contradictory repeat")
    check(env.q("SELECT a.rating FROM adhyayan.card_attempt a JOIN adhyayan.card c ON a.card=c.id WHERE c.goal=%s", (goal,))
          == [("recalled",)], "duplicate or wrong rating")
    check(study.events(env, goal) == [], "a rating wrote progress")
    check(study.one(env, "SELECT count(*) FROM adhyayan.model_usage") == usage, "provider used")
    front = study.ask(env, recall, QUESTION)
    entry = study.ask(env, "/settings study off")
    press(env, *study.button(entry, "pref/yes/"))
    study.ask(env, command, "Learning is off")
    study.ask(env, recall, "Learning is off")
    check(any("Learning is off" in s for s in texts(tap(env, front, "Reveal"))), "disabled reveal")
    check(study.one(env, "SELECT count(*) FROM adhyayan.card_attempt WHERE back IS NOT NULL AND card IN (SELECT id FROM adhyayan.card WHERE goal=%s)", goal) == (1,), "disabled write")
    env.shared["study"] = False


def exported(env):
    """An exported card joins exactly one accepted self-rating, without chat, update or origin identifiers."""
    enable(env)
    name, topic = f"Words {tag()}", f"Nouns {tag()}"
    goal = study.make(env, name, topic)
    entry = study.ask(env, f"/card {topic} | {QUESTION} | {ANSWER}", QUESTION, ANSWER)
    tap(env, entry, "Save")
    recall = f"/recall {topic}"
    front = study.ask(env, recall, QUESTION)
    msg, reveal = study.button(front, "ad/reveal/")

    # Synthetic crash after committing turn_card but before reserving a sendMessage.
    # The repeated update sends the answer that the first try could not.
    missing = reveal.split("/")[-1]
    request = env.api.next_update + 1
    env.admin.execute("UPDATE adhyayan.card_attempt SET back=%s WHERE id=%s::uuid", (request, missing))
    said = texts(press(env, msg, reveal))
    check(any(ANSWER in s for s in said), f"the repeated update stayed silent: {said}")
    check(env.q("SELECT state FROM beta.ui_call WHERE reply_update=%s", (request,)) == [("received",)], "no receipt for the repeated update")
    check(any("Already revealed" in s for s in texts(press(env, msg, reveal))), "a second press")
    front = study.ask(env, recall, QUESTION)

    uncertain = study.button(front, "ad/reveal/")[1].split("/")[-1]
    # The worker dies after Telegram took the answer, so Telegram hands out the same update again. It is not sent twice.
    env.api.add_fault("deliver-kill", contains=ANSWER)
    mark = env.api.mark()
    tap(env, front, "Reveal")
    env.proc.wait(30)
    pending = [u["update_id"] for u in env.api.updates]
    env.restart(kill=False)
    study.ask(env, "/date", "IST")
    sent = [e["outcome"] for e in env.api.since(mark) if ANSWER in e["body"].get("text", "")]
    check(sent == ["deliver-kill"], f"the answer was sent {sent}")
    taken = env.q("SELECT back FROM adhyayan.card_attempt WHERE id=%s::uuid", (uncertain,))[0][0]
    check(pending[:1] == [taken], f"the same update was not repeated: {pending}, {taken}")
    answer = [m for m in env.api.messages.values() if ANSWER in m["text"] and m["text"].startswith("Your answer:")][-1]    # not another case's
    button = answer["reply_markup"]["inline_keyboard"][0][0]["callback_data"]
    said = texts(press(env, answer["message_id"], button))
    check(any("closed" in s for s in said), f"accepted an uncertain answer: {said}")
    check(any("confirm delivery" in s for s in texts(tap(env, front, "Reveal"))), "uncertain retry")

    front = study.ask(env, recall, QUESTION)
    proven = study.button(front, "ad/reveal/")[1].split("/")[-1]
    back = tap(env, front, "Reveal")[-1]
    check(any("Already revealed" in s for s in texts(tap(env, front, "Reveal"))), "lost confirmed answer")
    tap(env, back, "Again")
    check(any("Already rated: Again" in s for s in texts(tap(env, front, "Reveal"))), "lost first mark")
    env.admin.execute("ALTER ROLE personal_backup LOGIN")
    folder = env.run_dir / "study-cards-export"
    run = subprocess.run([sys.executable, "-B", str(REPO / "scripts/personal-export.py"), str(folder), env.pg.name],
                         capture_output=True, text=True, timeout=120)
    check(run.returncode == 0, "personal export failed")
    cards = json.loads((folder / "learning-cards.json").read_text())
    days = json.loads((folder / "learning-card-attempts.json").read_text())
    mine = [row for row in cards if row["goal"] == name and row["topic"] == topic]
    check(len(mine) == 1 and (mine[0]["question"], mine[0]["answer"]) == (QUESTION, ANSWER), "lost card")
    # Export timestamps are local minutes. UUID tie-breaking is independent of delivery order.
    attempts = {row["attempt"]: (row["revealed"], row["rating"]) for row in days if row["card"] == mine[0]["card"]}
    check(attempts == {missing: (True, None), uncertain: (False, None), proven: (True, "again")},
          "the card export confused a reserved send with a confirmed reveal")
    check(study.one(env, "SELECT count(*) FROM adhyayan.card WHERE goal=%s", goal) == (1,), "card count")


CASES = [("L2-AD-CARDS", journey), ("L2-AD-CARDS-EXPORT", exported)]
