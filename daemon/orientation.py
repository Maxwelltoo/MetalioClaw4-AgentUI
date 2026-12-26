"""Conservative orientation metadata from the board's gravity and magnetic samples.

The board's SC7A20 and QMC6309 axes have not been calibrated against the camera
or enclosure. This module therefore reports sensor-frame quality and magnitudes,
while deliberately leaving yaw/heading unset. It never turns an uncalibrated
magnetic vector into a false compass direction.
"""
from __future__ import annotations

import math


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _vector(sample, suffix):
    if not isinstance(sample, dict):
        return None
    keys = tuple(f"{axis}_{suffix}" for axis in "xyz")
    values = tuple(sample.get(key) for key in keys)
    if not all(_number(value) for value in values):
        return None
    return values


def estimate(tilt, magnetic):
    """Return safe, sensor-frame orientation metadata or ``None``.

    ``tilt`` contains x_mg/y_mg/z_mg and may already contain pitch_deg/roll_deg.
    ``magnetic`` contains x_uT/y_uT/z_uT. The output is suitable for attaching
    to a capture result, but is explicitly not a calibrated camera pose.
    """
    gravity = _vector(tilt, "mg")
    field = _vector(magnetic, "uT")
    if gravity is None and field is None:
        return None
    result = {
        "frame": "sensor",
        "calibrated": False,
        "pitch_deg": tilt.get("pitch_deg") if isinstance(tilt, dict) and _number(tilt.get("pitch_deg")) else None,
        "roll_deg": tilt.get("roll_deg") if isinstance(tilt, dict) and _number(tilt.get("roll_deg")) else None,
        "yaw_deg": None,
        "heading_deg": None,
    }
    if gravity is not None:
        result["gravity_mg"] = round(math.sqrt(sum(value * value for value in gravity)), 2)
    if field is not None:
        result["magnetic_strength_uT"] = round(math.sqrt(sum(value * value for value in field)), 3)
    return result
