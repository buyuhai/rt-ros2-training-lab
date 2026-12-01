"""Tunable parameter defaults and strict validation for the vision pipeline."""

import math
from array import array
from collections.abc import Mapping

DETECTOR_DEFAULTS = {
    "hsv_low": [0, 65, 45],
    "hsv_high": [16, 255, 255],
    "minimum_fill": 0.58,
    "minimum_radius": 7.0,
    "maximum_radius_fraction": 0.13,
}
HSV_LIMITS = (179, 255, 255)


class ParameterError(ValueError):
    """A parameter has the wrong type or lies outside its allowed range."""


def _require_float(name, value):
    if type(value) is not float:
        raise ParameterError(
            f"{name} must be a float such as 0.5, got {type(value).__name__} {value!r}"
        )
    if not math.isfinite(value):
        raise ParameterError(f"{name} must be finite, got {value!r}")
    return value


def _require_hsv(name, value):
    if not isinstance(value, (list, tuple, array)):
        raise ParameterError(
            f"{name} must be an integer list of 3 values, got {type(value).__name__} {value!r}"
        )
    if len(value) != 3:
        raise ParameterError(f"{name} must have exactly 3 values, got {len(value)}: {value!r}")
    components = []
    for index, component in enumerate(value):
        if type(component) is not int:
            raise ParameterError(
                f"{name}[{index}] must be an integer, "
                f"got {type(component).__name__} {component!r}"
            )
        if not 0 <= component <= HSV_LIMITS[index]:
            raise ParameterError(
                f"{name}[{index}] must be within 0..{HSV_LIMITS[index]}, got {component}"
            )
        components.append(component)
    return components


def validate_detector(values: Mapping) -> dict:
    """Return the five detection parameters, or raise ParameterError."""
    merged = DETECTOR_DEFAULTS | dict(values)
    low = _require_hsv("hsv_low", merged["hsv_low"])
    high = _require_hsv("hsv_high", merged["hsv_high"])
    for index, (lower, upper) in enumerate(zip(low, high)):
        if lower > upper:
            raise ParameterError(
                f"hsv_low[{index}]={lower} must not exceed hsv_high[{index}]={upper}"
            )

    fill = _require_float("minimum_fill", merged["minimum_fill"])
    if not 0.0 <= fill <= 1.0:
        raise ParameterError(f"minimum_fill must be within [0, 1], got {fill}")

    radius = _require_float("minimum_radius", merged["minimum_radius"])
    if radius <= 0.0:
        raise ParameterError(f"minimum_radius must be positive, got {radius}")

    fraction = _require_float(
        "maximum_radius_fraction", merged["maximum_radius_fraction"]
    )
    if not 0.0 < fraction <= 1.0:
        raise ParameterError(
            f"maximum_radius_fraction must be within (0, 1], got {fraction}"
        )

    return {
        "hsv_low": low,
        "hsv_high": high,
        "minimum_fill": fill,
        "minimum_radius": radius,
        "maximum_radius_fraction": fraction,
    }
