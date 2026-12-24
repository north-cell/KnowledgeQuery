import asyncio
from fastapi import APIRouter, Depends, File, UploadFile, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field
from core.auth.jwt import get_current_user
from core.rag.documents import DocumentError, parse_document
from core.rag.public import PUBLIC_SOURCE, LEGACY_PUBLIC_SOURCE, parse_public
from services.knowledgebase import knowledge, MAX_BYTES

router = APIRouter()

class CreateKnowledge(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=100)


@router.get('/')
def get_knowledge_bases(user=Depends(get_current_user)):
    return dict(code=200, message='获取成功', data=knowledge.list(user.user_id), mode=knowledge.mode)


@router.post('/', status_code=201)
def create(body: CreateKnowledge, user=Depends(get_current_user)):
    return knowledge.create(user.user_id, body.name)


@router.delete('/{kid}', status_code=204)
def remove_base(kid: str, user=Depends(get_current_user)):
    knowledge.delete_base(user.user_id, kid)
    return Response(status_code=204)


@router.get('/{kid}/documents')
def documents(kid: str, user=Depends(get_current_user)):
    return knowledge.documents(user.user_id, kid)


@router.post('/{kid}/documents', status_code=201)
async def upload(kid: str, file: UploadFile = File(...), user=Depends(get_current_user)):
    try:
        with knowledge.db() as db:
            knowledge.access(db, user.user_id, kid, write=True)
        data = await file.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise DocumentError('file_too_large', 413)
        if kid == 'public' and file.filename in (PUBLIC_SOURCE.name, LEGACY_PUBLIC_SOURCE.name):
            source = parse_public(file.filename, data)
        else:
            source = await asyncio.to_thread(parse_document, file.filename, data)
        return await asyncio.to_thread(knowledge.ingest, user.user_id, kid, source, len(data))
    except DocumentError as exc:
        raise HTTPException(exc.status, detail=exc.code) from None
    except (UnicodeError, ValueError):
        raise HTTPException(422, detail='invalid_document') from None
    finally:
        await file.close()


@router.get('/{kid}/documents/{did}/chunks')
def preview(kid: str, did: str, user=Depends(get_current_user)):
    return knowledge.preview(user.user_id, kid, did)


@router.delete('/{kid}/documents/{did}', status_code=204)
def remove(kid: str, did: str, user=Depends(get_current_user)):
    knowledge.delete(user.user_id, kid, did)
    return Response(status_code=204)
