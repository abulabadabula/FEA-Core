"""Stream canonical receipt bytes unchanged and record independently hashed row fragments."""

import hashlib
import json
from collections.abc import Callable
from pathlib import Path

from fea_backend.domain.pdelta_index import PDeltaArtifactIndex, PDeltaBlockRange, PDeltaCaseIndex
from fea_backend.domain.pdelta_task import PDeltaReceipt
from fea_backend.domain.serialization import digest
from fea_backend.errors import BackendError


def encode(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def write_pdelta_artifact(receipt: PDeltaReceipt, target: Path, maximum: int,
                          check: Callable[[], None]) -> PDeltaArtifactIndex:
    data = receipt.model_dump(mode='json')
    blocks, total, checksum = [], 0, hashlib.sha256()
    with target.open('xb') as stream:
        def write(value: bytes) -> None:
            nonlocal total
            check()
            if total + len(value) > maximum:
                raise BackendError('OUTPUT_LIMIT', 'P-Delta receipt exceeds artifact budget')
            stream.write(value)
            checksum.update(value)
            total += len(value)

        def walk(value: object, path: tuple = ()) -> None:
            if (len(path) == 3 and path[0] == 'results'
                    and path[2] in {'channels', 'values', 'history', 'displacements'}):
                write(b'[')
                for start in range(0, len(value), 200):
                    if len(blocks) >= 4096:
                        raise BackendError('OUTPUT_LIMIT', 'P-Delta index block budget exceeded')
                    if start:
                        write(b',')
                    fragment = encode(value[start:start + 200])[1:-1]
                    if len(fragment) > 2097152:
                        raise BackendError('OUTPUT_LIMIT', 'P-Delta row block exceeds range budget')
                    blocks.append(PDeltaBlockRange(case_id=data['results'][path[1]]['case_id'],
                        field=path[2], first_row=start, row_count=len(value[start:start + 200]),
                        offset=total, length=len(fragment), checksum=digest(fragment)))
                    write(fragment)
                write(b']')
            elif isinstance(value, dict):
                write(b'{')
                for i, key in enumerate(sorted(value)):
                    if i:
                        write(b',')
                    write(encode(key) + b':')
                    walk(value[key], (*path, key))
                write(b'}')
            elif path == ('results',):
                write(b'[')
                for i, item in enumerate(value):
                    if i:
                        write(b',')
                    walk(item, (*path, i))
                write(b']')
            else:
                write(encode(value))

        walk(data)
    return PDeltaArtifactIndex(cases=tuple(PDeltaCaseIndex(case_id=r.case_id,
        responses=len(r.values), iterations=len(r.history), dofs=len(r.displacements)) for r in receipt.results), blocks=tuple(blocks),
        artifact_bytes=total, artifact_checksum='sha256:' + checksum.hexdigest())
