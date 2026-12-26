"""Adapter configuration. The token file is referenced by PATH ONLY: this module never opens or reads it."""
from dataclasses import dataclass
import os
from pathlib import Path
import re

from .. import target as tgt

BOT_USERNAME = "dincharya_acceptance_test_bot"
PERSONAL_BOT_MARKERS = ("personal",)


@dataclass(frozen=True)
class AdapterConfig:
    bot_username: str
    pinned_bot_id: int      # verified independently by the owner before live use; no default
    pinned_user_id: int
    token_path: Path        # owner-only 0600, outside git; contents never read by this code base
    deny_pins_path: Path    # owner-supplied, untracked; absent => live mode refuses
    window_minutes: int     # owner-approved exact time window
    approved_revision: str  # exact git revision the owner approved
    approved_manifest_sha256: str


def validate(config, home=None, repo=None):
    repo = Path(repo) if repo else Path(__file__).resolve().parents[4]
    tgt.refuse(config.bot_username != BOT_USERNAME or any(m in config.bot_username.lower() for m in PERSONAL_BOT_MARKERS),
               "only dincharya_acceptance_test_bot may be used; the personal bot is refused")
    tgt.refuse(type(config.pinned_bot_id) is not int or type(config.pinned_user_id) is not int
               or config.pinned_bot_id <= 0 or config.pinned_user_id <= 0 or config.pinned_bot_id == config.pinned_user_id,
               "numeric bot and user pins are required and must differ")
    tgt.refuse(not re.fullmatch(r"[0-9a-f]{40}", config.approved_revision)
               or not re.fullmatch(r"[0-9a-f]{64}", config.approved_manifest_sha256),
               "exact approved revision and manifest digest are required")
    tgt.refuse(not 1 <= config.window_minutes <= 120, "approved window must be 1..120 minutes")
    token, deny = (Path(os.path.realpath(p)) for p in (config.token_path, config.deny_pins_path))
    tgt.refuse(token == deny, "deny-pins path must differ from the token path")
    tgt.refuse(tgt.TOKEN_LIKE.search(Path(config.deny_pins_path).name) is not None,
               "deny-pins file name looks like a token or credential")
    for name in ("token_path", "deny_pins_path"):
        path = Path(os.path.abspath(getattr(config, name)))
        tgt.refuse(tgt.inside(path, repo), f"{name} must be outside the git repository")
        for forbidden in tgt.forbidden_roots(home):
            tgt.refuse(tgt.inside(path, forbidden), f"{name} under {forbidden} refused")
    return True


def token_file_mode_ok(path):
    """stat only (never reads the contents): the token file must exist and be exactly owner-only."""
    status = Path(path).stat()
    tgt.refuse(status.st_mode & 0o777 != 0o600 or status.st_uid != os.getuid(), "token file must be owner-only 0600")
    return True
