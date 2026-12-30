"""Detail covers have their own library-wide preference, separate from list views."""
from __future__ import annotations
import asyncio
import json
from .database import now


class DetailCoverSettings:
    key = 'detail-cover-settings-v1'

    def __init__(self, db):
        self.db = db
        self.subscribers = set()
        self.closed = False

    def _read(self, con):
        row = con.execute('SELECT value FROM studio_settings WHERE key=?', (self.key,)).fetchone()
        try:
            value = json.loads(row[0]) if row else {}
            return {'hidden': value.get('hidden') if type(value.get('hidden')) is bool else True,
                    'version': max(0, int(value.get('version', 0))), 'updated_at': value.get('updated_at')}
        except (ValueError, TypeError, AttributeError):
            return {'hidden': True, 'version': 0, 'updated_at': None}

    def get(self):
        with self.db.connect() as con:
            return self._read(con)

    async def update(self, hidden):
        with self.db.connect() as con:
            con.execute('BEGIN IMMEDIATE')
            previous = self._read(con)
            value = {'hidden': hidden, 'version': previous['version'] + 1, 'updated_at': now()}
            con.execute('INSERT INTO studio_settings(key,value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',
                        (self.key, json.dumps(value, ensure_ascii=False)))
        for queue in tuple(self.subscribers):
            if queue.full():
                queue.get_nowait()
            queue.put_nowait(value)
        return value

    async def events(self, request):
        if self.closed:
            return
        queue = asyncio.Queue(maxsize=1)
        self.subscribers.add(queue)
        try:
            yield 'data: ' + json.dumps(self.get()) + '\n\n'
            while not self.closed and not await request.is_disconnected():
                try:
                    value = await asyncio.wait_for(queue.get(), timeout=15)
                except asyncio.TimeoutError:
                    yield ': keepalive\n\n'
                    continue
                if value is None:
                    break
                yield 'data: ' + json.dumps(value) + '\n\n'
        finally:
            self.subscribers.discard(queue)

    async def close(self):
        self.closed = True
        for queue in tuple(self.subscribers):
            if queue.full():
                queue.get_nowait()
            queue.put_nowait(None)


class SampleVisibilitySettings(DetailCoverSettings):
    """A separate library-wide preference; never inherits the cover setting value."""
    key = 'sample-visibility-settings-v1'


class ActorAvatarSettings(DetailCoverSettings):
    """Shared by the actor center and dossiers; independent of work images."""
    key = 'actor-avatar-settings-v1'
