"""JSON + CSV + concise Markdown reports with digests, expected vs actual, latency, taxonomy and isolation evidence."""
import csv
import hashlib
import re
import json
from pathlib import Path
import subprocess

from . import environment, runner

REPO = Path(__file__).resolve().parents[3]
FIELDS = ("id", "stage", "area", "execution", "outcome", "classification", "evidence", "seconds", "reason")


CREDENTIAL_LIKE = re.compile(r"token|credential|secret|\.env|\.pem|\.key|password", re.I)
SUFFIXES = (".py", ".sql", ".sh", ".json", ".sha256", ".txt", ".md")


def tracked_files(roots):
    """Tracked files only (git ls-files); untracked or credential-looking files are never listed or read."""
    out = subprocess.run(["git", "ls-files", "-z", "--", *roots], cwd=REPO, capture_output=True, timeout=30)
    names = [n for n in out.stdout.decode().split("\0") if n]
    return sorted(n for n in names if n.endswith(SUFFIXES) and not CREDENTIAL_LIKE.search(Path(n).name))


def read_bytes(path):
    return Path(path).read_bytes()


def digest_tree(roots):
    try:
        names = tracked_files(roots)
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    h = hashlib.sha256()
    for name in names:
        h.update(name.encode() + b"\0" + hashlib.sha256(read_bytes(REPO / name)).digest())
    return h.hexdigest()


def git(*args):
    try:
        return subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True, timeout=20).stdout.strip() or "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def file_sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def provenance(selection):
    plan = environment.build_plan()
    return {"git_head": git("rev-parse", "HEAD"), "application_source_digest": digest_tree(("dincharya", "database", "scripts")),
            "suite_source_digest": digest_tree(("tools/uat/isolated", "tools/uat/comprehension")),
            "catalogue_sha256": {k: file_sha(p) for k, p in runner.CATALOGUES.items()},
            "regression_catalogue_sha256": file_sha(runner.pan.CATALOGUE), "selection": selection,
            "config_plan_digest": environment.plan_digest(plan)}


def taxonomy(results):
    out = {}
    for r in results:
        if r["outcome"] in ("fail", "blocked", "not-run"):
            key = f'{r["outcome"]}:{r.get("classification", "")}'
            out[key] = out.get(key, 0) + 1
    return dict(sorted(out.items()))


def isolation_evidence(run, target=None):
    offline = run["persistence"] == "offline"
    return {"mode": "offline-dispatcher (in-memory fakes)" if offline else "real-persistence",
            "docker_used": False, "network_used": False, "database_used": False, "telegram_used": False,
            "target": target.describe() if target else None,
            "cleanup": "not applicable: no external resources were created" if offline else "no target bound; nothing created",
            "production_status": "UNVERIFIED: this report proves nothing about the production deployment"}


def coverage_for(run, mode):
    cov = runner.coverage(runner.manifest(mode), run["results"])
    if (run.get("selection"), run.get("limit")) != runner.MODES[mode] or run.get("include_regression") is not True:
        cov["complete"], cov["mode_mismatch"] = False, True  # a run object cannot redefine its own required scope
    return cov


def build(run, mode, target=None):
    results = run["results"]
    return {"report": "UAT-ISOLATED-01", "provenance": provenance(run["selection"]),
            "accounting": {"catalogue": runner.accounting(run["catalogue_results"]),
                           "regression_and_callback": runner.accounting(run["regression_results"]) if run["regression_results"] else None,
                           "all": runner.accounting(results)},
            "coverage": coverage_for(run, mode),
            "failure_taxonomy": taxonomy(results),
            "latency_seconds": {"total": round(sum(r["seconds"] for r in results), 4),
                                "max": max((r["seconds"] for r in results), default=0)},
            "isolation": isolation_evidence(run, target), "results": results}


def write(report, out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.json").write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    with (out / "report.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(report["results"])
    a, p = report["accounting"]["all"], report["provenance"]
    lines = ["# UAT-ISOLATED-01 acceptance report", "",
             f"Evidence: {report['isolation']['mode']}. **Production: UNVERIFIED.**", "",
             f"- head {p['git_head'][:12]} | app source {p['application_source_digest'][:16]} | plan {p['config_plan_digest'][:16]}",
             f"- selection {p['selection']}; catalogue coverage {'complete' if report['coverage']['complete'] else 'INCOMPLETE'}",
             f"- outcomes: {json.dumps(a['counts'])}; pass={a['pass']} met={a['met']} not-met={a['not_met']} (blocked/not-run never count as met)",
             f"- taxonomy: {json.dumps(report['failure_taxonomy'])}",
             f"- latency total {report['latency_seconds']['total']}s", "", "## Not met", ""]
    lines += [f"- {r['id']} [{r['outcome']}] {r['reason'][:110]}" for r in report["results"] if r["outcome"] in ("fail", "blocked", "not-run")][:80]
    (out / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out
