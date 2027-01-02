"""android-tools/longrun.py without a phone: the small service, the reading of the lines, and what counts as passed."""
import contextlib
import http.client
import io
import json
from pathlib import Path
import sys
import unittest
from unittest import mock

TOOLS = Path(__file__).resolve().parents[1] / "android-tools"
with mock.patch.object(sys, "path", [str(TOOLS), *sys.path]):
    import longrun
    import winrun

AT = 1798880000
TAIL = "net={net} screen={screen} doze={doze} battery=80"


def look(second, first="Connected", state="Connected", ms=200, after=200, net="wifi+vpn", doze="no", late=0):
    return f"{(AT + second) * 1000} look first={first} state={state} tries=1 ms={ms} after={after} late={late} " + TAIL.format(net=net, screen="off", doze=doze)


def link(second, state):
    return f"{(AT + second) * 1000} link from=x state={state} after=1 " + TAIL.format(net="wifi", screen="on", doze="no")


class LongRun(unittest.TestCase):
    def test_the_service_answers_with_the_examples_of_now_and_only_with_the_token(self):
        stub = longrun.Stub("t" * 32, port=0)
        stub.start()
        self.addCleanup(stub.stop)
        port = stub.server.server_address[1]

        def ask(path, token="t" * 32):
            line = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            self.addCleanup(line.close)
            line.request("GET", path, headers={"Authorization": "Bearer " + token})
            answer = line.getresponse()
            return answer.status, json.loads(answer.read())
        status, health = ask("/v1/health")
        self.assertEqual((status, health["data"]["database"]), (200, "ok"))
        self.assertNotEqual(health["today"], "2027-02-09")
        self.assertEqual([ask(path)[0] for path in ("/v1/dashboard", "/v1/settings", "/v1/agenda?from=x", "/v1/nothing")], [200, 200, 200, 404])
        self.assertEqual(ask("/v1/health", "other")[0], 401)
        stub.database = False
        self.assertEqual(ask("/v1/health")[1]["error"]["code"], "database_unavailable")
        self.assertEqual(stub.asked, 7)

    def test_summary(self):
        rows = longrun.read("\n".join(["noise", look(0), look(900, ms=400, doze="yes", late=12), look(1800, "LaptopAway", after=4200, net="mobile+vpn"),
                                       look(5400, "PhoneOffline", "PhoneOffline", net="none"), link(5500, "PhoneOffline"), link(5507, "Connected")]))
        text = "\n".join(longrun.summary(rows))
        for words in ("4 looks in 1.5 hours: 2 answered within 2.5 s at the first try, 1 after a new try, 1 not within 25 s", "doze=yes: 1 of 1",
                      "net=mobile: 0 of 1", "median 300 ms, slowest 400 ms", "12 s late", "60 min", "LaptopAway, net=mobile+vpn doze=no: back after 4.2 s",
                      "PhoneOffline: back after 7.0 s", "80 % to 80 %"):
            self.assertIn(words, text)
        self.assertEqual(longrun.summary([]), ["no looks were recorded"])

    def test_verdicts(self):
        def rows(*lines):
            return longrun.read("\n".join(lines))
        lost = rows(link(0, "ServiceAway"), link(22, "Connected"))
        self.assertEqual(longrun.verdict("service", lost, 20), (True, "ServiceAway for 22.0 s; the way was cut for 20 s"))
        self.assertFalse(longrun.verdict("service", [], 20)[0])                      # the cut must have been seen
        self.assertTrue(longrun.verdict("screen", [], None)[0])
        self.assertFalse(longrun.verdict("wifi", rows(link(0, "PhoneOffline")), 25)[0])
        self.assertFalse(longrun.verdict("wifi", rows(look(0)), 25)[0])
        self.assertFalse(longrun.verdict("wifi", rows(look(1, net="mobile+vpn")), 25)[0])
        self.assertTrue(longrun.verdict("wifi", rows(look(1, net="mobile+vpn"), look(2)), 25)[0])
        self.assertFalse(longrun.verdict("airplane", rows(look(1, net="mobile+vpn"), look(2)), 25)[0])
        dozing = [look(n, doze="yes") for n in range(3)]
        self.assertTrue(longrun.verdict("doze", rows(*dozing), None)[0])
        self.assertFalse(longrun.verdict("doze", rows(*dozing[:2], look(3)), None)[0])
        self.assertFalse(longrun.verdict("doze", [], None)[0])

    def test_another_app_and_bad_values_are_refused_before_the_phone(self):
        with mock.patch.object(winrun, "run_bounded", side_effect=AssertionError("Windows was called")):
            for arguments in (["run", "--app-id", winrun.PERSONAL], ["cases", "x"], ["run", "--hours", "99"], ["run", "--every", "1"]):
                with self.subTest(arguments), self.assertRaises(winrun.Refused):
                    longrun.main(arguments)

    def test_the_address_comes_only_from_a_private_file(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "address"
            file.write_text("https://home-one.invented.ts.net:8443\n")
            file.chmod(0o644)
            self.assertRaises(winrun.Refused, longrun.address_of, str(file))
            file.chmod(0o600)
            self.assertEqual(longrun.address_of(str(file)), "https://home-one.invented.ts.net:8443")
            file.write_text("http://127.0.0.1:8787")
            self.assertRaises(winrun.Refused, longrun.address_of, str(file))

    def test_the_phone_is_cleaned_also_after_a_failure(self):
        lab = mock.Mock()
        with mock.patch.object(longrun, "Stub") as stub, contextlib.redirect_stdout(io.StringIO()), self.assertRaises(ValueError):
            with longrun.connected(lab, None):
                raise ValueError
        lab.tell.assert_called_once_with("STOP")
        self.assertEqual(lab.connect.call_count, 2)
        stub.return_value.stop.assert_called_once()
        self.assertEqual([call.args for call in lab.phone().adb.call_args_list], [("reverse", "tcp:8788", "tcp:8788"), ("reverse", "--remove", "tcp:8788")])


class UndoneTest(unittest.TestCase):
    """A phone that leaves adb in the middle of a case must come back to its own state by itself."""

    class Lab:
        def __init__(self, waiting):
            self.waiting, self.sent = waiting, []

        def background(self, script):
            self.sent.append(script)

        def shell(self, *_, **__):
            return self.waiting

    def test_the_undo_waits_on_the_phone_before_the_change(self):
        lab = self.Lab("123\n")
        longrun.undone(lab, "change", 5, "undo")
        self.assertEqual(["sleep 5; undo", "change"], lab.sent)

    def test_without_a_waiting_undo_nothing_is_changed(self):
        lab = self.Lab("")
        with self.assertRaises(longrun.winrun.Refused):
            longrun.undone(lab, "change", 5, "undo")
        self.assertNotIn("change", lab.sent)

    def test_doze_ends_also_on_a_locked_phone_that_lies_still(self):
        lab = self.Lab("false")
        lab.phone = mock.Mock()
        with mock.patch.object(longrun.time, "sleep"):
            longrun.doze(lab, None)
        self.assertIn("; dumpsys deviceidle unforce; dumpsys deviceidle motion; dumpsys battery reset; ", lab.sent[0])


if __name__ == "__main__":
    unittest.main()
