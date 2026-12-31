from fastapi import APIRouter, Depends, HTTPException, status, BackgroundTasks, Request
from fastapi.responses import Response, StreamingResponse
from services.chat.images import stream_payload, require_vision, prepare_image, read_image, delete_images
from services.chat.audio import read_audio, require_asr, transcribe
from sqlalchemy.orm import Session
from core.databases import get_db
from core.auth.jwt import get_current_user, TokenData
from pydantic import BaseModel, Field, field_validator
from core.databases import ChatSession
from config.config_info import settings
from services.agent import history, RunError, service, selected_knowledge
from services.agent.events import stream as run_stream
from uuid import uuid4
from typing import Literal, Optional
import time  # 添加time模块导入
import asyncio  # 添加asyncio模块导入
from services.chat import (
    create_chat_session, 
    get_user_chat_sessions, 
    get_chat_session, 
    delete_chat_session, 
    update_chat_session,
    send_message,
    send_streaming_message
)

router = APIRouter()


@router.post('/audio/transcribe', dependencies=[Depends(get_current_user)])
async def transcribe_recording(request: Request):
    require_asr()
    return await transcribe(await read_audio(request))

# 定义请求/响应模型
class ChatSessionCreate(BaseModel):
    title: str = "新对话"
    type: Literal[1, 2, 3, 5] = 5

    @field_validator('type', mode='before')
    @classmethod
    def strict_mode(cls, value):
        if type(value) is not int:
            raise ValueError('invalid session type')
        return value

class ChatSessionUpdate(BaseModel):
    title: str

class MessageCreate(BaseModel):
    content: str
    model: Optional[str] = None  # 添加可选的模型参数
    kb_id: str | None = Field(default=None, max_length=32)
    model_consent: bool = False
    source_mode: Literal['auto', 'public_kb', 'overseas_kg', 'personal_kb'] | None = None

class MessageResponse(BaseModel):
    id: int
    content: str
    is_user: bool
    created_at: str

class ChatSessionResponse(BaseModel):
    id: int
    title: str
    type: int
    created_at: str
    updated_at: str

# 创建新聊天会话
@router.post("/sessions", summary="创建新聊天会话")
async def create_session(
    request: ChatSessionCreate, 
    current_user: TokenData = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    try:
        session = create_chat_session(db, current_user.user_id, request.title, request.type)
        return {
            "code": 200,
            "message": "创建成功",
            "data": {
                "id": session.id,
                "title": session.title,
                "type": session.type,
                "created_at": session.created_at,
                "updated_at": session.updated_at
            }
        }
    except HTTPException as e:
        return {
            "code": e.status_code,
            "message": e.detail,
            "data": None
        }
    except Exception as e:
        return {
            "code": 500,
            "message": f"创建失败: {str(e)}",
            "data": None
        }

# 获取用户的所有聊天会话
@router.get("/sessions", summary="获取用户聊天会话列表")
async def get_sessions(
    current_user: TokenData = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    try:
        sessions = get_user_chat_sessions(db, current_user.user_id)
        return {
            "code": 200,
            "message": "获取成功",
            "data": [
                {
                    "id": session.id,
                    "title": session.title,
                    "type": session.type,
                    "created_at": session.created_at,
                    "updated_at": session.updated_at
                } for session in sessions
            ]
        }
    except HTTPException as e:
        return {
            "code": e.status_code,
            "message": e.detail,
            "data": None
        }
    except Exception as e:
        return {
            "code": 500,
            "message": f"获取失败: {str(e)}",
            "data": None
        }

# 获取单个聊天会话及其消息
@router.get("/sessions/{session_id}", summary="获取聊天会话详情")
async def get_session(
    session_id: int,
    current_user: TokenData = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    try:
        result = get_chat_session(db, session_id, current_user.user_id)
        session = result["session"]
        messages = result["messages"]
        runs = history(db, session_id) if settings.AGENT_ENABLED else {}
        
        return {
            "code": 200,
            "message": "获取成功",
            "data": {
                "session": {
                    "id": session.id,
                    "title": session.title,
                    "type": session.type,
                    "created_at": session.created_at,
                    "updated_at": session.updated_at
                },
                "messages": [
                    {
                        "id": msg.id,
                        "content": msg.content,
                        "is_user": msg.is_user,
                        "created_at": msg.created_at,
                        **runs.get(msg.id, {})
                    } for msg in messages
                ]
            }
        }
    except HTTPException as e:
        return {
            "code": e.status_code,
            "message": e.detail,
            "data": None
        }
    except Exception as e:
        return {
            "code": 500,
            "message": f"获取失败: {str(e)}",
            "data": None
        }

# 删除聊天会话
@router.delete("/sessions/{session_id}", summary="删除聊天会话")
async def delete_session(
    session_id: int,
    current_user: TokenData = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    try:
        await delete_chat_session(db, session_id, current_user.user_id)
        return {
            "code": 200,
            "message": "删除成功",
            "data": None
        }
    except HTTPException as e:
        return {
            "code": e.status_code,
            "message": e.detail,
            "data": None
        }
    except Exception as e:
        return {
            "code": 500,
            "message": f"删除失败: {str(e)}",
            "data": None
        }

# 更新聊天会话标题
@router.put("/sessions/{session_id}", summary="更新聊天会话标题")
async def update_session(
    session_id: int,
    request: ChatSessionUpdate,
    current_user: TokenData = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    try:
        session = update_chat_session(db, session_id, current_user.user_id, request.title)
        return {
            "code": 200,
            "message": "更新成功",
            "data": {
                "id": session.id,
                "title": session.title,
                "created_at": session.created_at,
                "updated_at": session.updated_at
            }
        }
    except HTTPException as e:
        return {
            "code": e.status_code,
            "message": e.detail,
            "data": None
        }
    except Exception as e:
        return {
            "code": 500,
            "message": f"更新失败: {str(e)}",
            "data": None
        }

def reject_archived_session(db, sid, uid):
    if db.query(ChatSession.id).filter_by(id=sid, user_id=uid, type=4).first():
        raise RunError(409, "session_archived")


def authorize_knowledge(db, sid, uid, request):
    session = db.query(ChatSession).filter_by(id=sid, user_id=uid).first()
    if not session:
        raise RunError(404, 'not_found')
    kid = selected_knowledge(session.type, request.source_mode, request.kb_id)
    if kid:
        return service.knowledge.snapshot(db, uid, kid, request.model_consent, lock=True)


# 发送消息并获取AI回复
@router.post("/sessions/{session_id}/messages", summary="发送消息")
async def create_message(
    session_id: int,
    request: MessageCreate,
    current_user: TokenData = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    reject_archived_session(db, session_id, current_user.user_id)
    passages = authorize_knowledge(db, session_id, current_user.user_id, request)
    try:
        result = await send_message(db, session_id, current_user.user_id, request.content,
                                    kb_id=request.kb_id, source_mode=request.source_mode, passages=passages)
        user_message = result["user_message"]
        ai_message = result["ai_message"]
        
        return {
            "code": 200,
            "message": "发送成功",
            "data": {
                "user_message": {
                    "id": user_message.id,
                    "content": user_message.content,
                    "is_user": user_message.is_user,
                    "created_at": user_message.created_at
                },
                "ai_message": {
                    "id": ai_message.id,
                    "content": ai_message.content,
                    "is_user": ai_message.is_user,
                    "created_at": ai_message.created_at
                }
            }
        }
    except HTTPException as e:
        return {
            "code": e.status_code,
            "message": e.detail,
            "data": None
        }
    except Exception as e:
        return {
            "code": 500,
            "message": f"发送失败: {str(e)}",
            "data": None
        }

@router.get('/images/{image_id}')
async def get_image(image_id: str, current_user: TokenData = Depends(get_current_user)):
    jpeg = await read_image(current_user.user_id, image_id)
    return Response(jpeg, media_type='image/jpeg', headers={
        'Cache-Control': 'private, max-age=86400', 'X-Content-Type-Options': 'nosniff', 'Vary': 'Authorization',
    })


# 发送消息并获取AI流式回复
@router.post("/sessions/{session_id}/stream", summary="发送消息并获取流式回复")
async def create_stream_message(
    session_id: int,
    http: Request,
    current_user: TokenData = Depends(get_current_user),
    db: Session = Depends(get_db),
    trace: bool = False
):
    request, raw = await stream_payload(http, MessageCreate)
    uid = current_user.user_id
    if raw is not None:
        mode = db.query(ChatSession.type).filter_by(id=session_id, user_id=uid).scalar()
        if mode is None:
            raise RunError(404, 'not_found')
        require_vision(mode)
        if not settings.AGENT_ENABLED:
            raise RunError(503, 'vision_unconfigured')
    else:
        reject_archived_session(db, session_id, uid)
    if (trace or raw is not None) and settings.AGENT_ENABLED:
        db.rollback()
        if not request.content.strip():
            raise RunError(422, 'invalid_request')
        jpeg, image = await prepare_image(raw, uid) if raw is not None else (None, None)
        try:
            run = service.create(uid, session_id, request.content, uuid4().hex,
                                 request.model or settings.AIHUBMIX_MODEL, legacy=True,
                                 kb_id=request.kb_id, model_consent=request.model_consent,
                                 source_mode=request.source_mode, image=image, jpeg=jpeg)
        except Exception:
            if image:
                await delete_images(uid, [image['id']])
            raise
        rid = run['run_id']
        batch = service.read(uid, rid, 0)
        return StreamingResponse(run_stream(service, uid, rid, 0, batch),
                                 media_type='text/event-stream',
                                 headers={'X-Run-ID':rid,'Cache-Control':'no-store','X-Accel-Buffering':'no'})
    passages = authorize_knowledge(db, session_id, current_user.user_id, request)
    try:
        # 保存用户消息并获取流式响应
        async def event_generator():
            # 发送开始标记，帮助前端识别响应开始
            yield f"data: [START]\n\n"
            
            # 传递模型参数，生成流式响应
            async for chunk in send_streaming_message(
                db, session_id, current_user.user_id, request.content, model=request.model,
                kb_id=request.kb_id, source_mode=request.source_mode, passages=passages
            ):
                if chunk:
                    yield f"data: {chunk}\n\n"
            
            # 发送结束标记，帮助前端识别响应结束
            yield f"data: [DONE]\n\n"
        
        # 设置正确的响应头，确保浏览器不缓存流
        return StreamingResponse(
            event_generator(), 
            media_type="text/event-stream",
            headers={
                'Cache-Control': 'no-cache, no-transform, must-revalidate',
                'Connection': 'keep-alive',
                'Content-Type': 'text/event-stream',
                'X-Accel-Buffering': 'no',  # 禁用Nginx的缓冲
                'Transfer-Encoding': 'chunked'
            }
        )
    except HTTPException as e:
        return {
            "code": e.status_code,
            "message": e.detail,
            "data": None
        }
    except Exception as e:
        return {
            "code": 500,
            "message": f"发送失败: {str(e)}",
            "data": None
        }
