"""Trusted deployment registrations only. No dynamic client imports or solver discovery."""

import json
from collections.abc import Callable
from dataclasses import dataclass
from importlib.metadata import PackageNotFoundError, version

from fea_backend.domain.contracts import SolverCapabilities
from fea_backend.domain.planning import CandidateDecision, VerificationReceipt
from fea_backend.domain.serialization import digest
from fea_backend.errors import BackendError
from fea_backend.solvers.base import SolverAdapter


def capabilities_hash(capabilities: SolverCapabilities) -> str:
    return digest(
        json.dumps(
            capabilities.model_dump(mode="json"), sort_keys=True, separators=(",", ":")
        ).encode()
    )


@dataclass(frozen=True)
class Registration:
    engine: str
    engine_version: str
    adapter_version: str
    postprocessor_version: str | None
    factory: Callable[[], SolverAdapter]
    verify: Callable[[SolverAdapter], VerificationReceipt]
    # Real optional engines must name the installed pinned distribution.
    distribution: str | None = None
    test_only: bool = False

    @property
    def key(self) -> tuple[str, str, str]:
        return self.engine, self.engine_version, self.adapter_version


@dataclass(frozen=True)
class AvailableAdapter:
    registration: Registration
    adapter: SolverAdapter
    capabilities: SolverCapabilities
    verification: VerificationReceipt


class SolverRegistry:
    def __init__(
        self,
        registrations: tuple[Registration, ...] = (),
        *,
        allowed_engines: tuple[str, ...] = (),
        test_mode: bool = False,
    ) -> None:
        if len({r.key for r in registrations}) != len(registrations):
            raise ValueError("Duplicate engine/version/adapter registration")
        self._available: dict[tuple[str, str, str], AvailableAdapter] = {}
        self._excluded: list[CandidateDecision] = []
        for registration in sorted(registrations, key=lambda r: r.key):
            if registration.test_only and not test_mode:
                # Test fixtures are never even advertised as production candidates.
                continue
            reason = ""
            if registration.engine not in allowed_engines:
                reason = "ENGINE_DISABLED"
            elif not registration.test_only and registration.distribution is None:
                reason = "ENGINE_INSTALLATION_UNVERIFIED"
            else:
                try:
                    if (
                        registration.distribution
                        and version(registration.distribution) != registration.engine_version
                    ):
                        reason = "ENGINE_VERSION_UNAVAILABLE"
                    if not reason:
                        adapter = registration.factory()
                        adapter.initialize()
                        caps = adapter.capabilities()
                        receipt = registration.verify(adapter)
                        rule_ids = tuple(r.rule_id for r in caps.verified_rules)
                        if (
                            (caps.engine, caps.engine_version, caps.adapter_version)
                            != registration.key
                            or not rule_ids
                            or len(set(rule_ids)) != len(rule_ids)
                            or any(
                                not r.rule_id
                                or not r.elements
                                or not r.materials
                                or not r.analyses
                                or r.analysis not in r.analyses
                                for r in caps.verified_rules
                            )
                            or set(receipt.rule_ids) != set(rule_ids)
                            or receipt.capabilities_hash != capabilities_hash(caps)
                            or (not registration.test_only and caps.result_stage is None)
                            or (
                                caps.result_stage == "raw"
                                and (
                                    registration.postprocessor_version is not None
                                    or not caps.recovery_version
                                )
                            )
                            or (
                                caps.result_stage == "certified"
                                and registration.postprocessor_version is None
                            )
                            or (
                                caps.result_stage == "modal"
                                and (
                                    registration.postprocessor_version != "native-modal-quality/1"
                                    or caps.raw_schema_version != "fea-modal-raw/1"
                                )
                            )
                        ):
                            reason = "CAPABILITY_VERIFICATION_FAILED"
                        else:
                            self._available[registration.key] = AvailableAdapter(
                                registration, adapter, caps, receipt
                            )
                except (ImportError, PackageNotFoundError):
                    reason = "ENGINE_NOT_INSTALLED"
                except Exception:
                    # No exception detail: plugin errors may contain paths or credentials.
                    reason = "ENGINE_INITIALIZATION_FAILED"
            if reason:
                self._excluded.append(self.decision(registration, reason, (reason,)))

    @staticmethod
    def decision(
        registration: Registration, code: str, reasons: tuple[str, ...]
    ) -> CandidateDecision:
        return CandidateDecision(
            engine=registration.engine,
            engine_version=registration.engine_version,
            adapter_version=registration.adapter_version,
            code=code,
            reasons=reasons,
        )

    @property
    def excluded(self) -> tuple[CandidateDecision, ...]:
        lost = tuple(
            self.decision(value.registration, "ENGINE_UNAVAILABLE", ("Live adapter unavailable",))
            for key, value in self._available.items()
            if self.resolve(key) is None
        )
        return tuple(self._excluded) + lost

    def available(self) -> tuple[AvailableAdapter, ...]:
        # Recheck a live descriptor before advertising: no stale initialized descriptor.
        return tuple(a for key in self._available if (a := self.resolve(key)) is not None)

    def resolve(self, key: tuple[str, str, str]) -> AvailableAdapter | None:
        value = self._available.get(key)
        if value is None:
            return None
        try:
            if (
                value.registration.distribution
                and version(value.registration.distribution) != value.registration.engine_version
            ):
                return None
            value.adapter.initialize()
            if (
                capabilities_hash(value.adapter.capabilities())
                != value.verification.capabilities_hash
            ):
                return None
        except Exception:
            return None
        return value

    def require(self, key: tuple[str, str, str]) -> AvailableAdapter:
        value = self.resolve(key)
        if value is None:
            raise BackendError("PINNED_ENGINE_UNAVAILABLE", "Frozen engine/version is unavailable")
        return value


def production_registry(
    allowed_engines: tuple[str, ...] = (), *, offline_receipt: bool = False
) -> SolverRegistry:
    registrations = []
    if "native-body-2d" in allowed_engines:
        from fea_backend.solvers.native.body_adapter import (
            ADAPTER_VERSION as BODY_ADAPTER_VERSION,
        )

        def body_factory() -> SolverAdapter:
            from fea_backend.solvers.native.body_adapter import NativeBodyAdapter

            return NativeBodyAdapter()

        def verify_body(adapter: SolverAdapter) -> VerificationReceipt:
            from fea_backend.solvers.native.body_verification import verify

            return verify(adapter)

        registrations.append(
            Registration(
                engine="native-body-2d",
                engine_version=version("fea-backend"),
                adapter_version=BODY_ADAPTER_VERSION,
                postprocessor_version=None,
                factory=body_factory,
                verify=verify_body,
                distribution="fea-backend",
            )
        )
    if "native-diaphragm-2d" in allowed_engines:
        from fea_backend.solvers.native.diaphragm_adapter import (
            ADAPTER_VERSION as DIAPHRAGM_ADAPTER_VERSION,
        )

        def diaphragm_factory() -> SolverAdapter:
            from fea_backend.solvers.native.diaphragm_adapter import NativeDiaphragmAdapter

            return NativeDiaphragmAdapter()

        def verify_diaphragm(adapter: SolverAdapter) -> VerificationReceipt:
            from fea_backend.solvers.native.diaphragm_verification import verify

            return verify(adapter)

        registrations.append(
            Registration(
                engine="native-diaphragm-2d",
                engine_version=version("fea-backend"),
                adapter_version=DIAPHRAGM_ADAPTER_VERSION,
                postprocessor_version=None,
                factory=diaphragm_factory,
                verify=verify_diaphragm,
                distribution="fea-backend",
            )
        )
    if "native-equal-2d" in allowed_engines:
        from fea_backend.solvers.native.equal_adapter import (
            ADAPTER_VERSION as EQUAL_ADAPTER_VERSION,
        )

        def equal_factory() -> SolverAdapter:
            from fea_backend.solvers.native.equal_adapter import NativeEqualAdapter

            return NativeEqualAdapter()

        def verify_equal(adapter: SolverAdapter) -> VerificationReceipt:
            from fea_backend.solvers.native.equal_verification import verify

            return verify(adapter)

        registrations.append(
            Registration(
                engine="native-equal-2d",
                engine_version=version("fea-backend"),
                adapter_version=EQUAL_ADAPTER_VERSION,
                postprocessor_version=None,
                factory=equal_factory,
                verify=verify_equal,
                distribution="fea-backend",
            )
        )
    if "native-plane-2d" in allowed_engines:
        from fea_backend.solvers.native.plane_adapter import (
            ADAPTER_VERSION as PLANE_ADAPTER_VERSION,
        )

        def plane_factory() -> SolverAdapter:
            from fea_backend.solvers.native.plane_adapter import NativePlaneAdapter

            return NativePlaneAdapter()

        def verify_plane(adapter: SolverAdapter) -> VerificationReceipt:
            from fea_backend.solvers.native.plane_verification import verify

            return verify(adapter)

        registrations.append(
            Registration(
                engine="native-plane-2d",
                engine_version=version("fea-backend"),
                adapter_version=PLANE_ADAPTER_VERSION,
                postprocessor_version=None,
                factory=plane_factory,
                verify=verify_plane,
                distribution="fea-backend",
            )
        )
    if "native-2d" in allowed_engines:
        from fea_backend.solvers.native.version import ADAPTER_VERSION, ENGINE

        def factory() -> SolverAdapter:
            from fea_backend.solvers.native.adapter import NativeAdapter

            return NativeAdapter()

        def verify_native(adapter: SolverAdapter) -> VerificationReceipt:
            if offline_receipt:
                from fea_backend.solvers.native.cloud_receipt import verify_offline

                return verify_offline(adapter)
            from fea_backend.solvers.native.verification import verify

            return verify(adapter)

        registration = Registration(
            engine=ENGINE,
            engine_version=version("fea-backend"),
            adapter_version=ADAPTER_VERSION,
            postprocessor_version=None,
            factory=factory,
            verify=verify_native,
            distribution="fea-backend",
        )
        registrations.append(registration)
    # Historical Pynite contracts remain readable; no vendor registration or import.
    if "native-3d" in allowed_engines:
        from fea_backend.solvers.native.frame3d.version import ADAPTER_VERSION as NATIVE3D_VERSION

        def native3d_factory() -> SolverAdapter:
            from fea_backend.solvers.native.frame3d.adapter import Native3DAdapter

            return Native3DAdapter()

        def verify_native3d(adapter: SolverAdapter) -> VerificationReceipt:
            if offline_receipt:
                from fea_backend.solvers.native.cloud_receipt import verify_offline

                return verify_offline(adapter)
            from fea_backend.solvers.native.frame3d.verification import verify

            return verify(adapter)

        registrations.append(
            Registration(
                engine="native-3d",
                engine_version=version("fea-backend"),
                adapter_version=NATIVE3D_VERSION,
                postprocessor_version=None,
                factory=native3d_factory,
                verify=verify_native3d,
                distribution="fea-backend",
            )
        )
    if "native-shell-3d" in allowed_engines:
        from fea_backend.solvers.native.shell.version import ADAPTER_VERSION as SHELL_VERSION

        def shell_factory() -> SolverAdapter:
            from fea_backend.solvers.native.shell.adapter import NativeShellAdapter

            return NativeShellAdapter()

        def verify_shell(adapter: SolverAdapter) -> VerificationReceipt:
            if offline_receipt:
                from fea_backend.solvers.native.cloud_receipt import verify_offline

                return verify_offline(adapter)
            from fea_backend.solvers.native.shell.verification import verify

            return verify(adapter)

        registrations.append(
            Registration(
                engine="native-shell-3d",
                engine_version=version("fea-backend"),
                adapter_version=SHELL_VERSION,
                postprocessor_version=None,
                factory=shell_factory,
                verify=verify_shell,
                distribution="fea-backend",
            )
        )
    if "native-connected-3d" in allowed_engines:
        from fea_backend.solvers.native.connected3d.version import (
            ADAPTER_VERSION as CONNECTED_VERSION,
        )

        def connected_factory() -> SolverAdapter:
            from fea_backend.solvers.native.connected3d.adapter import NativeConnected3DAdapter

            return NativeConnected3DAdapter()

        def verify_connected(adapter: SolverAdapter) -> VerificationReceipt:
            if offline_receipt:
                from fea_backend.solvers.native.cloud_receipt import verify_offline

                return verify_offline(adapter)
            from fea_backend.solvers.native.connected3d.verification import verify

            return verify(adapter)

        registrations.append(
            Registration(
                engine="native-connected-3d",
                engine_version=version("fea-backend"),
                adapter_version=CONNECTED_VERSION,
                postprocessor_version=None,
                factory=connected_factory,
                verify=verify_connected,
                distribution="fea-backend",
            )
        )
    if "native-modal-3d" in allowed_engines:
        from fea_backend.solvers.native.modal.adapter import NativeModalAdapter

        def verify_modal(adapter: SolverAdapter) -> VerificationReceipt:
            if offline_receipt:
                from fea_backend.solvers.native.cloud_receipt import verify_offline

                return verify_offline(adapter)
            from fea_backend.solvers.native.modal.verification import verify

            return verify(adapter)

        registrations.append(
            Registration(
                engine="native-modal-3d",
                engine_version=version("fea-backend"),
                adapter_version="native-modal-adapter/1",
                postprocessor_version="native-modal-quality/1",
                factory=NativeModalAdapter,
                verify=verify_modal,
                distribution="fea-backend",
            )
        )
    # Optional engines and test fixtures are not implicitly discovered/imported.
    return SolverRegistry(tuple(registrations), allowed_engines=allowed_engines)
