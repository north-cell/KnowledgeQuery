import asyncio
import logging
from datetime import datetime, timezone
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from config.config_info import settings
from core.agent.contracts import AgentError
from core.databases.knowledge import KnowledgeDocument
from services.agent import RunError, generate_answer
from services.agent.events import sse, trace_payload
from services.guest.limiter import GuestLimiter
from services.chat.images import stream_payload, prepare_image, require_vision
from services.chat.audio import read_audio, require_asr, transcribe
from core.llm.audio import asr_enabled
from services.knowledgebase import knowledge, KnowledgeError
from core.llm.router import normalize_rewrite_history

router = APIRouter()
limiter = GuestLimiter(settings.GUEST_DAILY_LIMIT, settings.GUEST_IP_DAILY_LIMIT,
                       settings.GUEST_VISION_DAILY_LIMIT, settings.GUEST_VISION_IP_DAILY_LIMIT,
                       settings.GUEST_ASR_DAILY_LIMIT, settings.GUEST_ASR_IP_DAILY_LIMIT)


class Turn(BaseModel):
    model_config = ConfigDict(extra='forbid')
    role: Literal['user', 'assistant']
    content: str


class Question(BaseModel):
    model_config = ConfigDict(extra='forbid')
    session_type: Literal[1, 2, 3, 5]
    source_mode: Literal['auto', 'public_kb', 'overseas_kg'] = 'auto'

    content: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=800)]
    history: list[Turn] = Field(default_factory=list)

    @field_validator('session_type', mode='before')
    @classmethod
    def strict_mode(cls, value):
        if type(value) is not int:
            raise ValueError('invalid session type')
        return value

    @field_validator('history')
    @classmethod
    def recent(cls, turns):
        return [Turn(**item) for item in normalize_rewrite_history([t.model_dump() for t in turns])]


def identity(request: Request):
    try:
        guest = UUID(request.headers.get('X-Guest-Id', ''))
    except ValueError:
        raise RunError(400, 'invalid_guest_id') from None
    return guest, request.client.host if request.client else 'unknown'


def headers(quota):
    return {'X-Guest-Remaining': str(quota['remaining']), 'X-Guest-Limit': str(quota['limit']),
            'X-Guest-Vision-Limit': str(quota['vision_limit']),
            'X-Guest-Vision-Remaining': str(quota['vision_remaining']),
            'X-Guest-Reset-At': quota['reset_at'], 'Cache-Control': 'no-store'}


def asr_headers(quota):
    return {'X-Guest-ASR-Limit': str(quota['asr_limit']),
            'X-Guest-ASR-Remaining': str(quota['asr_remaining']), 'Cache-Control': 'no-store'}


def asr_failure(exc, quota):
    return JSONResponse({'error': {'code': exc.code}}, status_code=exc.status, headers=asr_headers(quota))


def exhausted(quota):
    if quota['remaining']:
        return JSONResponse({'error': dict(code='guest_vision_quota_exceeded', **quota,
                             message='今日免费识图次数已用完，仍可继续文字提问或登录使用')},
                            status_code=429, headers=headers(quota))
    return JSONResponse({'error': dict(code='guest_quota_exceeded', message='今日免费体验次数已用完，请登录后继续使用',
                                       limit=quota['limit'], remaining=0, reset_at=quota['reset_at'])},
                        status_code=429, headers=headers(quota))


@router.get('/quota')
async def get_quota(client=Depends(identity)):
    quota = await limiter.quota(*client)
    return JSONResponse(dict(quota, vision_enabled=bool(settings.VLM_MODEL.strip()),
                             asr_enabled=asr_enabled()), headers={**headers(quota), **asr_headers(quota)})


@router.post('/audio/transcribe')
async def transcribe_guest_recording(request: Request, client=Depends(identity)):
    try:
        require_asr()
        allowed, quota = await limiter.check_asr(*client)
        if not allowed:
            return asr_failure(RunError(429, 'guest_asr_quota_exceeded'), quota)
        audio = await read_audio(request)
    except RunError as exc:
        return asr_failure(exc, await limiter.asr_quota(*client))

    charged_day, quota = await limiter.charge_asr(*client)
    if charged_day is None:
        return asr_failure(RunError(429, 'guest_asr_quota_exceeded'), quota)
    try:
        result = await transcribe(audio)
    except RunError as exc:
        return asr_failure(exc, await limiter.refund_asr(*client, charged_day=charged_day))
    except asyncio.CancelledError:
        await limiter.refund_asr(*client, charged_day=charged_day)
        raise
    return JSONResponse(result, headers=asr_headers(await limiter.asr_quota(*client)))


def public_snapshot(preflight=False):
    with knowledge.db() as db:
        if preflight:
            # Auto may never need documents. Defer loading text and checking vector IDs.
            knowledge.access(db, 0, 'public')
            if knowledge.mode != 'lexical' and db.query(KnowledgeDocument.id).filter_by(
                    kb_id='public', status='ready', dense_ready=False).first():
                raise KnowledgeError(409, 'index_not_ready')
            return
        return knowledge.snapshot(db, 0, 'public')


async def produce(queue, rid, question, passages, client, jpeg):
    answered = False
    seq = 0
    active_tools = set()

    async def trace(kind, **payload):
        nonlocal seq, answered
        if kind == 'answer.delta':
            answered = True
        payload = trace_payload(kind, payload, active_tools)
        seq += 1
        at = datetime.now(timezone.utc).isoformat(timespec='milliseconds')
        await queue.put(sse(dict(v=1, run_id=rid, seq=seq, created_at=at, type=kind, payload=payload)))

    try:
        await trace('run.started')
        messages = [turn.model_dump() for turn in question.history]
        messages.append(dict(role='user', content=question.content))
        await generate_answer(question.session_type, messages, settings.AIHUBMIX_MODEL,
                              trace, passages, knowledge.search, kb_id='public',
                              source_mode=question.source_mode, jpeg=jpeg)
        await trace('run.completed')
    except Exception as exc:
        code = exc.code if isinstance(exc, AgentError) else 'generation_failed'
        if jpeg is not None and not answered and code.startswith('vision_'):
            await limiter.refund(*client, vision=True)
        logging.getLogger(__name__).warning('Guest run %s failed (%s)', rid, type(exc).__name__)
        for name in sorted(active_tools):
            await trace('tool.finished', name=name, status='timeout' if 'timeout' in code else 'error')
        await trace('run.failed', error_code=code)
    await queue.put(None)


class GuestStream(StreamingResponse):
    """Own the reservation even if the client disconnects while sending headers."""
    def __init__(self, client, question, passages, quota, jpeg):
        self.guest = client[0]
        rid = 'guest_' + str(uuid4())
        queue = asyncio.Queue(maxsize=32)
        self.producer = asyncio.create_task(produce(queue, rid, question, passages, client, jpeg))
        super().__init__(self.frames(queue), media_type='text/event-stream',
                         headers={**headers(quota), 'X-Run-ID': rid, 'X-Accel-Buffering': 'no'})

    async def frames(self, queue):
        while True:
            try:
                frame = await asyncio.wait_for(queue.get(), timeout=10)
                if frame is None:
                    return
                yield frame
            except TimeoutError:
                yield ': heartbeat\n\n'

    async def __call__(self, scope, receive, send):
        try:
            await super().__call__(scope, receive, send)
        finally:
            self.producer.cancel()
            try:
                await asyncio.gather(self.producer, return_exceptions=True)
            finally:
                await limiter.release(self.guest)


@router.post('/stream')
async def stream(request: Request, client=Depends(identity)):
    question, raw = await stream_payload(request, Question)
    vision = raw is not None
    if vision:
        require_vision(question.session_type)
    guest, ip = client
    error, quota = await limiter.reserve(guest, ip, vision=vision)
    if error == 'guest_stream_busy':
        return JSONResponse({'error': dict(code=error, message='当前有回答正在生成，请稍候或先终止当前回答')},
                            status_code=409)
    if error:
        return exhausted(quota)
    started = False
    try:
        jpeg = memoryview((await prepare_image(raw))[0]) if vision else None
        del raw
        # Locked sources must have a usable snapshot before the debit.
        passages = None
        auto = question.session_type == 5 and question.source_mode == 'auto'
        if question.session_type == 2 or (question.session_type == 5 and question.source_mode == 'public_kb'):
            passages = await asyncio.to_thread(public_snapshot)
        elif auto:
            try:
                await asyncio.to_thread(public_snapshot, preflight=True)
                passages = public_snapshot
            except KnowledgeError as exc:
                if exc.code not in ('index_not_ready', 'knowledge_not_found'):
                    raise
        if await request.is_disconnected():
            return JSONResponse({'error': {'code': 'client_disconnected'}}, status_code=499)
        charged, quota = await limiter.charge(guest, ip, vision=vision)
        if not charged:
            return exhausted(quota)
        response = GuestStream(client, question, passages, quota, jpeg)
        started = True
        return response
    finally:
        if not started:
            await limiter.release(guest)
