"""M21/M22/M25 extension boundary; no unimplemented adapters are instantiated."""

from typing import Literal, Protocol

from fea_backend.domain.compilation import CompileRequest
from fea_backend.domain.contracts import CompilationResult
from fea_backend.domain.models import CanonicalModel


class CompilerExtension(Protocol):
    kind: Literal["mesh", "mpc", "mass"]
    version: str

    def compile(self, source: CanonicalModel, request: CompileRequest) -> CompilationResult: ...
