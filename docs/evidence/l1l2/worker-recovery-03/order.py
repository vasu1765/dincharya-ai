"""Run the discovered suite with modules (and optionally tests) reordered. Usage: order.py MODE [SEED]"""
import random, sys, unittest
mode, seed = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 0
sys.path.insert(0, "tests")
suite = unittest.defaultTestLoader.discover("tests")
def flat(s):
    for t in s:
        if isinstance(t, unittest.TestSuite): yield from flat(t)
        else: yield t
tests = list(flat(suite))
mods = {}
for t in tests: mods.setdefault(type(t).__module__, []).append(t)
names = list(mods)
if mode == "reverse": names.reverse()
elif mode == "shuffle_modules": random.Random(seed).shuffle(names)
elif mode == "shuffle_tests": random.Random(seed).shuffle(tests); names = None
elif mode == "lunar_last": names.remove("test_lunar_application"); names.append("test_lunar_application")
ordered = tests if names is None else [t for n in names for t in mods[n]]
print("ORDER", mode, seed, "lunar position", [i for i, t in enumerate(ordered) if type(t).__module__ == "test_lunar_application"][:1], "of", len(ordered), flush=True)
r = unittest.TextTestRunner(verbosity=2).run(unittest.TestSuite(ordered))
sys.exit(not r.wasSuccessful())
