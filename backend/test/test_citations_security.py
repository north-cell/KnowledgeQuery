import hashlib
import json
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

from httpx import ASGITransport, AsyncClient

from core.agent.contracts import AgentError
from core.llm import ai_llm, router
from core.llm.rag.knowledge_graph import KnowledgeGraph
from core.rag.base import Passage
from core.rag.citations import build_graph_evidence, numbered, sanitize_graph_snapshot
from services.account import hash_password, verify_password
from services.agent.events import trace_payload


class SecurityTests(unittest.IsolatedAsyncioTestCase):
    def test_password(self):
        password = '汉' * 24
        stored = hash_password(password)
        self.assertTrue(stored.startswith('$2b$12$'))
        self.assertEqual(len(stored), 60)
        self.assertEqual(verify_password(password, stored), (True, False))
        md5 = hashlib.md5(password.encode()).hexdigest().upper()
        self.assertEqual(verify_password(password, md5), (True, True))
        for value in (stored, md5, '$2a$broken', '$2y$坏', 'other'):
            self.assertEqual(verify_password('incorrect', value), (False, False))
            self.assertEqual(verify_password(password + 'a', value), (False, False))
        with self.assertRaises(ValueError):
            hash_password(password + 'a')

    async def test_account_validation(self):
        from main import app
        from api.account import UserRegisterRequest
        user = dict(name=' 小明 ', phone_number=' 13900000000 ', password='abcdef')
        valid = UserRegisterRequest(**user)
        self.assertEqual((valid.name, valid.phone_number), ('小明', '13900000000'))
        async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test') as client:
            for endpoint in ('register', 'login'):
                cases = [dict(phone_number='123'), dict(password=''), dict(password='汉' * 25)]
                if endpoint == 'register':
                    cases += [dict(name='  '), dict(name='超' * 21), dict(password='1'),
                              dict(password='a' * 65), dict(password=' ' * 6)]
                for change in cases:
                    response = await client.post('/v1/api/account/' + endpoint, json=user | change)
                    self.assertEqual(response.status_code, 422)
                    self.assertNotIn('input', response.json()['detail'][0])

    async def test_unsafe_and_private_errors(self):
        graph = KnowledgeGraph.__new__(KnowledgeGraph)
        graph.driver = Mock()
        graph.close = AsyncMock()
        generator = AsyncMock()
        trace = AsyncMock()
        with patch('core.llm.KnowledgeGraph', return_value=graph), patch('core.llm.CypherGenerator', return_value=generator):
            for query in ('MATCH (n) DETACH DELETE n', 'RETURN 1'.ljust(2001)):
                generator.generate_cypher.return_value = query
                with self.assertRaisesRegex(AgentError, 'unsafe_cypher'):
                    async for _ in ai_llm.get_kg_streaming_response([dict(role='user', content='问')], trace=trace):
                        pass
            graph.driver.session.assert_not_called()
            graph.execute_query = AsyncMock(side_effect=RuntimeError('private'))
            answer = ''.join([s async for s in ai_llm.get_kg_streaming_response([dict(role='user', content='问')])])
            self.assertNotIn('private', answer)
        self.assertFalse((Path(__file__).parents[1] / 'core/llm/rag' / ('cypher_' + 'querier.py')).exists())


class Citations(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.preview = dict(nodes=[
            dict(id='m', labels=['Museum'], properties=dict(museum_name='大英博物馆')),
            dict(id='r', labels=['CulturalRelic'], properties=dict(name='鼎', dynasty='商', type='器物',
                 source_key='secret', source='https://github.com/test', url='https://www.britishmuseum.org/item',
                 img_url='https://www.britishmuseum.org/1.jpg'))],
            relationships=[dict(source='r', target='m')], rows=[dict(total_count=12)])

    def test_graph_evidence(self):
        self.preview['nodes'] *= 3
        entries = build_graph_evidence(self.preview, 4)
        self.assertEqual([e['ref'] for e in entries], ['4', '5'])
        self.assertEqual(entries[0]['source_id'], 'kg:r')
        self.assertNotRegex(numbered(entries), 'checked_at|null|node_id')
        self.assertIn('[4] 海外三馆文物知识图谱', numbered(entries))
        self.assertEqual(entries[0]['locator']['museum'], '大英博物馆')
        self.assertEqual(entries[0]['urls'], ['https://www.britishmuseum.org/item'])
        self.assertNotRegex(str(entries), 'secret|github|source_key|jpg')
        self.assertIn('12', entries[0]['excerpt'])
        self.assertEqual(len(build_graph_evidence(dict(rows=[dict(x=i) for i in range(12)]))), 8)

    def test_graph_size_and_cleaning(self):
        self.preview['rows'] = [dict(r=dict(source_row=23, info='中' * 800))] * 21
        result = sanitize_graph_snapshot('RETURN 1', self.preview)['result']
        self.assertNotRegex(str(result), 'source_key|source_row|github')
        self.assertEqual(len(result['rows']), 20)
        self.assertEqual(len(result['rows'][0]['r']['info']), 400)
        self.preview.update(nodes=[dict(id=i, properties={str(j):'唐' * 600 for j in range(10)}) for i in range(40)],
                            relationships=[dict(source=i % 40, target=0) for i in range(80)])
        graph = sanitize_graph_snapshot('RETURN 1', self.preview)
        self.assertLessEqual(len(json.dumps(graph, ensure_ascii=False).encode()), 65536)
        result = graph['result']
        self.assertTrue(result['truncated'])
        self.assertEqual(result['rows'], [])
        self.assertEqual([result[k + '_count'] for k in ('node', 'relationship', 'row')], [40, 80, 21])
        ids = {n['id'] for n in result['nodes']}
        self.assertTrue(all({r['source'], r['target']} <= ids for r in result['relationships']))

    async def test_both_and_legacy_number_before_start(self):
        passage = Passage('id', 'doc', 'rev', '标题', '资料' * 400, 'L2', (), '2026-12-21', 'public_knowledge')
        events = []

        async def trace(kind, **data):
            events.append((kind, trace_payload(kind, data, set())))

        async def stream(messages, **kwargs):
            self.assertIn('[1]', messages[0]['content'])
            await trace('answer.started')
            yield '答[1]'

        with patch.object(router, 'search_graph', return_value=build_graph_evidence(self.preview)), \
                patch.object(ai_llm, 'get_streaming_response', stream), \
                patch.object(router, 'decide', return_value=('国博', 'both', '对比', False)):
            for mode in (2, 5):
                events.clear()
                async for _ in router.answer_stream(mode, [dict(role='user', content='国博')], 'test', trace,
                        [passage], lambda *_: ([passage], []), 'public', 'auto'):
                    pass
                self.assertEqual([k for k, _ in events[-2:]], ['evidence.ready', 'answer.started'])
                entries = events[-2][1]['evidence']
                self.assertEqual([e['ref'] for e in entries], ['1'] if mode == 2 else ['1','2','3'])
                self.assertEqual(entries[0]['checked_at'], '2026-12-21')
                self.assertEqual(entries[0]['revision'], 'rev')
                self.assertEqual(len(entries[0]['excerpt']), 500)
