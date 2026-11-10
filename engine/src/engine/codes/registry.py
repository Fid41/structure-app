"""Look up a `DesignCode` by name.

Codes are registered explicitly at the bottom of this module.
"""

from typing import Protocol

from engine.codes.base import CodeSettings, DesignCode
from engine.codes.bs8110 import BS8110
from engine.codes.ec2 import EC2
from engine.codes.errors import DesignCodeError, UnknownDesignCodeError


class CodeFactory(Protocol):
    """Builds a code from project settings; None means all defaults."""

    def __call__(self, settings: CodeSettings | None = None) -> DesignCode: ...


class CodeRegistry:
    """Maps a code name ("BS8110", "EC2") to a factory that builds it."""

    def __init__(self) -> None:
        self._factories: dict[str, CodeFactory] = {}

    def register(self, name: str, factory: CodeFactory) -> None:
        if not name.strip():
            raise DesignCodeError("design code name must not be empty")
        if name in self._factories:
            raise DesignCodeError(f"design code {name!r} is already registered")
        self._factories[name] = factory

    def get(self, name: str, settings: CodeSettings | None = None) -> DesignCode:
        factory = self._factories.get(name)
        if factory is None:
            known = ", ".join(self.names()) or "none"
            raise UnknownDesignCodeError(f"unknown design code {name!r} (registered: {known})")
        code = factory(settings)
        if code.name != name:
            raise DesignCodeError(f"factory for {name!r} built a code named {code.name!r}")
        return code

    def names(self) -> tuple[str, ...]:
        return tuple(sorted(self._factories))


_default_registry = CodeRegistry()
_default_registry.register("BS8110", BS8110)
_default_registry.register("EC2", EC2)


def get_code(name: str, settings: CodeSettings | None = None) -> DesignCode:
    """Return the design code registered under `name`, e.g. "BS8110" or "EC2".

    `settings` holds the project's code settings; None uses the code's defaults.
    """
    return _default_registry.get(name, settings)


def available_codes() -> tuple[str, ...]:
    """Names of all registered design codes, sorted."""
    return _default_registry.names()
