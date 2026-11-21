"""Bounded indexed JSON packaging inside the monitored numerical child."""

import hashlib
import os

from fea_backend.domain.direct_history_task import (
    DirectIndex, DirectMetadata, DirectSummary, DirectStoredBlock, DirectBlockRange, DirectGeometry, DirectGeometryNode,
)
from fea_backend.domain.history_index import HistoryRange
from fea_backend.domain.serialization import contract_hash, digest
from fea_backend.errors import BackendError
from fea_backend.postprocessing.history_index import encode


def write_direct_artifact(source, receipt, target, maximum, check, model) -> DirectSummary:
    if (source.definition.settings != receipt.raw.settings or source.revision_id != receipt.revision_id
            or source.compiled_hash != receipt.compiled_hash or source.runtime_source_hash != receipt.runtime_source_hash
            or model.compiled_hash != source.compiled_hash or model.revision_id != source.revision_id):
        raise BackendError("DIRECT_OUTPUT_INVALID", "Direct receipt differs from frozen source")
    geometry = DirectGeometry(nodes=tuple(DirectGeometryNode(analysis_id=node.analysis_id,
        source_id=node.source_id, coordinates=node.coordinates,
        translation_indices=tuple(next(i for i in node.dof_indices if model.dof_map.entries[i].dof == dof)
                                  for dof in ("UX", "UY", "UZ"))) for node in model.nodes),
        edges=tuple((element.node_indices[0], element.node_indices[-1]) for element in model.elements))
    metadata = DirectMetadata(source=source, receipt_hash=contract_hash(receipt), geometry=geometry,
        dependency_hash=receipt.raw.dependency_hash, quality=receipt.quality, dof_keys=receipt.dof_keys,
        sample_count=len(receipt.raw.samples), step_iterations=receipt.raw.step_iterations,
        displacement_extrema=receipt.raw.displacement_extrema, internal_step_extrema=receipt.raw.internal_step_extrema)
    encoded = encode(metadata.model_dump(mode="json"))
    if len(encoded) > 2097152:
        raise BackendError("OUTPUT_LIMIT", "Direct metadata exceeds2MiB")
    blocks, total = [], 0
    checksum = hashlib.sha256()
    with target.open("xb") as stream:
        def write(data):
            nonlocal total
            check()
            if total + len(data) > maximum:
                raise BackendError("OUTPUT_LIMIT", "Direct artifact exceeds private output budget")
            stream.write(data); checksum.update(data); total += len(data)
        write(b'{"metadata":')
        reference = HistoryRange(offset=total, length=len(encoded), checksum=digest(encoded))
        write(encoded); write(b',"blocks":[')
        offset = 0
        while offset < len(receipt.raw.samples):
            count = min(16, len(receipt.raw.samples) - offset)
            while True:
                check()
                block = DirectStoredBlock(sample_offset=offset, samples=receipt.raw.samples[offset:offset + count])
                encoded = encode(block.model_dump(mode="json"))
                if len(encoded) <= 2097152:
                    break
                if count == 1:
                    raise BackendError("OUTPUT_LIMIT", "One direct sample exceeds2MiB")
                count = max(1, count // 2)
            if len(blocks) >= 4096:
                raise BackendError("OUTPUT_LIMIT", "Direct block count exceeds4096")
            if blocks:
                write(b',')
            blocks.append(DirectBlockRange(offset=total, length=len(encoded), checksum=digest(encoded),
                sample_offset=offset, sample_count=count))
            write(encoded); offset += count
        write(b']}'); stream.flush(); os.fsync(stream.fileno())
    index = DirectIndex(metadata=reference, blocks=tuple(blocks), artifact_bytes=total,
                        artifact_checksum="sha256:" + checksum.hexdigest())
    return DirectSummary(source=source, receipt_hash=metadata.receipt_hash,
        dependency_hash=metadata.dependency_hash, quality=metadata.quality, index=index,
        sample_count=metadata.sample_count, dof_count=len(metadata.dof_keys))
