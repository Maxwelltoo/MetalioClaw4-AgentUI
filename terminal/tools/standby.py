"""Export one authenticated standby snapshot on Windows or compare JSON files offline.

Each file is reported independently, even for overlapping snapshots of one boot.
Battery averages and charge use only covered intervals. Sleep uses full elapsed time.
"""
import argparse
import json
from pathlib import Path
import re

PHASES = ('awake', 'grace', 'offline', 'transition')
FIELDS = ('seq phase start_ms end_ms attempts valid external suspect invalid covered_ms '
          'ma_ms2 uw_ms2 sleep_us entries rejected min_mv max_mv min_ma max_ma').split()


def validate(snapshot):
    rows = snapshot['segments']
    uptime = snapshot['uptime_ms']
    if (snapshot['version'] != 1 or not re.fullmatch('[0-9a-f]{16}', snapshot['elf'])
            or type(snapshot['boot']) is not int or type(uptime) is not int or uptime < 0
            or not isinstance(rows, list) or not 1 <= len(rows) <= 48):
        raise ValueError('invalid standby header')
    previous = 0
    for i, row in enumerate(rows):
        if set(row) != set(FIELDS) or any(type(v) is not int for v in row.values()):
            raise ValueError('invalid standby fields')
        duration = row['end_ms'] - row['start_ms']
        if (row['seq'] < 1 or (i and row['seq'] != rows[i-1]['seq'] + 1)
                or row['phase'] not in range(4) or not previous <= row['start_ms'] <= row['end_ms'] <= uptime
                or any(row[k] < 0 for k in FIELDS[4:10] + FIELDS[12:15])
                or row['attempts'] != sum(row[k] for k in FIELDS[5:9])
                or row['covered_ms'] > duration or row['ma_ms2'] > 0 or row['uw_ms2'] > 0
                or (row['covered_ms'] and (row['valid'] < 2 or not row['ma_ms2'] or not row['uw_ms2']))):
            raise ValueError('inconsistent standby segment')
        previous = row['end_ms']
    if rows and previous != uptime:
        raise ValueError('incomplete standby snapshot')
    return snapshot


def decode(detail, boot):
    header, *lines = detail.splitlines()
    version, elf, uptime, count = header.split()
    if version != '1' or not 1 <= int(count) <= 48 or len(lines) != int(count):
        raise ValueError('unsupported or truncated standby report')
    rows = [dict(zip(FIELDS, map(int, line.split()), strict=True)) for line in lines]
    return validate(dict(version=1, elf=elf, boot=boot, uptime_ms=int(uptime), segments=rows))


def summarize(snapshot, minimum=0.8):
    validate(snapshot)
    for phase, name in enumerate(PHASES[:3]):
        rows = [r for r in snapshot['segments'] if r['phase'] == phase]
        accepted = [r for r in rows if not r['external'] and not r['suspect']
                    and r['covered_ms'] and r['covered_ms'] >= minimum * (r['end_ms'] - r['start_ms'])]
        elapsed = sum(r['end_ms'] - r['start_ms'] for r in accepted)
        covered = sum(r['covered_ms'] for r in accepted)
        current = sum(r['ma_ms2'] for r in accepted)
        power = sum(r['uw_ms2'] for r in accepted)
        yield dict(phase=name, used=len(accepted), excluded=len(rows)-len(accepted),
                   excluded_ms=sum(r['end_ms'] - r['start_ms'] for r in rows) - elapsed,
                   elapsed_ms=elapsed, covered_ms=covered, missing_ms=elapsed-covered,
                   valid=sum(r['valid'] for r in accepted), attempts=sum(r['attempts'] for r in accepted),
                   mean_ma=current/(2*covered) if covered else None,
                   mean_mw=power/(2000*covered) if covered else None,
                   mah=current/7200000 if covered else None,
                   sleep=sum(r['sleep_us'] for r in accepted)/(1000*elapsed) if elapsed else None)


def export(path):
    from client import Client
    from wireless import load
    try:
        credentials = load()
        if not credentials:
            raise ValueError('missing credentials')
        snapshot = Client(credentials).standby()
    except Exception:
        raise SystemExit('Standby read failed. Check Windows pairing, connectivity and firmware.') from None
    with path.open('x', encoding='utf-8') as output:
        json.dump(snapshot, output, indent=2)
        output.write('\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='action', required=True)
    commands.add_parser('export', help='read once using existing Windows pairing').add_argument('output', type=Path)
    compare = commands.add_parser('compare', help='show independent per-phase summaries offline')
    compare.add_argument('files', nargs='+', type=Path)
    compare.add_argument('--segments', action='store_true', help='show all intervals, including USB and transition diagnostics')
    compare.add_argument('--min-coverage', type=float, default=0.8, help='minimum covered fraction per segment (default 0.8)')
    args = parser.parse_args()
    if args.action == 'export':
        export(args.output)
        return
    if not 0 <= args.min_coverage <= 1:
        parser.error('coverage must be between 0 and 1')
    for path in args.files:
        try:
            snapshot = validate(json.loads(path.read_text(encoding='utf-8')))
        except (KeyError, TypeError, ValueError, OSError):
            parser.error(f'cannot read standby snapshot {path.name}')
        print(path.name, snapshot['elf'], 'boot', snapshot['boot'], 'uptime_ms', snapshot['uptime_ms'])
        if snapshot['segments'][0]['seq'] != 1:
            print('Earlier segments overwritten:', snapshot['segments'][0]['seq'] - 1)
        if args.segments:
            for r in snapshot['segments']:
                elapsed = r['end_ms'] - r['start_ms']
                sleep = f"{r['sleep_us']/(1000*elapsed):.2%}" if elapsed else 'n/a'
                print(r['seq'], PHASES[r['phase']], f"ms={r['start_ms']}..{r['end_ms']}",
                      f"valid={r['valid']} external={r['external']} suspect={r['suspect']} invalid={r['invalid']}",
                      f"covered={r['covered_ms']} sleep={sleep} entries={r['entries']} rejected={r['rejected']}")
        for row in summarize(snapshot, args.min_coverage):
            print(row['phase'], f"used={row['used']} excluded={row['excluded']} excluded_ms={row['excluded_ms']}",
                  f"covered_ms={row['covered_ms']}/{row['elapsed_ms']} missing_ms={row['missing_ms']}",
                  f"valid/attempts={row['valid']}/{row['attempts']}", end=' ')
            if row['covered_ms']:
                print(f"{row['mean_ma']:.3f} mA {row['mean_mw']:.3f} mW {row['mah']:.6f} mAh sleep={row['sleep']:.2%}")
            else:
                print('no eligible data')


if __name__ == '__main__':
    main()
