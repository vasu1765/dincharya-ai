"""Byte-level verified Git export and input-image assembly contract."""

from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha1, sha256
from types import MappingProxyType

from . import MANIFEST, hex_value, require
from .plan import media_components

MAX_EXPORT_BYTES = 256 * 1024 * 1024
MOUNT_OPTIONS = ("ro", "noload", "nodev", "nosuid", "noexec")


@dataclass(frozen=True)
class Entry:
    executable: bool
    data: bytes


def _git_object(kind, data):
    return sha1(kind + b" " + str(len(data)).encode("ascii") + b"\0" + data).digest()


def git_tree(entries):
    require(isinstance(entries, Mapping) and 0 < len(entries) <= 100_000, "invalid Git export inventory")
    root = {}
    total = 0
    for path, entry in entries.items():
        parts = media_components(path)
        require(len(parts) <= 32 and ".git" not in parts and type(entry) is Entry and
                type(entry.data) is bytes and type(entry.executable) is bool, "unsupported Git export entry")
        total += len(entry.data)
        require(total <= MAX_EXPORT_BYTES, "Git export exceeds size cap")
        directory = root
        for part in parts[:-1]:
            directory = directory.setdefault(part, {})
            require(type(directory) is dict, "Git export file/directory collision")
        require(parts[-1] not in directory, "Git export file/directory collision")
        directory[parts[-1]] = entry

    def tree(directory):
        rows = []
        for name, entry in directory.items():
            raw = name.encode("ascii")
            if type(entry) is dict:
                rows.append((raw + b"/", b"40000 " + raw + b"\0" + tree(entry)))
            else:
                mode = b"100755" if entry.executable else b"100644"
                rows.append((raw, mode + b" " + raw + b"\0" + _git_object(b"blob", entry.data)))
        return _git_object(b"tree", b"".join(item for _, item in sorted(rows)))

    return tree(root).hex()


@dataclass(frozen=True)
class VerifiedExport:
    commit: str
    tree: str
    entries: Mapping
    manifest_sha256: str


def verify_export(commit, tree, commit_object, entries):
    require(hex_value(commit, 40) and hex_value(tree, 40) and type(commit_object) is bytes and
            len(commit_object) <= 1024 * 1024 and
            _git_object(b"commit", commit_object).hex() == commit and
            commit_object.split(b"\n", 1)[0] == b"tree " + tree.encode("ascii"), "Git commit/tree binding differs")
    snapshot = MappingProxyType(dict(entries))
    require(git_tree(snapshot) == tree and MANIFEST in snapshot, "export content differs from reviewed tree")
    return VerifiedExport(commit, tree, snapshot, sha256(snapshot[MANIFEST].data).hexdigest())


def assemble_input(commit, tree, commit_object, entries, *, build_ext4, read_ext4):
    """Build from verified immutable bytes and independently read back the filesystem."""
    source = verify_export(commit, tree, commit_object, entries)
    image = build_ext4(source.entries)
    require(type(image) is bytes and 0 < len(image) <= 2 * MAX_EXPORT_BYTES, "invalid raw input image")
    mounted = read_ext4(image, MOUNT_OPTIONS)
    require(git_tree(mounted) == source.tree and mounted == source.entries, "input image export differs")
    return image, {
        "candidate": source.commit,
        "tree": source.tree,
        "manifest_sha256": source.manifest_sha256,
        "input_image_sha256": sha256(image).hexdigest(),
    }


def verify_guest_input(binding, mounted, *, mount_options, block_read_only):
    require(block_read_only is True and set(MOUNT_OPTIONS) <= set(mount_options)
            and "rw" not in mount_options and git_tree(mounted) == binding["tree"] and MANIFEST in mounted
            and sha256(mounted[MANIFEST].data).hexdigest() == binding["manifest_sha256"],
            "guest is not executing the approved read-only export")
