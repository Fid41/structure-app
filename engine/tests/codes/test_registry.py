import pytest

from engine.codes import (
    CodeRegistry,
    DesignCodeError,
    UnknownDesignCodeError,
    available_codes,
    get_code,
)

from .fake_code import FakeCode


def test_register_and_get_round_trip() -> None:
    registry = CodeRegistry()
    registry.register("FAKE", FakeCode)
    code = registry.get("FAKE")
    assert isinstance(code, FakeCode)
    assert code.name == "FAKE"


def test_unknown_name_raises_typed_error() -> None:
    registry = CodeRegistry()
    registry.register("FAKE", FakeCode)
    with pytest.raises(UnknownDesignCodeError, match="registered: FAKE"):
        registry.get("BS5950")


def test_unknown_error_is_a_design_code_error() -> None:
    assert issubclass(UnknownDesignCodeError, DesignCodeError)


def test_duplicate_registration_raises() -> None:
    registry = CodeRegistry()
    registry.register("FAKE", FakeCode)
    with pytest.raises(DesignCodeError, match="already registered"):
        registry.register("FAKE", FakeCode)


def test_empty_name_rejected() -> None:
    with pytest.raises(DesignCodeError):
        CodeRegistry().register("  ", FakeCode)


def test_factory_name_must_match_registered_name() -> None:
    registry = CodeRegistry()
    registry.register("OTHER", FakeCode)
    with pytest.raises(DesignCodeError, match="built a code named 'FAKE'"):
        registry.get("OTHER")


def test_names_are_sorted() -> None:
    registry = CodeRegistry()
    registry.register("ZED", FakeCode)
    registry.register("ALPHA", FakeCode)
    assert registry.names() == ("ALPHA", "ZED")


def test_default_registry_has_no_fake_code() -> None:
    assert "FAKE" not in available_codes()
    with pytest.raises(UnknownDesignCodeError):
        get_code("FAKE")
