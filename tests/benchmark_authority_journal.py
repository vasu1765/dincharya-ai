"""Synthetic bounded append and reopen benchmark. Uses only temporary files."""
import argparse
import os
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter
from uuid import UUID, uuid4

from dincharya.authority_journal import (AuthorityJournal, ZERO_DIGEST, _atomic_write, _digest_record,
                                        _head, _record, canonical, record_bytes)


def seed(path, key, size):
    with AuthorityJournal.create(path, key) as journal:
        head = journal.head
    previous = ZERO_DIGEST
    last_checkpoint = None
    # Set up valid synthetic history in one pass rather than benchmarking
    # fixture construction. Measured appends below use the normal public API.
    with (path/"journal.log").open("wb") as log:
        for sequence in range(1,size+1):
            record = _record(key, head["stream_id"], 1, sequence, previous,
                             str(UUID(int=sequence)), head["authority_epoch"], "operator",
                             "checkpoint", "checkpoint",
                             {"checkpoint_id":str(UUID(int=size+sequence)),
                              "previous_checkpoint_sha256":last_checkpoint},
                             {"database_head_sha256":"1"*64, "ciphertext_sha256":"2"*64})
            log.write(record_bytes(record))
            previous = last_checkpoint = _digest_record(record)
        log.flush()
        os.fsync(log.fileno())
    tip = _head(key, head["stream_id"], 1, size, previous, head["authority_epoch"])
    for name in ("head.json", "checkpoint.json"):
        _atomic_write(path, name, canonical(tip))
    return tip


def measure(size):
    with TemporaryDirectory() as root:
        key = os.urandom(32)
        path = Path(root)/"journal"
        tip = seed(path,key,size)
        starts, appends = [], []
        for _ in range(3):
            start = perf_counter()
            with AuthorityJournal.open(path,key,trusted_head=tip) as journal:
                starts.append(perf_counter()-start)
                start = perf_counter()
                journal.checkpoint(str(uuid4()),"3"*64,"4"*64)
                appends.append(perf_counter()-start)
                tip = journal.head
        if AuthorityJournal.read(path,key,trusted_head=tip).head["sequence"] != size+3:
            raise ValueError("Unexpected benchmark history")
        print(f"records={size} bytes={(path/'journal.log').stat().st_size} "
              f"reopen_median_ms={median(starts)*1000:.1f} append_median_ms={median(appends)*1000:.1f}")


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sizes",type=int,nargs="+")
    for count in parser.parse_args().sizes:
        if not 1 <= count <= 20000:
            parser.error("size must be 1..20000")
        measure(count)
