import asyncio
import json
from datetime import datetime, timezone, timedelta
from time import monotonic

from core.databases.agent import Event

ACTIVE = ('queued', 'running')
TTL = timedelta(hours=24)


def append(db, run, kind, payload):
    run.last_seq += 1
    db.add(Event(run_id=run.id, seq=run.last_seq, type=kind,
                 payload_json=payload, created_at=datetime.now(timezone.utc).replace(tzinfo=None)))


def public(event):
    return dict(v=1, run_id=event.run_id, seq=event.seq, type=event.type,
                payload=event.payload_json)


async def stream(service, uid, rid, after, batch):
    heartbeat = monotonic()

    while True:
        frames, done = batch
        for frame in frames:
            after = frame['seq']
            data = json.dumps(frame, ensure_ascii=False, separators=(',', ':'))
            yield f"id: {after}\nevent: {frame['type']}\ndata: {data}\n\n"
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
