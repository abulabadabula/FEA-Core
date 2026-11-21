import json
from types import SimpleNamespace
from uuid import uuid4

import pytest
from pydantic import ValidationError

from fea_backend.application.result_queries.pdelta import PDeltaService
from fea_backend.domain.advanced3d import PDeltaSettings
from fea_backend.domain.pdelta_index import PDeltaArtifactIndex
from fea_backend.domain.pdelta_task import PDeltaReceipt, PDeltaQuery
from fea_backend.domain.serialization import contract_hash, digest
from fea_backend.errors import BackendError
from fea_backend.postprocessing.pdelta_index import write_pdelta_artifact
from tests.contracts.test_pdelta_diagnostics import sample


@pytest.fixture
def packed(tmp_path):
    settings = PDeltaSettings(case_ids=('case:1', 'combination:1'), load_steps=100)
    results = []
    for case in settings.case_ids:
        results.append(dict(case_id=case, dependency_hash='sha256:' + 'a' * 64, settings=settings,
            history=tuple(dict(step=i // 10 + 1, iteration=i % 10 + 1, load_factor=(i // 10 + 1) / 100,
                displacement_change=0.0, residual_relative=0.0, scaled_stiffness_condition=1.0) for i in range(501)),
            channels=tuple(dict(entity_id=f'node:{i}', field='nodal_translation', component='UX', unit='m') for i in range(501)),
            values=tuple((-1.0 if case == 'case:1' else 1.0) * (i + 1) / 7 for i in range(501)),
            displacements=(1.0, -2.0, 3.0), support_reactions=(0.0, 0.0, 0.0), constraint_actions=(0.0, 0.0, 0.0)))
    receipt = PDeltaReceipt(compiled_hash='sha256:' + 'b' * 64, runtime_source_hash='sha256:' + 'c' * 64,
        settings=settings, dof_keys=(('node:1', 'UX'), ('node:1', 'UY'), ('node:1', 'UZ')), results=results, quality=dict(case_residuals=(0.0, 0.0)))
    target = tmp_path / 'receipt.json'
    index = write_pdelta_artifact(receipt, target, 67108864, lambda: None)
    return receipt, target, index


def test_index_preserves_original_canonical_bytes_and_hash(packed):
    receipt, target, index = packed
    raw = target.read_bytes()
    assert raw == json.dumps(receipt.model_dump(mode='json'), sort_keys=True, separators=(',', ':'), allow_nan=False).encode()
    assert digest(raw) == contract_hash(receipt) == index.artifact_checksum
    assert index.artifact_bytes == len(raw)
    for block in index.blocks:
        fragment = raw[block.offset:block.offset + block.length]
        assert digest(fragment) == block.checksum
        assert len(json.loads(b'[' + fragment + b']')) == block.row_count


@pytest.mark.parametrize('change', ['overlap', 'gap', 'overflow', 'duplicate_case', 'count'])
def test_index_refuses_overlaps_gaps_unbounded_ranges_and_wrong_coverage(packed, change):
    _, _, index = packed
    data = index.model_dump(mode='json')
    if change == 'overlap': data['blocks'][1]['offset'] = data['blocks'][0]['offset']
    if change == 'gap': data['blocks'][1]['first_row'] += 1
    if change == 'overflow': data['blocks'][0]['length'] = data['artifact_bytes'] + 1
    if change == 'duplicate_case': data['cases'][1]['case_id'] = data['cases'][0]['case_id']
    if change == 'count': data['cases'][0]['responses'] += 1
    with pytest.raises(ValidationError): PDeltaArtifactIndex.model_validate(data)


def reader(packed, indexed=True):
    receipt, target, index = packed
    task, _ = sample()
    task = task.model_copy(update={'settings': receipt.settings})
    reference = SimpleNamespace(artifact_id=uuid4(), checksum=index.artifact_checksum)
    status = SimpleNamespace(job=SimpleNamespace(state='succeeded'), source=task,
        output=SimpleNamespace(artifact=reference, task_hash=contract_hash(task), index=index if indexed else None, geometry=None))
    calls = []
    def read_range(identity, project, ref, *, offset, length, checksum):
        calls.append((offset, length))
        with target.open('rb') as stream:
            stream.seek(offset); data = stream.read(length)
        if digest(data) != checksum:
            raise BackendError('ARTIFACT_CORRUPT', 'Range checksum differs')
        return data
    service = PDeltaService(None, SimpleNamespace(read_history_range=read_range, reauthorize=lambda *args: None))
    service.status = lambda *args: status
    def full_receipt(*args):
        if indexed: raise AssertionError('Indexed query read the whole receipt')
        return receipt
    service.receipt = full_receipt
    return service, calls


@pytest.mark.parametrize('indexed', [True, False])
def test_cross_block_pages_equal_legacy_values_and_iterations(packed, indexed):
    receipt, _, _ = packed
    service, calls = reader(packed, indexed)
    job = uuid4()
    for case in receipt.results:
        q = PDeltaQuery(case_id=case.case_id, offset=199, limit=200)
        page = service.responses(None, None, job, q)
        assert tuple(r.value for r in page.rows) == case.values[199:399]
        assert tuple(r.channel for r in page.rows) == case.channels[199:399]
        assert page.rows[0].index == 199 and page.next_offset == 399
        assert service.iterations(None, None, job, q).rows == case.history[199:399]
        end = PDeltaQuery(case_id=case.case_id, offset=501)
        assert service.responses(None, None, job, end).rows == ()
        assert service.iterations(None, None, job, end).next_offset is None
    assert len(calls) == (12 if indexed else 0)
    for query in [PDeltaQuery(case_id='missing'), PDeltaQuery(case_id='case:1', offset=502)]:
        with pytest.raises(BackendError, match='[Ii]nvalid|[Uu]nknown'):
            service.responses(None, None, job, query)


def test_indexed_range_corruption_and_packaging_budget_refused(packed, tmp_path):
    receipt, target, index = packed
    service, _ = reader(packed)
    block = index.blocks[0]
    with target.open('r+b') as stream:
        stream.seek(block.offset); stream.write(b'!')
    with pytest.raises(BackendError) as failure:
        service.responses(None, None, uuid4(), PDeltaQuery(case_id='case:1'))
    assert failure.value.code == 'ARTIFACT_CORRUPT'
    with pytest.raises(BackendError) as failure:
        write_pdelta_artifact(receipt, tmp_path / 'short.json', 100, lambda: None)
    assert failure.value.code == 'OUTPUT_LIMIT'



def test_deformation_uses_frozen_mapping_and_refuses_archived_geometry_absence(packed):
    from fea_backend.domain.direct_history_task import DirectGeometry
    from fea_backend.domain.pdelta_task import PDeltaDeformationQuery
    service, calls = reader(packed)
    status = service.status()
    status.output.geometry = DirectGeometry(nodes=[dict(analysis_id='an:1', source_id='node:1',
        coordinates=[8.0, 9.0, 10.0], translation_indices=[0, 1, 2])], edges=[])
    page = service.deformation(None, None, uuid4(), PDeltaDeformationQuery(case_id='case:1'))
    assert page.translations == ((1.0, -2.0, 3.0),)
    assert page.geometry.nodes[0].coordinates == (8.0, 9.0, 10.0)
    assert len(calls) == 1
    status.output.geometry = None
    with pytest.raises(BackendError) as error:
        service.deformation(None, None, uuid4(), PDeltaDeformationQuery(case_id='case:1'))
    assert error.value.code == 'PDELTA_GEOMETRY_UNAVAILABLE'


def test_previous_index_without_displacement_ranges_still_validates(packed):
    data = packed[2].model_dump(mode='json')
    data['blocks'] = [b for b in data['blocks'] if b['field'] != 'displacements']
    for case in data['cases']: case.pop('dofs')
    old = PDeltaArtifactIndex.model_validate(data)
    assert all(c.dofs is None for c in old.cases)
