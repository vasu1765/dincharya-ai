"""Static inventory of the unified native SQL groups. No database; the SQL is unexecuted. Used by test_native_coverage."""
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
RUNNER = HERE / "run_native.sh"
EXPECTED = HERE / "EXPECTED_LABELS.txt"
PRELUDE = HERE / "_unified_prelude.sql"
MIGRATIONS = HERE.parents[1] / "database" / "experimental" / "unified"
# Groups that name labels as literals. The two original groups compute some labels by concatenation and are covered by count only.
NEW_PREFIXES = "DVTG"
CALL = re.compile(r"^SELECT t_lr\.(chk|expect|expect_val|chk_sqlstate)\('(U[%s]-[^']+)'(?:,\s*'([^']*)')?(?:,\s*'([^']*)')?"
                  % NEW_PREFIXES, re.M)
SQLSTATE = re.compile(r"^[0-9A-Z]{5}$")


RACE_FILES = ("race_observe.sql", "race_verify.sql")


def race_labels():
    """Labels of the committing two-session paired race, in the order run_paired_race.sh runs the SQL."""
    out = []
    for name in RACE_FILES:
        out += re.findall(r"^SELECT t_lr\.chk\('(UD-race-[^']+)'", (HERE / name).read_text(), re.M)
    return out


def runner_groups():
    """Group files in the order the runner executes them."""
    text = RUNNER.read_text()
    loop = re.search(r"for group in (.*?); do", text, re.S).group(1).replace("\\\n", " ")
    return loop.split()


def new_groups():
    return [g for g in runner_groups() if g not in ("run_candidate_equivalence.sql", "run_review_inbox.sql")]


def calls(group):
    """[(kind, label, sqlstate_or_None)] in file order."""
    rows = []
    for m in CALL.finditer((HERE / group).read_text()):
        kind, label = m.group(1), m.group(2)
        state = m.group(4) if kind == "expect" else m.group(3) if kind == "chk_sqlstate" else None
        rows.append((kind, label, state))
    return rows


def header(group):
    """(labels, {label: sqlstate}) declared by the generated header of a group file."""
    text = (HERE / group).read_text()
    block = re.search(r"@@BEGIN-GENERATED-HEADER\n(.*?)-- @@END-GENERATED-HEADER", text, re.S).group(1)
    labels, rejections, in_rej = [], {}, False
    for line in block.splitlines():
        if line.startswith("-- EXPECTED REJECTIONS"):
            in_rej = True
        elif m := re.match(r"--   (\S+) -> (\S+)$", line):
            rejections[m.group(1)] = m.group(2)
        elif not in_rej and re.match(r"--   (\S+)$", line):
            labels.append(line.split()[1])
    return labels, rejections


def problems():
    """Every violated inventory rule as a short string; empty when the inventory is complete."""
    out = []
    runner = RUNNER.read_text()
    expected = [l for l in EXPECTED.read_text().splitlines() if l.strip() and not l.startswith("#")]
    files = sorted(p.name for p in HERE.glob("run_*.sql"))
    for name in files:
        if name not in runner_groups():
            out.append(f"{name} is not referenced by the run_native.sh group loop")
    if "PASS (U[CR%s]-" % NEW_PREFIXES not in runner:
        out.append("runner PASS pattern does not cover every unified label prefix")
    emitted = []
    for group in new_groups():
        rows = calls(group)
        labels = [label for _, label, _ in rows]
        emitted += labels
        if len(labels) != len(set(labels)):
            out.append(f"{group} repeats a label")
        declared, rejections = header(group)
        if declared != labels:
            out.append(f"{group} generated header lists different labels than the file")
        wanted = {label: state for kind, label, state in rows if kind in ("expect", "chk_sqlstate")}
        if rejections != wanted:
            out.append(f"{group} generated header lists different rejections than the file")
        for kind, label, state in rows:
            if kind in ("expect", "chk_sqlstate"):
                if state is None or not SQLSTATE.match(state) or not label.endswith("-" + state):
                    out.append(f"{label}: rejection without an explicit SQLSTATE equal to its label suffix")
            elif "rejected" in label:
                out.append(f"{label}: named a rejection but asserts no SQLSTATE")
        text = (HERE / group).read_text()
        if text.count("\nBEGIN;\n") != text.count("\nROLLBACK;\n") or text.count("\nBEGIN;\n") == 0:
            out.append(f"{group}: every scenario must be BEGIN ... ROLLBACK")
        if re.search(r"\bCOMMIT\b", text):
            out.append(f"{group}: contains COMMIT")
        if text.count("\nBEGIN;\n") != text.count("\n\\ir _unified_prelude.sql\n"):
            out.append(f"{group}: a scenario does not include the shared prelude")
    sources = [PRELUDE] + sorted(HERE.glob("_*.sql")) + [HERE / g for g in new_groups()]
    local = set()
    for path in sources:
        local |= set(re.findall(r"CREATE FUNCTION t_u\.(\w+)", path.read_text()))
    for path in sources:
        text = path.read_text()
        for target in re.findall(r"^\\ir (\S+)$", text, re.M):
            if not (path.parent / target).exists():
                out.append(f"{path.name}: \\ir target {target} does not exist")
        for name in set(re.findall(r"\bt_u\.(\w+)\(", text)) - local:
            out.append(f"{path.name}: t_u.{name} is not defined by the prelude")
    out += [f"prelude or group calls beta.{n}, which no migration creates" for n in wrapped_entry_points()]
    race = race_labels()
    if len(race) != len(set(race)) or not race:
        out.append("paired race labels are missing or repeated")
    if "run_paired_race.sh" not in runner or runner.index("run_paired_race.sh") < runner.index("done"):
        out.append("run_native.sh does not run run_paired_race.sh after the rolled-back groups")
    race_script = (HERE / "run_paired_race.sh").read_text()
    for name in ("race_setup.sql", "race_session_holder.sql", "race_session_approve.sql", "race_session_worker.sql",
                 "race_observe.sql", "race_verify.sql"):
        if name not in race_script or not (HERE / name).exists():
            out.append(f"run_paired_race.sh does not run {name}")
    emitted = emitted + race
    for label in emitted:
        if label not in expected:
            out.append(f"{label} is missing from EXPECTED_LABELS.txt")
    tail = [l for l in expected if re.match(r"U[%s]-" % NEW_PREFIXES, l)]
    if tail != emitted:
        out.append("EXPECTED_LABELS.txt new labels differ from the emitted order of the runner")
    if len(expected) != len(set(expected)):
        out.append("EXPECTED_LABELS.txt repeats a label")
    return out


def wrapped_entry_points():
    """beta.* functions the prelude and the groups call; each must be created by an e0035 or a historical migration."""
    names = set()
    for path in [PRELUDE] + [HERE / g for g in new_groups()]:
        names |= set(re.findall(r"(?<!INTO )\bbeta\.(\w+)\(", path.read_text()))
    created = set(re.findall(r"CREATE (?:OR REPLACE )?FUNCTION beta\.(\w+)", "".join(
        p.read_text() for p in sorted(MIGRATIONS.glob("e0035_*.sql")))))
    return sorted(n for n in names if n not in created and n not in _historical_names())


def _historical_names():
    base = HERE.parents[1] / "database"
    text = "".join(p.read_text() for d in ("personal", "experimental/stage1") for p in sorted((base / d).rglob("*.sql")))
    return set(re.findall(r"CREATE (?:OR REPLACE )?FUNCTION beta\.(\w+)", text))
