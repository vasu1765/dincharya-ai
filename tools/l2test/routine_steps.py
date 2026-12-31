"""e0047 opt-in synthetic journey on a disposable candidate, after M9."""
import json
import subprocess
import sys

from .arogya import OFF, key, switch, track
from .cases import check, texts
from .pg import REPO
from .ux import ask, tag, tap


def checklist(env):
    switch(env)
    name = f"Walk {tag()}"
    track(env, name, 3)
    routine = key(env, name)
    show = f"/steps {name}"
    save = show + " | Pack bag | चाबी २"
    ask(env, show, "No steps")
    tap(env, ask(env, save, "1. Pack bag", "2. चाबी २"), "Cancel")
    ask(env, show, "No steps")
    preview = ask(env, save, "Save your steps")
    check("Steps saved." in texts(tap(env, preview, "Save")), "save")
    env.restart(kill=True)
    ask(env, show, "1. Pack bag", "2. चाबी २")
    check(env.q("SELECT count(*) FROM beta.routine_record WHERE routine=%s", (routine,)) == [(0,)], "steps wrote a record")
    env.admin.execute("ALTER ROLE personal_backup LOGIN")
    folder = env.run_dir / "routine-steps-export"
    run = subprocess.run([sys.executable, "-B", str(REPO / "scripts/personal-export.py"), str(folder), env.pg.name],
                         capture_output=True, text=True, timeout=120)
    check(run.returncode == 0, "routine steps export failed")
    rows = json.loads((folder / "routine-steps.json").read_text())
    check([r["steps"] for r in rows if r["name"] == name] == [["Pack bag", "चाबी २"]], "exported steps")
    replace = ask(env, show + " | Pack bottle", "Current steps", "Pack bag", "New steps", "Pack bottle")
    # A newer edit wins even when an earlier preview was still open.
    env.admin.execute("UPDATE beta.routine_step_list SET revision=revision+1 WHERE routine=%s", (routine,))
    check(any("changed" in t for t in texts(tap(env, replace, "Save"))), "stale preview")
    ask(env, show, "Pack bag")
    tap(env, ask(env, show + " | -", "Clear", "Pack bag"), "Clear")
    ask(env, show, "No steps")
    switch(env, False)
    ask(env, save, OFF)
    ask(env, show, OFF)
    check(env.q("SELECT revision,items FROM beta.routine_step_list WHERE routine=%s", (routine,)) == [(3, [])], "disabled write")


CASES = [("L2-AR-STEPS", checklist)]
