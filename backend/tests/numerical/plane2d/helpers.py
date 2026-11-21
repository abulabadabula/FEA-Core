from uuid import UUID

from fea_backend.domain.plane import PlaneSolveRequest


def mesh(topology="q4", n=1, mode="plane-stress", E=200e9, nu=0.3, thickness=0.1):
    def node(i, j):
        return f"n:{i}:{j}"

    elements = []
    tractions = []
    for j in range(n):
        for i in range(n):
            bl, br, tr, tl = node(i, j), node(i + 1, j), node(i + 1, j + 1), node(i, j + 1)
            cells = ((bl, br, tr, tl),) if topology == "q4" else ((bl, br, tr), (bl, tr, tl))
            for k, ids in enumerate(cells):
                eid = f"e:{i}:{j}:{k}"
                elements.append(
                    dict(id=eid, kind="surface", formulation=mode, node_ids=ids, section_id="s")
                )
                if i == n - 1 and k == 0:
                    tractions.append(
                        dict(
                            id=f"t:{j}",
                            element_id=eid,
                            pattern_id="p",
                            edge=1,
                            traction=[1200.0, 0.0],
                        )
                    )
    return dict(
        revision_id=str(UUID(int=20)),
        model=dict(
            dimension=2,
            coordinate_system=dict(plane="XY", up_axis="Y"),
            nodes=[
                dict(id=node(i, j), coordinates=[i / n, j / n, 0.0])
                for j in range(n + 1)
                for i in range(n + 1)
            ],
            materials=[dict(id="m", E=E, nu=nu, mass_density=1000.0)],
            sections=[
                dict(id="s", kind="surface", material_id="m", thickness=thickness, behavior=mode)
            ],
            elements=elements,
            supports=[
                dict(node_id=node(0, j), fixed_dofs=["UX", "UY"] if j == 0 else ["UX"])
                for j in range(n + 1)
            ],
            load_patterns=[dict(id="p", name="Applied", self_weight_multiplier=0.0)],
            loads=[],
            load_cases=[
                dict(id="c", kind="linear_static", patterns=[dict(pattern_id="p", factor=1.0)])
            ],
        ),
        edge_tractions=tractions,
    )


def request(**kwargs):
    return PlaneSolveRequest.model_validate(mesh(**kwargs))
