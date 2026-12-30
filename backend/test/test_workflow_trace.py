import unittest
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace, ModuleType
from unittest.mock import AsyncMock, Mock, patch

from core.agent.contracts import AgentError
from core.llm import AiHubMixLLM


async def model_stream():
    yield SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content='测试回答'))])


class WorkflowTraceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.llm = AiHubMixLLM.__new__(AiHubMixLLM)
        self.llm.model = 'test'
        self.llm.async_client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(
            create=AsyncMock(side_effect=lambda **kwargs: model_stream()))))
        self.llm._executor = ThreadPoolExecutor(max_workers=1)
        self.addCleanup(self.llm._executor.shutdown)
        self.events = []
        self.messages = [{'role':'user','content':'测试问题'}]

    async def trace(self, kind, **payload):
        self.events.append((kind,payload))

    async def test_normal_stream_and_error(self):
        result = [chunk async for chunk in self.llm.get_streaming_response(self.messages,trace=self.trace)]
        self.assertEqual(result,['测试回答'])
        self.assertEqual(self.events,[('answer.started',{})])
        self.llm.async_client.chat.completions.create.side_effect = TimeoutError()
        with self.assertRaisesRegex(AgentError,'model_timeout'):
            async for _ in self.llm.get_streaming_response(self.messages,trace=self.trace):
                pass

    async def test_shared_retrieval_trace_and_no_evidence(self):
        from core.rag.base import Passage
        passage = Passage('chunk', 'doc', 'revision', '标题', '测试资料', '全文', source_type='public_knowledge')
        search = Mock(return_value=([passage], []))
        options = dict(trace=self.trace, passages=(passage,), retriever=search)
        result = [chunk async for chunk in self.llm.get_kb_streaming_response(self.messages, **options)]
        self.assertEqual(result, ['测试回答'])
        self.assertIn(('tool.finished', {'name':'search_docs','scope':'public','status':'ok','hits':1,
            'documents':[{'title':'标题','locator':'全文','text':'测试资料','urls':(),'source_id':'doc'}]}), self.events)
        self.assertIn(('context.retrieved', {'count':1}), self.events)
        self.events.clear()
        self.llm.async_client.chat.completions.create.reset_mock()
        search.return_value = ([], [])
        result = [chunk async for chunk in self.llm.get_kb_streaming_response(self.messages, **options)]
        self.assertIn('中国国家博物馆 923 节', ''.join(result))
        self.assertIn('恕不臆测', ''.join(result))
        self.assertIn(('tool.finished', {'name':'search_docs','scope':'public','status':'empty','hits':0,'documents':[]}), self.events)
        self.llm.async_client.chat.completions.create.assert_not_called()

    async def test_personal_no_hits_with_and_without_passages(self):
        from core.rag.base import Passage
        passage = Passage('chunk', 'doc', 'rev', '笔记', '资料', '全文')
        for passages in ([], [passage]):
            with self.subTest(empty=not passages):
                self.events.clear()
                result = [part async for part in self.llm.get_kb_streaming_response(
                    self.messages, passages=passages, kb_id='mine', trace=self.trace,
                    retriever=Mock(return_value=([], [])))]
                self.assertEqual(''.join(result), '当前所选个人知识库中暂未查到与您问题相关的依据，为保证文博信息严谨，恕不臆测。')
                self.assertIn(('tool.finished', dict(name='search_docs', scope='personal', status='empty',
                                                     hits=0, documents=[])), self.events)
        self.llm.async_client.chat.completions.create.assert_not_called()

    async def test_empty_snapshot_requires_explicit_public_id(self):
        for kb_id, scope in [(None, 'personal'), ('public', 'public')]:
            with self.subTest(kb_id=kb_id):
                self.events.clear()
                result = [part async for part in self.llm.get_kb_streaming_response(
                    self.messages, passages=[], kb_id=kb_id, trace=self.trace)]
                self.assertEqual('中国国家博物馆 923 节' in ''.join(result), scope == 'public')
                self.assertIn(('tool.finished', dict(name='search_docs', scope=scope, status='empty',
                                                     hits=0, documents=[])), self.events)

    async def test_outside_public_collection(self):
        from core.rag.base import Passage
        hit = Passage('id', 'source', 'rev', '国博预约', '免费参观', '1', source_type='public_knowledge')
        question = [{'role': 'user', 'content': '故宫太和殿门票多少钱'}]
        result = [part async for part in self.llm.get_kb_streaming_response(
            question, passages=(hit,), retriever=lambda *_: ([hit], []), trace=self.trace)]
        self.assertIn('恕不臆测', ''.join(result))
        self.assertIn(('tool.finished', dict(name='search_docs', scope='public', status='empty', hits=0, documents=[])), self.events)
        self.llm.async_client.chat.completions.create.assert_not_called()

    async def test_empty_graph_returns_only_collection_notice(self):
        from core.llm.rag.knowledge_graph import query_preview
        graph = AsyncMock()
        graph.execute_query.return_value = []
        with patch('core.llm.CypherGenerator', return_value=AsyncMock()), patch('core.llm.KnowledgeGraph', return_value=graph):
            answer = ''.join([p async for p in self.llm.get_kg_streaming_response(self.messages, trace=self.trace)])
        self.assertIn('哈佛艺术博物馆', answer)
        self.assertNotIn('请稍后再试', answer)
        self.assertIn(('tool.finished', dict(name='neo4j.query', status='empty', hits=0, result=query_preview([]))), self.events)
        self.llm.async_client.chat.completions.create.assert_not_called()
        graph.close.assert_awaited_once()

    async def test_graph_trace(self):
        cypher = SimpleNamespace(generate_cypher=AsyncMock(return_value='MATCH (n) RETURN n LIMIT 1'))
        graph = SimpleNamespace(execute_query=AsyncMock(return_value=[{'name':'示例'}]),
                                format_results=AsyncMock(return_value='示例'),close=AsyncMock())
        with patch('core.llm.CypherGenerator',return_value=cypher),patch('core.llm.KnowledgeGraph',return_value=graph):
            result = [chunk async for chunk in self.llm.get_kg_streaming_response(self.messages,trace=self.trace)]
        self.assertEqual(result,['测试回答'])
        self.assertEqual([p['name'] for k,p in self.events if k=='tool.started'],['cypher.generate','neo4j.query'])
        self.assertIn(('tool.finished', {'name':'cypher.generate','status':'ok',
                                       'cypher':'MATCH (n) RETURN n LIMIT 1'}), self.events)
        preview = next(p['result'] for k,p in self.events if k=='tool.finished' and p['name']=='neo4j.query')
        self.assertEqual([k for k, _ in self.events[-2:]], ['evidence.ready', 'answer.started'])
        self.assertEqual(self.events[-2][1]['evidence'][0]['ref'], '1')
        self.assertEqual(preview['rows'], [{'name':'示例'}])
        self.assertEqual(preview['nodes'], [])
        graph.close.assert_awaited_once()

    async def test_cypher_language_fence(self):
        from core.llm.rag.cypher_generator import CypherGenerator
        client = SimpleNamespace(get_response=AsyncMock(return_value='```cypher\nMATCH (n) RETURN n LIMIT 5\n```'))
        self.assertEqual(await CypherGenerator(client).generate_cypher('测试'), 'MATCH (n) RETURN n LIMIT 5')

    def test_graph_preview_preserves_actual_relationship(self):
        from neo4j.graph import Graph, Node
        from core.llm.rag.knowledge_graph import QueryResults, query_preview

        graph = Graph()
        relic = Node(graph, 'relic', 1, ['CulturalRelic'], {'name':'青铜器'})
        museum = Node(graph, 'museum', 2, ['Museum'], {'museum_name':'国博'})
        relationship = graph.relationship_type('所在博物馆')(graph, 'rel', 3, {})
        relationship._start_node, relationship._end_node = relic, museum
        records = QueryResults([{'r':dict(relic), 'm':dict(museum)}],
                               SimpleNamespace(nodes=[relic, museum], relationships=[relationship]))
        preview = query_preview(records)
        self.assertEqual(preview['nodes'][0]['properties'], {'name':'青铜器'})
        self.assertEqual(preview['relationships'], [{'id':'rel','type':'所在博物馆',
                                                  'source':'relic','target':'museum','properties':{}}])
