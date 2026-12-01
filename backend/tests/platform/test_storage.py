from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256

import pytest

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
