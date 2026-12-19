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

    async def test_milvus_trace_and_fallback(self):
        milvus = ModuleType('pymilvus')
        milvus.connections = SimpleNamespace(connect=Mock())
        embeddings = ModuleType('langchain_huggingface')
        embeddings.HuggingFaceEmbeddings = Mock()
        store = ModuleType('langchain_milvus')
        search = Mock(return_value=[(SimpleNamespace(page_content='测试资料'),0.1)])
        store.Milvus = Mock(return_value=SimpleNamespace(similarity_search_with_score=search))
        modules = {'pymilvus':milvus,'langchain_huggingface':embeddings,'langchain_milvus':store}
        with patch.dict('sys.modules',modules):
            result = [chunk async for chunk in self.llm.get_kb_streaming_response(self.messages,trace=self.trace)]
            self.assertEqual(result,['测试回答'])
            self.assertEqual([p['name'] for k,p in self.events if k=='tool.started'],
                             ['kb.prepare','milvus.connect','embedding.load','milvus.search'])
            self.assertIn(('tool.finished',{'name':'milvus.search','status':'ok','hits':1}),self.events)
            self.assertIn(('context.retrieved',{'count':1}),self.events)
            self.events.clear()
            search.return_value = []
            result = [chunk async for chunk in self.llm.get_kb_streaming_response(self.messages,trace=self.trace)]
            self.assertEqual(result,['测试回答'])
            self.assertIn(('answer.fallback',{}),self.events)
            self.assertIn(('tool.finished',{'name':'milvus.search','status':'empty','hits':0}),self.events)

    async def test_graph_trace(self):
        cypher = SimpleNamespace(generate_cypher=AsyncMock(return_value='MATCH (n) RETURN n LIMIT 1'))
        graph = SimpleNamespace(execute_query=AsyncMock(return_value=[{'name':'示例'}]),
                                format_results=AsyncMock(return_value='示例'),close=AsyncMock())
        with patch('core.llm.CypherGenerator',return_value=cypher),patch('core.llm.KnowledgeGraph',return_value=graph):
            result = [chunk async for chunk in self.llm.get_kg_streaming_response(self.messages,trace=self.trace)]
        self.assertEqual(result,['测试回答'])
        self.assertEqual([p['name'] for k,p in self.events if k=='tool.started'],['cypher.generate','neo4j.query'])
        self.assertIn(('tool.finished',{'name':'neo4j.query','status':'ok','hits':1}),self.events)
        graph.close.assert_awaited_once()
