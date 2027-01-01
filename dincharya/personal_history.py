"""One-shot historical calculation in the accepted, isolated astronomy dependency scope."""
from pathlib import Path
from subprocess import TimeoutExpired
import subprocess
import os
import sys
import sysconfig
import json
import time


def child(command, *, seconds=None, **options):
    """`seconds` also counts the time the laptop sleeps, so that nothing waits for this calculation after waking."""
    try:
        if seconds is None:
            return subprocess.run(command,**options)
        began=time.time()
        text=options.pop("input")
        options.update(stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        for name in ("timeout","capture_output"):
            options.pop(name)
        with subprocess.Popen(command,**options) as process:
            while True:
                try:
                    out,err=process.communicate(text,timeout=0.5)
                    return subprocess.CompletedProcess(command,process.returncode,out,err)
                except TimeoutExpired:
                    text=None
                    if not 0<=time.time()-began<seconds:
                        process.kill()
                        raise
    except TimeoutExpired:
        raise TimeoutError("Calendar calculation timed out") from None


# Test-run override, set only by the L2/L3 harness launcher (tools/l2test/runner.LAUNCHER); a release process never
# takes the extra site-packages directory from its own environment.
TEST_ENVIRON=None


def _child_env():
    """Fixed child environment; DINCHARYA_ASTRO_SITE (test runs) names an extra site-packages directory."""
    env={"TZ":"UTC","OPENBLAS_NUM_THREADS":"1"}
    site=(TEST_ENVIRON or {}).get("DINCHARYA_ASTRO_SITE")
    if site:
        env["DINCHARYA_ASTRO_SITE"]=site
    return env


def lookup(question,detailed,kernel,wheel,*,structured=False,seconds=None):
    from dincharya.attended_runtime import verify_wheel
    verify_wheel(wheel)
    if len(question)>160:
        return {"text":"Please give one Delhi date and optional local time.","context":None} if structured else "Please give one Delhi date and optional local time."
    r=child([sys.executable,"-I","-S","-B",str(Path(__file__).resolve()),str(wheel),
                      str(kernel),("structured-" if structured else "")+("detail" if detailed else "brief")],input=question,text=True,
                     env=_child_env(),cwd="/",timeout=30,seconds=seconds,capture_output=True,close_fds=True)
    if r.returncode or not 0<len(r.stdout)<=4096:
        raise RuntimeError("Historical calculation unavailable")
    return json.loads(r.stdout) if structured else r.stdout


def calendar_values(asked,kernel,wheel,*,seconds=None):
    """The same calculation as values instead of text, for the API: {"day": ...} for "2027-02-09", {"days": [...]} for "2027-02"."""
    from dincharya.attended_runtime import verify_wheel
    verify_wheel(wheel)
    r=child([sys.executable,"-I","-S","-B",str(Path(__file__).resolve()),str(wheel),str(kernel),"data"],input=asked,text=True,
            env=_child_env(),cwd="/",timeout=30,seconds=seconds,capture_output=True,close_fds=True)
    if r.returncode or not 0<len(r.stdout)<=8192:
        raise RuntimeError("Calendar calculation unavailable")
    return json.loads(r.stdout)


def anniversary(rule,year,kernel,wheel,*,diagnostics=False):
    from dincharya.attended_runtime import verify_wheel
    verify_wheel(wheel)
    result=child([sys.executable,"-I","-S","-B",str(Path(__file__).resolve()),str(wheel),str(kernel),
                           ("guarded-assessment" if diagnostics else "guarded-anniversary")],input=json.dumps(dict(rule=rule,year=year)),text=True,
                          env=_child_env(),cwd="/",timeout=45,capture_output=True,close_fds=True)
    if result.returncode or not 0<len(result.stdout)<=4096:
        raise RuntimeError("Lunar calculation unavailable")
    return json.loads(result.stdout)


if __name__=="__main__":
    wheel,kernel,mode=sys.argv[1:]
    if not (sys.flags.isolated and sys.flags.no_site and Path(wheel).is_absolute() and Path(kernel).is_absolute()
            and mode in ("detail","brief","structured-detail","structured-brief","guarded-anniversary","guarded-assessment","data")):
        raise SystemExit(2)
    sys.path[:0]=[wheel,str(Path(__file__).resolve().parents[1])]
    sys.path.extend([sysconfig.get_path("purelib"),sysconfig.get_path("platlib")])
    if os.environ.get("DINCHARYA_ASTRO_SITE"):
        sys.path.append(os.environ["DINCHARYA_ASTRO_SITE"])
    from dincharya.daily_review import concise, detailed_text
    from dincharya.delhi_sun import sun_times
    from dincharya.historical_panchang import HistoricalPanchang, historical_text, label
    from dincharya.lunar_intent import Clarify
    from prototypes.panchang.astronomy import Unsupported
    from prototypes.panchang.guarded import GuardedCalendar
    calendar=GuardedCalendar(Path(kernel))
    if mode.startswith("guarded-"):
        from dincharya.personal_lunar import assessment, candidate
        try:
            value=json.loads(sys.stdin.read(1025))
            result=(assessment(calendar,value["rule"],value["year"])
                    if mode=="guarded-assessment" else candidate(calendar,value["rule"],value["year"]))
            sys.stdout.write(json.dumps(result))
        except (Unsupported, Clarify, ValueError):
            sys.stdout.write('{ "status": "unqualified" }' if mode=="guarded-assessment" else "null")
        raise SystemExit(0)
    if mode=="data":
        from datetime import date
        asked=sys.stdin.read(11)
        reader=HistoricalPanchang(calendar)
        instant=lambda at: at and at.isoformat()
        sun=lambda times: {name:instant(at) for name,at in times.items()}
        if len(asked)==7:
            from dincharya.panchang_month import MonthPanchang
            days=MonthPanchang(calendar).month(date.fromisoformat(asked+"-01"))
            sys.stdout.write(json.dumps(dict(days=[dict(date=day.isoformat(),sunrise=tithi,**sun(times)) for day,times,tithi in days])))
            raise SystemExit(0)
        value=reader.read(historical_text(date.fromisoformat(asked).isoformat()+" Delhi"))
        value.update(sun_times(kernel,date.fromisoformat(asked),value["dawns"]))
        sys.stdout.write(json.dumps(dict(day={name:value.get(name) for name in ("sunrise","sunrise_months","transitions")}|
                                         sun({name:value[name] for name in ("sunrise_at","sunset_at")}))))
        raise SystemExit(0)
    context=None
    try:
        question=sys.stdin.read(161)
        event=historical_text(question)
        reader=HistoricalPanchang(calendar)
        value=reader.read(event)
        value.update(sun_times(kernel,event.day,value["dawns"]))
        answer=detailed_text(reader,event,value) if mode.endswith("detail") else concise(event,value,label,
            devanagari=any("\u0900"<=c<="\u097f" for c in question))
        instant=event.clock is not None
        ordinal=value["interval"]["ordinal"] if instant else value["sunrise"]
        months=value["months"] if instant else value.get("sunrise_months",{})
        # Never derive a recurrence from an uncertain month or sunrise.
        context=dict(day=event.day.isoformat(),clock=event.clock.isoformat() if instant else None,basis={})
        if ordinal:
            for convention,month in months.items():
                if month:
                    context["basis"][convention]=dict(month=month["month"],intercalation=month["intercalation"],
                        convention=convention,paksha="shukla" if ordinal<=15 else "krishna",
                        tithi=(ordinal-1)%15+1,birth_basis="instant" if instant else "sunrise")
    except (Clarify,Unsupported):
        answer=("I can’t name the Tithi for that request. Check the date and time (Delhi, 1900 to 2100), "
                "or choose a time further from a Tithi change.")
    sys.stdout.write(json.dumps(dict(text=answer,context=context)) if mode.startswith("structured") else answer)
