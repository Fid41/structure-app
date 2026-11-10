"""Errors raised by the design code layer."""


class DesignCodeError(ValueError):
    """A design code object was built or used with invalid input."""


class UnknownDesignCodeError(DesignCodeError):
    """No design code is registered under the requested name."""


class UnknownEditionError(DesignCodeError):
    """The design code does not recognise the requested edition."""


class UnknownCombinationRuleError(DesignCodeError):
    """The design code does not recognise the requested load combination rule."""


class UnsupportedSettingError(DesignCodeError):
    """A setting was given that this design code does not use."""
