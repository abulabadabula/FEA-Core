from uuid import uuid4

import pytest
from pydantic import ValidationError

from fea_backend.domain.pdelta_members import COMPONENTS, PDeltaMemberGeometry
from fea_backend.domain.pdelta_task import PDeltaMemberPage


def member():
    return dict(analysis_id='an:frame:1', source_id='frame:1', node_indices=[0, 1],
        local_axes=[[0.0, 1.0, 0.0], [-1.0, 0.0, 0.0], [0.0, 0.0, 1.0]], response_start=198)


def page():
    m = member()
    return dict(job_id=uuid4(), revision_id=uuid4(), compiled_hash='sha256:'+'a'*64,
        artifact_checksum='sha256:'+'b'*64, case_id='case:1', member=m,
        rows=[dict(index=198+i, value=float(i), channel=dict(entity_id=m['source_id'],
            analysis_entity_id=m['analysis_id'], field='member_generalized_end_action',
            component=c, unit='N' if i % 6 < 3 else 'N*m')) for i,c in enumerate(COMPONENTS)])


def test_member_rows_round_trip_preserves_local_signs_and_compiled_mapping():
    value = PDeltaMemberPage.model_validate(page())
    assert PDeltaMemberPage.model_validate_json(value.model_dump_json()) == value
    assert value.member.response_start == 198 and value.rows[-1].index == 209


@pytest.mark.parametrize('change', ['source', 'analysis', 'component', 'units', 'offset', 'missing', 'nonfinite'])
def test_member_channel_binding_refuses_wrong_rows(change):
    value = page()
    row = value['rows'][0]
    if change == 'source': row['channel']['entity_id'] = 'frame:other'
    if change == 'analysis': row['channel']['analysis_entity_id'] = 'an:other'
    if change == 'component': row['channel']['component'] = 'J:FX'
    if change == 'units': row['channel']['unit'] = 'kN'
    if change == 'offset': row['index'] += 1
    if change == 'missing': value['rows'].pop()
    if change == 'nonfinite': row['value'] = float('nan')
    with pytest.raises(ValidationError): PDeltaMemberPage.model_validate(value)


@pytest.mark.parametrize('change', ['left_handed', 'nonunit', 'parallel', 'same_node'])
def test_member_geometry_refuses_invalid_local_axes(change):
    value = member()
    if change == 'left_handed': value['local_axes'][2][2] = -1.0
    if change == 'nonunit': value['local_axes'][0][1] = 2.0
    if change == 'parallel': value['local_axes'][1] = value['local_axes'][0]
    if change == 'same_node': value['node_indices'] = [0, 0]
    with pytest.raises(ValidationError): PDeltaMemberGeometry.model_validate(value)
