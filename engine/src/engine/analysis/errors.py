"""Errors raised by the analysis layer."""


class AnalysisInputError(ValueError):
    """An analysis model or load case is invalid (bad geometry, unstable supports, bad load)."""
