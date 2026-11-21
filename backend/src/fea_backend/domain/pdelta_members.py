"""Frozen compiled member mapping for exact generalized end-action views."""

from typing import Annotated, Self

from pydantic import Field, model_validator

from fea_backend.domain.models import Contract, Identifier, Scalar

COMPONENTS = tuple(f'{end}:{component}' for end in ('I', 'J') for component in ('FX', 'FY', 'FZ', 'MX', 'MY', 'MZ'))


class PDeltaMemberGeometry(Contract):
    analysis_id: Identifier
    source_id: Identifier
    node_indices: tuple[Annotated[int, Field(strict=True, ge=0, le=5999)], Annotated[int, Field(strict=True, ge=0, le=5999)]]
    local_axes: tuple[tuple[Scalar, Scalar, Scalar], tuple[Scalar, Scalar, Scalar], tuple[Scalar, Scalar, Scalar]]
    response_start: Annotated[int, Field(strict=True, ge=0, le=1999988)]

    @model_validator(mode='after')
    def axes(self) -> Self:
        import math
        a = self.local_axes
        dot = lambda x, y: sum(u * v for u, v in zip(x, y))
        cross = (a[0][1]*a[1][2]-a[0][2]*a[1][1], a[0][2]*a[1][0]-a[0][0]*a[1][2], a[0][0]*a[1][1]-a[0][1]*a[1][0])
        if (self.node_indices[0] == self.node_indices[1]
                or any(not math.isclose(dot(v, v), 1, abs_tol=1e-8) for v in a)
                or any(abs(dot(a[i], a[j])) > 1e-8 for i, j in ((0, 1), (0, 2), (1, 2)))
                or any(abs(x-y) > 1e-8 for x, y in zip(cross, a[2]))):
            raise ValueError('PDELTA_MEMBER_GEOMETRY_INVALID')
        return self
