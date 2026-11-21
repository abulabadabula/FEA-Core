"""Bounded source-node incidence and explicit MPC semantics; no stiffness assembly."""

import itertools
import json
import math
from collections import defaultdict
from pathlib import Path

from fea_backend.domain.connections import (
    CoincidentConnectionPair,
    ConnectionAttachment,
    ConnectionCapabilities,
    ConnectionCheckRequest,
    ConnectionCheckResult,
    ConnectionProfile,
    DeclaredMPCConnection,
    SharedNodeConnection,
)
from fea_backend.domain.models import CanonicalModel, Dof, Frame2D, Frame3D, Surface, Truss2D
from fea_backend.domain.serialization import canonical_bytes, content_hash, digest
from fea_backend.errors import BackendError
from fea_backend.preprocessing.validation import DOFS, ModelValidator

U2: tuple[Dof, ...] = ("UX", "UY")
F2: tuple[Dof, ...] = ("UX", "UY", "RZ")


def implementation_hash() -> str:
    root = Path(__file__).resolve().parents[1]
    names = (
        "preprocessing/connections.py",
        "domain/connections.py",
        "preprocessing/validation.py",
        "domain/validation.py",
        "domain/models.py",
        "domain/compilation.py",
        "solvers/native/adapter.py",
        "solvers/native/plane_adapter.py",
        "solvers/native/equal_adapter.py",
        "solvers/native/diaphragm_adapter.py",
        "solvers/native/body_adapter.py",
        "solvers/native/frame3d/adapter.py",
    )
    return digest(b"".join(n.encode() + b"\0" + (root / n).read_bytes() + b"\0" for n in names))


def connection_capabilities() -> ConnectionCapabilities:
    rows = [
        (
            "frame-frame-2d/1",
            2,
            ("frame2d",),
            F2,
            "shared_global_rotation_subject_to_local_end_releases",
            ("native-planar-linear/1",),
            None,
        ),
        (
            "truss-truss-2d/1",
            2,
            ("truss2d",),
            U2,
            "no_rotational_dofs",
            ("native-planar-linear/1",),
            None,
        ),
        (
            "frame-truss-2d/1",
            2,
            ("frame2d", "truss2d"),
            U2,
            "frame_rotation_is_independent_of_truss",
            ("native-planar-linear/1",),
            None,
        ),
        (
            "plane-plane-2d/1",
            2,
            ("plane",),
            U2,
            "no_rotational_dofs",
            ("native-pure-plane-linear/1",),
            None,
        ),
        (
            "members-plane-2d/1",
            2,
            ("frame2d", "truss2d", "plane"),
            U2,
            "plane_has_no_direct_nodal_moment_transfer",
            ("native-mixed-plane-linear/1",),
            None,
        ),
        (
            "frame-frame-3d/1",
            3,
            ("frame3d",),
            DOFS,
            "shared_global_rotations_subject_to_local_end_releases",
            ("native-spatial-eb-linear/1",),
            None,
        ),
        (
            "equal-2d/1",
            2,
            ("frame2d", "truss2d"),
            None,
            "only_explicitly_declared_equal_dofs",
            ("native-equal-frame-truss-static/1",),
            "equal_2d",
        ),
        (
            "diaphragm-2d/1",
            2,
            ("frame2d", "truss2d"),
            U2,
            "geometric_reference_rz_slave_rotations_independent",
            ("native-xy-diaphragm-frame-truss-static/1",),
            "diaphragm_xy_2d",
        ),
        (
            "body-2d/1",
            2,
            ("frame2d",),
            F2,
            "geometric_rigid_motion_slave_rz_equals_reference",
            ("native-body-frame-truss-static/1",),
            "body_rigid_2d",
        ),
        (
            "mpc-3d-unverified/1",
            3,
            ("frame3d",),
            None,
            "spatial_mpc_production_not_verified",
            (),
            None,
        ),
        (
            "frame-surface-3d-unverified/1",
            3,
            ("frame3d", "surface3d"),
            None,
            "surface_dofs_and_moment_transfer_not_verified",
            (),
            None,
        ),
        (
            "frame-solid-3d-unverified/1",
            3,
            ("frame3d", "solid"),
            None,
            "solid_formulation_and_connection_not_implemented",
            (),
            None,
        ),
        ("unverified-2d/1", 2, (), None, "connection_not_verified", (), None),
        ("unverified-3d/1", 3, (), None, "connection_not_verified", (), None),
    ]
    return ConnectionCapabilities(
        implementation_hash=implementation_hash(),
        profiles=tuple(
            ConnectionProfile(
                profile_id=i,
                dimension=d,
                families=f,
                shared_dofs=s,
                rotation_relation=r,
                candidate_rule_ids=rules,
                production_compiler_policy=p,
            )
            for i, d, f, s, r, rules, p in rows
        ),
    )


def inspect_connections(request: ConnectionCheckRequest) -> ConnectionCheckResult:
    request = ConnectionCheckRequest.model_validate_json(request.model_dump_json())
    model = CanonicalModel.model_validate(json.loads(canonical_bytes(request.model))["model"])
    settings = request.settings
    work = 0
    items = 0

    def spend(n: int = 1) -> None:
        nonlocal work
        work += n
        if work > settings.maximum_work:
            raise BackendError(
                "CONNECTION_RESOURCE_LIMIT", "Connection inspection work budget exceeded"
            )

    def item() -> None:
        nonlocal items
        items += 1
        if items > settings.maximum_items:
            raise BackendError(
                "CONNECTION_RESOURCE_LIMIT", "Complete connection report exceeds item budget"
            )

    spend(
        len(model.nodes)
        + len(model.elements)
        + len(model.supports)
        + len(model.loads)
        + sum(len(e.node_ids) for e in model.elements)
        + sum(1 + len(c.node_ids) for c in model.constraints)
    )
    validation = ModelValidator().report(model, settings.compiler)
    catalog = connection_capabilities()
    revision = content_hash(model)
    settings_hash = digest(
        json.dumps(
            settings.model_dump(mode="json"), sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode()
    )
    unsafe = any(
        i.severity == "error"
        and (i.stage == "reference" or i.code in {"COORDINATE_RANGE", "MODEL_LIMIT_EXCEEDED"})
        for i in validation.issues
    )
    connections: list[SharedNodeConnection] = []
    pairs: list[CoincidentConnectionPair] = []
    mpcs: list[DeclaredMPCConnection] = []
    if not unsafe:
        incident: dict[str, list[ConnectionAttachment]] = {n.id: [] for n in model.nodes}
        constraints: dict[str, set[str]] = defaultdict(set)
        fixed: dict[str, set[Dof]] = defaultdict(set)
        for c in model.constraints:
            for n in c.node_ids:
                constraints[n].add(c.id)
        for support in model.supports:
            fixed[support.node_id].update(support.fixed_dofs)
        for e in sorted(model.elements, key=lambda e: e.id):
            dofs: tuple[Dof, ...] | None = None
            family: str = "surface3d" if isinstance(e, Surface) else e.kind
            if isinstance(e, Truss2D) and model.dimension == 2:
                dofs = U2
            elif isinstance(e, Frame2D) and model.dimension == 2:
                dofs = F2
            elif isinstance(e, Frame3D) and model.dimension == 3:
                dofs = DOFS
            elif (
                isinstance(e, Surface)
                and model.dimension == 2
                and e.formulation in {"plane-stress", "plane-strain"}
            ):
                family = "plane"
                dofs = U2
            for j, n in enumerate(e.node_ids):
                releases: tuple[Dof, ...] = ()
                if isinstance(e, (Frame2D, Frame3D)):
                    releases = e.releases_i if j == 0 else e.releases_j
                incident[n].append(
                    ConnectionAttachment(
                        element_id=e.id,
                        element_kind=e.kind,
                        formulation=e.formulation,
                        family=family,
                        active_dofs=dofs,
                        released_local_dofs=releases,
                    )
                )
        for n in sorted(incident):
            attached = incident[n]
            if len(attached) < 2:
                continue
            item()
            families = {a.family for a in attached}
            known = {d for a in attached for d in (a.active_dofs or ())}
            resolved = all(a.active_dofs is not None for a in attached)
            shared = set(DOFS)
            for a in attached:
                shared.intersection_update(a.active_dofs or ())
            profile = f"unverified-{model.dimension}d/1"
            if families == {"frame2d"} and model.dimension == 2:
                profile = "frame-frame-2d/1"
            elif families == {"truss2d"} and model.dimension == 2:
                profile = "truss-truss-2d/1"
            elif families == {"frame2d", "truss2d"} and model.dimension == 2:
                profile = "frame-truss-2d/1"
            elif families == {"plane"} and model.dimension == 2:
                profile = "plane-plane-2d/1"
            elif (
                "plane" in families
                and families <= {"frame2d", "truss2d", "plane"}
                and model.dimension == 2
            ):
                profile = "members-plane-2d/1"
            elif families == {"frame3d"} and model.dimension == 3:
                profile = "frame-frame-3d/1"
            elif "surface3d" in families and model.dimension == 3:
                profile = "frame-surface-3d-unverified/1"
            connections.append(
                SharedNodeConnection(
                    node_id=n,
                    profile_id=profile,
                    attachments=tuple(attached),
                    active_dofs=tuple(d for d in DOFS if d in known) if resolved else None,
                    known_active_dofs=tuple(d for d in DOFS if d in known),
                    shared_dofs=tuple(d for d in DOFS if d in shared) if resolved else None,
                    declared_fixed_dofs=tuple(d for d in DOFS if d in fixed[n]),
                    constraint_ids=tuple(sorted(constraints[n])),
                )
            )
        cells: dict[tuple[int, ...], list[str]] = defaultdict(list)
        nodes = {n.id: n for n in model.nodes}
        tol = settings.compiler.length_tolerance
        neighbours = tuple(itertools.product((-1, 0, 1), repeat=3))
        for node in sorted(model.nodes, key=lambda n: n.id):
            cell = tuple(math.floor(v / tol) for v in node.coordinates)
            for delta in neighbours:
                key = tuple(a + b for a, b in zip(cell, delta, strict=True))
                for other in cells.get(key, ()):
                    spend()
                    distance = math.dist(node.coordinates, nodes[other].coordinates)
                    if distance <= tol:
                        item()
                        pairs.append(
                            CoincidentConnectionPair(
                                node_ids=(other, node.id),
                                distance=distance,
                                common_element_ids=tuple(
                                    sorted(
                                        {a.element_id for a in incident[other]}
                                        & {a.element_id for a in incident[node.id]}
                                    )
                                ),
                                declared_constraint_ids=tuple(
                                    sorted(constraints[other] & constraints[node.id])
                                ),
                            )
                        )
            cells[cell].append(node.id)
        for c in sorted(model.constraints, key=lambda c: c.id):
            item()
            reference = None
            reference_dofs: tuple[Dof, ...] | None = None
            if c.body is not None:
                reference = c.body.reference_node_id
                reference_dofs = F2 if model.dimension == 2 else DOFS
            elif c.diaphragm is not None:
                reference = c.diaphragm.reference_node_id
                reference_dofs = F2
            profile = (
                {"Equal": "equal-2d/1", "Diaphragm": "diaphragm-2d/1", "Body": "body-2d/1"}[c.kind]
                if model.dimension == 2
                else "mpc-3d-unverified/1"
            )
            mpcs.append(
                DeclaredMPCConnection(
                    constraint_id=c.id,
                    kind=c.kind,
                    profile_id=profile,
                    node_ids=tuple(sorted(c.node_ids)),
                    declared_dofs=c.dofs,
                    reference_node_id=reference,
                    required_reference_dofs=reference_dofs,
                    active_reference_dofs=(
                        tuple(
                            d
                            for d in DOFS
                            if any(d in (a.active_dofs or ()) for a in incident[reference])
                        )
                        if reference in incident
                        and incident[reference]
                        and all(a.active_dofs is not None for a in incident[reference])
                        else None
                    ),
                    source_policy=settings.compiler.constraint_policy,
                )
            )
    result = ConnectionCheckResult(
        revision_id=request.revision_id,
        revision_hash=revision,
        source_dimension=model.dimension,
        node_count=len(model.nodes),
        element_count=len(model.elements),
        settings_hash=settings_hash,
        report_hash="sha256:" + "0" * 64,
        catalog=catalog,
        validation=validation,
        complete=not unsafe,
        coincidence_checked=not unsafe,
        work_used=work,
        node_connections=tuple(connections),
        coincident_pairs=tuple(sorted(pairs, key=lambda p: p.node_ids)),
        mpc_connections=tuple(mpcs),
    )
    fingerprint = digest(
        json.dumps(
            result.model_dump(mode="json", exclude={"report_hash"}),
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
            ensure_ascii=False,
        ).encode()
    )
    return result.model_copy(update={"report_hash": fingerprint})
