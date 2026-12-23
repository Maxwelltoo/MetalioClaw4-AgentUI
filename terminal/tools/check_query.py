"""Exercise a synthetic query fixture against the daemon without starting a collector."""
import argparse
import json
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'daemon'))
from actions import strict_object
from queries import MAX_BYTES
from sources import Collector


def check(folder):
    fixture = (folder / 'query.fixture.json').read_bytes()
    if len(fixture) > MAX_BYTES:
        raise ValueError('fixture exceeds snapshot budget')
    data = json.loads(fixture.decode('utf-8'), object_pairs_hook=strict_object)
    query = Collector(folder).query
    if query is None:
        raise ValueError('missing collector.query declaration')
    # Validate the full snapshot, then compare the actual serialized pages with it.
    with patch('queries._run', return_value=data):
        for view in query.views:
            params = {'view': view, 'limit': 24}
            items, pages, largest, revision = [], 0, 0, None
            while True:
                body = json.dumps(params, ensure_ascii=False, separators=(',', ':')).encode()
                status, response = query.get(query.parse(folder.name.encode('ascii'), body))
                if status:
                    raise ValueError(f'query failed on page {pages+1} with status {status}')
                result = json.loads(response)
                if 'error' in result or result['total'] != len(data[view]):
                    raise ValueError('unexpected result')
                pages += 1
                largest = max(largest, len(response))
                if revision is not None and revision != result['revision']:
                    raise ValueError('snapshot changed')
                revision = result['revision']
                items.extend(result['items'])
                if 'cursor' not in result:
                    break
                if not result['items'] or len(items) >= result['total']:
                    raise ValueError('invalid continuation')
                params = {'view': view, 'cursor': result['cursor']}
            if items != data[view]:
                raise ValueError('page order or content mismatch')
            print(f'{view}  {len(items)} rows  {pages} pages  largest response {largest} bytes')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    check(parser.parse_args().folder.resolve())
