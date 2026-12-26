"""Benchmark the segmented journal with deterministic synthetic history only."""
import argparse
from math import ceil
import os
from pathlib import Path
import resource
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter
from uuid import UUID, uuid4

from dincharya.authority_journal import AuthorityJournal, ZERO_DIGEST, _digest_record, _head, _record
from dincharya.segmented_journal import SEGMENT_RECORDS, SegmentedJournal, _build
from test_segmented_journal import FileTip, checkpoint


class MeasuredTip(FileTip):
    def advance(self, expected, updated):
        self.advance_started = perf_counter()
        return super().advance(expected,updated)


def records(genesis, key, size):
    previous = ZERO_DIGEST
    for sequence in range(1,size+1):
        record = _record(key,genesis["stream_id"],1,sequence,previous,str(UUID(int=sequence)),
                         genesis["authority_epoch"],"operator","checkpoint","checkpoint",
                         dict(checkpoint_id=str(UUID(int=size+sequence)),previous_checkpoint_sha256=(
                             None if previous==ZERO_DIGEST else previous)),
                         dict(database_head_sha256="1"*64,ciphertext_sha256="2"*64))
        yield record
        previous = _digest_record(record)


def stats(label, values):
    return (f"{label}_n={len(values)} {label}_median_ms={median(values)*1000:.2f} "
            f"{label}_p95_ms={sorted(values)[ceil(.95*len(values))-1]*1000:.2f}")


def measure(size, samples, rollover):
    with TemporaryDirectory(prefix="segmented-journal-bench-") as tmp:
        path = Path(tmp)/"authority"
        path.mkdir(mode=0o700)
        key = os.urandom(32)
        genesis = _head(key,str(uuid4()),1,0,ZERO_DIGEST,str(uuid4()))
        start = perf_counter()
        tip = _build(path,key,genesis,records(genesis,key,size))
        build = perf_counter()-start
        print(f"seeded={size} seed_ms={build*1000:.2f}",flush=True)
        pin = MeasuredTip(Path(tmp)/"independent")
        pin.setup(tip)
        opens, local, total = [], [], []
        for _ in range(samples):
            before = perf_counter()
            with AuthorityJournal.open(path,key,trusted_head=pin.read()) as writer:
                writer.bind_tip_custodian(pin)
                opens.append(perf_counter()-before)
                before = perf_counter()
                checkpoint(writer)
                total.append(perf_counter()-before)
                local.append(pin.advance_started-before)
        print(" ".join([f"records={size}",stats("open",opens),stats("local_append",local),
                        stats("append_and_pin",total)]),flush=True)
        if rollover:
            with AuthorityJournal.open(path,key,trusted_head=pin.read()) as writer:
                writer.bind_tip_custodian(pin)
                while writer.head["sequence"] % SEGMENT_RECORDS:
                    checkpoint(writer)
                before = perf_counter()
                checkpoint(writer)
                roll = perf_counter()-before
            print(f"records={size} rollover_n=1 rollover_ms={roll*1000:.2f}",flush=True)
        timings = {}
        for name, rebuild in (("scrub",False),("rebuild",True)):
            before = perf_counter()
            SegmentedJournal.scrub(path,key,trusted_head=pin.read(),rebuild=rebuild)
            timings[name] = perf_counter()-before
        print(f"records={size} scrub_n=1 scrub_ms={timings['scrub']*1000:.2f} "
              f"rebuild_n=1 rebuild_ms={timings['rebuild']*1000:.2f} "
              f"rss_peak_kib={resource.getrusage(resource.RUSAGE_SELF).ru_maxrss} "
              f"bytes={sum(p.stat().st_size for p in path.iterdir())}",flush=True)


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("size", type=int, choices=(1000,10000,100000,1000000))
    args.add_argument("--samples", type=int, default=25)
    args.add_argument("--rollover", action="store_true")
    options = args.parse_args()
    if not 1 <= options.samples <= 100:
        args.error("samples must be 1..100")
    measure(options.size,options.samples,options.rollover)
