"""Decrypt recovery ciphertext without passing key material in argv or environment."""
import os
from pathlib import Path
import subprocess

from dincharya.authority_journal import InvalidTransition, _open_file
from dincharya.operational_custody import private_root


def decrypt(ciphertext, certificate, private_key_file, passphrase, output):
    paths=(ciphertext,certificate,private_key_file)
    if any(not isinstance(path,Path) or not path.is_absolute() for path in paths):
        raise ValueError("Expected absolute protected recovery file paths")
    if type(passphrase) is not bytes or not passphrase or b"\n" in passphrase or b"\0" in passphrase:
        raise ValueError("Invalid recovery passphrase")
    from contextlib import ExitStack
    with ExitStack() as stack:
        files=[stack.enter_context(os.fdopen(_open_file(private_root(path.parent),path.name,os.O_RDONLY),"rb"))
               for path in paths]
        fds=tuple(f.fileno() for f in files)
        source,cert,key=(f"/proc/self/fd/{fd}" for fd in fds)
        command=["/usr/bin/openssl","cms","-decrypt","-binary","-inform","DER",
                 "-in",source,"-recip",cert,"-inkey",key,"-passin","stdin"]
        try:
            result=subprocess.run(command,input=passphrase+b"\n",stdout=output,stderr=subprocess.DEVNULL,
                                  pass_fds=fds,env={"PATH":"/usr/bin:/bin","LC_ALL":"C"},timeout=120)
        except (OSError,subprocess.SubprocessError):
            raise InvalidTransition("CMS decryption failed") from None
        if result.returncode:
            raise InvalidTransition("CMS decryption failed")
