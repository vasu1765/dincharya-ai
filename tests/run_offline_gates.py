"""Authoritative offline gate: runs tests/ and tests/panchang/ and fails on zero tests.

Usage: python -B tests/run_offline_gates.py [set_dir ...]
Honours DINCHARYA_PUBLIC_DE440S exactly as the tests do (read by the tests themselves).
"""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SETS = ("tests", "tests/panchang")


def main(argv):
    for p in (str(ROOT), str(ROOT / "tests")):
        if p not in sys.path:
            sys.path.insert(0, p)
    os.chdir(ROOT)
    if os.environ.get("DINCHARYA_PUBLIC_DE440S"):
        print("KERNEL: set -> panchang kernel-gated tests will RUN")
    else:
        print("KERNEL: not set -> panchang kernel-gated tests will SKIP")
    sets = tuple(argv) or DEFAULT_SETS
    ok = True
    total = 0
    for name in sets:
        start = (ROOT / name).resolve() if not os.path.isabs(name) else Path(name)
        # -s <dir> semantics: top_level_dir defaults to start dir (as the repo commands do).
        suite = unittest.TestLoader().discover(str(start), pattern="test_*.py")
        res = unittest.TextTestRunner(verbosity=1).run(suite)
        total += res.testsRun
        print(f"SET {name}: Ran {res.testsRun} tests "
              f"(failures={len(res.failures)} errors={len(res.errors)} skipped={len(res.skipped)})")
        if res.testsRun == 0:
            print(f"FAIL: set {name} discovered ZERO tests")
            ok = False
        if not res.wasSuccessful():
            ok = False
    if total == 0:
        print("FAIL: zero tests discovered in total")
        ok = False
    print("GATES:", "OK" if ok else "FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
