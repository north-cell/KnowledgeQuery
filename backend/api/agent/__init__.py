from fastapi import APIRouter, Depends, Query, Response
from fastapi.responses import JSONResponse, StreamingResponse

from core.auth.jwt import get_current_user
from services.agent import service
from services.agent.events import stream

router = APIRouter()


async def run_error(request, exc):
    return JSONResponse({'error': {'code': exc.code}}, status_code=exc.status)


@router.get('/sessions/{sid}/documents')
async def documents(sid: int, user=Depends(get_current_user)):
    return service.list_documents(user.user_id, sid)


@router.delete('/sessions/{sid}/documents/{document_id}', status_code=204)
async def remove_document(sid: int, document_id: str, user=Depends(get_current_user)):
    service.delete_document(user.user_id, sid, document_id)
    return Response(status_code=204)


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
