"""Persistent A2UI projections. Confirmations only append local events and edit state."""
from contextlib import closing, contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import stat
import time

from actions import ActionError
from sources import NAME, pack


_SCHEMA = (
    '''CREATE TABLE IF NOT EXISTS cards (
        seq INTEGER PRIMARY KEY, card TEXT NOT NULL UNIQUE, revision TEXT NOT NULL UNIQUE,
        summary TEXT NOT NULL, body TEXT NOT NULL, row_count INTEGER NOT NULL,
        source TEXT NOT NULL, expires_at INTEGER NOT NULL)''',
    '''CREATE TABLE IF NOT EXISTS events (
        id INTEGER PRIMARY KEY AUTOINCREMENT, card TEXT NOT NULL, revision TEXT NOT NULL UNIQUE,
        row INTEGER NOT NULL, component TEXT NOT NULL, action TEXT NOT NULL,
        value TEXT NOT NULL, created_at INTEGER NOT NULL)''',
    'CREATE INDEX IF NOT EXISTS card_events ON events(card, id)',
)
_META = 'card,summary,revision,expires_at,row_count AS rows'
_ID = re.compile('[A-Za-z][A-Za-z0-9_-]{0,15}')


def _slug(value):
    if not isinstance(value, str) or not NAME.fullmatch(value):
        raise ValueError('invalid card name')


def _integer(value, low, high):
    return type(value) is int and low <= value <= high


def _valid_value(row, value):
    kind = row['kind']
    if kind == 'button':
        return value is True
    if kind == 'switch':
        return type(value) is bool
    if kind == 'slider':
        return _integer(value, 0, 100)
    if kind == 'selector':
        return _integer(value, 1, len(row['options']))
    return False


def _page(meta, rows, index, count, page):
    pages = max(1, (len(rows)+2)//3)
    if not _integer(page, 1, pages):
        page = 1
    items = rows[(page-1)*3:page*3]
    result = dict(revision=meta['revision'], total=len(items), items=items,
                  summary=meta['summary'], card=meta['card'], index=index,
                  count=count, pages=pages, page=page)
    pack(result)
    return result


class CardStore:
    def __init__(self, path=None):
        self.path = Path(path) if path is not None else Path.home()/'.local/share/metalio/cards.sqlite3'

    @contextmanager
    def _transaction(self, write=False):
        # The parent may be shared with existing read-only assets. Reject any
        # directory in which another user could substitute SQLite sidecars.
        folder = self.path.parent
        folder.mkdir(parents=True, mode=0o700, exist_ok=True)
        info = folder.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o022:
            raise PermissionError('unsafe card directory')
        # Closing a second descriptor for a live SQLite file would release the
        # process's POSIX locks. Only open our own descriptor on first creation.
        try:
            os.close(os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_RDWR | os.O_NOFOLLOW, 0o600))
        except FileExistsError:
            pass
        info = self.path.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or
                info.st_uid != os.getuid() or info.st_mode & 0o077):
            raise PermissionError('unsafe card database')
        with closing(sqlite3.connect(self.path, timeout=4)) as db, db:
            db.row_factory = sqlite3.Row
            # Readers of a newly created database also serialize initialization.
            init = db.execute('PRAGMA user_version').fetchone()[0] == 0
            db.execute('BEGIN IMMEDIATE' if write or init else 'BEGIN')
            if init:
                for statement in _SCHEMA:
                    db.execute(statement)
                db.execute('PRAGMA user_version=1')
            yield db

    def publish(self, slug, doc, ttl=0):
        from card_catalog import project
        _slug(slug)
        if not _integer(ttl, 0, 31536000):
            raise ValueError('invalid ttl')
        projected = project(doc)
        rows = projected['rows']
        if not isinstance(rows, list) or not 1 <= len(rows) <= 12:
            raise ValueError('invalid row count')
        body = json.dumps(rows, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)
        source = hashlib.sha256(json.dumps([ttl, projected['summary'], body]).encode()).hexdigest()
        with self._transaction(True) as db:
            now = int(time.time())
            expires = now + ttl if ttl else 0
            db.execute('DELETE FROM cards WHERE expires_at != 0 AND expires_at <= ?', (now,))
            current = db.execute('SELECT source FROM cards WHERE card=?', (slug,)).fetchone()
            if current and current['source'] == source:
                # Republishing the same projection renews the lease without
                # resetting values already confirmed by a person.
                db.execute('UPDATE cards SET expires_at=? WHERE card=?', (expires, slug))
            else:
                revision = secrets.token_hex(8)
                meta = dict(card=slug, revision=revision, summary=projected['summary'])
                for page in range(1, (len(rows)+2)//3 + 1):
                    _page(meta, rows, 2147483647, 2147483647, page)
                db.execute('''INSERT INTO cards(card,revision,summary,body,row_count,source,expires_at)
                    VALUES(?,?,?,?,?,?,?) ON CONFLICT(card) DO UPDATE SET
                    revision=excluded.revision, summary=excluded.summary, body=excluded.body,
                    row_count=excluded.row_count, source=excluded.source, expires_at=excluded.expires_at''',
                    (slug, revision, projected['summary'], body, len(rows), source, expires))
            return dict(db.execute(f'SELECT {_META} FROM cards WHERE card=?', (slug,)).fetchone())

    def list(self):
        with self._transaction() as db:
            return [dict(row) for row in db.execute(f'SELECT {_META} FROM cards '
                    'WHERE expires_at=0 OR expires_at>? ORDER BY seq', (int(time.time()),))]

    def remove(self, slug):
        _slug(slug)
        with self._transaction(True) as db:
            return db.execute('DELETE FROM cards WHERE card=?', (slug,)).rowcount == 1

    def events(self, after=0, limit=50, slug=None):
        if not _integer(after, 0, 2**63-1) or not _integer(limit, 1, 100):
            raise ValueError('invalid event cursor or limit')
        sql = 'SELECT * FROM events WHERE id>?'
        params = [after]
        if slug is not None:
            _slug(slug)
            sql += ' AND card=?'
            params.append(slug)
        with self._transaction() as db:
            return [dict(row, value=json.loads(row['value'])) for row in
                    db.execute(sql+' ORDER BY id LIMIT ?', (*params, limit))]

    def panel(self, index=1, page=1):
        with self._transaction() as db:
            now = int(time.time())
            count = db.execute('SELECT count(*) FROM cards WHERE expires_at=0 OR expires_at>?', (now,)).fetchone()[0]
            if not count:
                return _page(dict(revision='empty', card='', summary='暂无卡片'), [], 1, 0, 1)
            if not _integer(index, 1, count):
                index = page = 1
            meta = db.execute('SELECT card,revision,summary,body FROM cards '
                              'WHERE expires_at=0 OR expires_at>? ORDER BY seq LIMIT 1 OFFSET ?',
                              (now, index-1)).fetchone()
            return _page(meta, json.loads(meta['body']), index, count, page)

    @staticmethod
    def _valid_args(args):
        return (set(args) == {'r', 'i', 'v'} and isinstance(args['r'], str) and
                re.fullmatch('[0-9a-f]{16}', args['r']) and _integer(args['i'], 1, 12))

    @staticmethod
    def _target(db, args, now):
        card = db.execute('SELECT card,body FROM cards WHERE revision=? AND (expires_at=0 OR expires_at>?)',
                          (args['r'], now)).fetchone()
        if not card:
            raise ActionError('denied')
        rows = json.loads(card['body'])
        if args['i'] > len(rows):
            raise ActionError('denied')
        row = rows[args['i']-1]
        if (not _valid_value(row, args['v']) or not _ID.fullmatch(row.get('action', '')) or
                not _ID.fullmatch(row.get('id', ''))):
            raise ActionError('denied')
        return card['card'], rows, row

    def _summary(self, args):
        try:
            with self._transaction() as db:
                _, _, row = self._target(db, args, int(time.time()))
        except (sqlite3.Error, OSError) as exc:
            raise ActionError('unavailable') from exc
        value = args['v']
        if row['kind'] == 'selector':
            value = row['options'][value-1]
        elif row['kind'] == 'switch':
            value = '开' if value else '关'
        elif row['kind'] == 'button':
            value = '提交'
        return f"{row['label']} → {value}"

    def _confirm(self, args):
        # Recheck inside the same write transaction as both mutations. A second
        # nonce or process racing this one can never consume the same revision.
        with self._transaction(True) as db:
            now = int(time.time())
            slug, rows, row = self._target(db, args, now)
            cursor = db.execute('''INSERT INTO events(card,revision,row,component,action,value,created_at)
                                VALUES(?,?,?,?,?,?,?)''', (slug, args['r'], args['i'], row['id'],
                                row['action'], json.dumps(args['v']), now))
            if row['kind'] != 'button':
                row['value'] = args['v']
            revision = secrets.token_hex(8)
            db.execute('UPDATE cards SET revision=?,body=? WHERE card=?',
                       (revision, json.dumps(rows, ensure_ascii=False, separators=(',', ':')), slug))
            return dict(event=cursor.lastrowid, revision=revision)

    def register(self, registry):
        registry.register('action.cards', self._valid_args, self._confirm, self._summary)
