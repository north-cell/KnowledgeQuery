import asyncio
from core.rag.citations import build_graph_evidence
import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from core.llm import router
from services.agent.events import trace_payload


class RouterTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.options = self.enterContext(patch.object(router.ai_llm.async_client, 'with_options'))
        self.complete = AsyncMock()
        self.options.return_value.chat.completions.create = self.complete
        self.events = []

    async def trace(self, kind, **fields):
        self.events.append((kind, fields))

    def response(self, content):
        message = SimpleNamespace(content=content)
        self.complete.return_value = SimpleNamespace(choices=[SimpleNamespace(message=message)])

    def test_normalize(self):
        history = [dict(role='user', content='旧' * 3800), dict(role='assistant', content='答' * 999),
                   dict(role='assistant', content='答复\n\n[用户已终止回答]'), dict(role='assistant', content=' '),
                   dict(role='assistant', content='恕不臆测'), dict(role='user', content='错误', status='failed')]
        items = router.normalize_rewrite_history(history)
        self.assertEqual([len(item['content']) for item in items], [3498, 500, 2])
        self.assertEqual(len(router.normalize_rewrite_history(history * 5, max_chars=50000)), 6)

    async def test_short_circuit_and_structured_rewrite(self):
        for mode in ('general_qa', 'public_kb', 'overseas_kg', 'personal_kb'):
            self.assertEqual((await router.decide('原问', [], mode, 'test'))[:2], ('原问', mode))
        self.options.assert_not_called()
        result = dict(rewritten_query='鼎多重？', changed=True, route='both', reason='跨馆')
        self.response('```json\n' + json.dumps(result) + '\n```')
        history = [dict(role='user', content='鼎')]
        locked = await router.decide('它多重？', history, 'personal_kb', 'test')
        self.assertEqual(locked[:2], ('鼎多重？', 'personal_kb'))
        self.options.assert_called_once_with(max_retries=0, timeout=8.0)
        self.complete.assert_awaited_once()
        self.assertEqual(self.complete.await_args.kwargs['max_tokens'], 256)
        auto = await router.decide('它多重？', history, 'auto', 'test')
        self.assertEqual(auto, ('鼎多重？', 'both', '跨馆', False))
        first = await router.decide('原问', [], 'auto', 'test')
        self.assertEqual(first[:2], ('原问', 'both'))
        self.assertEqual(self.complete.await_count, 3)

    async def test_router_fallback_rejects_private_and_malformed_data(self):
        for text in ('not json', '{"route":"personal_kb","rewritten_query":"问","changed":false}'):
            self.response(text)
            for q, route in [('大英博物馆','overseas_kg'),('开放时间','public_kb'),
                             ('有哪些玉器','both'),('什么是范铸法','general_qa')]:
                value = await router.decide(q, [], 'auto', None)
                self.assertEqual(value[:2], (q, route))
                self.assertTrue(value[-1])
        for error in (TimeoutError, ConnectionError):
            self.complete.side_effect = error
            result = await router.decide('它呢', [dict(role='user', content='玉器')], 'public_kb', None)
            self.assertEqual(result[:2], ('它呢', 'public_kb'))
            self.assertTrue(result[-1])

    async def answer(self, query, route, mode='auto'):
        return ''.join([s async for s in router.smart_answer(
            query, mode, route, '理由', False, 'test', self.trace, (), Mock())])

    async def test_parallel_single_success_and_mutual_backup(self):
        started = asyncio.Event()

        async def docs(*args):
            await asyncio.wait_for(started.wait(), 1)
            return None

        async def graph(*args):
            started.set()
            return build_graph_evidence(dict(rows=[{'name':'青铜鼎'}]))

        async def answer(messages, **kwargs):
            self.assertIn('青铜鼎', messages[0]['content'])
            yield '馆藏'

        self.enterContext(patch.object(router.ai_llm, 'get_streaming_response', answer))
        with patch.object(router, 'search_docs', docs), patch.object(router, 'search_graph', graph):
            self.assertEqual(await self.answer('青铜器', 'both'), '馆藏')
        for route, first, backup in [('public_kb','search_docs','search_graph'),
                                     ('overseas_kg','search_graph','search_docs')]:
            with patch.object(router, first, return_value=[]), patch.object(router, backup,
                    return_value=build_graph_evidence(dict(rows=[{'name':'青铜鼎'}]))) as other:
                self.assertEqual(await self.answer('青铜器', route), '馆藏')
                other.assert_awaited_once()
                self.assertTrue([p for k,p in self.events if k == 'route.decided'][-1]['fallback'])
                self.assertIn('恕不臆测', await self.answer('青铜器', route, route))
                other.assert_awaited_once()

    async def test_legacy_sources_use_rewritten_query_without_rerouting(self):
        self.response('{"rewritten_query":"青铜鼎多重？","changed":true,"route":"both"}')
        messages = [dict(role='user', content='介绍青铜鼎'), dict(role='user', content='它多重？')]

        async def legacy(turns, **kwargs):
            self.assertEqual(turns[-1]['content'], '青铜鼎多重？')
            yield '已检索'

        for mode, method in [(2, 'get_kb_streaming_response'), (3, 'get_kg_streaming_response')]:
            with patch.object(router.ai_llm, method, legacy):
                stream = router.answer_stream(mode, messages, 'test', self.trace, (), Mock(), 'public', None)
                self.assertEqual([part async for part in stream], ['已检索'])
        self.assertEqual(self.complete.await_count, 2)
        self.assertTrue(all(kind == 'query.rewritten' for kind, _ in self.events))

    async def test_split_legacy_prefix_is_removed(self):
        async def stream(*args, **kwargs):
            for chunk in ('【基于', '知识图谱】', '\n来自海外图谱'):
                yield chunk

        with patch.object(router.ai_llm, 'get_streaming_response', stream), \
                patch.object(router, 'search_graph', return_value=build_graph_evidence(dict(rows=[{'name': '凤冠'}]))):
            self.assertEqual(await self.answer('凤冠', 'overseas_kg'), '来自海外图谱')

    async def test_out_of_scope_and_empty_never_generate(self):
        with patch.object(router, 'search_graph', return_value=[]) as graph, \
                patch.object(router, 'search_docs', return_value=[]) as docs:
            self.assertIn('恕不臆测', await self.answer('故宫门票', 'public_kb'))
            graph.assert_not_called()
            self.assertIn('恕不臆测', await self.answer('大英博物馆', 'overseas_kg'))
            docs.assert_awaited_once()
            self.assertIn('恕不臆测', await self.answer('大英博物馆', 'public_kb'))
            self.assertEqual(graph.await_count, 2)
            self.assertIn('恕不臆测', await self.answer('青铜器', 'both'))
        self.options.assert_not_called()

    def test_event_whitelist(self):
        tools = set()
        for name in ('search_docs', 'neo4j.query'):
            trace_payload('tool.started', dict(name=name), tools)
        for name, allowed in [('search_docs', {'documents','scope'}), ('neo4j.query',{'result','cypher'})]:
            fields = trace_payload('tool.finished', dict(name=name, documents=[], scope='public',
                                   result={}, cypher='MATCH', ignored=True), tools)
            self.assertEqual(set(fields), allowed | {'name'})
        self.assertFalse(tools)
        self.assertEqual(trace_payload('answer.validated', dict(hits=2), tools), {'hits': 2})
        self.assertEqual(trace_payload('decision.finished', dict(name='greet'), tools), {'name': 'greet'})
        self.assertEqual(trace_payload('route.decided', dict(route='both', kb_id='x'), tools), {'route':'both'})
        self.assertEqual(trace_payload('query.rewritten', dict(original='问', debug=1), tools), {'original':'问'})
