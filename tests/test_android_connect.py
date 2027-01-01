"""The link between the phone and the personal service. No phone and no service are used."""
from contextlib import redirect_stdout
import io
from pathlib import Path
import subprocess
import sys
import unittest
from unittest import mock

TOOLS = Path(__file__).resolve().parents[1] / "android-tools"
with mock.patch.object(sys, "path", [str(TOOLS), *sys.path]):
    import connect
    import winrun

TOKEN = "invented_token-for-a-test-0123456789"


class Connect(unittest.TestCase):
    def setUp(self):
        self.front = winrun.APP
        self.phone = mock.Mock(adb_exe="adb.exe", serial="INVENTED")
        self.phone.text.side_effect = lambda *_, **__: f"topResumedActivity=ActivityRecord{{1 u0 {self.front}/app.dincharya.MainActivity t1}}"
        self.typed = []
        self.code = 0

        def bounded(command, timeout, stdin=None):
            self.typed.append((command, stdin.read().decode()))
            return self.code, b""
        for target, name, value in ((winrun, "Phone", mock.Mock(return_value=self.phone)), (winrun.Root, "find", mock.Mock()),
                                    (winrun, "run_bounded", bounded)):
            patcher = mock.patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_main(self, *arguments, answer=f"Token for the phone. It is not shown again:\n{TOKEN}\n", code=0):
        out = io.StringIO()
        with redirect_stdout(out), mock.patch("builtins.input", return_value=""), \
                mock.patch.object(connect.subprocess, "run", return_value=subprocess.CompletedProcess([], code, answer, "")) as self.made:
            result = connect.main(list(arguments))
        self.assertEqual(result, 0)
        return out.getvalue()

    def test_the_link_alone_makes_no_token(self):
        self.run_main()
        self.phone.adb.assert_called_once_with("reverse", "tcp:8787", "tcp:8787")
        self.made.assert_not_called()

    def test_the_token_is_typed_and_neither_shown_nor_in_a_command(self):
        shown = self.run_main("--token")
        (command, keys), = self.typed
        self.assertEqual(keys, f"input text {TOKEN}\nexit\n")
        self.assertNotIn(TOKEN, shown + " ".join(command))

    def test_another_app_in_front_gets_nothing_and_the_old_token_stays(self):
        self.front = "com.example.other"
        with self.assertRaisesRegex(winrun.Refused, "open Dincharya"):
            self.run_main("--token")
        self.made.assert_not_called()
        self.assertEqual(self.typed, [])

    def test_a_service_without_setup_types_nothing(self):
        for answer, code in (("", 1), ("run setup; input text x\n", 0)):
            with self.subTest(answer), self.assertRaisesRegex(winrun.Refused, "setup"):
                self.run_main("--token", answer=answer, code=code)
        self.assertEqual(self.typed, [])

    def test_another_app_id_is_refused(self):
        with self.assertRaises(winrun.Refused):
            self.run_main("--app-id", "com.example.other")


if __name__ == "__main__":
    unittest.main()
