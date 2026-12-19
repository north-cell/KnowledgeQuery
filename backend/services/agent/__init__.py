import asyncio
import hashlib
import json
import logging
from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import update, func
from core.databases import ChatSession, ChatMessage, SessionLocal
from core.databases.agent import Run, Event, Evidence
from core.agent.runner import run_once
from core.agent.model import create_model, DemoModel
from config.config_info import settings
from core.agent.contracts import ToolContext, AgentError
from .events import ACTIVE, TTL, append, public

logger = logging.getLogger(__name__)


def make_model(name):
    return DemoModel() if name == "demo" else create_model(name, settings.AGENT_DECISION_MODE)


class RunError(LookupError):
    def __init__(self, status, code):
        self.status = status
        self.code = code


def owned(db, uid, rid):
    run = db.query(Run).join(ChatSession).filter(
        Run.id == rid, ChatSession.user_id == uid, ChatSession.type == 4).first()
    if not run:
        raise RunError(404, 'not_found')
    return run


def summary(run):
    return dict(run_id=run.id, status=run.status)


def sources(db, rid):
    return [e.public() for e in db.query(Evidence).filter_by(run_id=rid).order_by(Evidence.ref)]


def history(db, sid):
    info = {}
    by_run = {}
    for entry in db.query(Evidence).join(Run).filter(Run.session_id == sid).order_by(Evidence.ref):
        by_run.setdefault(entry.run_id, []).append(entry.public())
    for run in db.query(Run).filter_by(session_id=sid):
        item = dict(**summary(run), error_code=run.error_code)
        info[run.user_message_id] = item
        if run.assistant_message_id:
            info[run.assistant_message_id] = dict(**item, evidence=by_run.get(run.id, []))
    return info


class RunService:
    def __init__(self, factory):
        self.db = factory
        self.tasks = {}

    def create(self, uid, sid, content, key, model):
        digest = hashlib.sha256(json.dumps([content, model]).encode()).hexdigest()
        with self.db.begin() as db:
            session = db.query(ChatSession).filter_by(
                id=sid, user_id=uid, type=4).with_for_update().first()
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
            session.updated_at = func.now()
            if session.title == '智能导览' and not runs.first():
                session.title = content[:30]
            msg = ChatMessage(session_id=sid, content=content, is_user=True)
            db.add(msg)
            db.flush()
            rid = uuid4().hex
            db.add(Run(id=rid, session_id=sid, user_message_id=msg.id,
                       client_request_id=key, request_hash=digest, status='queued',
                       started_at=datetime.now(timezone.utc).replace(tzinfo=None), model=model))
        task = asyncio.create_task(self.execute(uid, rid, content, model))
        self.tasks[rid] = task
        task.add_done_callback(lambda _: self.tasks.pop(rid, None))
        return dict(run_id=rid, status='queued')

    def detail(self, uid, rid):
        with self.db() as db:
            run = owned(db, uid, rid)
            message = db.get(ChatMessage, run.assistant_message_id) if run.assistant_message_id else None
            question = db.get(ChatMessage, run.user_message_id)
            return dict(**summary(run), question=question.content, model=run.model,
                        started_at=run.started_at.isoformat() + 'Z',
                        ended_at=run.ended_at.isoformat() + 'Z' if run.ended_at else None,
                        session_id=run.session_id, error_code=run.error_code,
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

    def finish(self, rid, status, result=None, error=None):
        with self.db.begin() as db:
            won = db.execute(update(Run).where(Run.id == rid, Run.status.in_(ACTIVE))
                             .values(status=status, ended_at=datetime.now(timezone.utc).replace(tzinfo=None), error_code=error))
            if not won.rowcount:
                return False
            run = db.get(Run, rid)
            if status == 'completed':
                evidence = result['evidence']
                for entry in evidence:
                    fields = entry.copy()
                    db.add(Evidence(run_id=rid, urls_json=fields.pop('urls'), **fields))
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
                msg = ChatMessage(session_id=run.session_id, is_user=False, content='\n'.join(lines))
                db.add(msg)
                db.flush()
                run.assistant_message_id = msg.id
            append(db, run, 'run.' + status, dict(error_code=error) if error else {})
            return True

    async def execute(self, uid, rid, content, model):
        async def emit(kind, payload):
            with self.db.begin() as db:
                run = db.query(Run).filter_by(id=rid, status='running').with_for_update().first()
                if not run:
                    raise asyncio.CancelledError
                append(db, run, kind, {k: payload[k] for k in ('name','status','hits','error_code') if k in payload})

        try:
            with self.db.begin() as db:
                run = db.query(Run).filter_by(id=rid, status='queued').with_for_update().first()
                if not run:
                    return
                run.status = 'running'
                append(db, run, 'run.started', {})
            context = ToolContext(user_id=uid)
            result = await asyncio.wait_for(run_once(content, make_model(model), context, emit), 60)
            self.finish(rid, 'completed', result)
        except AgentError as exc:
            self.finish(rid, 'failed', error=exc.code)
        except TimeoutError:
            self.finish(rid, 'failed', error='timeout')
        except Exception as exc:
            logger.warning('Guide run %s failed (%s)', rid, type(exc).__name__)
            self.finish(rid, 'failed', error='generation_failed')

    def purge(self):
        with self.db.begin() as db:
            db.query(Event).filter(Event.created_at < datetime.now(timezone.utc).replace(tzinfo=None) - TTL).delete()

    def recover(self):
        with self.db() as db:
            ids = [r.id for r in db.query(Run.id).filter(Run.status.in_(ACTIVE))]
        for rid in ids:
            self.finish(rid, 'failed', error='interrupted')
        self.purge()


service = RunService(SessionLocal)
