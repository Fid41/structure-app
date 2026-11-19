"""Shared building blocks for the project model: frozen models, ids and SI number types."""

from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints


class Frozen(BaseModel):
    """An immutable model that rejects unknown fields."""

    model_config = ConfigDict(frozen=True, extra="forbid")


# Ids are short, non-empty and free of whitespace ("B12", "storey-1").
Id = Annotated[str, StringConstraints(min_length=1, max_length=64, pattern=r"^\S+$")]
Label = Annotated[str, StringConstraints(min_length=1, max_length=32)]
Text = Annotated[str, StringConstraints(max_length=200)]

# Internal units are N, mm and MPa (architecture-context.md §2.6).
Finite = Annotated[float, Field(allow_inf_nan=False)]
Positive = Annotated[float, Field(gt=0, allow_inf_nan=False)]
NonNegative = Annotated[float, Field(ge=0, allow_inf_nan=False)]


def _whole_mm(value: float) -> float:
    if value != round(value):
        raise ValueError(f"{value:g} mm: use whole millimetres")
    return value


# Section sizes (b, h, flange, thicknesses) are whole millimetres (founder, spec 10 step 2c).
WholeMm = Annotated[float, Field(gt=0, allow_inf_nan=False), AfterValidator(_whole_mm)]
# A whole-millimetre depth that may be 0 (groundwater at the base level, spec 10 step 4).
WholeMmOrZero = Annotated[float, Field(ge=0, allow_inf_nan=False), AfterValidator(_whole_mm)]
