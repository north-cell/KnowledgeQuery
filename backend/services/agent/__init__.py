import asyncio
import hashlib
import json
import logging
from datetime import datetime, timezone
from time import monotonic
from uuid import uuid4

from sqlalchemy import update, func
from core.databases import ChatSession, ChatMessage, SessionLocal
from core.databases.agent import Run, Event, Evidence, Document, RunGraph
from core.rag.citations import sanitize_graph_snapshot
from core.agent.runner import run_once
from core.agent.model import create_model, DemoModel
from config.config_info import settings
from core.agent.contracts import ToolContext, AgentError
from core.rag.documents import DocumentSource, MAX_DOCUMENTS
from core.databases.knowledge import RunKnowledge
from services.knowledgebase import knowledge, KnowledgeService, KnowledgeError, redact
from .events import ACTIVE, TTL, append, public, trace_payload

logger = logging.getLogger(__name__)


def make_model(name):
    return DemoModel() if name == "demo" else create_model(name, settings.AGENT_DECISION_MODE)


class RunError(LookupError):
    def __init__(self, status, code):
        self.status = status
        self.code = code


def owned(db, uid, rid):
    run = db.query(Run).join(ChatSession).filter(
        Run.id == rid, ChatSession.user_id == uid).first()
    if not run:
        raise RunError(404, 'not_found')
    return run


def summary(run):
    return dict(run_id=run.id, status=run.status)


def sources(db, rid):
    return [e.public() for e in db.query(Evidence).filter_by(run_id=rid).order_by(func.length(Evidence.ref), Evidence.ref)]


def history(db, sid):
    info = {}
    by_run = {}
    for entry in db.query(Evidence).join(Run).filter(Run.session_id == sid).order_by(func.length(Evidence.ref), Evidence.ref):
        by_run.setdefault(entry.run_id, []).append(entry.public())
    for run in db.query(Run).filter_by(session_id=sid):
        item = dict(**summary(run), error_code=run.error_code)
        info[run.user_message_id] = item.copy()
        if image := (run.usage_json or {}).get('image'):
            info[run.user_message_id]['image'] = image
        if run.assistant_message_id:
            info[run.assistant_message_id] = dict(**item, usage=run.usage_json, evidence=by_run.get(run.id, []))
    return info


def persist_sources(db, run, session_type):
    # The conditional terminal update owns this transaction. Replay the same
    # committed events even when cancel() ran outside the generation task.
    usage = {**(run.usage_json or {}), 'decision_mode': 'smart_router' if session_type == 5 else 'pipeline',
             'tool_statuses': {}}
    evidence, cypher, preview = [], '', None
    kinds = ('vision.analyzed', 'query.rewritten', 'route.decided', 'tool.finished', 'evidence.ready')
    for event in db.query(Event).filter(Event.run_id == run.id, Event.type.in_(kinds)).order_by(Event.seq):
        payload = event.payload_json
        if event.type == 'vision.analyzed':
            usage['vision'] = {k: v for k, v in payload.items() if k != '_at'}
        elif event.type == 'query.rewritten':
            usage.update(rewritten_query=payload['rewritten'], query_changed=payload['changed'])
        elif event.type == 'route.decided':
            usage.update({k: payload[k] for k in ('source_mode', 'route', 'sources', 'reason', 'fallback')})
        elif event.type == 'evidence.ready':
            evidence = payload['evidence']
        else:
            name = payload['name']
            usage['tool_statuses'][name] = payload['status']
            if name == 'search_docs' and payload.get('scope'):
                usage['kb_id'] = db.query(RunKnowledge.kb_id).filter_by(run_id=run.id).scalar()
            elif name == 'cypher.generate':
                cypher = payload.get('cypher', '')
            elif name == 'neo4j.query' and payload['status'] == 'ok':
                cypher = payload.get('cypher', cypher)
                preview = payload.get('result')
    store_evidence(db, run.id, evidence)
    usage.update(evidence_count=len(evidence), has_graph=False, graph_nodes=0, graph_edges=0)
    if cypher and preview and (preview.get('nodes') or preview.get('rows')):
        graph = sanitize_graph_snapshot(cypher, preview)
        result = graph['result']
        db.add(RunGraph(run_id=run.id, cypher=graph['cypher'], result_json=result))
        usage.update(has_graph=True, graph_nodes=len(result['nodes']), graph_edges=len(result['relationships']))
    run.usage_json = usage


def store_evidence(db, rid, evidence):
    for entry in evidence:
        fields = entry.copy()
        db.add(Evidence(run_id=rid, urls_json=fields.pop('urls'), **fields))


def selected_knowledge(session_type, source_mode, kb_id):
    if session_type == 5:
        if source_mode == 'personal_kb':
            if not kb_id or kb_id.strip().lower() in ('', 'public'):
                raise RunError(422, 'invalid_request')
            return kb_id
        if kb_id and kb_id != 'public':
            raise RunError(422, 'invalid_request')
        return 'public' if source_mode == 'public_kb' else None
    if session_type == 2:
        return kb_id or 'public'
    if kb_id and session_type != 4:
        raise RunError(422, 'invalid_request')
    return kb_id


async def generate_answer(session_type, messages, model, trace, passages, retriever, kb_id=None, source_mode=None, jpeg=None):
    from core.llm.router import answer_stream
    await trace('context.ready', count=len(messages))
    parts, buffer = [], ''
    last_emit = None
    async for chunk in answer_stream(session_type, messages, model, trace, passages, retriever, kb_id, source_mode, jpeg):
        if not chunk:
            continue
        parts.append(chunk)
        buffer += chunk
        if last_emit is None or len(buffer) >= 160 or monotonic() - last_emit >= .12:
            await trace('answer.delta', text=buffer)
            buffer, last_emit = '', monotonic()
    if buffer:
        await trace('answer.delta', text=buffer)
    answer = ''.join(parts)
    if not answer.strip():
        raise AgentError('empty_answer')
    return answer


class RunService:
    def __init__(self, factory):
        self.db = factory
        self.knowledge = knowledge if factory is SessionLocal else KnowledgeService(factory)
        self.tasks = {}

    def document_session(self, db, uid, sid, lock=False):
        query = db.query(ChatSession).filter_by(id=sid, user_id=uid, type=4)
        session = (query.with_for_update() if lock else query).first()
        if not session:
            raise RunError(404, 'not_found')
        if lock and db.query(Run.id).filter(Run.session_id == sid, Run.status.in_(ACTIVE)).first():
            raise RunError(409, 'run_active')
        return session

    def list_documents(self, uid, sid):
        with self.db() as db:
            self.document_session(db, uid, sid)
            return [doc.public() for doc in db.query(Document).filter_by(session_id=sid)
                    .order_by(Document.created_at, Document.id)]

    def add_document(self, uid, sid, source, size_bytes):
        with self.db.begin() as db:
            self.document_session(db, uid, sid, lock=True)
            documents = db.query(Document).filter_by(session_id=sid)
            if documents.filter_by(revision=source.revision).first():
                raise RunError(409, 'duplicate_document')
            if documents.count() >= MAX_DOCUMENTS:
                raise RunError(409, 'document_limit')
            doc = Document(id=source.id, session_id=sid, filename=source.filename,
                           revision=source.revision, size_bytes=size_bytes, chunks_json=source.chunks,
                           created_at=datetime.now(timezone.utc).replace(tzinfo=None))
            db.add(doc)
            return doc.public()

    def delete_document(self, uid, sid, document_id):
        with self.db.begin() as db:
            self.document_session(db, uid, sid, lock=True)
            doc = db.query(Document).filter_by(id=document_id, session_id=sid).first()
            if not doc:
                raise RunError(404, 'not_found')
            redact(db, doc.id)
            db.delete(doc)

    def create(self, uid, sid, content, key, model, legacy=False, kb_id=None, model_consent=False, source_mode=None,
               image=None, jpeg=None):
        request = [content, model] if kb_id is None else [content, model, kb_id, model_consent]
        if source_mode:
            request.append(source_mode)
        if image:
            request.append(image['id'])
        digest = hashlib.sha256(json.dumps(request).encode()).hexdigest()
        with self.db.begin() as db:
            session = db.query(ChatSession).filter(
                ChatSession.id == sid, ChatSession.user_id == uid,
                ChatSession.type.in_((1, 2, 3, 5) if legacy else (4,))).with_for_update().first()
            if not session:
                raise RunError(404, 'not_found')
            runs = db.query(Run).filter_by(session_id=sid)
            previous = runs.filter_by(client_request_id=key).first()
            if previous:
                if previous.request_hash != digest:
                    raise RunError(409, 'request_conflict')
                return summary(previous)
            if runs.filter(Run.status.in_(ACTIVE)).first():
                raise RunError(409, 'run_active')
            session_type = session.type
            documents = ()
            passages = None
            messages = []
            selected_kb = selected_knowledge(session_type, source_mode, kb_id)
            if selected_kb:
                try:
                    passages = self.knowledge.snapshot(db, uid, selected_kb,
                                                       model_consent or (session_type == 4 and model == 'demo'),
                                                       lock=True)
                except KnowledgeError as exc:
                    raise RunError(exc.status, exc.code) from None
            if legacy:
                if image and session_type != 5:
                    raise RunError(422, 'vision_requires_smart_mode')
                turns = (db.query(ChatMessage, Run.usage_json, Run.status)
                         .outerjoin(Run, Run.user_message_id == ChatMessage.id)
                         .filter(ChatMessage.session_id == sid)
                         .order_by(ChatMessage.created_at, ChatMessage.id))
                for msg, usage, status in turns:
                    if not msg.content or status == 'failed':
                        continue
                    clue = (usage or {}).get('vision', {}).get('summary')
                    prefix = f'[用户上传文物图识别线索：{clue}] ' if msg.is_user and clue else ''
                    messages.append(dict(role='user' if msg.is_user else 'assistant', content=prefix + msg.content))
                messages.append({'role': 'user', 'content': content})
            elif not selected_kb:
                if model != 'demo' and not model_consent:
                    raise RunError(403, 'model_consent_required')
                documents = tuple(DocumentSource(doc.id, doc.filename, doc.revision, doc.chunks_json)
                                  for doc in db.query(Document).filter_by(session_id=sid))
                if not documents:
                    raise RunError(409, 'documents_required')
            session.updated_at = func.now()
            first_turn = len(messages) <= 2 if legacy else not runs.first()
            if session.title in ('智能导览', '文档问答', '新对话', '新知识库问答', '新知识图谱问答', '新智能对话') and first_turn:
                session.title = content[:30]
            msg = ChatMessage(session_id=sid, content=content, is_user=True)
            db.add(msg)
            db.flush()
            rid = uuid4().hex
            db.add(Run(id=rid, session_id=sid, user_message_id=msg.id,
                       client_request_id=key, request_hash=digest, status='queued',
                       usage_json={'image': image} if image else {},
                       started_at=datetime.now(timezone.utc).replace(tzinfo=None), model=model))
            if selected_kb:
                db.flush()
                db.add(RunKnowledge(run_id=rid, kb_id=selected_kb))
        task = asyncio.create_task(self.execute(uid, rid, content, model, documents, session_type,
                                                messages, passages, kb_id=selected_kb, source_mode=source_mode, jpeg=jpeg))
        self.tasks[rid] = task
        task.add_done_callback(lambda _: self.tasks.pop(rid, None))
        return dict(run_id=rid, status='queued')

    def detail(self, uid, rid):
        with self.db() as db:
            run = owned(db, uid, rid)
            message = db.get(ChatMessage, run.assistant_message_id) if run.assistant_message_id else None
            question = db.get(ChatMessage, run.user_message_id)
            graph = db.get(RunGraph, rid)
            return dict(**summary(run), question=question.content, model=run.model,
                        started_at=run.started_at.isoformat() + 'Z',
                        ended_at=run.ended_at.isoformat() + 'Z' if run.ended_at else None,
                        session_id=run.session_id, session_type=db.get(ChatSession, run.session_id).type,
                        error_code=run.error_code,
                        graph=dict(cypher=graph.cypher, result=graph.result_json) if graph else None,
                        content=message.content if message else None, evidence=sources(db,rid),
                        usage=run.usage_json, **(run.answer_json or dict(claims=[], gaps=[])))

    def read(self, uid, rid, after):
        with self.db() as db:
            run = owned(db, uid, rid)
            if run.started_at < datetime.now(timezone.utc).replace(tzinfo=None) - TTL:
                raise RunError(410, 'events_expired')
            events = db.query(Event).filter(Event.run_id == rid, Event.seq > after).order_by(Event.seq)
            return [public(e) for e in events], run.status not in ACTIVE

    def cancel(self, uid, rid):
        with self.db() as db:
            owned(db, uid, rid)
        if self.finish(rid, 'cancelled'):
            self.stop(rid)
        with self.db() as db:
            return summary(owned(db, uid, rid))

    def stop(self, rid):
        task = self.tasks.get(rid)
        if task:
            task.cancel()

    def finish(self, rid, status, result=None, error=None, text=None):
        with self.db.begin() as db:
            won = db.execute(update(Run).where(Run.id == rid, Run.status.in_(ACTIVE))
                             .values(status=status, ended_at=datetime.now(timezone.utc).replace(tzinfo=None), error_code=error))
            if not won.rowcount:
                return False
            run = db.get(Run, rid)
            answer = None
            if status == 'completed' and text is not None:
                answer = text
            elif status == 'completed':
                evidence = result['evidence']
                store_evidence(db, rid, evidence)
                if evidence:
                    append(db, run, 'evidence.ready', dict(evidence=evidence))
                run.answer_json = dict(claims=result['claims'], gaps=result['gaps'])
                run.usage_json = dict(decision_mode=result['decision_mode'])
                lines = [c['text'] + ''.join(f'[{ref}]' for ref in c['refs'])
                         for c in result['claims']] + result['gaps']
                if not lines:
                    lines = ['资料不足']
                for i, line in enumerate(lines):
                    append(db, run, 'answer.delta', dict(text=('\n' if i else '') + line))
                answer = '\n'.join(lines)
            elif status == 'cancelled' and db.get(ChatSession,run.session_id).type != 4:
                # Keep the public text already delivered by a legacy streaming run.
                deltas = db.query(Event).filter_by(run_id=rid,type='answer.delta').order_by(Event.seq)
                partial = ''.join(event.payload_json.get('text','') for event in deltas)
                if partial:
                    answer = partial + '\n\n[用户已终止回答]'
            if answer is not None:
                if result is None:
                    persist_sources(db, run, db.get(ChatSession, run.session_id).type)
                msg = ChatMessage(session_id=run.session_id, is_user=False, content=answer)
                db.add(msg)
                db.flush()
                run.assistant_message_id = msg.id
            elif (run.usage_json or {}).get('image'):
                # A later generation failure must not discard a successful observation.
                persist_sources(db, run, 5)
            append(db, run, 'run.' + status, dict(error_code=error) if error else {})
            return True

    def public_for_run(self, uid, rid):
        # Auto routing must only pin a library when this run actually needs it.
        with self.db.begin() as db:
            passages = self.knowledge.snapshot(db, uid, 'public', lock=True)
            if not db.query(Run.id).filter_by(id=rid, status='running').with_for_update().first():
                raise asyncio.CancelledError
            db.add(RunKnowledge(run_id=rid, kb_id='public'))
            return passages

    async def execute(self, uid, rid, content, model, documents, session_type=4, messages=None,
                      passages=None, kb_id=None, source_mode=None, jpeg=None):
        active_tools = set()

        async def emit(kind, payload):
            fields = trace_payload(kind, payload, active_tools)
            with self.db.begin() as db:
                run = db.query(Run).filter_by(id=rid, status='running').with_for_update().first()
                if not run:
                    raise asyncio.CancelledError
                append(db, run, kind, fields)

        async def trace(kind, **payload):
            await emit(kind, payload)

        async def fail(error):
            for name in sorted(active_tools):
                await trace('tool.finished', name=name,
                            status='timeout' if 'timeout' in error else 'error')
            self.finish(rid, 'failed', error=error)

        try:
            with self.db.begin() as db:
                run = db.query(Run).filter_by(id=rid, status='queued').with_for_update().first()
                if not run:
                    return
                run.status = 'running'
                append(db, run, 'run.started', {})
            if session_type == 4:
                context = ToolContext(user_id=uid, allowed_kbs=frozenset({'uploads'}), documents=documents,
                                      passages=passages, retriever=self.knowledge.search if passages is not None else None)
                result = await asyncio.wait_for(run_once(content, make_model(model), context, emit), 60)
                self.finish(rid, 'completed', result)
            else:
                if session_type == 5 and (source_mode or 'auto') == 'auto':
                    passages = lambda: self.public_for_run(uid, rid)
                answer = await generate_answer(session_type, messages, model, trace,
                                               passages, self.knowledge.search, kb_id=kb_id,
                                               source_mode=source_mode, jpeg=jpeg)
                self.finish(rid, 'completed', text=answer)
        except AgentError as exc:
            await fail(exc.code)
        except TimeoutError:
            await fail('timeout')
        except Exception as exc:
            logger.warning('Agent run %s failed (%s)', rid, type(exc).__name__)
            await fail('generation_failed')

    def purge(self):
        with self.db.begin() as db:
            cutoff = datetime.now(timezone.utc).replace(tzinfo=None) - TTL
            expired = db.query(Run.id).filter(Run.started_at < cutoff, ~Run.status.in_(ACTIVE))
            db.query(Event).filter(Event.run_id.in_(expired)).delete(synchronize_session=False)

    def recover(self):
        with self.db() as db:
            ids = [r.id for r in db.query(Run.id).filter(Run.status.in_(ACTIVE))]
        for rid in ids:
            self.finish(rid, 'failed', error='interrupted')
        self.purge()


service = RunService(SessionLocal)
