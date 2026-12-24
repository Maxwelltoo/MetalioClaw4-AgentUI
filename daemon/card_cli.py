"""Same-user commands for the local interactive card store."""
import argparse
import json
import sqlite3
import sys
from actions import strict_object


def main(argv):
    from card_catalog import project
    from card_store import CardStore
    parser = argparse.ArgumentParser(prog='metalio cards', description=__doc__)
    commands = parser.add_subparsers(dest='op', required=True)
    check = commands.add_parser('validate', help='check an A2UI snapshot without publishing')
    publish = commands.add_parser('publish', help='create or replace one card')
    publish.add_argument('slug')
    publish.add_argument('--ttl', type=int, default=0, help='seconds until expiry, 0 keeps the card')
    for cmd in (check, publish):
        cmd.add_argument('file', help='UTF-8 snapshot path or - for stdin')
    commands.add_parser('list', help='list active cards')
    commands.add_parser('remove', help='withdraw a card').add_argument('slug')
    events = commands.add_parser('events', help='read confirmed events without consuming them')
    events.add_argument('--after', type=int, default=0, help='exclusive event ID')
    events.add_argument('--limit', type=int, default=50)
    events.add_argument('--card')
    args = parser.parse_args(argv)
    try:
        store = CardStore()
        if args.op in ('publish', 'validate'):
            if args.file == '-':
                data = sys.stdin.buffer.read(16385)
            else:
                with open(args.file, 'rb') as stream:
                    data = stream.read(16385)
            if len(data) > 16384:
                parser.error('snapshot exceeds 16 KiB')
            doc = json.loads(data.decode('utf-8'), object_pairs_hook=strict_object)
            if args.op == 'validate':
                result = {'rows': len(project(doc)['rows'])}
            else:
                result = store.publish(args.slug, doc, args.ttl)
        elif args.op == 'list':
            result = {'cards': store.list()}
        elif args.op == 'remove':
            result = {'removed': store.remove(args.slug)}
        else:
            result = {'events': store.events(args.after, args.limit, args.card)}
        print(json.dumps(dict(status='ok', **result), ensure_ascii=False))
        return 0
    except json.JSONDecodeError as exc:
        parser.error(f'invalid JSON at line {exc.lineno}, column {exc.colno}')
    except (ValueError, RecursionError, OverflowError):
        parser.error('invalid snapshot or arguments, check the Metalio component catalog and limits')
    except (OSError, sqlite3.Error):
        parser.error('check snapshot path and card database permissions or availability')
