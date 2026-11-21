"""Explicit TEST ONLY adapter. No numerical engine or result certification is implemented."""

from dataclasses import replace

from fea_backend.domain.contracts import CapabilityRule, SolverCapabilities
from fea_backend.domain.models import Issue
from fea_backend.domain.planning import VerificationReceipt
from fea_backend.domain.serialization import digest
from fea_backend.solvers.registry import Registration, SolverRegistry, capabilities_hash


class TestOnlyAdapter:
    __test__ = False

    def __init__(self, engine="fixture-a", engine_version="1", rules=None):
        self.alive = True
        self.caps = SolverCapabilities(
            engine=engine,
            engine_version=engine_version,
            adapter_version="fixture-adapter/1",
            verified_rules=rules if rules is not None else (frame_rule(),),
        )

    def initialize(self):
        if not self.alive:
            raise RuntimeError("TEST ONLY unavailable")

    def capabilities(self):
        return self.caps

    def validate(self, model, options):
        return tuple(
            Issue(
                code="OPTION_UNSUPPORTED",
                message="TEST ONLY unsupported option",
                stage="capability",
            )
            for option in options
            if option.name != "pivot_tolerance"
            or not isinstance(option.value, float)
            or not 0 < option.value < 1
        )

    def prepare(self, *args):
        raise AssertionError("Planner must not prepare a solver")

    def solve(self, *args):
        raise AssertionError("TEST ONLY adapter cannot solve")

    def normalize_results(self, *args):
        raise AssertionError("TEST ONLY adapter cannot certify results")


def frame_rule(**updates):
    data = dict(
        dimension=2,
        formulation="euler_bernoulli",
        analysis="linear_static",
        rule_id="fixture-frame",
        elements=("frame2d:euler_bernoulli",),
        materials=("isotropic_elastic",),
        analyses=("linear_static", "linear_add", "envelope"),
        constraints=("global_fixed", "prescribed_displacement"),
        loads=("nodal:global", "uniform_frame:global", "uniform_frame:local", "self_weight"),
        outputs=("nodal_translation", "support_force"),
    )
    return CapabilityRule(**(data | updates))


def receipt(adapter):
    return VerificationReceipt(
        capabilities_hash=capabilities_hash(adapter.capabilities()),
        rule_ids=tuple(r.rule_id for r in adapter.capabilities().verified_rules),
        suite_version="TEST-ONLY-contract/1",
        evidence_hash=digest(b"TEST ONLY no numerical evidence"),
    )


def registration(adapter=None, **updates):
    adapter = adapter or TestOnlyAdapter()
    result = Registration(
        engine=adapter.caps.engine,
        engine_version=adapter.caps.engine_version,
        adapter_version=adapter.caps.adapter_version,
        postprocessor_version="TEST-ONLY-post/1",
        factory=lambda: adapter,
        verify=receipt,
        test_only=True,
    )
    return replace(result, **updates)


def test_registry(*adapters):
    return SolverRegistry(
        tuple(registration(a) for a in (adapters or (TestOnlyAdapter(),))),
        allowed_engines=tuple(a.caps.engine for a in adapters) or ("fixture-a",),
        test_mode=True,
    )


test_registry.__test__ = False


def plan_input(**analysis_updates):
    from fea_backend.domain.contracts import PlanInput

    return PlanInput.model_validate(
        {
            "analysis": dict(
                kind="linear_static",
                case_ids=["case:1"],
                output_fields=["nodal_translation"],
                wall_time_seconds=300.0,
                memory_mib=4096.0,
            )
            | analysis_updates
        }
    )
