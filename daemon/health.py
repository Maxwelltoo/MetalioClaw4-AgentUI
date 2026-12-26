"""Bounded, in-memory device telemetry. Call ingest only on authenticated frames."""
from collections import deque
import struct
import threading
import time

_HEADER = struct.Struct('!BBBB12I8sBBHhHI')
_EVENT = struct.Struct('!IIBBI')
SIZE = _HEADER.size + 4 * _EVENT.size
assert SIZE == 128
FRESH = 45
_UNKNOWN = 0xffffffff
_STAGES = ('unknown', 'startup', 'load', 'session', 'sensors', 'exchange', 'parse', 'idle',
           'magnetic', 'permission', 'report', 'release', 'capture', 'upload', 'download',
           'playback', 'vibrate', 'play', 'output')
_CODES = ('boot', 'lan_failure', 'lan_recovery', 'media_failure', 'media_stale',
          'playback_failure', 'camera_failure', 'wifi_down', 'wifi_up')
_RESETS = ('unknown', 'poweron', 'external', 'software', 'panic', 'interrupt_wdt', 'task_wdt',
           'wdt', 'deep_sleep', 'brownout', 'sdio', 'usb', 'jtag', 'efuse', 'power_glitch',
           'cpu_lockup')


def _decode(data):
    if not isinstance(data, (bytes, bytearray)) or len(data) != SIZE:
        return None
    (version, reset, stage, flags, boot, uptime, ram, block, low, psram, psblock, pslow, dma,
     media_age, failures, recoveries, digest, level, reserved, mv, ma, pad, battery_age) = _HEADER.unpack_from(data)
    if (version != 1 or reset >= len(_RESETS) or stage >= len(_STAGES) or flags & 128
            or reserved or pad or (flags & 64 and not flags & 32)
            or (flags & 1 and level > 100) or (not flags & 1 and (flags or level != 255))
            or (not flags & 8 and mv) or (not flags & 16 and ma)):
        return None
    battery = dict(age_ms=None if battery_age == _UNKNOWN else battery_age,
                   level=level if flags & 1 else None,
                   voltage_mv=mv if flags & 8 else None, current_ma=ma if flags & 16 else None,
                   external_power=bool(flags & 64) if flags & 32 else None,
                   charging=bool(flags & 2) if flags & 1 else None,
                   discharging=bool(flags & 4) if flags & 1 else None)
    events = []
    empty = False
    for seq, at, code, reserved, value in _EVENT.iter_unpack(data[_HEADER.size:]):
        if not seq and not (at or code or reserved or value):
            empty = True
            continue
        if (empty or reserved or not seq or not 0 < code < len(_CODES) or at > uptime
                or (events and (seq != (events[-1]['seq'] + 1 & _UNKNOWN or 1)
                                or at < events[-1]['uptime_s']))):
            return None
        events.append(dict(boot_id=boot, seq=seq, uptime_s=at, code=_CODES[code], value=value))
    return dict(boot_id=boot, uptime_s=uptime, reset_reason=_RESETS[reset], reset_code=reset,
                elf_sha256_prefix=digest.hex(), internal_free=ram, internal_largest=block,
                internal_min_free=low, psram_free=psram, psram_largest=psblock, psram_min_free=pslow,
                dma_largest=dma, media_stage=_STAGES[stage],
                media_poll_age_s=None if media_age == _UNKNOWN else media_age,
                lan_failures=failures, lan_recoveries=recoveries, battery=battery), events


class Health:
    def __init__(self):
        self._lock = threading.Lock()
        self._sample = None
        self._seen = None
        self._history = deque(maxlen=6)

    def ingest(self, payload):
        parsed = _decode(payload)
        if parsed is None:
            return False
        sample, events = parsed
        with self._lock:
            boot = sample['boot_id']
            if self._sample is None or self._sample['boot_id'] != boot:
                self._history.append(dict(boot_id=boot, seq=0, uptime_s=0, code='boot', value=sample['reset_code']))
            elif sample['uptime_s'] < self._sample['uptime_s']:
                return False
            for event in events:
                if not any(e['boot_id'] == boot and e['seq'] == event['seq'] for e in self._history):
                    self._history.append(event)
            self._sample = sample
            self._seen = time.monotonic()
        return True

    def read(self):
        with self._lock:
            if self._sample is None:
                return dict(status='unavailable', online=False, age_s=None, events=[])
            age = min(_UNKNOWN, max(0, int(time.monotonic() - self._seen)))
            fresh = age < FRESH
            # All readings, including battery and media ages, are as of the sample.
            out = dict(self._sample)
            out['battery'] = dict(out['battery'])
            out.update(status='ok' if fresh else 'unavailable', online=fresh,
                       age_s=age, events=[dict(e) for e in self._history])
            return out
