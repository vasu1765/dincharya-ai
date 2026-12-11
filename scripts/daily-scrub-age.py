"""Read-only: print the authenticated journal manifest's ``scrubbed_ns`` as JSON.

Run with PYTHONPATH set to the verified release checkout (imports only ``dincharya.*`` release code). It never scrubs,
rebuilds or advances the tip; it fails if the manifest head differs from the independent tip.
"""
import argparse
import json


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("journal", "tip", "journal-custody"):
        p.add_argument("--" + name, required=True)
    args = p.parse_args(argv)
    from pathlib import Path
    from dincharya.operational_custody import FileHeadCustody, private_bytes, private_root
    from dincharya.segmented_journal import _read_manifest
    key = private_bytes(private_root(args.journal_custody), "journal.key", 32)
    manifest, _ = _read_manifest(private_root(args.journal), key)
    if manifest["head"] != FileHeadCustody(Path(args.tip)).read():
        raise SystemExit("journal head differs from the independent tip")
    print(json.dumps({"scrubbed_ns": int(manifest["scrubbed_ns"])}))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception as exc:
        raise SystemExit("Scrub age unavailable: " + type(exc).__name__) from None
