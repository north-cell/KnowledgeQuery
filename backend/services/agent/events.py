import asyncio
import json
from datetime import datetime, timezone, timedelta
from time import monotonic

from core.databases.agent import Event

ACTIVE = ('queued', 'running')
TTL = timedelta(hours=24)


def append(db, run, kind, payload):
    run.last_seq += 1
    # MySQL DATETIME in the original schema stores whole seconds.
    now = datetime.now(timezone.utc)
    db.add(Event(run_id=run.id, seq=run.last_seq, type=kind,
                 payload_json={**payload, '_at': now.isoformat(timespec='milliseconds')},
                 created_at=now.replace(tzinfo=None)))


def public(event):
    payload = event.payload_json.copy()
    at = payload.pop('_at', event.created_at.isoformat() + 'Z')
    return dict(created_at=at, v=1, run_id=event.run_id, seq=event.seq, type=event.type,
                payload=payload)


def sse(frame):
    data = json.dumps(frame, ensure_ascii=False, separators=(',', ':'))
    return f"id: {frame['seq']}\nevent: {frame['type']}\ndata: {data}\n\n"


async def stream(service, uid, rid, after, batch):
    heartbeat = monotonic()

    while True:
        frames, done = batch
        for frame in frames:
            after = frame['seq']
            yield sse(frame)
        if done:
            return
        if monotonic() - heartbeat >= 10:
            yield ': heartbeat\n\n'
            heartbeat = monotonic()
        await asyncio.sleep(.25)
        try:
            batch = service.read(uid, rid, after)
        except LookupError:
            return
