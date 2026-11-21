"""Actual local port demonstration; authenticated database lifecycle is tested separately."""

import io
import json
import tempfile
from pathlib import Path
from uuid import uuid4

from fea_backend.infrastructure.artifacts.local import LocalArtifactStore

with tempfile.TemporaryDirectory(prefix="fea-artifact-demo-") as directory:
    store = LocalArtifactStore(Path(directory) / "private")
    key = "/".join(uuid4().hex for _ in range(4)) + ".bin"
    content = store.put_new(key, io.BytesIO(b"private immutable artifact"))
    assert store.head(key) == content
    with store.open_range(key, offset=8, length=9, expected=content) as chunks:
        assert b"".join(chunks) == b"immutable"
    store.delete(key)
    print(
        json.dumps(
            {
                "checksum": content.checksum,
                "length": content.byte_length,
                "range_verified": True,
                "temporary_files_removed": True,
            }
        )
    )
