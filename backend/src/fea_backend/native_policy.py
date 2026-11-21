"""Process-wide native-only boundary, also active in isolated installed children."""

import sys
from collections.abc import Sequence
from importlib.abc import MetaPathFinder
from importlib.machinery import ModuleSpec
from types import ModuleType

FORBIDDEN_ROOTS = frozenset({"pynite", "pynitefea", "femaster"})


def forbidden(name: str) -> bool:
    return name.split(".", 1)[0].casefold() in FORBIDDEN_ROOTS


class NativeOnlyFinder(MetaPathFinder):
    """Fail before vendor code runs; retained adapter source stays readable."""

    def find_spec(
        self,
        fullname: str,
        path: Sequence[str] | None = None,
        target: ModuleType | None = None,
    ) -> ModuleSpec | None:
        if forbidden(fullname):
            raise ModuleNotFoundError(
                "NATIVE_ONLY_POLICY: external finite-element engines are disabled",
                name=fullname,
            )
        return None


def install() -> None:
    if any(forbidden(name) for name in sys.modules):
        raise RuntimeError("NATIVE_ONLY_POLICY: vendor engine already loaded")
    if not any(isinstance(finder, NativeOnlyFinder) for finder in sys.meta_path):
        sys.meta_path.insert(0, NativeOnlyFinder())


def imported_vendor_modules() -> tuple[str, ...]:
    return tuple(sorted(name for name in sys.modules if forbidden(name)))
