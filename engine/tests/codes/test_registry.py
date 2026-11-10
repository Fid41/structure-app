import pytest

from engine.codes import (
    CodeRegistry,
    CodeSettings,
    DesignCodeError,
    UnknownDesignCodeError,
    UnknownEditionError,
    UnsupportedSettingError,
    available_codes,
    get_code,
)
from engine.codes.bs8110 import BS8110
from engine.codes.ec2 import EC2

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


def test_default_registry_provides_bs8110() -> None:
    assert "BS8110" in available_codes()
    assert isinstance(get_code("BS8110"), BS8110)


def test_edition_is_passed_to_the_factory() -> None:
    registry = CodeRegistry()
    registry.register("FAKE", FakeCode)
    assert registry.get("FAKE", CodeSettings(edition="FAKE-1")).edition == "FAKE-1"
    with pytest.raises(UnknownEditionError):
        registry.get("FAKE", CodeSettings(edition="FAKE-9"))


def test_unused_setting_is_rejected() -> None:
    registry = CodeRegistry()
    registry.register("FAKE", FakeCode)
    with pytest.raises(UnsupportedSettingError):
        registry.get("FAKE", CodeSettings(combination_rule="6.10"))


def test_get_code_passes_settings() -> None:
    bs = get_code("BS8110", CodeSettings(edition="1997 original"))
    assert bs.edition == "1997 original"
    ec2 = get_code("EC2", CodeSettings(edition="Recommended (CEN)", combination_rule="6.10a/b"))
    assert isinstance(ec2, EC2)
    assert (ec2.edition, ec2.combination_rule) == ("Recommended (CEN)", "6.10a/b")


def test_default_registry_provides_ec2() -> None:
    assert available_codes() == ("BS8110", "EC2")
    assert isinstance(get_code("EC2"), EC2)


def test_default_registry_has_no_fake_code() -> None:
    assert "FAKE" not in available_codes()
    with pytest.raises(UnknownDesignCodeError):
        get_code("FAKE")
