import asyncio
import json
import unittest
from unittest.mock import AsyncMock, Mock, patch

from neo4j import READ_ACCESS

from core.llm import AiHubMixLLM, router
from core.llm.rag.knowledge_graph import KnowledgeGraph, is_trusted_image_url, validate_read_query
from core.rag.citations import build_graph_evidence, sanitize_graph_snapshot


BM = 'https://media.britishmuseum.org/a.jpg'
PU = 'https://media.artmuseum.princeton.edu/b'
HU = 'https://nrs.hvrd.art/urn-3:HUAM:567?width=3000&height=3000'


def relic(rid, **props):
    return dict(id=rid, labels=['CulturalRelic'], properties=props)


class GraphImages(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.kg = KnowledgeGraph.__new__(KnowledgeGraph)
        self.kg.driver = Mock()
        context = AsyncMock()
        self.kg.driver.session.return_value = context
        self.session = context.__aenter__.return_value
        self.tx = AsyncMock()

        async def execute(callback):
            self.assertEqual(callback.timeout, 3.0)
            return await callback(self.tx)

        self.session.execute_read.side_effect = execute

    def test_image_hosts(self):
        for url in (BM, PU, HU, HU.upper(), 'https://nrs.hvrd.art:443/x', BM.ljust(400, 'a')):
            self.assertEqual(is_trusted_image_url(url), url)
        for url in (None, {}, 'javascript:alert(0)', 'https://github.com/x', 'http://nrs.hvrd.art/x',
                    'https://nrs.hvrd.art:8443/x', HU + '\x00', HU + '\x1f',
                    'https://nrs.hvrd.art.bad.com', 'https://www.britishmuseum.org/',
                    'https://a:b@nrs.hvrd.art', 'https://@nrs.hvrd.art', 'https://[', HU.ljust(401, 'a')):
            self.assertIsNone(is_trusted_image_url(url))

    async def test_batch(self):
        nodes = [relic('1'), relic('2', img_url='bad'), relic('3', img_url=BM),
                 dict(id='m', labels=['Museum'])]
        preview = dict(nodes=nodes, relationships=[])
        self.tx.run.return_value.data.return_value = [
            dict(rid='1', urls=['bad', HU, BM]), dict(rid='2', urls=[PU]), dict(rid='3', urls=[PU])]
        self.assertIs(await self.kg.enrich_preview_images(preview), preview)
        self.kg.driver.session.assert_called_once_with(default_access_mode=READ_ACCESS)
        self.session.execute_read.assert_awaited_once()
        query, = self.tx.run.await_args.args
        validate_read_query(query)
        self.assertIn('elementId(r) IN $ids', query)
        self.assertEqual(self.tx.run.await_args.kwargs, dict(ids=['1', '2']))
        self.assertEqual([n['properties']['img_url'] for n in nodes[:3]], [HU, PU, BM])
        self.assertEqual((len(nodes), preview['relationships']), (4, []))

    async def test_skip_and_failure(self):
        for nodes in ([], [relic('r', img_url=HU)]):
            await self.kg.enrich_preview_images(dict(nodes=nodes))
        self.kg.driver.session.assert_not_called()
        preview = dict(nodes=[relic('1')])
        for error in (asyncio.TimeoutError(), RuntimeError()):
            self.tx.run.side_effect = error
            with self.assertLogs(level='WARNING'), patch('asyncio.wait_for', wraps=asyncio.wait_for) as wait:
                self.assertIs(await self.kg.enrich_preview_images(preview), preview)
                self.assertEqual(wait.await_args.kwargs['timeout'], 3.0)
                self.assertEqual(preview['nodes'], [relic('1')])

    async def test_both_routes_stream_enriched_snapshot_but_plain_evidence(self):
        async def enrich(preview):
            props = preview['nodes'][0]['properties']
            props.update(img_url=HU, source_row=10)
            return preview

        llm = AiHubMixLLM.__new__(AiHubMixLLM)
        llm.model = 'test'
        llm.async_client = Mock()
        llm.async_client.chat.completions.create = AsyncMock()
        for module in ('core.llm', 'core.llm.router'):
            graph = AsyncMock()
            graph.execute_query.return_value = [{'name': '玉环'}]
            graph.enrich_preview_images.side_effect = enrich
            generator = AsyncMock()
            generator.generate_cypher.return_value = 'MATCH (r:CulturalRelic) RETURN r'
            trace = AsyncMock()
            preview = dict(nodes=[relic('r', name='玉环')])
            with patch(module + '.KnowledgeGraph', return_value=graph), \
                    patch(module + '.CypherGenerator', return_value=generator), \
                    patch(module + '.query_preview', return_value=preview):
                if module == 'core.llm':
                    async for _ in llm.get_kg_streaming_response([dict(role='user', content='玉环')], trace=trace):
                        pass
                    self.assertNotIn(HU, str(llm.async_client.chat.completions.create.await_args))
                else:
                    self.assertNotIn(HU, str(await router.search_graph('玉环', trace)))
            graph.enrich_preview_images.assert_awaited_once()
            graph.close.assert_awaited_once()
            result = next(c.kwargs['result'] for c in trace.await_args_list if 'result' in c.kwargs)
            self.assertEqual(result['nodes'][0]['properties'], {'name': '玉环', 'img_url': HU})

    def test_snapshot_and_evidence(self):
        official = 'https://www.britishmuseum.org/'
        nodes = [relic('r', name='鼎', img_url=HU, url=official), relic('2', img_url=official),
                 dict(id='i', labels=['Image'], properties=dict(img_url=BM))]
        snapshot = sanitize_graph_snapshot('RETURN 1', dict(nodes=nodes))['result']
        self.assertEqual(snapshot['nodes'][0]['properties']['img_url'], HU)
        self.assertNotIn('img_url', snapshot['nodes'][1]['properties'])
        evidence = build_graph_evidence(dict(nodes=nodes))
        self.assertEqual(len(evidence), 2)
        self.assertEqual(evidence[0]['urls'], [official])
        self.assertEqual(evidence[1]['urls'], [])
        self.assertNotRegex(str(evidence), 'img_url|nrs.hvrd|media.britishmuseum')
        nodes.extend(relic(str(i), img_url=BM, name='青' * 500, description='鼎' * 500) for i in range(40))
        graph = sanitize_graph_snapshot('RETURN 1', dict(nodes=nodes, rows=nodes))
        self.assertTrue(graph['result']['truncated'])
        self.assertLessEqual(len(json.dumps(graph, ensure_ascii=False).encode()), 65536)
        self.assertEqual(graph['result']['nodes'][0]['properties']['img_url'], HU)
