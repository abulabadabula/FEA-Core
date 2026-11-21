"""Portable Equal MPC compilation and offline results; no engine or database objects."""

from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from fea_backend.domain.models import Contract, Dof, Identifier, Scalar


class EqualEquation(Contract):
    constraint_id: Identifier
    dof: Dof
    primary_index: Annotated[int, Field(ge=0)]
    secondary_index: Annotated[int, Field(ge=0)]
    sign_convention: Literal["u_secondary_minus_u_primary_equals_zero"] = (
        "u_secondary_minus_u_primary_equals_zero"
    )


class EqualReduction(Contract):
    version: Literal["equal-reduction/1"] = "equal-reduction/1"
    application: Literal["offline_native_transform_once", "native_transform_once"] = (
        "offline_native_transform_once"
    )
    column_map: Annotated[tuple[int | None, ...], Field(min_length=1, max_length=50_000)]
    offsets: tuple[Scalar, ...]
    representatives: tuple[int, ...]
    equations: Annotated[tuple[EqualEquation, ...], Field(min_length=1, max_length=50_000)]

    @model_validator(mode="after")
    def consistent(self) -> Self:
        n, q = len(self.column_map), len(self.representatives)
        if (
            len(self.offsets) != n
            or len(set(self.representatives)) != q
            or any(not 0 <= i < n for i in self.representatives)
            or any(c is not None and not 0 <= c < q for c in self.column_map)
            or {c for c in self.column_map if c is not None} != set(range(q))
            or any(
                self.column_map[i] != j or self.offsets[i] != 0
                for j, i in enumerate(self.representatives)
            )
            or any(
                c is not None and v != 0 for c, v in zip(self.column_map, self.offsets, strict=True)
            )
        ):
            raise ValueError("Invalid Equal affine column/offset mapping")
        pairs = set()
        parent = list(range(n))

        def root(i: int) -> int:
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        for e in self.equations:
            a, b = e.primary_index, e.secondary_index
            if not 0 <= a < n or not 0 <= b < n or a == b:
                raise ValueError("Invalid Equal equation indices")
            pair = min(a, b), max(a, b)
            if pair in pairs or root(a) == root(b):
                raise ValueError("Equal equation graph must be an independent forest")
            pairs.add(pair)
            parent[root(b)] = root(a)
            if self.column_map[a] != self.column_map[b] or self.offsets[a] != self.offsets[b]:
                raise ValueError("Equal equation differs from affine mapping")
        columns: dict[int, int] = {}
        for i, c in enumerate(self.column_map):
            if c is not None:
                component = root(i)
                if c in columns and columns[c] != component:
                    raise ValueError("Unconnected DOFs cannot share an affine column")
                columns[c] = component
        return self


class EqualCapabilities(Contract):
    version: Literal["offline-equal-2d/1"] = "offline-equal-2d/1"
    dimension: Literal[2] = 2
    elements: tuple[Literal["frame2d", "truss2d"], ...] = ("frame2d", "truss2d")
    dofs: tuple[Literal["UX", "UY", "RZ"], ...] = ("UX", "UY", "RZ")
    constraints: tuple[Literal["Equal"], ...] = ("Equal",)
    nonzero_supported_displacements: Literal[True] = True
    mass_congruence_interface: Literal[True] = True
    production_enabled: Literal[False] = False
    pynite_enabled: Literal[False] = False
    diaphragm_enabled: Literal[False] = False
    body_enabled: Literal[False] = False
    publication_ready: Literal[False] = False
    maximum_dofs: Literal[50000] = 50000
    maximum_member_samples: Literal[100000] = 100000
    maximum_quality_work: Literal[1000000] = 1000000
    maximum_raw_bytes: Literal[67108864] = 67108864


# Solve request/results are declared in equal_results.py to keep compiler imports acyclic.
