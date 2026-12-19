import asyncio
import unittest
from uuid import uuid4
from unittest.mock import patch
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from core.databases import engine, ChatSession, ChatMessage
from core.databases.migrate_agent import migrate
from core.databases.agent import Run, Event, Evidence
from services.agent import RunService, RunError


class Runs(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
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
        for table in (Evidence, Event, Run):
            table.__table__.drop(cls.engine)
        with cls.engine.begin() as conn:
            conn.execute(text('DELETE FROM agent_schema_versions'))
        migrate(cls.engine)
        migrate(cls.engine)
        with cls.db() as db:
            assert db.get(ChatSession, 1).title == '保留'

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
            for path in ('/account/reset_password','/account/check_user'):
                self.assertEqual((await client.post(path,json={})).status_code,404)
            for path in ('/stream','/messages'):
                self.assertEqual((await client.post(chat+path,json={'content':'hi'})).status_code,409)
            self.assertEqual((await client.post('/chat/sessions',json={'type':5})).status_code,422)
            with patch.object(service,'db',self.db), patch.object(settings,'AGENT_DEMO',True):
                created = await client.post(f'/agent/sessions/{self.sid}/runs',
                    json=dict(content='司母戊鼎有多重？',client_request_id='test'))
                self.assertEqual(created.status_code,202)
                rid = created.json()['run_id']
                if rid in service.tasks:
                    await service.tasks[rid]
                url = '/agent/runs/'+rid
                detail = (await client.get(url)).json()
                self.assertEqual(detail['status'],'completed',detail.get('error_code'))
                self.assertIn('832.84',detail['content'])
                events = (await client.get(url+'/events?after=2')).text
                self.assertTrue(events.startswith('id: 3\n'))
                self.assertIn('event: run.completed',events)
                self.assertIn('event: answer.started', events)
                self.assertIn('event: answer.validated', events)
                self.assertIn('"created_at":', events)
                self.assertEqual(detail['question'], '司母戊鼎有多重？')
                messages = (await client.get(chat)).json()['data']['messages']
                self.assertEqual(messages[-1]['run_id'], rid)
                self.assertEqual(messages[-1]['evidence'],detail['evidence'])
                async def pending_answer(*args):
                    await asyncio.sleep(60)
                with patch('services.agent.run_once', pending_answer):
                    pending = service.create(1,self.sid,'问题','delete','demo')['run_id']
                    task = service.tasks[pending]
                    self.assertEqual((await client.delete(chat)).json()['code'],200)
                    await asyncio.gather(task, return_exceptions=True)
                    self.assertTrue(task.cancelled())
                    with self.assertRaises(RunError):
                        service.detail(1,pending)


RESULT = dict(claims=[dict(text='重832.84千克。',refs=['E1'])], gaps=[], decision_mode='native',
              evidence=[dict(ref='E1',source_type='doc',source_id='a',revision='v1',locator='52',
                             title='方鼎',excerpt='重832.84千克',urls=[],checked_at='2026-01-01')])
