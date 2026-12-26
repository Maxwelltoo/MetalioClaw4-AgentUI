"""Single-terminal static tilt. No validated magnetic heading or lens transform."""
from __future__ import annotations

import json
import math
import os
import stat
from dataclasses import dataclass


@dataclass(frozen=True)
class Calibration:
    bias_mg: tuple
    gain: tuple
    magnetic_bias_uT: tuple
    field_uT: float


def load_profile(directory):
    """Ignore missing, malformed or pre-pairing profiles. No global device defaults."""
    path = directory / 'orientation.json'
    try:
        info = path.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_size > 2048 or
                info.st_uid != os.getuid() or info.st_mode & 0o077 or
                info.st_mtime_ns < (directory / 'key').stat().st_mtime_ns):
            return None
        data = json.loads(path.read_bytes())
        def vector(name, low, high):
            v = data[name]
            if not isinstance(v, list) or len(v) != 3 or not all(_number(x) and low <= x <= high for x in v):
                raise ValueError(name)
            return tuple(v)
        if not isinstance(data, dict) or data.get('schema') != 'sc7a20-qmc6309-v1':
            return None
        field = data['field_uT']
        if not _number(field) or not 20 <= field <= 70:
            return None
        return Calibration(vector('bias_mg', -250, 250), vector('gain', .75, 1.25),
                           vector('magnetic_bias_uT', -3000, 3000), field)
    except (OSError, KeyError, ValueError, OverflowError, RecursionError):
        return None


def measure_tilt(x, y, z, profile=None, previous=None):
    raw = dict(frame='sensor', x_mg=x, y_mg=y, z_mg=z, yaw_deg=None)
    if profile:
        x, y, z = [(v-b)*s for v, b, s in zip((x,y,z), profile.bias_mg, profile.gain)]
        raw['corrected_mg'] = [round(v, 2) for v in (x,y,z)]
    g = math.hypot(x,y,z)
    if not 700 <= g <= 1300:
        return None
    # Sparse snapshots only support a consistency check, never proof of rest.
    quality = 'single_sample'
    if abs(g-1000) > 90:
        quality = 'acceleration_suspect'
    elif previous:
        prior = previous.get('corrected_mg') or _vector(previous, 'mg')
        quality = 'changed' if math.dist((x,y,z), prior) > 100 else 'consistent'
    # A pose change since the previous poll does not imply motion at exposure.
    usable = quality != 'acceleration_suspect'
    raw.update(accel_calibrated=profile is not None, gravity_mg=round(g, 2), tilt_quality=quality,
               pitch_deg=round(math.degrees(math.atan2(-x, math.hypot(y,z))), 2) if usable else None,
               roll_deg=round(math.degrees(math.atan2(y,z)), 2) if usable and math.hypot(y,z) > .05*g else None)
    if profile:
        raw['screen_inclination_deg'] = round(math.degrees(math.atan2(math.hypot(x,y),z)), 2) if usable else None
    return raw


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


def estimate(tilt, magnetic, profile=None):
    """Attach screen tilt when calibrated. Neither magnetic yaw nor camera pose is known."""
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
        if profile:
            sample = tilt if tilt.get('accel_calibrated') else measure_tilt(*gravity, profile)
            if sample:
                result.update({k: sample[k] for k in ('pitch_deg', 'roll_deg', 'gravity_mg',
                              'screen_inclination_deg', 'accel_calibrated', 'tilt_quality')})
                result['frame'] = 'screen'
            else:
                result.update(pitch_deg=None, roll_deg=None, tilt_quality='unavailable')
        else:
            result['gravity_mg'] = round(math.hypot(*gravity), 2)
    else:
        result.update(pitch_deg=None, roll_deg=None, tilt_quality='unavailable')
    result['magnetic_quality'] = 'missing' if field is None else 'uncalibrated'
    if field is not None:
        result['magnetic_strength_uT'] = round(math.hypot(*field), 3)
        if profile:
            strength = math.dist(field, profile.magnetic_bias_uT)
            result['debiased_strength_uT'] = round(strength, 2)
            result['magnetic_quality'] = ('field_anomaly' if abs(strength-profile.field_uT) > .2*profile.field_uT
                                          else 'heading_unverified')
    return result
