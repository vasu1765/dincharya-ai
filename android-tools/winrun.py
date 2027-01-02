"""Shared helpers of the Android scripts. They run in WSL and start Windows programs with a time limit.

Draft for M11: no script here has run against a phone or an Android SDK yet.
Everything on Windows lives in one folder, %LOCALAPPDATA%\\dincharya-android:
  jdk, sdk, gradle-home, user-home (debug key), src (a copy of android/ that only build.py writes), out (logs, screenshots)."""
import base64
from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import tempfile

APP = "app.dincharya.test"           # the lab app: invented data, the only app these scripts touch
PERSONAL = "app.dincharya.dev"       # the owner's app with real data: only `install.py --personal` updates it, connect.py links it
TEST_APP = APP + ".test"             # its test package; Android needs a second id for it. Never selectable
RUNNER = TEST_APP + "/androidx.test.runner.AndroidJUnitRunner"
REPO = Path(__file__).resolve().parents[1]
TIMED_OUT = 124
NATIVE = "/mnt/c/Windows"            # Windows programs start here: cmd.exe and Java do not work from a WSL path


class Refused(Exception):
    """The script does not start, or stops, for the stated reason."""


def require_app(app_id):
    if app_id == PERSONAL:
        raise Refused(f"{PERSONAL} is the personal app with real data; only {APP} is allowed")
    if app_id != APP:
        raise Refused(f"only {APP} is allowed")
    return app_id


def add_app_argument(parser):
    parser.add_argument("--app-id", default=APP, help=f"must be {APP}; every other id is refused")


def main_guard(main):
    """Exit codes: 0 done, 1 failed, 2 refused or a missing tool, 124 time limit, 130 ended from outside.
    idle-run.sh starts jobs with SIGINT ignored and ends them with SIGTERM; both must reach the cleaning code here."""
    def end(*_):
        raise KeyboardInterrupt
    before = {number: signal.signal(number, end) for number in (signal.SIGINT, signal.SIGTERM)}
    try:
        return main()
    except Refused as exc:
        print("REFUSED:", exc, flush=True)
        return 2
    except subprocess.TimeoutExpired as exc:
        print(f"TIME LIMIT of {exc.timeout:.0f}s reached", flush=True)
        return TIMED_OUT
    except KeyboardInterrupt:
        print("ENDED from outside", flush=True)
        return 130
    finally:
        for number, handler in before.items():
            signal.signal(number, handler)


# -- Windows programs -------------------------------------------------------------------------------------------
def run_bounded(command, timeout, stdin=subprocess.DEVNULL):
    """(exit code, output bytes). Output goes to a file, not a pipe: the adb server that the first adb call starts
    keeps an inherited pipe open, and reading it would then never end."""
    with tempfile.TemporaryFile() as out:
        try:
            code = subprocess.run(command, stdin=stdin, stdout=out, stderr=subprocess.STDOUT, timeout=timeout,
                                  cwd=NATIVE if os.path.isdir(NATIVE) else None).returncode
        except FileNotFoundError as exc:
            raise Refused(f"{Path(command[0]).name} not found") from exc
        out.seek(0)
        return code, out.read()


def powershell(script, timeout):
    """Run PowerShell text. -EncodedCommand needs no quoting between Linux and Windows and no execution policy."""
    prefix = "$ProgressPreference='SilentlyContinue'; [Console]::OutputEncoding=[Text.Encoding]::UTF8\n"
    encoded = base64.b64encode((prefix + script).encode("utf-16-le")).decode()
    code, out = run_bounded(["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded], timeout)
    return code, out.decode("utf-8", "replace").replace("\r", "")


def quote(text):
    """A PowerShell single-quoted literal."""
    return "'" + str(text).replace("'", "''") + "'"


def windows_path(path):
    return subprocess.run(["wslpath", "-w", str(path)], check=True, capture_output=True, text=True, timeout=10).stdout.strip()


class Root:
    """The Windows folder, as a WSL path (`path`) and as a Windows path (`win`)."""

    def __init__(self, path, win):
        self.path, self.win = Path(path), win

    @classmethod
    def find(cls):
        code, out = powershell("[Environment]::GetFolderPath('LocalApplicationData')", 30)
        if code or not re.match(r"^[A-Za-z]:\\", out.strip()):
            raise Refused("Windows did not name its local application folder")
        win = out.strip() + "\\dincharya-android"
        path = subprocess.run(["wslpath", "-u", win], check=True, capture_output=True, text=True, timeout=10).stdout.strip()
        return cls(path, win)

    def tool(self, *parts):
        path = self.path.joinpath(*parts)
        if not path.exists():
            raise Refused(f"{parts[-1]} is missing; run preflight.py")
        return path


def bounded_script(root, command, log, seconds):
    """PowerShell text: run `command` (a cmd.exe line) in src with our own JDK, SDK and Gradle folders, write `log`,
    and end it after `seconds`. Only our own processes are ended: the process tree that was started here, then
    java.exe from our private JDK folder (Gradle detaches its build process from the tree)."""
    return f"""
$root = {quote(root.win)}
$env:JAVA_HOME = "$root\\jdk"; $env:ANDROID_HOME = "$root\\sdk"
$env:GRADLE_USER_HOME = "$root\\gradle-home"; $env:ANDROID_USER_HOME = "$root\\user-home"
$line = {quote(command)} + ' > "' + {quote(log)} + '" 2>&1'
$p = Start-Process -FilePath cmd.exe -ArgumentList ('/d /s /c "' + $line + '"') -WorkingDirectory "$root\\src" -WindowStyle Hidden -PassThru
$null = $p.Handle
if ($p.WaitForExit({int(seconds) * 1000})) {{ if ($p.ExitCode -eq 0) {{ exit 0 }} else {{ exit 1 }} }}
taskkill.exe /T /F /PID $p.Id 2>&1 | Out-Null
{STOP_JAVA}
exit {TIMED_OUT}
"""


STOP_JAVA = """Get-CimInstance Win32_Process -Filter "Name='java.exe'" |
  Where-Object { $_.ExecutablePath -and $_.ExecutablePath.StartsWith("$root\\jdk\\", 'OrdinalIgnoreCase') } |
  ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"""


def run_in_src(root, command, log_name, seconds):
    """Run one bounded command in src. An interrupt or a lost PowerShell also ends our own Java."""
    (root.path / "out").mkdir(exist_ok=True)
    log = root.path / "out" / log_name
    try:
        code, out = powershell(bounded_script(root, command, root.win + "\\out\\" + log_name, seconds), seconds + 60)
    except BaseException:
        powershell(f"$root = {quote(root.win)}\n{STOP_JAVA}", 60)
        raise
    text = log.read_bytes().decode("utf-8", "replace").replace("\r", "") if log.exists() else out
    return code, text


# -- one heavy job at a time --------------------------------------------------------------------------------------
def under_idle_run():
    """True when this process was started by idle-run.sh (the lock shared with L2, L3 and the full offline suite)."""
    pid = os.getpid()
    while pid > 1:
        try:
            words = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
            pid = int(Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            return False
        if any(w.rsplit(b"/", 1)[-1] == b"idle-run.sh" for w in words[:2]):
            return True
    return False


def require_idle_run():
    if not under_idle_run():
        raise Refused("start this through ~/dincharya-handoff/tools/idle-run.sh: one heavy job at a time")


@contextmanager
def build_lock():
    """Two builds must never share src."""
    with open(Path(tempfile.gettempdir()) / f"dincharya-android-{os.getuid()}.lock", "w") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise Refused("another Android script is working in the build folder") from exc
        yield


# -- the phone ------------------------------------------------------------------------------------------------------
def parse_devices(text):
    """[(serial, state)] from `adb devices`."""
    rows = [line.split("\t") for line in text.replace("\r", "").splitlines() if "\t" in line]
    return [(r[0].strip(), r[1].strip().split()[0]) for r in rows if r[1].strip()]


def choose_device(devices, serial=None):
    """Exactly one usable phone, or the one that was named. Serial numbers are never printed in full."""
    if serial:
        devices = [d for d in devices if d[0] == serial]
    if not devices:
        raise Refused("no phone is connected with USB debugging")
    if len(devices) > 1:
        raise Refused(f"{len(devices)} devices are connected; name one with --serial")
    name, state = devices[0]
    if state == "unauthorized":
        raise Refused("the phone waits for your answer: unlock it and allow USB debugging for this computer")
    if state != "device":
        raise Refused(f"the phone is {state}")
    return name


class Phone:
    def __init__(self, root, serial=None):
        self.adb_exe = str(root.tool("sdk", "platform-tools", "adb.exe"))
        run_bounded([self.adb_exe, "start-server"], 30)
        self.serial = choose_device(parse_devices(run_bounded([self.adb_exe, "devices"], 20)[1].decode("utf-8", "replace")), serial)

    def adb(self, *args, timeout=30, check=True):
        if any(PERSONAL in str(arg) for arg in args):
            raise Refused("no command may name the personal app")
        code, out = run_bounded([self.adb_exe, "-s", self.serial, *args], timeout)
        if code and check:
            raise Refused(f"adb {args[0]} failed: " + out.decode("utf-8", "replace").replace(self.serial, "PHONE").strip()[-300:])
        return out

    def text(self, *args, **options):
        return self.adb(*args, **options).decode("utf-8", "replace").replace("\r", "")

    def pid(self):
        """The process id of our app, or None. `pidof` matches the whole name."""
        found = self.text("shell", "pidof", "-s", APP, check=False).strip()
        return found if found.isdigit() else None


def resumed_package(dumpsys):
    """The package of the activity in front, from `dumpsys activity activities`."""
    found = re.search(r"(?:topResumedActivity|mResumedActivity|ResumedActivity)[=:]\s*ActivityRecord\{\S+ \S+ ([\w.]+)/", dumpsys)
    return found.group(1) if found else None


def apk_package(badging):
    """The package name from `aapt2 dump badging`."""
    found = re.search(r"^package: name='([^']+)'", badging, re.M)
    return found.group(1) if found else None


def output_folder(chosen):
    """Screenshots and logs stay outside every Git checkout: the repository is public."""
    folder = Path(chosen or Path.home() / "dincharya-android-out").expanduser().resolve()
    probe = folder
    while probe != probe.parent:
        if (probe / ".git").exists():
            raise Refused("choose a folder outside the repository")
        probe = probe.parent
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    return folder


def have(program):
    return shutil.which(program) is not None
