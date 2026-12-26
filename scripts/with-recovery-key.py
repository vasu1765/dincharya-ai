#!/usr/bin/env python3
"""Run a release script and answer its CMS passphrase prompt from the owner's Windows-protected copy. Owner-run only.

    python3 -B scripts/with-recovery-key.py RELEASE_CHECKOUT/scripts/upgrade-session.py run --plan FILE --approve SHA256

The recovery key's passphrase is a random value sealed to the owner's Windows account (DPAPI) since the key was made. It
goes from Windows into this process only: never shown, stored, or put in arguments or the environment. The release script,
its plan and its other prompts are unchanged."""
import getpass
from pathlib import Path
import runpy
import subprocess
import sys

PROMPT = "CMS recovery key passphrase: "
UNWRAP = Path.home() / "dincharya-native-evidence/m2-release-session/dpapi-unwrap.sh"


def unwrap(path=UNWRAP):
    done = subprocess.run(["bash", str(path)], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=60)
    value = done.stdout.decode().rstrip("\r\n")
    if done.returncode or not value:
        raise RuntimeError("Windows did not release the recovery passphrase")
    return value


def main(argv, path=UNWRAP):
    if not argv:
        raise SystemExit(__doc__)
    typed = getpass.getpass

    def answer(prompt="Password: ", stream=None):
        if prompt != PROMPT:
            return typed(prompt, stream)
        value = unwrap(path)
        print(prompt + "supplied by Windows")
        return value

    getpass.getpass = answer
    script = Path(argv[0]).resolve(strict=True)
    sys.argv = [str(script), *argv[1:]]
    sys.path[0] = str(script.parent)            # the release's own modules, not this checkout's
    runpy.run_path(str(script), run_name="__main__")


if __name__ == "__main__":
    main(sys.argv[1:])
