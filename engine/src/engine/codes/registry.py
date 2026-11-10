"""Look up a `DesignCode` by name.

The default registry starts empty. BS 8110 (unit 1.3) and EC2 (unit 1.4) register
themselves here explicitly; nothing registers on import as a side effect.
"""

from collections.abc import Callable

from engine.codes.base import DesignCode
from engine.codes.errors import DesignCodeError, UnknownDesignCodeError

CodeFactory = Callable[[], DesignCode]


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

    def get(self, name: str) -> DesignCode:
        factory = self._factories.get(name)
        if factory is None:
            known = ", ".join(self.names()) or "none"
            raise UnknownDesignCodeError(f"unknown design code {name!r} (registered: {known})")
        code = factory()
        if code.name != name:
            raise DesignCodeError(f"factory for {name!r} built a code named {code.name!r}")
        return code

    def names(self) -> tuple[str, ...]:
        return tuple(sorted(self._factories))


_default_registry = CodeRegistry()


def get_code(name: str) -> DesignCode:
    """Return the design code registered under `name`, e.g. "BS8110" or "EC2"."""
    return _default_registry.get(name)


def available_codes() -> tuple[str, ...]:
    """Names of all registered design codes, sorted."""
    return _default_registry.names()
