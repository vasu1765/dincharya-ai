import io
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from dincharya.authority_journal import InvalidTransition
from dincharya.cms_restore import decrypt


class RestoreSecretBoundary(unittest.TestCase):
    def test_recovery_material_uses_descriptors_and_stdin(self):
        with tempfile.TemporaryDirectory() as name:
            root=Path(name)
            files=[root / name for name in ("archive.cms","recipient.pem","key.pem")]
            marker=b"fixture-key-bytes"
            for path in files:
                path.write_bytes(marker)
                path.chmod(0o600)
            passphrase=b"fixture-passphrase"
            def inspect(command, **kwargs):
                self.assertNotIn(marker,repr(command).encode())
                self.assertNotIn(passphrase,repr(command).encode())
                self.assertNotIn(marker,repr(kwargs["env"]).encode())
                self.assertNotIn(passphrase,repr(kwargs["env"]).encode())
                self.assertEqual(kwargs["input"],passphrase+b"\n")
                self.assertEqual(kwargs["stderr"],subprocess.DEVNULL)
                self.assertEqual(kwargs["pass_fds"],tuple(
                    int(command[command.index(option)+1].rsplit("/",1)[1])
                    for option in ("-in","-recip","-inkey")))
                self.assertTrue(all(os.fstat(fd).st_size==len(marker) for fd in kwargs["pass_fds"]))
                raise subprocess.TimeoutExpired(command,120,stderr=marker)
            with patch("dincharya.cms_restore.subprocess.run", side_effect=inspect) as process:
                with self.assertRaisesRegex(InvalidTransition,"^CMS decryption failed$") as error:
                    decrypt(*files,passphrase,io.BytesIO())
                self.assertTrue(error.exception.__suppress_context__)
                process.assert_called_once()
                with self.assertRaisesRegex(ValueError,"Expected absolute protected"):
                    decrypt(files[0],files[1],marker,passphrase,io.BytesIO())
                process.assert_called_once()

    def test_actual_encrypted_pkcs8_cms_round_trip(self):
        with tempfile.TemporaryDirectory() as name:
            root=Path(name)
            certificate,key,cipher=(root/n for n in ("cert.pem","key.pem","archive.cms"))
            phrase=b"fixture-recovery-phrase"
            data=b"known synthetic archive\x00"
            subprocess.run(["/usr/bin/openssl","req","-x509","-newkey","rsa:2048","-days","1",
                            "-subj","/CN=CMS restore fixture","-keyout",key,"-out",certificate,"-passout","stdin"],
                           check=True,input=phrase+b"\n",capture_output=True)
            subprocess.run(["/usr/bin/openssl","cms","-encrypt","-binary","-aes-256-gcm",
                            "-outform","DER","-out",cipher,certificate],input=data,capture_output=True,check=True)
            for p in (certificate,key,cipher):
                p.chmod(0o600)
            with tempfile.TemporaryFile() as plain:
                decrypt(cipher,certificate,key,phrase,plain)
                plain.seek(0)
                self.assertEqual(plain.read(),data)
