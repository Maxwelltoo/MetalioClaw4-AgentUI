"""USB pairing and LAN deployment utility."""
import argparse
import sys
import time
from pathlib import Path
from client import Client, OPS, pair

ROOT = Path(__file__).resolve().parents[1]
B = ROOT / 'examples/nas/clear.lua'

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('op',choices=OPS+('probe','test','watch'))
    p.add_argument('args',nargs='*')
    args=p.parse_args()
    if args.op=='probe':
        print('Wi-Fi ready' if pair()!='0.0.0.0' else 'USB ready, Wi-Fi offline')
        raise SystemExit
    c=Client()
    if args.op=='test':
        if not __debug__: raise RuntimeError('Regression requires assertions')
        sys.path.insert(0, str(ROOT / 'tests'))
        from reload import regression
        regression(c)
    elif args.op=='click': c.command('click',x=int(args.args[0]),y=int(args.args[1]))
    elif args.op=='snapshot': c.snapshot(args.args[0] if args.args else 'terminal.png')
    elif args.op in ('deploy','watch'):
        path=Path(args.args[0]) if args.args else B
        prev=None
        while True:
            script=path.read_bytes()
            if script!=prev:
                try: c.command('deploy',script)
                except RuntimeError as e:
                    if args.op!='watch': raise
                    print(e)
                prev=script
            if args.op!='watch': break
            time.sleep(.3)
    else: c.command(args.op)
