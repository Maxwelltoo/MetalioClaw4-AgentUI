"""Bounded, two-phase actions. Only the trusted host registers handlers."""
import json
import re
import secrets
import threading
import time


class ActionError(Exception):
    pass


def strict_object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError('duplicate key')
    return obj


class ActionRegistry:
    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._handlers = {}
        self._pending = {}
        self._tokens = {}
        self._lock = threading.Lock()
        self._worker = threading.BoundedSemaphore(1)

    def register(self, name, validate, handler, summary, timeout_s=10, confirm=True):
        if not isinstance(name, str) or not re.fullmatch(r'action\.[a-z][a-z0-9-]{0,30}', name):
            raise ValueError('name')
        if not callable(validate) or not callable(handler) or not (isinstance(summary, str) or callable(summary)):
            raise ValueError('handler')
        if type(timeout_s) is not int or not 1 <= timeout_s <= 15 or confirm is not True:
            raise ValueError('confirmation and timeout required')
        with self._lock:
            if name in self._handlers:
                raise ValueError('duplicate action')
            self._handlers[name] = (validate, handler, summary, timeout_s)

    @staticmethod
    def _args(raw):
        try:
            text = raw if isinstance(raw, str) else json.dumps(raw, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
            if len(text.encode()) > 96:
                raise ValueError
            args = json.loads(text, object_pairs_hook=strict_object)
            if not isinstance(args, dict) or len(args) > 8:
                raise ValueError
            for key, value in args.items():
                if not re.fullmatch('[a-zA-Z_][a-zA-Z_0-9]{0,47}', key):
                    raise ValueError
                if type(value) is int and -(2**31) <= value < 2**31 or type(value) is bool:
                    continue
                if not isinstance(value, str) or not value.isprintable():
                    raise ValueError
            return args
        except (ValueError, TypeError, RecursionError):
            raise ActionError('invalid_argument') from None

    def _purge(self, now):
        self._pending = {k:v for k,v in self._pending.items() if v[0] > now}
        self._tokens = {k:v for k,v in self._tokens.items() if v > now}

    def prepare(self, name, raw, uid='device'):
        with self._lock:
            item = self._handlers.get(name)
        if not item:
            raise ActionError('denied')
        validate, _, summary, _ = item
        args = self._args(raw)
        if not validate(args):
            raise ActionError('denied')
        label = summary(args) if callable(summary) else summary
        nonce = secrets.token_urlsafe(12)
        response = dict(status='prepare', summary=label, nonce=nonce, expires_s=30)
        if not isinstance(label, str) or not label or len(json.dumps(response, ensure_ascii=False, separators=(',', ':')).encode()) > 128:
            raise ActionError('unavailable')
        with self._lock:
            now = self._clock()
            self._purge(now)
            if len(self._pending) >= 64:
                raise ActionError('busy')
            self._pending[nonce] = (now + 30, name, uid, args)
        return response

    def confirm(self, name, nonce, client_token, uid='device'):
        if not isinstance(nonce, str) or not isinstance(client_token, str) or not re.fullmatch('[a-zA-Z0-9_-]{8,32}', client_token):
            raise ActionError('invalid_argument')
        with self._lock:
            now = self._clock()
            self._purge(now)
            key = (uid, client_token)
            if key in self._tokens:
                raise ActionError('replayed')
            pending = self._pending.get(nonce)
            if not pending or pending[1:3] != (name, uid):
                raise ActionError('denied')
            if len(self._tokens) >= 256 or not self._worker.acquire(False):
                raise ActionError('busy')
            del self._pending[nonce]
            self._tokens[key] = now + 60
            _, handler, _, timeout = self._handlers[name]

        # A timeout cannot undo an external write. Keep the slot until it actually exits.
        outcome = []
        def execute():
            try:
                result = handler(pending[3])
                if not isinstance(result, dict) or 'status' in result:
                    raise ValueError
                reply = dict(status='ok', **result)
                if len(json.dumps(reply, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()) > 128:
                    raise ValueError
                outcome.append(reply)
            except TimeoutError:
                outcome.append('timeout')
            except Exception:
                outcome.append('unavailable')
            finally:
                self._worker.release()

        worker = threading.Thread(target=execute, daemon=True)
        try:
            worker.start()
        except RuntimeError:
            self._worker.release()
            raise ActionError('unavailable') from None
        worker.join(timeout)
        if worker.is_alive():
            raise ActionError('timeout')
        if not outcome or isinstance(outcome[0], str):
            raise ActionError(outcome[0] if outcome else 'unavailable')
        return outcome[0]
