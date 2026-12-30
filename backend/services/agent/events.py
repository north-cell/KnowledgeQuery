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


VISION_FIELDS = ('is_relic', 'scene_type', 'image_quality', 'confidence', 'label_text', 'candidate_names',
                 'category', 'dynasty_guess', 'material', 'museum_hint', 'search_query', 'summary',
                 'visual_features', 'non_relic_reason')


def trace_payload(kind, payload, active_tools):
    name = payload.get('name')
    keys = {
        'vision.analyzed': VISION_FIELDS,
        'query.rewritten': ('original', 'rewritten', 'changed', 'history_turns'),
        'route.decided': ('source_mode', 'route', 'sources', 'reason', 'fallback'),
        'decision.finished': ('name',),
        'answer.validated': ('hits',),
        'context.ready': ('count',),
        'context.retrieved': ('count',),
        'evidence.ready': ('evidence',),
        'answer.delta': ('text',),
        'tool.started': ('name',),
        'tool.finished': ('name', 'status', 'hits', 'error_code'),
        'run.failed': ('error_code',),
    }.get(kind, ())
    if kind == 'tool.started':
        active_tools.add(name)
    elif kind == 'tool.finished':
        active_tools.discard(name)
        if name == 'vlm.analyze':
            keys += VISION_FIELDS
        elif name == 'search_docs':
            keys += ('documents', 'scope')
        elif name in ('cypher.generate', 'neo4j.query'):
            keys += ('cypher', 'result')
    return {key: payload[key] for key in keys if key in payload}
