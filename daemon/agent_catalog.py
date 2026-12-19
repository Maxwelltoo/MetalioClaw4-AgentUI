"""Discover local ACP adapters and build isolated, no-secret OpenCode clients."""
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

from acp_client import Client

_NAMES = ('codex', 'opencode', 'agy')


def _executable(path):
    try:
        return path.is_file() and os.access(path, os.X_OK)
    except OSError:
        return False


def _candidates(home, name):
    home = Path(home).expanduser()
    if name == 'codex':
        local = (home / '.local/share/metalio-acp/adapter/node_modules/.bin/codex-acp',
                 home / '.local/bin/codex-acp', home / 'bin/codex-acp')
        system = (Path('/usr/local/bin/codex-acp'), Path('/usr/bin/codex-acp'))
    elif name == 'opencode':
        local = (home / '.opencode/bin/opencode', home / '.local/bin/opencode',
                 home / 'bin/opencode')
        system = (Path('/usr/local/bin/opencode'), Path('/usr/bin/opencode'))
    else:
        local = (home / '.agy/bin/agy', home / '.local/bin/agy', home / 'bin/agy')
        system = (Path('/usr/local/bin/agy'), Path('/usr/bin/agy'))
    return local + system


def discover(home):
    """Return conventional executable paths, without reading client data."""
    result = {}
    for name in _NAMES:
        for candidate in _candidates(home, name):
            if _executable(candidate):
                result[name] = str(candidate.resolve())
                break
    return result


def _endpoint(value):
    if not isinstance(value, str) or not value or len(value) > 512 or '\0' in value:
        raise ValueError('endpoint')
    parsed = urlsplit(value)
    if parsed.scheme not in ('http', 'https') or not parsed.hostname:
        raise ValueError('endpoint')
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError('endpoint credentials or query')
    if parsed.hostname not in ('localhost','127.0.0.1','::1'):
        raise ValueError('endpoint host')
    return value.rstrip('/')


def _model(value):
    if not isinstance(value, str) or not value or len(value) > 160 or '\0' in value:
        raise ValueError('model')
    if '/' not in value:
        value = 'metalio/' + value
    provider, name = value.split('/', 1)
    if provider != 'metalio' or not name or '/' in name or any(ch.isspace() for ch in name):
        raise ValueError('model provider')
    return value, name


def opencode_client(root, binary, endpoint, model):
    """Create an isolated OpenCode ACP Client with explicit loopback config."""
    root = Path(root).expanduser().resolve()
    binary = Path(binary).expanduser().resolve()
    if not _executable(binary):
        raise ValueError('adapter binary')
    endpoint = _endpoint(endpoint)
    model, model_id = _model(model)
    for path in (root, root / 'home', root / 'config', root / 'cache',
                 root / 'data', root / 'state', root / 'work'):
        path.mkdir(parents=True, exist_ok=True, mode=0o700)
    config = {
        'model': model,
        'small_model': model,
        'provider': {'metalio': {
            'npm': '@ai-sdk/openai-compatible',
            'name': 'Metalio loopback endpoint',
            'options': {'baseURL': endpoint},
            'models': {model_id: {'name': model_id}},
        }},
        'permission': 'deny',
        'share': 'disabled',
        'autoupdate': False,
    }
    env = {
        'HOME': str(root / 'home'),
        'PATH': os.pathsep.join((str(binary.parent), '/usr/local/bin', '/usr/bin', '/bin')),
        'XDG_CONFIG_HOME': str(root / 'config'),
        'XDG_CACHE_HOME': str(root / 'cache'),
        'XDG_DATA_HOME': str(root / 'data'),
        'XDG_STATE_HOME': str(root / 'state'),
        'OPENCODE_CONFIG_CONTENT': json.dumps(config, ensure_ascii=False, separators=(',', ':')),
        'OPENCODE_DISABLE_AUTOUPDATE': 'true',
        'OPENCODE_DISABLE_MODELS_FETCH': 'true',
        'OPENCODE_DISABLE_DEFAULT_PLUGINS': 'true',
        'OPENCODE_DISABLE_PROJECT_CONFIG': 'true',
        'HTTP_PROXY': 'http://127.0.0.1:1',
        'HTTPS_PROXY': 'http://127.0.0.1:1',
        'NO_PROXY': 'localhost,127.0.0.1,::1',
        'LANG': 'C.UTF-8',
    }
    return Client(root / 'opencode.db', [str(binary), 'acp'], root / 'work', env,
                  profile='opencode')
