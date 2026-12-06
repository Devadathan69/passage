"""Content-addressed local storage for immutable artifacts."""

import hashlib
import os
import re
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryFile
from typing import BinaryIO

from .validation import STREAM_CHUNK_BYTES

SHA256 = re.compile(r"[0-9a-f]{64}")


class LocalArtifactStore:
    def __init__(self, root: Path) -> None:
        self.root = root

    def initialize(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)

    def temporary_upload(self) -> BinaryIO:
        self.initialize()
        return TemporaryFile(dir=self.root)

    def put(self, data: bytes) -> str:
        digest, _ = self.put_stream(BytesIO(data))
        return digest

    def put_stream(self, stream: BinaryIO) -> tuple[str, int]:
        self.initialize()
        checksum = hashlib.sha256()
        size = 0
        with NamedTemporaryFile(dir=self.root, delete=False) as temporary:
            temporary_path = Path(temporary.name)
            try:
                while chunk := stream.read(STREAM_CHUNK_BYTES):
                    size += len(chunk)
                    checksum.update(chunk)
                    temporary.write(chunk)
                digest = checksum.hexdigest()
                target = self.path_for(digest)
                if target.is_file():
                    return digest, size
                temporary.flush()
                os.fsync(temporary.fileno())
                temporary.close()
                target.parent.mkdir(parents=True, exist_ok=True)
                # An existing key represents the same bytes, including concurrent writes.
                try:
                    os.link(temporary_path, target)
                except FileExistsError:
                    pass
            finally:
                temporary.close()
                temporary_path.unlink(missing_ok=True)
        return digest, size

    def read(self, digest: str) -> bytes:
        return self.path_for(digest).read_bytes()

    def read_verified(self, digest: str, size_bytes: int) -> bytes:
        with self.path_for(digest).open("rb") as stream:
            data = stream.read(size_bytes + 1)
        if len(data) != size_bytes or hashlib.sha256(data).hexdigest() != digest:
            raise ValueError("Stored artifact does not match its registered metadata.")
        return data

    def verified_path(self, digest: str, size_bytes: int) -> Path:
        path = self.path_for(digest)
        with path.open("rb") as stream:
            if (
                os.fstat(stream.fileno()).st_size != size_bytes
                or hashlib.file_digest(stream, "sha256").hexdigest() != digest
            ):
                raise ValueError("Stored artifact does not match its registered metadata.")
        return path

    def path_for(self, digest: str) -> Path:
        if not SHA256.fullmatch(digest):
            raise ValueError("An artifact key must be a lowercase SHA-256 digest")
        return self.root / digest[:2] / digest
