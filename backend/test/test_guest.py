import asyncio
import json
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch
from uuid import uuid4

from httpx import ASGITransport, AsyncClient

from api import guest
from config.config_info import settings
from core.llm import ai_llm
from main import app
from services.guest.limiter import GuestLimiter, SHANGHAI
from services.knowledgebase import KnowledgeError

BASE = '/v1/api/chat/guest'


class GuestTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.limiter = GuestLimiter(10, 50)
        self.enterContext(patch.object(guest, 'limiter', self.limiter))
        self.snapshot = self.enterContext(patch.object(guest, 'public_snapshot', return_value=()))
        self.client = await self.enterAsyncContext(AsyncClient(transport=ASGITransport(app=app),
                                                              base_url='http://test'))
        self.headers = {'X-Guest-Id': str(uuid4())}
        self.calls = []
        self.enterContext(patch.object(ai_llm.async_client, 'with_options', side_effect=TimeoutError))

        async def generate(messages, model, trace, **options):
            self.calls.append((messages, model, options))
            await trace('answer.started')
            for part in ('开', '始', '回答'):
                yield part

        for method in ('get_streaming_response', 'get_kb_streaming_response', 'get_kg_streaming_response'):
            self.enterContext(patch.object(ai_llm, method, generate))

    async def quota(self):
        response = await self.client.get(BASE + '/quota', headers=self.headers)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(response.headers['X-Guest-Remaining'], str(data['remaining']))
        self.assertEqual(response.headers['X-Guest-Reset-At'], data['reset_at'])
        return data

    async def send(self, mode=1, content='  问题 ', **params):
        return await self.client.post(BASE + '/stream', headers=self.headers,
                                      json=dict(session_type=mode, content=content, **params))

    async def test_credentials_and_validation(self):
        for path in ('/chat/sessions', '/knowledgebase/'):
            self.assertEqual((await self.client.get('/v1/api' + path, headers=self.headers)).status_code, 401)
        for headers in ({}, {'X-Guest-Id': 'invalid'}):
            self.assertEqual((await self.client.get(BASE + '/quota', headers=headers)).status_code, 400)
            response = await self.client.post(BASE + '/stream', json=dict(session_type=1, content='问'), headers=headers)
            self.assertEqual(response.status_code, 400)
        for mode in (4, 0, True, '1', 1.5):
            self.assertEqual((await self.send(mode)).status_code, 422)
        for content in (' ', '问' * 801, 123):
            self.assertEqual((await self.send(content=content)).status_code, 422)
        self.assertEqual((await self.send(history=[dict(role='system', content='hi')])).status_code, 422)
        self.assertEqual((await self.send(5, source_mode='personal_kb')).status_code, 422)
        self.assertEqual((await self.send(2, kb_id='private')).status_code, 422)
        self.assertEqual((await self.quota())['used'], 0)

    async def test_stream_modes_and_history(self):
        for mode in (1, 2, 3):
            response = await self.send(mode, history=[dict(role='user', content=str(i)) for i in range(8)])
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers['X-Guest-Remaining'], str(10 - mode))
            frames = [json.loads(s[6:]) for s in response.text.splitlines() if s.startswith('data: ')]
            self.assertEqual([f['type'] for f in frames], ['run.started', 'context.ready', 'query.rewritten', 'answer.started',
                                                            'answer.delta', 'answer.delta', 'run.completed'])
            self.assertEqual(frames[-2]['payload']['text'], '始回答')
            for seq, frame in enumerate(frames, 1):
                self.assertEqual(frame['seq'], seq)
                self.assertEqual(frame['v'], 1)
                self.assertTrue(frame['run_id'].startswith('guest_'))
                self.assertEqual(frame['run_id'], response.headers['X-Run-ID'])
                datetime.fromisoformat(frame['created_at'])
            messages, model, options = self.calls[-1]
            self.assertEqual(model, settings.AIHUBMIX_MODEL)
            self.assertEqual(messages[-1], dict(role='user', content='问题'))
            self.assertEqual(len(messages), 7)
            if mode == 1:
                self.assertEqual(messages[0]['content'], '2')
            if mode == 2:
                self.assertEqual(options['top_k'], 3)
                self.assertEqual(options['kb_id'], 'public')
        self.snapshot.assert_called_once()

    async def test_guest_smart_evidence_before_answer(self):
        from core.rag.base import Passage

        passage = Passage('chunk', 'doc', 'rev', '青铜鼎', '商代晚期', 'L1', (),
                          '2026-12-21', 'public_knowledge')
        self.snapshot.return_value = (passage,)
        with patch.object(guest.knowledge, 'search', return_value=([passage], [])):
            response = await self.send(5, '国博青铜鼎', source_mode='public_kb')
        frames = [json.loads(s[6:]) for s in response.text.splitlines() if s.startswith('data: ')]
        kinds = [f['type'] for f in frames]
        i = kinds.index('evidence.ready')
        self.assertLess(i, kinds.index('answer.started'))
        entry = frames[i]['payload']['evidence'][0]
        self.assertEqual((entry['ref'], entry['checked_at']), ('1', '2026-12-21'))

    async def test_day_and_device_limit(self):
        now = datetime.now(SHANGHAI)
        initial = await self.quota()
        self.assertEqual(initial['remaining'], 10)
        self.assertEqual(datetime.fromisoformat(initial['reset_at']).date(), now.date() + timedelta(days=1))
        for _ in range(10):
            self.assertEqual((await self.send()).status_code, 200)
        response = await self.send()
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response.json()['error']['code'], 'guest_quota_exceeded')
        self.limiter.day = now.date() - timedelta(days=1)
        self.assertEqual((await self.quota())['remaining'], 10)

    async def test_tools_and_failure_are_streamed(self):
        from core.agent.contracts import AgentError

        async def failed(*args, trace, **kwargs):
            await trace('tool.started', name='neo4j.query')
            raise AgentError('tool_timeout')
            yield

        with patch.object(ai_llm, 'get_kg_streaming_response', failed):
            response = await self.send(3)
        frames = [json.loads(s[6:]) for s in response.text.splitlines() if s.startswith('data: ')]
        self.assertEqual(frames[-2]['type'], 'tool.finished')
        self.assertEqual(frames[-2]['payload'], dict(name='neo4j.query', status='timeout'))
        self.assertEqual(frames[-1]['type'], 'run.failed')
        self.assertEqual(frames[-1]['payload'], dict(error_code='tool_timeout'))
        self.assertFalse(self.limiter.active)

    async def test_smart_history_and_active_tools(self):
        async def fail(mode, messages, model, trace, *args, **kwargs):
            self.assertEqual(mode, 5)
            self.assertEqual(messages[0]['content'], '人面鱼纹彩陶盆')
            self.assertEqual(messages[1]['content'], '仰韶文化')
            await trace('tool.started', name='search_docs')
            await trace('tool.started', name='cypher.generate')
            raise RuntimeError

        with patch.object(guest, 'generate_answer', fail):
            response = await self.send(5, content='它呢', history=[
                dict(role='user', content='人面鱼纹彩陶盆'),
                dict(role='assistant', content='仰韶文化\n\n[用户已终止回答]')])
        frames = [json.loads(s[6:]) for s in response.text.splitlines() if s.startswith('data: ')]
        self.assertEqual({f['payload']['name'] for f in frames if f['type'] == 'tool.finished'},
                         {'search_docs', 'cypher.generate'})
        self.assertEqual(frames[-1]['type'], 'run.failed')

    async def test_public_snapshot_and_no_chat_writes(self):
        from sqlalchemy import event
        from core.databases import engine

        statements = []

        def record(connection, cursor, statement, parameters, context, many):
            statements.append(statement)

        event.listen(engine, 'before_cursor_execute', record)
        self.addCleanup(event.remove, engine, 'before_cursor_execute', record)
        for mode in (1, 2, 3):
            self.assertEqual((await self.send(mode)).status_code, 200)
        self.snapshot.assert_called_once()
        self.assertEqual(statements, [])

    async def test_ip_limit(self):
        self.limiter.ip_limit = 1
        await self.send()
        self.headers['X-Guest-Id'] = str(uuid4())
        self.assertEqual((await self.send()).status_code, 429)
        self.assertEqual((await self.quota())['remaining'], 0)

    async def test_index_not_ready(self):
        self.snapshot.side_effect = KnowledgeError(409, 'index_not_ready')
        response = await self.send(2)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()['error']['code'], 'index_not_ready')
        self.assertEqual((await self.send(5, source_mode='public_kb')).status_code, 409)
        self.assertEqual((await self.quota())['used'], 0)
        response = await self.send(5, history=[dict(role='user', content='问' * 2001)] * 2)
        self.assertEqual(response.status_code, 200)
        self.assertIn('general_qa', response.text)
        self.assertEqual((await self.quota())['used'], 1)

    async def test_busy_and_abort_release(self):
        entered = asyncio.Event()
        cancelled = asyncio.Event()

        async def blocked(*args, **kwargs):
            try:
                entered.set()
                await asyncio.Event().wait()
                yield 'never'
            finally:
                cancelled.set()

        with patch.object(ai_llm, 'get_streaming_response', blocked):
            task = asyncio.create_task(self.send())
            await asyncio.wait_for(entered.wait(), 3)
            response = await self.send()
            self.assertEqual(response.status_code, 409)
            self.assertEqual(response.json()['error']['code'], 'guest_stream_busy')
            self.assertEqual((await self.quota())['used'], 1)
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            self.assertTrue(cancelled.is_set())
        self.assertEqual((await self.send()).status_code, 200)
