import asyncio
from core.rag.citations import build_graph_evidence
import os
import tempfile
import unittest
from uuid import uuid4
from unittest.mock import patch
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from core.databases import engine, ChatSession, ChatMessage, User
from core.databases.migrate_agent import migrate
from core.databases.agent import Run, Event, Evidence, Document, RunGraph
from core.databases.knowledge import RunKnowledge
from services.knowledgebase import KnowledgeService, KnowledgeError
from core.rag.documents import parse_document
from services.agent import RunService, RunError


class Runs(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        if os.environ.get('TEST_SQLITE') == '1':
            cls.setup_sqlite()
            return
        if engine.url.host not in ('localhost','127.0.0.1'):
            raise unittest.SkipTest('Local MySQL only')
        cls.name = 'test_guide_' + uuid4().hex
        with engine.begin() as conn:
            conn.exec_driver_sql('CREATE DATABASE ' + cls.name + ' CHARACTER SET utf8mb4')
        cls.addClassCleanup(cls.cleanup_db)
        cls.engine = create_engine(engine.url.set(database=cls.name))
        cls.db = sessionmaker(cls.engine)
        migrate(cls.engine)
        with cls.db.begin() as db:
            db.add(ChatSession(type=1, user_id=1, title='保留'))
            db.add(User(phone_number='13900000001', password='legacy',
                        name='旧用户', id_number='123456789012345678'))
        with cls.engine.begin() as conn:
            conn.exec_driver_sql("ALTER TABLE `user` MODIFY COLUMN `password` VARCHAR(32) NOT NULL")
            conn.exec_driver_sql("ALTER TABLE `user` MODIFY COLUMN `id_number` VARCHAR(18) NOT NULL COMMENT '身份证号'")
        for table in (RunKnowledge, RunGraph, Evidence, Event, Run, Document):
            table.__table__.drop(cls.engine)
        with cls.engine.begin() as conn:
            conn.execute(text('DELETE FROM agent_schema_versions'))
        migrate(cls.engine)
        migrate(cls.engine)
        with cls.db() as db:
            assert db.get(ChatSession, 1).title == '保留'
            assert db.query(User).filter_by(phone_number='13900000001').one().id_number == '123456789012345678'

    @classmethod
    def setup_sqlite(cls):
        # Disposable DB for environments where MySQL DDL is prohibited.
        from sqlalchemy import MetaData, event, DefaultClause
        from core.databases import Base
        from core.databases.knowledge import KnowledgeBase

        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.engine = create_engine(f'sqlite:///{folder.name}/runs.db')
        cls.addClassCleanup(cls.engine.dispose)

        @event.listens_for(cls.engine, 'connect')
        def configure(connection, _):
            connection.execute('PRAGMA foreign_keys=ON')
            connection.create_collation('utf8mb4_bin', lambda a, b: (a > b) - (a < b))

        metadata = MetaData()
        for table in Base.metadata.sorted_tables:
            copy = table.to_metadata(metadata)
            for column in copy.columns:
                if column.server_default and 'ON UPDATE' in str(column.server_default.arg):
                    column.server_default = DefaultClause(text('CURRENT_TIMESTAMP'))
        metadata.create_all(cls.engine)
        cls.db = sessionmaker(cls.engine)
        with cls.db.begin() as db:
            db.add(User(phone_number='13900000001', password='legacy', name='旧用户'))
            db.add(KnowledgeBase(id='public', visibility='public', name='国博'))

    @classmethod
    def cleanup_db(cls):
        cls.engine.dispose()
        with engine.begin() as conn:
            conn.exec_driver_sql('DROP DATABASE ' + cls.name)

    def setUp(self):
        self.service = RunService(self.db)
        with self.db.begin() as db:
            s = ChatSession(type=4, user_id=1)
            db.add(s)
            db.flush()
            self.sid = s.id
        source = parse_document('实验记录.txt', '月桂项目预算为54321元。'.encode())
        self.document = self.service.add_document(1, self.sid, source, 33)

    async def test_knowledgebase_ingest_permissions_versions_and_deletion(self):
        from unittest.mock import Mock
        from core.databases.knowledge import Chunk
        from core.rag.public import LEGACY_PUBLIC_SOURCE, public_source

        dense = Mock()
        kb = KnowledgeService(self.db, mode='lexical', dense=dense, build_dense=True)
        self.service.knowledge = kb
        public, size = public_source(LEGACY_PUBLIC_SOURCE)
        self.assertEqual(kb.ingest(0, 'public', public, size, admin=True)['chunk_count'], 100)
        with self.db() as db:
            self.assertEqual(len(kb.snapshot(db, 2, 'public')), 100)
        kid = kb.create(1, '个人实验资料')['id']
        self.assertNotIn(kid, [item['id'] for item in kb.list(2)])
        with self.assertRaisesRegex(KnowledgeError, 'knowledge_not_found'):
            kb.documents(2, kid)
        with self.assertRaisesRegex(KnowledgeError, 'knowledge_read_only'):
            kb.ingest(1, 'public', parse_document('a.txt', b'example'), 7)
        first = parse_document('记录.txt', '青松项目预算为78901元。'.encode())
        result = kb.ingest(1, kid, first, 32)
        self.assertEqual(result['status'], 'ready')
        self.assertTrue(result['dense_ready'])
        duplicate = kb.ingest(1, kid, parse_document('副本.txt', '青松项目预算为78901元。'.encode()), 32)
        self.assertEqual(duplicate['id'], first.id)
        with self.db() as db:
            with self.assertRaisesRegex(KnowledgeError, 'model_consent_required'):
                kb.snapshot(db, 1, kid)
            hits, _ = kb.search('青松项目预算', kb.snapshot(db, 1, kid, True))
            self.assertIn('78901', hits[0].text)
        dense.upsert.side_effect = RuntimeError('index failed')
        failed = kb.ingest(1, kid, parse_document('记录.txt', '青松项目预算改为12345元。'.encode()), 32)
        self.assertEqual(failed['status'], 'failed')
        dense.upsert.side_effect = None
        with self.db() as db:
            hits, _ = kb.search('青松项目预算', kb.snapshot(db, 1, kid, True))
            self.assertIn('78901', hits[0].text)
        rid = self.service.create(1, self.sid, '青松项目预算是多少？', 'kb', 'demo',
                                  kb_id=kid, model_consent=True)['run_id']
        with self.assertRaisesRegex(KnowledgeError, 'knowledge_in_use'):
            kb.delete(1, kid, first.id)
        await self.service.tasks[rid]
        self.assertIn('78901', self.service.detail(1, rid)['content'])
        self.assertEqual(self.service.detail(1, rid)['evidence'][0]['source_id'], first.id)
        kb.delete(1, kid, first.id)
        self.assertEqual(self.service.detail(1, rid)['evidence'][0]['excerpt'], '原文已移除')
        with self.db() as db:
            self.assertEqual(kb.snapshot(db, 1, kid, True), ())
            self.assertEqual(db.query(Chunk).filter_by(doc_id=first.id).count(), 0)
        dense.delete.assert_called()

    async def test_delete_base_redacts_trace_and_retries_vector_cleanup(self):
        from unittest.mock import Mock
        from core.databases.knowledge import KnowledgeBase, KnowledgeDocument, Chunk
        from core.llm import ai_llm

        dense = Mock()
        kb = KnowledgeService(self.db, mode='lexical', dense=dense, build_dense=True)
        self.service.knowledge = kb
        kid = kb.create(1, '待删除资料')['id']
        source = parse_document('样品.txt', '玉石样品重量为456克。'.encode())
        kb.ingest(1, kid, source, 32)
        with self.assertRaisesRegex(KnowledgeError, 'knowledge_not_found'):
            kb.delete_base(2, kid)
        with self.assertRaisesRegex(KnowledgeError, 'knowledge_read_only'):
            kb.delete_base(1, 'public')
        with self.db.begin() as db:
            session = ChatSession(user_id=1, type=2, title='知识库问答')
            db.add(session)
            db.flush()
            sid = session.id

        async def answer(messages, **kwargs):
            yield '样品重456克。'

        with patch.object(ai_llm, 'get_streaming_response', answer):
            rid = self.service.create(1, sid, '玉石样品重量', 'trace', 'deepseek-flash',
                                      legacy=True, kb_id=kid, model_consent=True)['run_id']
            with self.assertRaisesRegex(KnowledgeError, 'knowledge_in_use'):
                kb.delete_base(1, kid)
            await self.service.tasks[rid]
        frames, _ = self.service.read(1, rid, 0)
        result = next(e['payload'] for e in frames if e['type']=='tool.finished')
        self.assertIn('456', result['documents'][0]['text'])
        dense.delete.side_effect = RuntimeError('Milvus unavailable')
        kb.delete_base(1, kid)
        self.assertNotIn(kid, [item['id'] for item in kb.list(1)])
        with self.assertRaisesRegex(KnowledgeError, 'knowledge_not_found'):
            kb.documents(1, kid)
        frames, _ = self.service.read(1, rid, 0)
        result = next(e['payload'] for e in frames if e['type']=='tool.finished')
        self.assertEqual(result['documents'][0]['text'], '原文已移除')
        self.assertIn('456', self.service.detail(1, rid)['content'])
        with self.db() as db:
            self.assertEqual(db.get(KnowledgeBase, kid).visibility, 'deleted')
            self.assertEqual(db.query(Chunk).filter_by(doc_id=source.id).one().text, '')
        dense.delete.side_effect = None
        kb.cleanup_pending()
        with self.db() as db:
            self.assertIsNone(db.get(KnowledgeBase, kid))
            self.assertIsNone(db.get(KnowledgeDocument, source.id))
            self.assertEqual(db.query(Chunk).filter_by(doc_id=source.id).count(), 0)

    async def test_knowledgebase_api_and_replacement(self):
        from core.auth.jwt import TokenData, get_current_user
        from config.config_info import settings
        from main import app
        from httpx import AsyncClient, ASGITransport
        from services.agent import service
        from api import knowledgebase as kb_api
        kb = KnowledgeService(self.db, mode='lexical', build_dense=False)
        app.dependency_overrides[get_current_user] = lambda: TokenData(user_id=1)
        self.addCleanup(app.dependency_overrides.clear)
        with patch.object(kb_api, 'knowledge', kb), patch.object(service, 'db', self.db), \
                patch.object(service, 'knowledge', kb), patch.object(settings, 'AGENT_DEMO', True):
            async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test/v1/api/') as client:
                created = await client.post('/knowledgebase/', json={'name':'资料'})
                self.assertEqual(created.status_code, 201)
                kid = created.json()['id']
                url = f'/knowledgebase/{kid}/documents'
                for text in ('玉石样品重量为123克。', '玉石样品重量为456克。'):
                    uploaded = await client.post(url, files={'file':('样品.txt', text.encode(), 'text/plain')})
                    self.assertEqual(uploaded.status_code, 201)
                    self.assertEqual(uploaded.json()['status'], 'ready')
                doc_id = uploaded.json()['id']
                self.assertEqual(len((await client.get(url)).json()), 1)
                self.assertIn('456', (await client.get(f'{url}/{doc_id}/chunks')).json()[0]['text'])
                app.dependency_overrides[get_current_user] = lambda: TokenData(user_id=2)
                self.assertEqual((await client.get(url)).status_code, 404)
                self.assertEqual((await client.get(f'{url}/{doc_id}/chunks')).status_code, 404)
                self.assertEqual((await client.delete(f'{url}/{doc_id}')).status_code, 404)
                self.assertEqual((await client.delete(f'/knowledgebase/{kid}')).status_code, 404)
                app.dependency_overrides[get_current_user] = lambda: TokenData(user_id=1)
                run = service.create(1, self.sid, '玉石样品重量是多少？', 'kb-api', 'demo',
                                     kb_id=kid, model_consent=True)
                rid = run['run_id']
                if rid in service.tasks:
                    await service.tasks[rid]
                detail = (await client.get(f'/agent/runs/{rid}')).json()
                self.assertIn('456', detail['content'])
                self.assertEqual((await client.delete(f'{url}/{doc_id}')).status_code, 204)
                self.assertEqual((await client.delete(f'/knowledgebase/{kid}')).status_code, 204)
                self.assertEqual((await client.get(url)).status_code, 404)
                self.assertEqual((await client.delete('/knowledgebase/public')).status_code, 403)

    async def test_duplicate_owner_and_cancel(self):
        service = self.service
        args = (1,self.sid,'你好','key','demo')
        run = service.create(*args)
        rid = run['run_id']
        self.assertEqual(run, service.create(*args))
        for call in (lambda: service.create(1,self.sid,'不同','key','demo'),
                     lambda: service.create(1,self.sid,'你好','other','demo'),
                     lambda: service.create(2,self.sid,'你好','key','demo'),
                     lambda: service.detail(2,rid),lambda: service.cancel(2,rid),
                     lambda: service.read(2,rid,0)):
            with self.assertRaises(RunError):
                call()
        self.assertEqual(service.cancel(1,rid)['status'],'cancelled')
        self.assertFalse(service.finish(rid, 'completed', result=RESULT))
        self.assertEqual(service.cancel(1,rid)['status'],'cancelled')
        with self.db() as db:
            self.assertEqual(db.query(ChatMessage).filter_by(session_id=self.sid).count(),1)

    async def test_legacy_modes_traced_stream_and_history(self):
        from main import app
        from core.auth.jwt import TokenData, get_current_user
        from core.databases import get_db
        from core.llm import ai_llm
        from services.agent import service
        from httpx import AsyncClient, ASGITransport
        import json

        def isolated():
            with self.db() as db:
                yield db

        app.dependency_overrides[get_db] = isolated
        app.dependency_overrides[get_current_user] = lambda: TokenData(user_id=1)
        self.addCleanup(app.dependency_overrides.clear)
        kb = KnowledgeService(self.db, mode='lexical', build_dense=False)
        with patch.object(service,'db',self.db), patch.object(service,'knowledge',kb):
            async with AsyncClient(transport=ASGITransport(app=app),base_url='http://test') as client:
                for mode, method, tool in [
                    (1,'get_streaming_response',None),
                    (2,'get_kb_streaming_response','milvus.search'),
                    (3,'get_kg_streaming_response','neo4j.query'),
                ]:
                    async def fake(messages, model=None, trace=None, **kwargs):
                        self.assertEqual(messages[-1]['content'],'问题')
                        self.assertEqual(model,'deepseek-flash')
                        if tool:
                            await trace('tool.started',name=tool)
                            await trace('tool.finished',name=tool,status='ok',hits=2)
                        await trace('answer.started')
                        yield '测试\n\n'
                        yield '回答'
                    with self.db.begin() as db:
                        session = ChatSession(user_id=1,type=mode,title='新对话')
                        db.add(session)
                        db.flush()
                        sid = session.id
                    chat_url = f'/v1/api/chat/sessions/{sid}'
                    with patch.object(ai_llm,method,fake):
                        response = await client.post(chat_url+'/stream?trace=true',
                            json={'content':'问题','model':'deepseek-flash'})
                    self.assertEqual(response.status_code,200,response.text)
                    rid = response.headers['X-Run-ID']
                    frames = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith('data: ')]
                    self.assertEqual(''.join(e['payload']['text'] for e in frames if e['type']=='answer.delta'),'测试\n\n回答')
                    self.assertEqual(frames[-1]['type'],'run.completed')
                    if tool:
                        self.assertIn(tool,[e['payload'].get('name') for e in frames])
                    detail = (await client.get('/v1/api/agent/runs/'+rid)).json()
                    self.assertEqual(detail['session_type'],mode)
                    self.assertEqual(detail['content'],'测试\n\n回答')
                    messages = (await client.get(chat_url)).json()['data']['messages']
                    self.assertEqual(len(messages),2)
                    self.assertEqual(messages[-1]['run_id'],rid)
                    app.dependency_overrides[get_current_user] = lambda: TokenData(user_id=2)
                    self.assertEqual((await client.get('/v1/api/agent/runs/'+rid)).status_code,404)
                    app.dependency_overrides[get_current_user] = lambda: TokenData(user_id=1)

    async def test_smart_private_access_redaction_and_auto_usage(self):
        from core.llm import ai_llm
        from core.llm import router
        from services.agent import history

        kb = KnowledgeService(self.db, mode='lexical', build_dense=False)
        self.service.knowledge = kb
        kid = kb.create(1, '私人资料')['id']
        other = kb.create(2, '不可读取')['id']
        doc = parse_document('记录.txt', '青松计划预算为123元。'.encode())
        kb.ingest(1, kid, doc, 30)
        with self.db.begin() as db:
            session = ChatSession(type=5, user_id=1, title='新智能对话')
            db.add(session)
            db.flush()
            sid = session.id

        def start(mode, selected=None, consent=False):
            return self.service.create(1, sid, '青松计划预算', uuid4().hex, 'test', legacy=True,
                                       source_mode=mode, kb_id=selected, model_consent=consent)['run_id']

        for mode, selected, code in [('auto', kid, 422), ('overseas_kg', kid, 422), ('public_kb', kid, 422),
                                     ('personal_kb', None, 422), ('personal_kb', 'public', 422),
                                     ('personal_kb', other, 404), ('personal_kb', kid, 403)]:
            with self.assertRaises(RunError) as failure:
                start(mode, selected)
            self.assertEqual(failure.exception.status, code)
        with patch.object(kb, 'snapshot', side_effect=KnowledgeError(409, 'index_not_ready')) as snapshot:
            with self.assertRaises(RunError) as failure:
                start('personal_kb', kid, True)
            self.assertEqual(failure.exception.status, 409)
            self.assertTrue(snapshot.call_args.kwargs['lock'])

        async def answer(*args, **kwargs):
            yield '预算123元。'

        with patch.object(ai_llm, 'get_streaming_response', answer):
            rid = start('personal_kb', kid, True)
            with self.assertRaisesRegex(KnowledgeError, 'knowledge_in_use'):
                kb.delete(1, kid, doc.id)
            await self.service.tasks[rid]
            with self.db() as db:
                self.assertEqual(db.get(ChatSession, sid).title, '青松计划预算')
                self.assertIsNotNone(db.get(RunKnowledge, (rid, kid)))
                self.assertIsNone(db.get(Run, rid).answer_json)
            detail = self.service.detail(1, rid)
            self.assertEqual(detail['evidence'][0]['source_id'], doc.id)
            self.assertNotRegex(str(detail['usage']), '记录.txt|123元')
            with patch.object(router, 'decide', return_value=('青松', 'personal_kb', '指定', False)):
                expired = start('personal_kb', kid, True)
                await self.service.tasks[expired]
            self.expire(expired)
            kb.delete(1, kid, doc.id)
            for run_id in (expired, rid):
                item = self.service.detail(1, run_id)['evidence'][0]
                self.assertEqual(item['excerpt'], '原文已移除')
                self.assertFalse(item['urls'])
                with self.db() as db:
                    msg = history(db, sid)[db.get(Run, run_id).assistant_message_id]
                    self.assertEqual(msg['evidence'], [item])
            frames, _ = self.service.read(1, rid, 0)
            self.assertEqual(next(e['payload'] for e in frames if e['type'] == 'evidence.ready')
                             ['evidence'][0]['excerpt'], '原文已移除')
            payload = next(e['payload'] for e in frames if e['type'] == 'tool.finished')
            self.assertEqual(payload['documents'][0]['text'], '原文已移除')
            with patch.object(router, 'decide', return_value=('青松', 'both', '跨馆', False)), \
                    patch.object(router, 'search_graph', return_value=build_graph_evidence(dict(rows=[dict(name='青松')]))), \
                    patch.object(kb, 'snapshot', wraps=kb.snapshot) as snapshot:
                rid = start('auto')
                await self.service.tasks[rid]
                self.assertEqual(snapshot.call_count, 1)
                self.assertEqual(snapshot.call_args.args[2], 'public')
        with self.db() as db:
            run = db.get(Run, rid)
            self.assertIsNotNone(db.get(RunKnowledge, (rid, 'public')))
            self.assertIsNone(db.get(RunKnowledge, (rid, kid)))
            self.assertIsNone(run.answer_json)
            usage = history(db, sid)[run.assistant_message_id]['usage']
            self.assertEqual(usage['decision_mode'], 'smart_router')
            self.assertEqual(usage['sources'], ['public_kb', 'overseas_kg'])
            self.assertEqual(usage['kb_id'], 'public')
            self.assertEqual(usage['rewritten_query'], '青松')
            self.assertTrue(usage['query_changed'])
            self.assertFalse(usage['fallback'])

    async def test_parallel_failure_closes_each_active_tool(self):
        async def fail(*args, **kwargs):
            trace = args[3]
            await trace('tool.started', name='search_docs')
            await trace('tool.started', name='neo4j.query')
            raise TimeoutError

        with self.db.begin() as db:
            session = ChatSession(user_id=1, type=5)
            db.add(session)
            db.flush()
            sid = session.id
        with patch('services.agent.generate_answer', fail):
            rid = self.service.create(1, sid, '文物', 'parallel', 'test', legacy=True)['run_id']
            await self.service.tasks[rid]
        events, _ = self.service.read(1, rid, 0)
        self.assertEqual({e['payload']['name'] for e in events if e['type'] == 'tool.finished'
                          and e['payload']['status'] == 'timeout'}, {'search_docs', 'neo4j.query'})
        self.assertEqual(events[-1]['type'], 'run.failed')

    async def test_legacy_cancel_keeps_partial_text(self):
        from core.llm import ai_llm
        with self.db.begin() as db:
            session = ChatSession(user_id=1,type=1)
            db.add(session)
            db.flush()
            sid = session.id
        started = asyncio.Event()

        async def fake(messages, model=None, trace=None):
            preview = dict(rows=[dict(total_count=4)])
            await trace('tool.finished', name='neo4j.query', status='ok', cypher='RETURN 4', result=preview)
            await trace('evidence.ready', evidence=build_graph_evidence(preview))
            await trace('answer.started')
            yield '已经输出的内容'
            started.set()
            await asyncio.sleep(60)

        with patch.object(ai_llm,'get_streaming_response',fake):
            rid = self.service.create(1,sid,'问题','partial','demo',legacy=True)['run_id']
            task = self.service.tasks[rid]
            await asyncio.wait_for(started.wait(),2)
            self.assertEqual(self.service.cancel(1,rid)['status'],'cancelled')
            await asyncio.gather(task,return_exceptions=True)
        self.assertTrue(task.cancelled())
        detail = self.service.detail(1, rid)
        self.assertEqual(detail['graph']['cypher'], 'RETURN 4')
        self.assertEqual(detail['evidence'][0]['ref'], '1')
        self.assertIn('已经输出的内容',self.service.detail(1,rid)['content'])
        events,done = self.service.read(1,rid,0)
        self.assertTrue(done)
        self.assertEqual(events[-1]['type'],'run.cancelled')

    async def test_complete_replay_delete(self):
        service = self.service
        async def fake(content, model, context, emit):
            await emit('tool.started', {'name':'search_docs'})
            await emit('tool.finished', {'name':'search_docs','status':'ok','hits':1})
            return RESULT
        with patch('services.agent.run_once',fake), patch('services.agent.make_model'):
            rid = service.create(1,self.sid,'重量','key','demo')['run_id']
            await service.tasks[rid]
        self.assertEqual(service.cancel(1,rid)['status'],'completed')
        self.assertEqual(service.detail(1,rid)['evidence'], RESULT['evidence'])
        frames, done = service.read(1,rid,1)
        self.assertTrue(done)
        self.assertEqual([f['seq'] for f in frames],list(range(2,7)))
        with self.db.begin() as db:
            db.delete(db.get(ChatSession,self.sid))
        with self.db() as db:
            for table in (Evidence,Event):
                self.assertFalse(db.query(table).filter_by(run_id=rid).count())
            self.assertFalse(db.query(Document).filter_by(session_id=self.sid).count())


    async def test_failed_commit_leaves_no_partial_answer(self):
        async def invalid_result(*args):
            return dict(RESULT, evidence=RESULT['evidence'] * 2)
        with patch('services.agent.run_once', invalid_result):
            rid = self.service.create(1,self.sid,'重量','failure','demo')['run_id']
            with self.assertLogs('services.agent', level='WARNING'):
                await self.service.tasks[rid]
        detail = self.service.detail(1,rid)
        self.assertEqual(detail['status'],'failed')
        self.assertIsNone(detail['content'])
        self.assertFalse(detail['evidence'])
        frames, done = self.service.read(1,rid,0)
        self.assertTrue(done)
        self.assertEqual([f['type'] for f in frames], ['run.started','run.failed'])

    async def test_race(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        barrier = Barrier(2)
        rid = self.service.create(1,self.sid,'重量','race','demo')['run_id']
        def compete(status):
            barrier.wait(timeout=5)
            return self.service.finish(rid, status, RESULT)
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sum(pool.map(compete, ('cancelled','completed'))), 1)
        await self.service.tasks[rid]
        frames, done = self.service.read(1,rid,0)
        self.assertTrue(done)
        self.assertEqual(sum(f['type'].startswith('run.') for f in frames),1)
        detail = self.service.detail(1,rid)
        self.assertEqual(bool(detail['evidence']), detail['status']=='completed')
        self.assertEqual(bool(detail['content']), detail['status']=='completed')

    def test_migrate_and_login_upgrade(self):
        import hashlib
        from sqlalchemy import inspect
        from services.account import login_user, register_user

        migrate(self.engine)
        migrate(self.engine)
        schema = inspect(self.engine)
        field = next(c for c in schema.get_columns('user') if c['name'] == 'password')
        self.assertEqual(field['type'].length, 128)
        self.assertFalse(field['nullable'])
        self.assertEqual(schema.get_foreign_keys('run_graphs')[0]['options']['ondelete'], 'CASCADE')
        with self.db() as db:
            self.assertEqual(db.scalar(text('SELECT max(version) FROM agent_schema_versions')), 5)
            register_user(db, '13900000004', 'abcdef', '新用户')
            self.assertTrue(db.query(User).filter_by(phone_number='13900000004').one().password.startswith('$2b$12$'))
            phone = '13900000003'
            db.add(User(phone_number=phone, name='旧账号', password=hashlib.md5(b'old').hexdigest()))
            db.commit()
            login_user(db, phone, 'old')
        with self.db() as db:
            self.assertTrue(db.query(User).filter_by(phone_number=phone).one().password.startswith('$2b$12$'))
            login_user(db, phone, 'old')

    def expire(self, rid):
        from datetime import timedelta
        with self.db.begin() as db:
            db.get(Run, rid).started_at -= timedelta(hours=25)
        self.service.purge()
        with self.db() as db:
            self.assertFalse(db.query(Event).filter_by(run_id=rid).count())

    async def test_history_survives_event_purge(self):
        from main import app
        from core.auth.jwt import TokenData, get_current_user
        from core.llm import router
        from services.agent import service, history
        from httpx import AsyncClient, ASGITransport

        async def answer(*args, **kwargs):
            trace = args[3]
            await trace('query.rewritten', original='它', rewritten='鼎', changed=True)
            await trace('route.decided', source_mode='auto', route='overseas_kg',
                        sources=['overseas_kg'], reason='海外', fallback=False)
            preview = dict(nodes=[dict(id='a', labels=['CulturalRelic'], properties=dict(name='鼎'))])
            await trace('tool.finished', name='cypher.generate', status='ok', cypher='MATCH (n) RETURN n')
            await trace('tool.finished', name='neo4j.query', status='ok', result=preview)
            await trace('evidence.ready', evidence=build_graph_evidence(preview))
            yield '鼎[1]'

        with self.db.begin() as db:
            db.get(ChatSession, self.sid).type = 5
        with patch.object(router, 'answer_stream', answer):
            rid = self.service.create(1, self.sid, '它', 'ttl', 'test', legacy=True)['run_id']
            await self.service.tasks[rid]
        self.expire(rid)
        app.dependency_overrides[get_current_user] = lambda: TokenData(user_id=1)
        self.addCleanup(app.dependency_overrides.clear)
        with patch.object(service, 'db', self.db):
            async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test') as client:
                url = '/v1/api/agent/runs/' + rid
                self.assertEqual((await client.get(url + '/events')).status_code, 410)
                detail = (await client.get(url)).json()
        self.assertEqual(detail['graph']['result']['nodes'][0]['id'], 'a')
        self.assertEqual(detail['evidence'][0]['source_id'], 'kg:a')
        self.assertTrue(detail['usage']['has_graph'])
        self.assertEqual(detail['usage']['evidence_count'], 1)
        self.assertEqual(detail['usage']['rewritten_query'], '鼎')
        with self.db() as db:
            msg = history(db, self.sid)[db.get(Run, rid).assistant_message_id]
            self.assertEqual(msg['evidence'], detail['evidence'])
            self.assertEqual(msg['usage'], detail['usage'])

    async def test_recovery_and_expiry(self):
        from datetime import datetime, timezone, timedelta
        rid = self.service.create(1,self.sid,'重量','restart','demo')['run_id']
        self.service.stop(rid)
        self.service.recover()
        self.assertEqual(self.service.detail(1,rid)['error_code'],'interrupted')
        with self.db.begin() as db:
            old = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=2)
            db.get(Run,rid).started_at = old
            db.query(Event).filter_by(run_id=rid).update(dict(created_at=old))
        self.service.purge()
        with self.assertRaises(RunError) as error:
            self.service.read(1,rid,0)
        self.assertEqual(error.exception.status,410)
        self.assertEqual(self.service.detail(1,rid)['status'],'failed')

    async def test_api(self):
        from main import app
        from core.auth.jwt import TokenData, get_current_user
        from core.databases import get_db
        from services.agent import service
        from config.config_info import settings
        from httpx import AsyncClient, ASGITransport

        def isolated():
            with self.db() as db:
                yield db
        app.dependency_overrides[get_db] = isolated
        app.dependency_overrides[get_current_user] = lambda: TokenData(user_id=1)
        self.addCleanup(app.dependency_overrides.clear)
        chat = f'/chat/sessions/{self.sid}'
        async with AsyncClient(transport=ASGITransport(app=app),base_url='http://test/v1/api/') as client:
            registration = {'phone_number': '13900000002', 'password': 'test-secret', 'name': '新用户'}
            result = (await client.post('/account/register', json=registration)).json()
            self.assertEqual(result['code'], 200, result)
            with self.db() as db:
                self.assertIsNone(db.get(User, result['data']['user_id']).id_number)
            login = (await client.post('/account/login', json={
                'phone_number': registration['phone_number'], 'password': registration['password']
            })).json()
            self.assertEqual(login['code'], 200, login)
            for path in ('/account/reset_password','/account/check_user'):
                self.assertEqual((await client.post(path,json={})).status_code,404)
            for path in ('/stream','/messages'):
                self.assertEqual((await client.post(chat+path,json={'content':'hi'})).status_code,409)
            self.assertEqual((await client.post('/chat/sessions', json={})).json()['data']['type'], 5)
            for session_type in (4, 6, 0, True, '5'):
                self.assertEqual((await client.post('/chat/sessions',json={'type':session_type})).status_code,422)
            for session_type in (1, 2, 3, 5):
                created = (await client.post('/chat/sessions',json={'type':session_type})).json()
                self.assertEqual(created['data']['type'], session_type)
            with patch.object(service,'db',self.db), patch.object(settings,'AGENT_DEMO',True):
                docs_url = f'/agent/sessions/{self.sid}/documents'
                listed = (await client.get(docs_url)).json()
                self.assertEqual(len(listed), 1)
                self.assertNotIn('chunks_json', listed[0])
                self.assertEqual((await client.delete(docs_url + '/' + listed[0]['id'])).status_code, 204)
                retired = await client.post(f'/agent/sessions/{self.sid}/runs',
                    json=dict(content='司母戊鼎有多重？',client_request_id='empty'))
                self.assertEqual(retired.status_code,404)
                upload = await client.post(docs_url, files={'file':('会议纪要.txt', '青松计划预算为67890元。'.encode(), 'text/plain')})
                self.assertEqual(upload.status_code,405)
                source = parse_document('会议纪要.txt', '青松计划预算为67890元。'.encode())
                document_id = service.add_document(1, self.sid, source, 33)['id']
                app.dependency_overrides[get_current_user] = lambda: TokenData(user_id=2)
                self.assertEqual((await client.get(docs_url)).status_code,404)
                self.assertEqual((await client.delete(docs_url+'/'+document_id)).status_code,404)
                app.dependency_overrides[get_current_user] = lambda: TokenData(user_id=1)
                rid = service.create(1, self.sid, '青松计划预算是多少？', 'test', 'demo')['run_id']
                if rid in service.tasks:
                    await service.tasks[rid]
                url = '/agent/runs/'+rid
                detail = (await client.get(url)).json()
                self.assertEqual(detail['status'],'completed',detail.get('error_code'))
                self.assertIn('67890',detail['content'])
                self.assertEqual(detail['evidence'][0]['title'], '会议纪要.txt')
                self.assertEqual(detail['evidence'][0]['source_id'], document_id)
                events = (await client.get(url+'/events?after=2')).text
                self.assertTrue(events.startswith('id: 3\n'))
                self.assertIn('event: run.completed',events)
                self.assertIn('event: answer.started', events)
                self.assertIn('event: answer.validated', events)
                self.assertIn('"created_at":', events)
                self.assertEqual(detail['question'], '青松计划预算是多少？')
                messages = (await client.get(chat)).json()['data']['messages']
                self.assertEqual(messages[-1]['run_id'], rid)
                self.assertEqual(messages[-1]['evidence'],detail['evidence'])
                self.assertEqual((await client.delete(docs_url+'/'+document_id)).status_code,204)
                self.assertEqual((await client.get(url)).json()['evidence'][0]['excerpt'], '原文已移除')
                # Reattach a document for the cancellation/delete-session test.
                service.add_document(1, self.sid, parse_document('新资料.txt', b'test document'), 13)
                async def pending_answer(*args):
                    await asyncio.sleep(60)
                with patch('services.agent.run_once', pending_answer):
                    pending = service.create(1,self.sid,'问题','delete','demo')['run_id']
                    task = service.tasks[pending]
                    attached = (await client.get(docs_url)).json()[0]['id']
                    self.assertEqual((await client.delete(docs_url+'/'+attached)).status_code,409)
                    self.assertEqual((await client.delete(chat)).json()['code'],200)
                    await asyncio.gather(task, return_exceptions=True)
                    self.assertTrue(task.cancelled())
                    with self.assertRaises(RunError):
                        service.detail(1,pending)


RESULT = dict(claims=[dict(text='重832.84千克。',refs=['E1'])], gaps=[], decision_mode='native',
              evidence=[dict(ref='E1',source_type='doc',source_id='a',revision='v1',locator='52',
                             title='方鼎',excerpt='重832.84千克',urls=[],checked_at='2026-01-01')])
