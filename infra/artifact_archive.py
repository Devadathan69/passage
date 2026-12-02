"""Stream a PASSAGE artifact volume to or from a verified tar archive."""

import argparse
import hashlib
import os
import re
import sys
import tarfile
from pathlib import Path

OBJECT_PATH = re.compile(r"([0-9a-f]{2})/([0-9a-f]{64})")


def digest_for(path: str) -> str:
    match = OBJECT_PATH.fullmatch(path)
    if not match or not match[2].startswith(match[1]):
        raise ValueError("Invalid path in artifact archive")
    return match[2]


def backup(root: Path) -> None:
    with tarfile.open(fileobj=sys.stdout.buffer, mode="w|") as archive:
        for path in sorted(root.glob("*/*")):
            name = path.relative_to(root).as_posix()
            if not OBJECT_PATH.fullmatch(name):
                continue
            if path.is_symlink() or path.parent.is_symlink() or not path.is_file():
                raise ValueError("Unexpected entry in artifact volume")
            with path.open("rb") as source:
                if hashlib.file_digest(source, "sha256").hexdigest() != digest_for(name):
                    raise ValueError("Artifact volume checksum mismatch")
                source.seek(0)
                archive.addfile(archive.gettarinfo(path, name), source)


def restore(root: Path) -> None:
    if root.is_symlink() or any(root.iterdir()):
        raise ValueError("Restore requires an empty artifact volume")
    with tarfile.open(fileobj=sys.stdin.buffer, mode="r|") as archive:
        for member in archive:
            expected_digest = digest_for(member.name)
            if not member.isfile() or (source := archive.extractfile(member)) is None:
                raise ValueError("Unexpected entry in artifact archive")
            target = root / member.name
            target.parent.mkdir(exist_ok=True)
            digest = hashlib.sha256()
            with source, target.open("xb") as destination:
                while chunk := source.read(1024 * 1024):
                    digest.update(chunk)
                    destination.write(chunk)
            if digest.hexdigest() != expected_digest:
                target.unlink()
                raise ValueError("Restored artifact checksum mismatch")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("backup", "restore"))
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    operation = backup if args.operation == "backup" else restore
    operation(args.root)


if __name__ == "__main__":
    main()
