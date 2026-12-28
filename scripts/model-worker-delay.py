#!/usr/bin/env python3
"""Does a model that is working delay the reminder worker? For M4 WP6.

  scripts/model-worker-delay.py [--reminders 3]

Uses the disposable environment of scripts/l2test.py: its own PostgreSQL, the real worker and a local Bot API, invented data only. First without
a model, then while the model of ollama_provider loads and answers one question after another. Prints how late reminders came and how long replies
and a database query took. The personal bot and its database are never touched."""
import argparse
from datetime import datetime, timedelta
from pathlib import Path
from statistics import median
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
import ollama_provider  # noqa: E402
from tools.l2test.cases import IST, approve, tag  # noqa: E402
from tools.l2test.runner import Env  # noqa: E402

NOW = "2026-12-11T11:30:00+05:30"


class Inference(threading.Thread):
    """Asks without a pause. The first answer includes loading the model."""

    def __init__(self):
        super().__init__(daemon=True)
        self.stopped, self.seconds, self.error = threading.Event(), [], None

    def run(self):
        try:
            while not self.stopped.is_set():
                start, n = time.monotonic(), len(self.seconds)
                if n % 4 == 3:
                    ollama_provider.ask("explain", dict(topic="Tides", question=f"Why are there tides? ({n})", language="hinglish", max_words=120))
                else:
                    ollama_provider.ask("intent", dict(text=f"Kal shaam {n % 9 + 1} baje painting {n} karni hai", context=None, now=NOW))
                self.seconds.append(time.monotonic() - start)
        except Exception as error:
            self.error = repr(error)


def phase(env, reminders):
    """(delays of the reminders, reply times, query times) in seconds."""
    first = (datetime.now(IST) + timedelta(seconds=75)).replace(second=0, microsecond=0) + timedelta(minutes=1)
    planned, mark = {}, env.api.mark()
    for n in range(reminders):
        name, due = tag(), first + timedelta(minutes=n)
        approve(env, f"Schedule L2 bell {name} on {due:%Y-%m-%d} at {due:%H:%M}; at start")
        planned[name] = due.timestamp()
    replies, queries = [], []
    while time.time() < max(planned.values()) + 15:
        start, at = time.time(), env.api.mark()
        env.api.user_send("/today")
        answer = env.api.wait_for(at, lambda e: e["method"] == "sendMessage" and not e["body"]["text"].startswith("L2 bell"), 30)
        replies.append(answer["t"] - start if answer else 30.0)
        start = time.perf_counter()
        env.q("SELECT count(*) FROM beta.occurrence o JOIN beta.proposal p ON p.id=o.rule")
        queries.append(time.perf_counter() - start)
        time.sleep(3)
    sent = {name: next((e["t"] for e in env.api.since(mark, ("sendMessage",)) if e["body"]["text"].find(name + " · ") > 0 and e["t"] >= due), None)
            for name, due in planned.items()}
    return [sent[name] - due if sent[name] else None for name, due in planned.items()], replies, queries


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--reminders", type=int, default=3)
    args = parser.parse_args()
    env = Env(m7=True)
    try:
        env.up()
        env.boot()
        show = lambda values: f"median {median(values):.3f}, longest {max(values):.3f} ({len(values)})"
        for name in ("without a model", "with inference"):
            work = Inference() if name == "with inference" else None
            if work:
                ollama_provider.ask.unload()
                work.start()
            late, replies, queries = phase(env, args.reminders)
            if work:
                work.stopped.set()
                work.join(120)
                print(f"model: {len(work.seconds)} answers, first {work.seconds[0] if work.seconds else 0:.1f} s, error {work.error}")
            print(f"{name}: reminders late by {', '.join('not sent' if d is None else f'{d:.2f}' for d in late)} s; replies {show(replies)} s; query {show(queries)} s", flush=True)
    finally:
        ollama_provider.ask.unload()
        env.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
