"""Read cached BQ27220 and live CX25601N measurements via a paired development server."""
import argparse
import json
import statistics
import time
from client import Client

FIELDS = 'generation age_ms level mv ma input_flag discharging external status enabled iin_ma ichg_ma vreg_mv'.split()


def decode(detail):
    values = list(map(int, detail.split()))
    wireless = values.pop() if len(values) == len(FIELDS)+1 else None
    row = dict(zip(FIELDS, values, strict=True))
    for name, value in row.items():
        if value == (65536 if name == 'ma' else -1):
            row[name] = None
    reg = row['status']
    if reg is not None:
        row['vbus'] = ('none','SDP','CDP','DCP','unknown','nonstandard','other','OTG')[reg & 7]
        row['phase'] = ('off/done','pre/CC','CV','topoff')[(reg >> 3) & 3]
    row['rx60'] = {-2:'bus-error',-1:'pending',0:'absent',1:'ack',2:'configured'}.get(wireless)
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('-n', type=int, default=1, help='number of polls')
    parser.add_argument('--interval', type=float, default=5)
    args = parser.parse_args()
    if args.n < 1 or not 1 <= args.interval <= 3600:
        parser.error('use at least one poll and 1 to 3600 seconds between polls')
    client = Client()
    currents = {}
    for i in range(args.n):
        if i:
            time.sleep(args.interval)
        row = decode(client.call('power')[0]['detail'])
        print(time.strftime('%H:%M:%S'), json.dumps(row, separators=(',', ':')), flush=True)
        if row['ma'] is not None:
            currents[row['generation']] = row['ma']
    if currents:
        values = list(currents.values())
        print(f'unique={len(values)} battery_mA min={min(values)} mean={statistics.mean(values):.1f} max={max(values)}')


if __name__ == '__main__':
    main()
