"""Project a complete Metalio A2UI snapshot into declarative rows. No I/O."""
import json
import re

MAX_BYTES = 16 * 1024
MAX_ROWS = 12
_ID = re.compile(r'[A-Za-z][A-Za-z0-9_-]{0,15}')
_KEY = re.compile(r'[A-Za-z_][A-Za-z0-9_]{0,31}')
_CONTROLS = {'Slider': 'slider', 'Switch': 'switch', 'Selector': 'selector', 'ProgressBar': 'progress'}


def _require(condition, reason):
    if not condition:
        raise ValueError(reason)


def _fields(obj, *names):
    _require(isinstance(obj, dict) and set(obj) == set(names), 'unexpected or missing fields')


def _single(obj):
    _require(isinstance(obj, dict) and len(obj) == 1, 'expected one variant')
    return next(iter(obj.items()))


def _identifier(value):
    _require(isinstance(value, str) and _ID.fullmatch(value), 'invalid id or action')
    return value


def _text(value, limit=20):
    _require(isinstance(value, str) and 1 <= len(value) <= limit and value.isprintable(), 'invalid text')
    return value


def _typed(kind, value):
    if kind == 'String':
        return _text(value)
    if kind == 'Boolean':
        _require(type(value) is bool, 'expected boolean')
    elif kind == 'Number':
        _require(type(value) is int and 0 <= value <= 100, 'expected integer 0..100')
    else:
        raise ValueError('unsupported binding')
    return value


def _model(contents, values):
    _require(isinstance(contents, list), 'expected contents array')
    for entry in contents:
        _require(isinstance(entry, dict) and len(entry) == 2, 'invalid model entry')
        key = entry.get('key')
        _require(isinstance(key, str) and _KEY.fullmatch(key), 'invalid model key')
        field, value = _single({k: v for k, v in entry.items() if k != 'key'})
        _require(isinstance(field, str) and field.startswith('value'), 'invalid value field')
        values['/' + key] = _typed(field[5:], value)


def _snapshot(messages):
    _require(isinstance(messages, list) and 1 <= len(messages) <= 12, 'invalid message count')
    nodes, values, root = {}, {}, None
    for message in messages:
        kind, spec = _single(message)
        _require(isinstance(spec, dict) and spec.get('surfaceId') == 'panel', 'expected panel')
        if kind == 'surfaceUpdate':
            _fields(spec, 'surfaceId', 'components')
            _require(isinstance(spec['components'], list), 'expected component array')
            updated = set()
            for node in spec['components']:
                _fields(node, 'id', 'component')
                key = _identifier(node['id'])
                _require(key not in updated, 'duplicate component in update')
                updated.add(key)
                nodes[key] = _single(node['component'])
                _require(len(nodes) <= 32, 'too many components')
        elif kind == 'dataModelUpdate':
            _fields(spec, 'surfaceId', 'contents', *(['path'] if 'path' in spec else []))
            _require(spec.get('path', '/') == '/', 'expected root model')
            _model(spec['contents'], values)
        elif kind == 'beginRendering' and root is None:
            _fields(spec, 'surfaceId', 'root')
            root = _identifier(spec['root'])
        else:
            raise ValueError('unsupported or duplicate message')
    return nodes, values, root


def project(doc):
    """Return a new summary and ordered rows, or reject the whole snapshot with ValueError."""
    try:
        size = len(json.dumps(doc, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode())
    except (TypeError, RecursionError, ValueError) as exc:
        raise ValueError('invalid JSON') from exc
    _require(size <= MAX_BYTES, 'snapshot too large')
    _fields(doc, 'summary', 'messages')
    summary = _text(doc['summary'])
    nodes, values, root = _snapshot(doc['messages'])
    rows, seen = [], set()

    def bind(binding, expected):
        variant, value = _single(binding)
        if variant == 'path':
            _require(isinstance(value, str) and value in values, 'unknown binding path')
            value = values[value]
        else:
            _require(variant == 'literal' + expected, 'incorrect literal type')
        return _typed(expected, value)

    def take(key, depth):
        _identifier(key)
        _require(depth <= 4 and key in nodes and key not in seen, 'invalid component reference')
        seen.add(key)
        return nodes[key]

    def action(spec):
        _fields(spec, 'name')
        return _identifier(spec['name'])

    def visit(key, depth):
        kind, spec = take(key, depth)
        if kind in ('Column', 'List'):
            _require(kind == 'List' or depth == 1, 'Column must be the root')
            _fields(spec, 'children')
            _fields(spec['children'], 'explicitList')
            children = spec['children']['explicitList']
            _require(isinstance(children, list) and children, 'expected nonempty child array')
            for child in children:
                visit(child, depth + 1)
            return

        row = {'id': key}
        if kind in ('Text', 'Card', 'Button'):
            row['kind'] = kind.lower()
            if kind != 'Text':
                if kind == 'Button':
                    _fields(spec, 'child', 'action')
                    row['action'] = action(spec['action'])
                    if row['action'] == 'refresh':
                        row['kind'] = 'refresh'
                else:
                    _fields(spec, 'child')
                child_kind, spec = take(spec['child'], depth + 1)
                _require(child_kind == 'Text', 'expected Text child')
            _fields(spec, 'text')
            row['label'] = _text(bind(spec['text'], 'String'), 8 if row['kind'] == 'button' else 20)
        elif kind in _CONTROLS:
            fields = ['label', 'value']
            if kind != 'ProgressBar':
                fields.append('action')
            if kind == 'Selector':
                fields.append('options')
            _fields(spec, *fields)
            row['kind'] = _CONTROLS[kind]
            row['label'] = _text(bind(spec['label'], 'String'), 8)
            row['value'] = bind(spec['value'], 'Boolean' if kind == 'Switch' else 'Number')
            if 'action' in spec:
                row['action'] = action(spec['action'])
                _require(row['action'] != 'refresh', 'refresh is reserved for buttons')
            if kind == 'Selector':
                options = spec['options']
                _require(isinstance(options, list) and 2 <= len(options) <= 4, 'invalid option count')
                _require(1 <= row['value'] <= len(options), 'invalid option index')
                row['options'] = [_text(option, 4) for option in options]
        else:
            raise ValueError('unsupported component')
        rows.append(row)
        _require(len(rows) <= MAX_ROWS, 'too many rows')

    visit(root, 1)
    _require(rows and len(seen) == len(nodes), 'empty or disconnected surface')
    return {'summary': summary, 'rows': rows}
