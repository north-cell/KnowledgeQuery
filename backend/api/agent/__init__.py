import asyncio
from fastapi import APIRouter, Depends, Query, UploadFile, File, Response
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from config.config_info import settings
from core.auth.jwt import get_current_user
from services.agent import RunError, service
from services.agent.events import stream
from core.rag.documents import parse_document, DocumentError, MAX_FILE_BYTES

router = APIRouter()


class CreateRun(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    content: str = Field(min_length=1, max_length=2000)
    client_request_id: str = Field(min_length=1, max_length=128)
    model: str | None = Field(default=None, max_length=200)
    kb_id: str | None = Field(default=None, max_length=32)
    model_consent: bool = False


async def run_error(request, exc):
    return JSONResponse({'error': {'code': exc.code}}, status_code=exc.status)


@router.get('/sessions/{sid}/documents')
async def documents(sid: int, user=Depends(get_current_user)):
    return service.list_documents(user.user_id, sid)


@router.post('/sessions/{sid}/documents', status_code=201)
async def upload(sid: int, file: UploadFile = File(...), user=Depends(get_current_user)):
    service.list_documents(user.user_id, sid)
    try:
        data = await file.read(MAX_FILE_BYTES + 1)
        document = await asyncio.to_thread(parse_document, file.filename, data)
        return service.add_document(user.user_id, sid, document, len(data))
    except DocumentError as exc:
        raise RunError(exc.status, exc.code) from None
    finally:
        await file.close()


@router.delete('/sessions/{sid}/documents/{document_id}', status_code=204)
async def remove_document(sid: int, document_id: str, user=Depends(get_current_user)):
    service.delete_document(user.user_id, sid, document_id)
    return Response(status_code=204)


@router.post('/sessions/{sid}/runs', status_code=202)
async def create(sid: int, body: CreateRun, user=Depends(get_current_user)):
    model = 'demo' if settings.AGENT_DEMO else settings.AIHUBMIX_MODEL
    if body.model is not None and body.model != model:
        raise RunError(422, 'unsupported_model')
    if not body.kb_id and model != 'demo' and not body.model_consent:
        raise RunError(403, 'model_consent_required')
    return service.create(user.user_id, sid, body.content, body.client_request_id, model,
                          kb_id=body.kb_id, model_consent=body.model_consent)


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
