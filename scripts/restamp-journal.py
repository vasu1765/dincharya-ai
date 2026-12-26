#!/usr/bin/env python3
"""Refresh the authority journal's file stamps after a WSL restart changed the disk's device number.

    V -B scripts/restamp-journal.py --plan FILE --approve SHA256

The signed segment manifest records device, inode, size and times of each journal file, so a plain scrub refuses the
unchanged journal once WSL attaches the disk under another device number. This works inside one upgrade session that
stopped before its SCRUB step. It refuses unless the configured key authenticates the manifest, the head equals the
trusted tip and the device number is the only difference. It keeps a private copy, then runs the release's own
``SegmentedJournal.scrub(rebuild=True)``: every record is authenticated and replayed before the replay cache and the
stamps are rewritten. Records, keys, head and tip never change. STOP stays, the database is only read."""
import argparse
from hashlib import file_digest
import json
import os
from pathlib import Path
import runpy
import shutil
import sys

RELEASE = Path.home() / "dincharya-release-419323661ffb"


def digests(root):
    out = {}
    for path in sorted(root.glob("segment-*.log")):
        with path.open("rb") as handle:
            out[path.name] = file_digest(handle, "sha256").hexdigest()
    return out


def stamped(root, manifest, sj):
    """(recorded, current) stamps of every segment and of the replay cache."""
    names = [sj._segment_name(n) for n in range(len(manifest["segments"]))]
    recorded = [entry["stamp"] for entry in manifest["segments"]] + [manifest["index_stamp"]]
    return list(zip(recorded, [sj._file_stamp(root, name) for name in names + [sj.INDEX]], strict=True))


def restamp(journal, tip, key, backup, sj, stop, confirm):
    """One verified restamp. A rerun after an interruption is judged against the private copy of the first attempt."""
    manifest, _ = sj._read_manifest(journal, key)                      # authenticated with the configured key
    head = json.loads((tip / "head.json").read_bytes())
    if manifest["head"] != head:
        raise stop("the journal head differs from the trusted tip")
    pairs, before = stamped(journal, manifest, sj), digests(journal)
    if all(old == new for old, new in pairs):
        return "the stamps already match; nothing was changed"
    if not backup.exists():
        if any(old[1:] != new[1:] for old, new in pairs) or len({(old[0], new[0]) for old, new in pairs}) != 1:
            raise stop("more than the device number changed; inspect the journal")
        partial = backup.with_name(backup.name + ".partial")
        if partial.exists():
            shutil.rmtree(partial)                                     # this tool's own unfinished copy
        partial.mkdir(mode=0o700)
        shutil.copytree(journal, partial / "authority")
        shutil.copytree(tip, partial / "tip")
        os.replace(partial, backup)
    if digests(backup / "authority") != before or (backup / "tip/head.json").read_bytes() != (tip / "head.json").read_bytes():
        raise stop("the journal differs from its private copy; inspect both")
    confirm(f"{head['sequence']} journal entries, unchanged. Device number {pairs[0][0][0]} -> {pairs[0][1][0]}.\nCopy: {backup}")
    sj.SegmentedJournal.scrub(journal, key, trusted_head=head, rebuild=True)
    after, _ = sj._read_manifest(journal, key)
    if (digests(journal) != before or after["head"] != head or json.loads((tip / "head.json").read_bytes()) != head
            or after["index_root"] != manifest["index_root"] or any(old != new for old, new in stamped(journal, after, sj))):
        raise stop("the restamped journal differs; keep STOP and inspect")
    return f"{head['sequence']} entries authenticated and unchanged; stamps refreshed"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--plan", required=True)
    parser.add_argument("--approve", required=True)
    args = parser.parse_args()
    sys.path.insert(0, str(RELEASE))
    os.chdir(RELEASE)
    space = runpy.run_path(str(RELEASE / "scripts/upgrade-session.py"), run_name="restamp_journal")
    from dincharya import segmented_journal as sj
    from dincharya.authority_journal import JournalError
    stop = space["Stop"]
    try:
        session = space["Session"](space["approved"](args.plan, args.approve), args.approve)    # takes the session lock
        if session.state["done"] != ["PREFLIGHT", "START-DB"] or session.state["started"]:
            raise stop("only a session that stopped at SCRUB can be restamped")
        session.window()                                               # STOP present, inside the approved window
        if session.live(session.R["SESSIONS"], "postgres") != "0" or session.live(session.R["LOCKS"]) != "0":
            raise stop("another client uses the parked database")
        key = space["private_bytes"](space["private_root"](session.t["custody_source"]), "journal.key", 32)
        result = restamp(Path(session.t["journal"]), Path(session.t["tip"]), key, session.work / "journal-before-restamp", sj, stop,
                         lambda text: session.confirm(text, "restamp"))
    except (stop, JournalError, OSError, ValueError, KeyError) as error:
        print("STOP:", type(error).__name__, error, file=sys.stderr)
        return 1
    print("PASS", result, "\nNow run the approved upgrade command again.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
