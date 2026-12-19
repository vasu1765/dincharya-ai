#!/usr/bin/env python3
"""One-time owner setup of the dedicated Telegram test identities for `scripts/l2test.py --mode live`.

    $HOME/venvs/m2-context-safe/bin/python -B scripts/l2-live-setup.py [--dir ~/.config/dincharya-l2]

Prompts (hidden input) for the TEST bot token, the test bot's username, and the TEST account's api_id/api_hash from
my.telegram.org; logs the test account in once with Telethon (it asks for the login code Telegram sends to that
account) and writes <dir>/bot.key and <dir>/telethon.json, mode 0600, in a mode-0700 directory. Never use the
production bot or a personal account. Nothing is printed except file paths.
"""
import argparse
import getpass
import json
import os
from pathlib import Path


def write_private(path, text):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w") as handle:
        handle.write(text)
    os.chmod(path, 0o600)


def save(directory, token, bot_username, api_id, api_hash, string_session):
    directory = Path(directory).expanduser()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(directory, 0o700)
    if ":" not in token or not token.split(":")[0].isdigit():
        raise SystemExit("bot token must look like <numeric id>:<secret>")
    write_private(directory / "bot.key", token.strip() + "\n")
    write_private(directory / "telethon.json", json.dumps({
        "api_id": int(api_id), "api_hash": api_hash.strip(), "string_session": string_session,
        "bot_username": bot_username.strip().lstrip("@")}) + "\n")
    return directory


def login(api_id, api_hash):  # pragma: no cover - interactive, owner-run
    from telethon.sessions import StringSession
    from telethon.sync import TelegramClient
    with TelegramClient(StringSession(), int(api_id), api_hash) as client:
        return client.session.save()


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--dir", default="~/.config/dincharya-l2")
    a = p.parse_args(argv)
    token = getpass.getpass("TEST bot token: ")
    bot_username = input("TEST bot username: ")
    api_id = input("TEST account api_id: ")
    api_hash = getpass.getpass("TEST account api_hash: ")
    directory = save(a.dir, token, bot_username, api_id, api_hash, login(api_id, api_hash))
    print(f"wrote {directory / 'bot.key'} and {directory / 'telethon.json'} (0600)")


if __name__ == "__main__":
    main()
