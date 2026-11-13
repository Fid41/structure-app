"""Errors raised while building a report."""


class ReportError(ValueError):
    """A report cannot be built (missing font file, text the fonts cannot print)."""
