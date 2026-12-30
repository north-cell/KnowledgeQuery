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
from services.agent import RunError, generate_answer
from services.agent.events import sse
from services.guest.limiter import GuestLimiter
from services.knowledgebase import knowledge

router = APIRouter()
limiter = GuestLimiter(settings.GUEST_DAILY_LIMIT, settings.GUEST_IP_DAILY_LIMIT)


class Turn(BaseModel):
    model_config = ConfigDict(extra='forbid')
    role: Literal['user', 'assistant']
    content: str = Field(min_length=1, max_length=4000)


class Question(BaseModel):
    model_config = ConfigDict(extra='forbid')
    session_type: int = Field(strict=True, ge=1, le=3)
    content: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=800)]
    history: list[Turn] = Field(default_factory=list)

    @field_validator('history')
    @classmethod
    def recent(cls, turns):
        turns = turns[-6:]
        if sum(len(turn.content) for turn in turns) > 4000:
            raise ValueError('history exceeds 4000 characters')
        return turns


def identity(request: Request):
    try:
        guest = UUID(request.headers.get('X-Guest-Id', ''))
    except ValueError:
        raise RunError(400, 'invalid_guest_id') from None
    return guest, request.client.host if request.client else 'unknown'


def headers(quota):
    return {'X-Guest-Remaining': str(quota['remaining']), 'X-Guest-Limit': str(quota['limit']),
            'X-Guest-Reset-At': quota['reset_at'], 'Cache-Control': 'no-store'}


def exhausted(quota):
    return JSONResponse({'error': dict(code='guest_quota_exceeded', message='今日免费体验次数已用完，请登录后继续使用',
                                       limit=quota['limit'], remaining=0, reset_at=quota['reset_at'])},
                        status_code=429, headers=headers(quota))


@router.get('/quota')
async def get_quota(client=Depends(identity)):
    quota = await limiter.quota(*client)
    return JSONResponse(quota, headers=headers(quota))


def public_snapshot():
    with knowledge.db() as db:
        return knowledge.snapshot(db, 0, 'public')


async def produce(queue, rid, question, passages):
    seq = 0
    active_tool = None

    async def trace(kind, **payload):
        nonlocal seq, active_tool
        if kind == 'tool.started':
            active_tool = payload['name']
        elif kind == 'tool.finished':
            active_tool = None
        seq += 1
        at = datetime.now(timezone.utc).isoformat(timespec='milliseconds')
        await queue.put(sse(dict(v=1, run_id=rid, seq=seq, created_at=at, type=kind, payload=payload)))

    try:
        await trace('run.started')
        messages = [turn.model_dump() for turn in question.history] if question.session_type == 1 else []
        messages.append(dict(role='user', content=question.content))
        await generate_answer(question.session_type, messages, settings.AIHUBMIX_MODEL,
                              trace, passages, knowledge.search, kb_id='public')
        await trace('run.completed')
    except Exception as exc:
        code = exc.code if isinstance(exc, AgentError) else 'generation_failed'
        logging.getLogger(__name__).warning('Guest run %s failed (%s)', rid, type(exc).__name__)
        if active_tool:
            await trace('tool.finished', name=active_tool, status='timeout' if 'timeout' in code else 'error')
        await trace('run.failed', error_code=code)
    await queue.put(None)


class GuestStream(StreamingResponse):
    """Own the reservation even if the client disconnects while sending headers."""
    def __init__(self, guest, question, passages, quota):
        self.guest = guest
        rid = 'guest_' + str(uuid4())
        queue = asyncio.Queue(maxsize=32)
        self.producer = asyncio.create_task(produce(queue, rid, question, passages))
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
async def stream(request: Request, question: Question, client=Depends(identity)):
    guest, ip = client
    error, quota = await limiter.reserve(guest, ip)
    if error == 'guest_stream_busy':
        return JSONResponse({'error': dict(code=error, message='当前有回答正在生成，请稍候或先终止当前回答')},
                            status_code=409)
    if error:
        return exhausted(quota)
    started = False
    try:
        # Reuse the checked snapshot so an index change cannot fail after the debit.
        passages = await asyncio.to_thread(public_snapshot) if question.session_type == 2 else None
        if await request.is_disconnected():
            return JSONResponse({'error': {'code': 'client_disconnected'}}, status_code=499)
        charged, quota = await limiter.charge(guest, ip)
        if not charged:
            return exhausted(quota)
        response = GuestStream(guest, question, passages, quota)
        started = True
        return response
    finally:
        if not started:
            await limiter.release(guest)
