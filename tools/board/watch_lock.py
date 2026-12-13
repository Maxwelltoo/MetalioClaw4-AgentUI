"""Watch authenticated UI status transitions without injecting any touch events."""
import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'terminal/tools'))
from client import Client


def observe(client, seconds):
    started = time.monotonic()
    last = None
    locked = False
    missed = False
    while time.monotonic() - started < seconds:
        result, _ = client.call('status')
        state = result['detail']
        if state not in ('HOME', 'LOCKED', 'SCREEN_OFF', 'LOCKED_HIT_MISS'):
            state = 'OTHER'
        if last != state:
            print(f'{time.monotonic() - started:.1f}s {state}', flush=True)
            last = state
        if state == 'LOCKED_HIT_MISS':
            missed = True
        elif state == 'LOCKED':
            locked = True
        elif state == 'HOME' and locked:
            return 1 if missed else 0
        time.sleep(0.35)
    return 1 if missed else 2


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seconds', type=int, default=90)
    args = parser.parse_args()
    raise SystemExit(observe(Client(), args.seconds))
