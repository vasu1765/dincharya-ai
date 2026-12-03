"""Stream an encrypted recovery archive using protected files and stdin custody."""
import argparse
from pathlib import Path
import sys

from dincharya.authority_journal import InvalidTransition
from dincharya.cms_restore import decrypt


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ciphertext",type=Path)
    parser.add_argument("certificate",type=Path)
    parser.add_argument("key_file",type=Path)
    args=parser.parse_args()
    try:
        phrase=sys.stdin.buffer.readline(1025)
        if not phrase.endswith(b"\n") or len(phrase)>1024:
            raise ValueError("Invalid passphrase input")
        decrypt(args.ciphertext,args.certificate,args.key_file,phrase[:-1],sys.stdout.buffer)
    except (InvalidTransition,OSError,ValueError):
        sys.exit("CMS restore refused")
