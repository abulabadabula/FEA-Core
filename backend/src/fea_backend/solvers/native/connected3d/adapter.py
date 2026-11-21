"""Opt-in exact spatial MPC/rigid floor and fully rigid eccentric end adapter."""

from fea_backend.domain.building_results import PIER_FIELDS, STORY_FIELDS
from fea_backend.domain.contracts import CapabilityRule, SolverCapabilities
from fea_backend.solvers.native.connected3d.version import (
    ADAPTER_VERSION as ADAPTER_VERSION,
)
from fea_backend.solvers.native.connected3d.version import (
    ENGINE as ENGINE,
)
from fea_backend.solvers.native.connected3d.version import (
    RAW_SCHEMA as RAW_SCHEMA,
)
from fea_backend.solvers.native.connected3d.version import (
    RECOVERY_VERSION as RECOVERY_VERSION,
)
from fea_backend.solvers.native.shell.adapter import NativeShellAdapter


class NativeConnected3DAdapter(NativeShellAdapter):
    allows_connections = True
    raw_schema = RAW_SCHEMA
    adapter_identity = ADAPTER_VERSION
    recovery_identity = RECOVERY_VERSION

    def capabilities(self) -> SolverCapabilities:
        base = super().capabilities()
        common = (
            "nodal_translation",
            "nodal_rotation",
            "support_force",
            "support_moment",
            "constraint_force",
            "constraint_moment",
            "member_force",
            "member_displacement",
        )
        constraints = (
            "global_fixed",
            "prescribed_displacement",
            "local_end_release:RX",
            "local_end_release:RY",
            "local_end_release:RZ",
            "mpc:Equal",
            "mpc:Body",
            "mpc:Diaphragm",
            "mpc:rigid_end_geometry",
        )
        loads = base.verified_rules[0].loads
        rules = []
        for name, elements, required, outputs in (
            ("frame", ("frame3d:euler_bernoulli",), ("frame3d:euler_bernoulli",), common),
            (
                "membrane",
                ("frame3d:euler_bernoulli", "surface:Membrane"),
                ("surface:Membrane",),
                common + ("shell_membrane_force", "shell_surface_stress"),
            ),
            (
                "plate",
                ("frame3d:euler_bernoulli", "surface:Plate-Thin"),
                ("surface:Plate-Thin",),
                common + ("shell_bending_moment", "shell_shear_force", "shell_surface_stress"),
            ),
            (
                "mixed",
                (
                    "frame3d:euler_bernoulli",
                    "surface:Membrane",
                    "surface:Plate-Thin",
                    "surface:Shell-Thin",
                    "surface:Shell-Thick",
                ),
                ("surface:Shell-Thin", "surface:Shell-Thick"),
                common
                + (
                    "shell_membrane_force",
                    "shell_bending_moment",
                    "shell_shear_force",
                    "shell_surface_stress",
                ),
            ),
        ):
            rules.append(
                CapabilityRule(
                    shell_policies=("reject", "planar_surface_cartesian"),
                    constraint_policies=("spatial_rigid_3d",),
                    rule_id=f"spatial-effective-{name}/2",
                    dimension=3,
                    formulation=f"exact-spatial-effective-{name}-eb-timoshenko",
                    analysis="linear_static",
                    analyses=("linear_static", "linear_add"),
                    elements=elements + ("frame3d:timoshenko",),
                    requires_any_elements=required
                    + (("frame3d:timoshenko",) if name == "frame" else ()),
                    materials=("isotropic_elastic", "element_stiffness_modifiers"),
                    constraints=constraints,
                    loads=loads,
                    outputs=outputs,
                )
            )
        for rule in tuple(rules):
            for tags, extra in (
                (("building_aggregation",), STORY_FIELDS),
                (("building_aggregation", "pier_aggregation"), STORY_FIELDS + PIER_FIELDS),
            ):
                rules.append(
                    rule.model_copy(
                        update=dict(
                            rule_id=rule.rule_id + ("-building" if len(tags) == 1 else "-piers"),
                            materials=rule.materials + tags,
                            requires_materials=tags,
                            outputs=rule.outputs + extra,
                        )
                    )
                )
        return base.model_copy(
            update=dict(
                engine=ENGINE,
                adapter_version=ADAPTER_VERSION,
                recovery_version=RECOVERY_VERSION,
                raw_schema_version=RAW_SCHEMA,
                verified_rules=tuple(rules),
            )
        )
