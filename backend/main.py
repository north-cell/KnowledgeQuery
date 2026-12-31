import asyncio
import logging
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI, APIRouter
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from starlette.middleware.cors import CORSMiddleware

from api import AccountRouter, ChatRouter, KnowledgeBaseRouter, AgentRouter
from api.agent import run_error
from api.guest import router as GuestRouter
from services.agent import RunError, service
from config.config_info import settings
from services.knowledgebase import knowledge, KnowledgeError


async def expire_events():
    while True:
        await asyncio.sleep(600)
        try:
            if settings.AGENT_ENABLED:
                service.purge()
            await asyncio.to_thread(knowledge.cleanup_pending)
        except Exception as exc:
            logging.getLogger(__name__).warning('Background cleanup failed (%s)', type(exc).__name__)


@asynccontextmanager
async def lifespan(app):
    await asyncio.to_thread(knowledge.recover)
    if settings.AGENT_ENABLED:
        service.recover()
    cleanup = asyncio.create_task(expire_events())
    try:
        yield
    finally:
        tasks = [cleanup, *service.tasks.values()]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


app = FastAPI(lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in settings.DEV_ORIGINS.split(',')
                   if origin.strip().startswith(('http://', 'https://'))],
    allow_credentials=True,
    allow_methods=['GET', 'POST', 'PUT', 'PATCH', 'DELETE'],
    allow_headers=['Authorization', 'Content-Type', 'X-Guest-Id'],
    expose_headers=['X-Run-ID', 'X-Guest-Remaining', 'X-Guest-Limit', 'X-Guest-Reset-At',
                    'X-Guest-Vision-Limit', 'X-Guest-Vision-Remaining',
                    'X-Guest-ASR-Limit', 'X-Guest-ASR-Remaining'],
)
app.add_exception_handler(RunError, run_error)
app.add_exception_handler(KnowledgeError, run_error)


@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    if request.url.path.startswith('/v1/api/agent/'):
        return await run_error(request, RunError(422, 'invalid_request'))
    if request.url.path.startswith('/v1/api/account/'):
        # FastAPI's default validation payload echoes the rejected password.
        return JSONResponse(status_code=422, content={'detail': [
            {k: error[k] for k in ('loc', 'msg', 'type')} for error in exc.errors()]})
    return await request_validation_exception_handler(request, exc)


router = APIRouter()
router.include_router(AccountRouter, prefix='/account', tags=['account'])
router.include_router(GuestRouter, prefix='/chat/guest', tags=['guest'])
router.include_router(ChatRouter, prefix='/chat', tags=['chat'])
router.include_router(KnowledgeBaseRouter, prefix='/knowledgebase', tags=['knowledgebase'])
if settings.AGENT_ENABLED:
    router.include_router(AgentRouter, prefix='/agent', tags=['agent'])
app.include_router(router, prefix='/v1/api')


if __name__ == '__main__':
    uvicorn.run('main:app', host='127.0.0.1', port=9988, reload=True)
