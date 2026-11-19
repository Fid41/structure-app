"""Errors raised when reading or writing project files."""


class ProjectFileError(Exception):
    """A project file cannot be created, opened or saved; the message says why."""


class DxfImportError(Exception):
    """A DXF drawing cannot be read as an underlay; the message says why."""


class DxfUnitsUnknownError(DxfImportError):
    """The DXF does not say its units (no or unknown $INSUNITS); the user must choose them."""
