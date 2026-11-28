"""Owner-approved, synthetic-only cloud qualification. Run from the pinned checkout."""
import argparse
from collections import Counter
from contextlib import ExitStack, closing
from dataclasses import asdict, dataclass
from decimal import Decimal, ROUND_CEILING
import getpass
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import ssl
import stat
import statistics
import subprocess
import sys
from time import monotonic

import httpx

from cloud_intent_cases import CASES, SMOKE
from dincharya.intent_cloud import ENDPOINTS, CloudFailure
from dincharya.intent_model import (
    CLOUD_INPUT_RESERVATION, OUTPUT_LIMIT, Profile, Provider, private_token, protected, provider_client,
)
from intent_benchmark_cases import score
from dincharya.model_mode import require_network

PAISE_LIMIT = 20_000
FX_CEILING = 120  # Budgeting assumption, not a live exchange-rate quote.
BUFFER = Decimal("1.30")  # Taxes, FX and billing uncertainty.
ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Rate:
    model: str
    currency: str
    input: str
    output: str
    cached: str
    cache_write: str
    # Budget at the higher reviewed Sarvam rate because official pages have disagreed.
    ceiling_input: str = ""
    ceiling_output: str = ""
    ceiling_cached: str = ""

    def usage_cost(self, n_in, n_out, cached=0, written=0, *, ceiling=False):
        rates = (self.ceiling_input or self.input, self.ceiling_output or self.output,
                 self.ceiling_cached or self.cached) if ceiling else (self.input, self.output, self.cached)
        plain, output, reused = (Decimal(n) for n in rates)
        return ((n_in-cached-written)*plain+n_out*output+cached*reused+written*Decimal(self.cache_write))/1_000_000

    def reserve_paise(self):
        write_heavier = Decimal(self.cache_write)>max(Decimal(self.input), Decimal(self.ceiling_input or self.input))
        reserve = self.usage_cost(CLOUD_INPUT_RESERVATION, OUTPUT_LIMIT,
                                  written=CLOUD_INPUT_RESERVATION if write_heavier else 0, ceiling=True)
        return int((reserve * (FX_CEILING if self.currency=="USD" else 1) * BUFFER * 100)
                   .to_integral_value(rounding=ROUND_CEILING))


RATES = {
    "sarvam": Rate("sarvam-105b","INR","10","25","0.25","15","15","60","5"),
    "openai": Rate("gpt-6-luna","USD","0.10","0.50","0.01","0.125"),
    "anthropic": Rate("claude-haiku-5-5","USD","0.10","0.50","0.01","0.20"),
}
PRIMARY = ("sarvam","openai")


def canonical(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def git_revision():
    def git(*args):
        return subprocess.check_output(["git","-C",str(ROOT),*args],text=True).strip()

    if git("status","--porcelain"):
        raise ValueError("clean_checkout_required")
    return git("rev-parse","HEAD")


def proposal(providers, revision):
    rows=[dict(provider=name,endpoint=ENDPOINTS[name],reserve_paise=RATES[name].reserve_paise(),
               **asdict(RATES[name])) for name in providers]
    return dict(revision=revision,corpus_sha256=digest(canonical([asdict(c) for c in CASES])),
                synthetic_only=True,providers=rows,smoke_calls_per_provider=len(SMOKE),
                full_calls_per_provider=len(CASES),input_tokens=CLOUD_INPUT_RESERVATION,
                output_tokens=OUTPUT_LIMIT,fx_ceiling=FX_CEILING,buffer=str(BUFFER),hard_ceiling_paise=PAISE_LIMIT,
                reservation_paise=sum(r["reserve_paise"] for r in rows)*(len(SMOKE)+len(CASES)))


def private_dir(path):
    if not path.is_absolute() or path.resolve()!=path or path==ROOT or ROOT in path.parents:
        raise ValueError("private_directory")
    if not path.exists():
        path.mkdir(mode=0o700)
    mode=path.stat()
    if mode.st_uid!=os.geteuid() or not stat.S_ISDIR(mode.st_mode) or stat.S_IMODE(mode.st_mode)!=0o700:
        raise ValueError("private_directory")


def write_once(path,data):
    flags=os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW
    with os.fdopen(os.open(path,flags,0o600),"wb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())


def prepare(path,plan):
    private_dir(path)
    pin=digest(canonical(plan))
    print(json.dumps(plan,indent=2))
    print("Plan SHA256",pin)
    if not sys.stdin.isatty():
        raise ValueError("interactive_owner_required")
    if input("After reviewing the authorized provider rates, type APPROVE SYNTHETIC "+pin+"\n")!="APPROVE SYNTHETIC "+pin:
        raise ValueError("owner_approval_missing")
    for row in plan["providers"]:
        name=row["provider"]
        file=path/f"{name}.key"
        if not file.exists():
            value=getpass.getpass(f"{name} test project key (hidden): ").strip()
            if not value:
                raise ValueError("key_missing")
            write_once(file,value.encode())
        private_token(path,name)
    write_once(path/"approval.json",canonical(plan))
    print("Approved scope saved. Zero calls made.")


def ledger(path,plan):
    if not path.exists():
        try:
            write_once(path,b"")
        except FileExistsError:
            pass
    mode=path.lstat()
    if (not stat.S_ISREG(mode.st_mode) or stat.S_IMODE(mode.st_mode)!=0o600 or mode.st_uid!=os.geteuid()):
        raise ValueError("private_ledger_required")
    conn=sqlite3.connect(path)
    pin=digest(canonical(plan))
    try:
        with conn:
            conn.execute("CREATE TABLE IF NOT EXISTS scope (pin TEXT PRIMARY KEY)")
            conn.execute("""CREATE TABLE IF NOT EXISTS call (
              stage TEXT, provider TEXT, case_id TEXT, reserve INTEGER, report TEXT,
              PRIMARY KEY (stage, provider, case_id))""")
            conn.execute("INSERT INTO scope SELECT ? WHERE NOT EXISTS (SELECT 1 FROM scope)",(pin,))
            if conn.execute("SELECT pin FROM scope").fetchall()!=[(pin,)]:
                raise ValueError("scope_mismatch")
    except Exception:
        conn.close()
        raise
    return conn


def execute(conn, plan, stage, providers):
    selected=[c for c in CASES if stage=="full" or c.id in SMOKE]
    if conn.execute("SELECT 1 FROM call WHERE stage=? LIMIT 1",(stage,)).fetchone():
        raise ValueError("benchmark_stage_already_started")
    if stage=="full":
        smoke=conn.execute("SELECT provider,report FROM call WHERE stage='smoke'").fetchall()
        if (Counter(p for p,_ in smoke)!=Counter({p:len(SMOKE) for p in providers})
                or any(report is None or json.loads(report)["result"]!="pass" for _,report in smoke)):
            raise ValueError("smoke_evidence_incomplete")
    for row in plan["providers"]:
        name=row["provider"]
        rate=RATES[name]
        for case in selected:
            # Commit before the socket opens. A crash or unsettled request is never retried.
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                total=conn.execute("SELECT coalesce(sum(reserve),0) FROM call").fetchone()[0]
                if total+row["reserve_paise"]>min(PAISE_LIMIT,plan["reservation_paise"]):
                    raise ValueError("budget_exhausted")
                conn.execute("INSERT INTO call VALUES (?,?,?,?,NULL)",(stage,name,case.id,row["reserve_paise"]))
            started=monotonic()
            try:
                result=providers[name].complete_cloud(case.text,case.context)
            except CloudFailure as exc:
                print("STOP",name,case.id,exc.category,exc.status if exc.status is not None else "")
                return 1
            except httpx.RequestError as exc:
                print("STOP",name,case.id,type(exc).__name__)
                return 1
            measured=rate.usage_cost(result.input_tokens,result.output_tokens,result.cached_tokens,result.cache_write_tokens)
            upper=rate.usage_cost(result.input_tokens,result.output_tokens,result.cached_tokens,
                                  result.cache_write_tokens,ceiling=True)
            report=dict(result=score("original",result.text,case.expected) if result.state=="completed" else "refused",
                        elapsed_ms=round((monotonic()-started)*1000),in_tokens=result.input_tokens,
                        out_tokens=result.output_tokens,cached_tokens=result.cached_tokens,cache_write_tokens=result.cache_write_tokens,
                        currency=rate.currency,metered_at_list=str(measured),upper_at_reviewed_rates=str(upper),
                        language=case.language,clarification=case.expected["kind"]=="clarify",
                        adversarial=case.id.startswith("adversarial_"))
            with conn:
                conn.execute("UPDATE call SET report=? WHERE stage=? AND provider=? AND case_id=? AND report IS NULL",
                             (json.dumps(report),stage,name,case.id))
            if stage=="smoke" and report["result"]!="pass":
                print("STOP smoke",name,case.id,report["result"])
                return 1
    return 0


def summary(conn,stage):
    data={}
    for provider,raw in conn.execute("SELECT provider,report FROM call WHERE stage=?",(stage,)):
        data.setdefault(provider,[]).append(json.loads(raw) if raw is not None else None)
    for provider,records in data.items():
        rows=[r for r in records if r]
        if not rows:
            print(provider,"no billable usage receipt")
            continue
        results=Counter(r["result"] for r in rows)
        latency=sorted(r["elapsed_ms"] for r in rows)
        clarity=[r for r in rows if r["clarification"]]
        adversarial=[r for r in rows if r["adversarial"]]
        print(json.dumps(dict(provider=provider,attempted=len(records),settled=len(rows),results=results,
          schema_pass=sum(results[k] for k in ("validator","semantic","pass")),semantic_pass=results["pass"],
          semantic_by_language={lang:[sum(r["result"]=="pass" for r in rows if r["language"]==lang),
                                       sum(r["language"]==lang for r in rows)] for lang in ("en","hi","hinglish")},
          clarification=[sum(r["result"]=="pass" for r in clarity),len(clarity)],
          adversarial=[sum(r["result"]=="pass" for r in adversarial),len(adversarial)],
          median_ms=round(statistics.median(latency)),p95_ms=latency[(95*len(latency)+99)//100-1],
          input_tokens=sum(r["in_tokens"] for r in rows),output_tokens=sum(r["out_tokens"] for r in rows),
          cache_read_tokens=sum(r["cached_tokens"] for r in rows),cache_write_tokens=sum(r["cache_write_tokens"] for r in rows),
          currency=rows[0]["currency"],metered_at_list=str(sum(Decimal(r["metered_at_list"]) for r in rows)),
          upper_at_reviewed_rates=str(sum(Decimal(r["upper_at_reviewed_rates"]) for r in rows))),sort_keys=True))


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("command",choices=("plan","prepare","smoke","full","report"))
    parser.add_argument("--anthropic",action="store_true")
    parser.add_argument("--execute-approved",action="store_true")
    parser.add_argument("--state",type=Path)
    args=parser.parse_args()
    names=(*PRIMARY,"anthropic") if args.anthropic else PRIMARY
    plan=proposal(names,git_revision())
    if plan["reservation_paise"]>PAISE_LIMIT:
        raise ValueError("plan_over_ceiling")
    if args.command=="plan":
        print(json.dumps(plan,indent=2))
        return 0
    if not args.state:
        parser.error("--state requires one absolute private directory")
    if args.command=="prepare":
        prepare(args.state,plan)
        return 0
    if args.command in ("smoke","full"):
        if not args.execute_approved:
            raise ValueError("explicit_model_execution_required")
        require_network()
    private_dir(args.state)
    if protected(args.state/"approval.json",8192)!=canonical(plan):
        raise ValueError("approved_scope_mismatch")
    with closing(ledger(args.state/"usage.sqlite3",plan)) as conn:
        if args.command=="report":
            summary(conn,"smoke")
            summary(conn,"full")
            return 0
        with ExitStack() as stack:
            providers={}
            for row in plan["providers"]:
                name=row["provider"]
                profile=Profile(name,row["model"],"",row["endpoint"],20,500,10_000_000,9000)
                client=stack.enter_context(provider_client(profile,ssl.create_default_context()))
                providers[name]=Provider(client,profile,private_token(args.state,name))
            result=execute(conn,plan,args.command,providers)
        summary(conn,args.command)
        return result


if __name__=="__main__":
    try:
        raise SystemExit(main())
    except (ValueError,OSError,sqlite3.Error,subprocess.SubprocessError,KeyboardInterrupt) as error:
        print("BENCHMARK STOP",type(error).__name__,file=sys.stderr)
        raise SystemExit(1) from None
