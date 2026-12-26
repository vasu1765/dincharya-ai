import sys, unittest
sys.path.insert(0, "tests")
first = sys.argv[1]
suite = unittest.TestSuite([unittest.defaultTestLoader.loadTestsFromName(first), unittest.defaultTestLoader.loadTestsFromName("test_lunar_application")])
r = unittest.TextTestRunner(verbosity=0, stream=open("/dev/null", "w")).run(suite)
print(first, r.testsRun, len(r.failures), len(r.errors))
