"""Audited action preparation and confirmation for trusted applications."""
import json
import secrets
import time


class ActionError(Exception):
    pass


class ActionRegistry:
    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._handlers = {}
        self._pending = {}
        self._tokens = {}

    def register(self, name, validate, handler, summary, timeout_s=10, confirm=True):
        if not isinstance(name, str) or not name.startswith('action.') or len(name) > 36:
            raise ValueError('name')
        if not callable(validate) or not callable(handler) or not isinstance(summary, str):
            raise ValueError('handler')
        if type(timeout_s) is not int or not 1 <= timeout_s <= 15:
            raise ValueError('timeout')
        self._handlers[name] = (validate, handler, summary, timeout_s, bool(confirm))

    @staticmethod
    def _args(raw):
        if isinstance(raw, dict):
            value = raw
            encoded = json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode()
            if not encoded or len(encoded) > 96:
                raise ActionError('invalid_argument')
        elif isinstance(raw, str) and 0 < len(raw.encode()) <= 96 and '\x00' not in raw:
            try:
                value = json.loads(raw)
            except (TypeError, ValueError):
                raise ActionError('invalid_argument')
        else:
            raise ActionError('invalid_argument')
        if not isinstance(value, dict) or len(value) > 8:
            raise ActionError('invalid_argument')
        return value

    def _purge(self, now):
        for nonce, item in list(self._pending.items()):
            if item['expires'] <= now:
                del self._pending[nonce]
        for token, expires in list(self._tokens.items()):
            if expires <= now:
                del self._tokens[token]

    def prepare(self, name, raw, uid='device'):
        now = self._clock()
        self._purge(now)
        item = self._handlers.get(name)
        if item is None:
            raise ActionError('denied')
        validate, _, summary, timeout_s, confirm = item
        args = self._args(raw)
        if not validate(args):
            raise ActionError('denied')
        if not confirm:
            return {'status': 'ready', 'summary': summary}
        nonce = secrets.token_urlsafe(12)
        self._pending[nonce] = {'name': name, 'args': args, 'uid': uid, 'expires': now + 30}
        return {'status': 'prepare', 'summary': summary, 'nonce': nonce, 'expires_s': 30}

    def confirm(self, name, nonce, client_token, uid='device'):
        now = self._clock()
        self._purge(now)
        if not isinstance(client_token, str) or not 8 <= len(client_token) <= 32:
            raise ActionError('invalid_argument')
        if client_token in self._tokens:
            raise ActionError('replayed')
        pending = self._pending.pop(nonce, None)
        if pending is None or pending['name'] != name or pending['uid'] != uid:
            raise ActionError('denied')
        handler = self._handlers[name][1]
        self._tokens[client_token] = now + 60
        try:
            result = handler(pending['args'])
        except TimeoutError:
            raise ActionError('timeout')
        except Exception:
            raise ActionError('unavailable')
        if not isinstance(result, dict):
            raise ActionError('unavailable')
        return {'status': 'ok', **result}
