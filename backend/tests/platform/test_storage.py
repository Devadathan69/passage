from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from io import BytesIO
from uuid import uuid4

import pytest

from passage.application.errors import PassageError
from passage.application.inputs import register_stream
from passage.storage.local import LocalArtifactStore


def test_files_persist_and_identical_concurrent_uploads_share_content(tmp_path):
    store = LocalArtifactStore(tmp_path)
    data = b"Synthetic Atlas source"
    with ThreadPoolExecutor(max_workers=4) as pool:
        digests = list(pool.map(store.put, [data] * 8))
    assert set(digests) == {sha256(data).hexdigest()}
    assert LocalArtifactStore(tmp_path).read(digests[0]) == data
    assert len(list(tmp_path.rglob("*"))) == 2
    with pytest.raises(ValueError, match="SHA-256"):
        store.read("../anything")


def test_streamed_sources_preserve_unsupported_and_invalid_inputs(tmp_path):
    store = LocalArtifactStore(tmp_path)
    project_id = uuid4()
    content = b"\x00\x01source bytes"

    def register(filename, stream, kind=None):
        return register_stream(
            store, project_id=project_id, world_version=0, kind=kind, filename=filename,
            stream=BytesIO(stream), synthetic=False,
        )

    archive = register("untitled.dwg", content)
    assert archive.kind == "SOURCE"
    assert archive.mime_type == "application/octet-stream"
    assert store.verified_path(archive.sha256, archive.size_bytes).read_bytes() == content
    assert register("mislabeled.ifc", content).kind == "SOURCE"
    assert register("empty.txt", b"", kind="SOURCE").size_bytes == 0
    assert register("notes.txt", b"text").kind == "DOCUMENT"
    with pytest.raises(PassageError, match="content does not match"):
        register("mislabeled.ifc", content, kind="IFC")
    with pytest.raises(PassageError, match="filename without a directory"):
        register("../unsafe.dwg", content)


def test_stream_registration_and_verification_use_bounded_reads(tmp_path):
    store = LocalArtifactStore(tmp_path)
    chunk = b"A" * (1024 * 1024)

    class LargeSource:
        remaining_chunks = 33

        def read(self, size):
            assert 0 < size <= len(chunk)
            if self.remaining_chunks == 0:
                return b""
            self.remaining_chunks -= 1
            return chunk

    digest, size = store.put_stream(LargeSource())
    assert size == 33 * len(chunk)
    path = store.verified_path(digest, size)
    with path.open("r+b") as stream:
        stream.write(b"B")
    with pytest.raises(ValueError, match="does not match"):
        store.verified_path(digest, size)
