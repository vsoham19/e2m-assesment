import math

from pydantic import BaseModel, ConfigDict


class ScaleError(ValueError):
    pass


class PointIn(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)

    x: float
    y: float


class ScaleIn(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)

    top: PointIn
    bottom: PointIn
    height_m: float


def metres_per_pixel(
    top: tuple[float, float],
    bottom: tuple[float, float],
    height_m: float,
) -> float:
    if not all(math.isfinite(value) for value in (*top, *bottom, height_m)):
        raise ScaleError("Points and height must be finite numbers.")
    if height_m <= 0:
        raise ScaleError("Door height must be greater than 0 metres.")
    distance_px = math.hypot(bottom[0] - top[0], bottom[1] - top[1])
    if distance_px == 0:
        raise ScaleError("Top and bottom points must be different.")
    return height_m / distance_px
