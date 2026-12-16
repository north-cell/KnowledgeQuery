from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from config.config_info import settings
from core.auth.jwt import get_current_user
from services.agent import RunError, service
from services.agent.events import stream

router = APIRouter()


class CreateRun(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    content: str = Field(min_length=1, max_length=2000)
    client_request_id: str = Field(min_length=1, max_length=128)
    model: str | None = Field(default=None, max_length=200)


async def run_error(request, exc):
    return JSONResponse({'error': {'code': exc.code}}, status_code=exc.status)


@router.post('/sessions/{sid}/runs', status_code=202)
async def create(sid: int, body: CreateRun, user=Depends(get_current_user)):
    model = 'demo' if settings.AGENT_DEMO else settings.AIHUBMIX_MODEL
    if body.model is not None and body.model != model:
        raise RunError(422, 'unsupported_model')
    return service.create(user.user_id, sid, body.content, body.client_request_id, model)


@router.get('/runs/{rid}')
async def detail(rid: str, user=Depends(get_current_user)):
    return service.detail(user.user_id, rid)


@router.post('/runs/{rid}/cancel')
async def cancel(rid: str, user=Depends(get_current_user)):
    return service.cancel(user.user_id, rid)


@router.get('/runs/{rid}/events')
async def events(rid: str, after: int = Query(0, ge=0), user=Depends(get_current_user)):
    batch = service.read(user.user_id, rid, after)
    return StreamingResponse(stream(service, user.user_id, rid, after, batch),
                             media_type='text/event-stream',
                             headers={'Cache-Control':'no-store', 'X-Accel-Buffering':'no'})
