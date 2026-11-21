"""JSONB may expand exponents, but must never hide a changed metadata value."""
import pytest
from fea_backend.domain.serialization import json_numeric_equivalent


@pytest.mark.parametrize('left,right',[
    (b'{"metadata":{"yield":1e30}}',b'{"metadata":{"yield":1000000000000000000000000000000}}'),
    (b'[1e-30,-0.0,1.0]',b'[0.000000000000000000000000000001,0,1]'),
    (b'{"b":true,"a":[1,2]}',b'{"a":[1.0,2.0],"b":true}'),
])
def test_jsonb_numeric_spelling_is_equal_without_rounding(left,right):
    assert json_numeric_equivalent(left,right)


@pytest.mark.parametrize('left,right',[
    (b'1e30',b'1000000000000000000000000000001'),
    (b'1e-30',b'1.000000000000000000000000000001e-30'),
    (b'true',b'1'),(b'false',b'0'),(b'"1"',b'1'),
    (b'[1,2]',b'[2,1]'),(b'{"a":1}',b'{"a":1,"b":2}'),
])
def test_jsonb_tampering_remains_distinct(left,right):
    assert not json_numeric_equivalent(left,right)
