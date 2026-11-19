"""Plan points and extents shared by the model view and the underlay schemas."""

from pydantic import BaseModel


class PointOut(BaseModel):
    """A plan point in world mm, plan y up (canvas world units)."""

    x_mm: float
    y_mm: float


class ExtentOut(BaseModel):
    """Bounding box of every grid line in world mm (zoom to fit)."""

    min_x_mm: float
    min_y_mm: float
    max_x_mm: float
    max_y_mm: float
