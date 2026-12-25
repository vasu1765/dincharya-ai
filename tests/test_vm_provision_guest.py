"""provision-guest.sh runs the installer under umask 022 (its own 0755 directory checks and the postgres child)."""
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parent.parent / "tools/uat/isolated/vm_bootstrap_install/provision-guest.sh"


class ProvisionUmask(unittest.TestCase):
    def test_installer_line_runs_under_umask_022_after_the_private_stage(self):
        text = SCRIPT.read_text()
        self.assertLess(text.index("umask 077"), text.index('mkdir -m 0700 "$stage"'))
        self.assertLess(text.index('mkdir -m 0700 "$stage"'), text.index("umask 022"))
        self.assertLess(text.index("umask 022"), text.index('"$installer" provision'))
        subprocess.run(["sh", "-n", str(SCRIPT)], check=True)

    def test_installer_directory_check_needs_that_umask(self):
        """Reproduce the refusal: the installer's mkdir(0o755) + exact 0755 check under each umask."""
        for mask, ok in ((0o077, False), (0o022, True)):
            root = Path(tempfile.mkdtemp())
            self.addCleanup(shutil.rmtree, root)
            previous = os.umask(mask)
            try:
                directory = root / "state"
                directory.mkdir(mode=0o755)
            finally:
                os.umask(previous)
            self.assertEqual(stat.S_IMODE(directory.stat().st_mode) == 0o755, ok, oct(mask))


if __name__ == "__main__":
    unittest.main()
