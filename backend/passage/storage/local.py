"""Content-addressed local storage for immutable artifacts."""

import hashlib
import os
import re
from pathlib import Path
from tempfile import NamedTemporaryFile

SHA256 = re.compile(r"[0-9a-f]{64}")


class LocalArtifactStore:
    def __init__(self, root: Path) -> None:
        self.root = root

    def initialize(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)

    def put(self, data: bytes) -> str:
        digest = hashlib.sha256(data).hexdigest()
        target = self._path(digest)
        if target.is_file():
            return digest
        target.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=target.parent, delete=False) as temporary:
            temporary_path = Path(temporary.name)
            try:
                temporary.write(data)
                temporary.flush()
                os.fsync(temporary.fileno())
                temporary.close()
                # An existing key represents the same bytes, including concurrent writes.
                try:
                    os.link(temporary_path, target)
                except FileExistsError:
                    pass
            finally:
                temporary.close()
                temporary_path.unlink(missing_ok=True)
        return digest

    def read(self, digest: str) -> bytes:
        return self._path(digest).read_bytes()

    def read_verified(self, digest: str, size_bytes: int) -> bytes:
        with self._path(digest).open("rb") as stream:
            data = stream.read(size_bytes + 1)
        if len(data) != size_bytes or hashlib.sha256(data).hexdigest() != digest:
            raise ValueError("Stored artifact does not match its registered metadata.")
        return data

    def _path(self, digest: str) -> Path:
        if not SHA256.fullmatch(digest):
            raise ValueError("An artifact key must be a lowercase SHA-256 digest")
        return self.root / digest[:2] / digest
