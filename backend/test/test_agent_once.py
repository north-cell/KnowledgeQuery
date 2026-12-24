import unittest
from time import monotonic
from unittest.mock import AsyncMock

from core.agent.contracts import AgentError, ToolContext
from core.agent.model import FakeModel
from core.agent.runner import run_once
from core.rag.public import LEGACY_PUBLIC_SOURCE


CALL = dict(name='search_docs', arguments={'query': '司母戊鼎', 'k': 1}, tool_call_id='original')
ANSWER = {'claims': [{'text': '资料记载其重量为 832.84 千克。', 'refs': ['E1']},
                     {'text': '器身与四足整体铸成，鼎耳随后另行浇铸。', 'refs': ['E1']}], 'gaps': []}


class AgentTests(unittest.IsolatedAsyncioTestCase):
    async def ask(self, decision=CALL, answer=ANSWER, **kwargs):
        self.emit = AsyncMock()
        self.model = FakeModel(decision, answer)
        return await run_once('司母戊鼎有多重？', self.model, ToolContext(1, source=LEGACY_PUBLIC_SOURCE, **kwargs), self.emit)

    async def test_greet_and_clarify(self):
        for name in ('greet', 'clarify'):
            self.assertTrue((await self.ask(dict(CALL, name=name, arguments={})))['gaps'])
            self.emit.assert_awaited_once_with('decision.finished', {'name': name})

    async def test_grounding_and_call_id(self):
        result = await self.ask()
        self.assertEqual(result['claims'], ANSWER['claims'])
        evidence, = result['evidence']
        self.assertIn('832.84', evidence['excerpt'])
        self.assertEqual(evidence['checked_at'], '2026-12-02')
        self.assertEqual(evidence['locator'], 'L52-L53')
        self.assertEqual(self.model.messages[-1]['tool_call_id'], 'original')
        self.assertEqual([c.args[0] for c in self.emit.await_args_list],
                         ['decision.finished', 'tool.started', 'tool.finished', 'answer.started', 'answer.validated'])

    async def test_empty(self):
        result = await self.ask(dict(CALL, arguments={'query': 'xyzzzzxyz'}))
        self.assertFalse(result['claims'])
        self.assertTrue(result['gaps'])

    async def test_invalid(self):
        for decision in [dict(CALL, name='other'), *(dict(CALL, arguments=args) for args in
                         [{'query':' '}, {'query':'x'*301}, {'query':'x','k':6},
                          {'query':'xx','user_id':2}, {'query':'xx','path':'a'}])]:
            with self.assertRaisesRegex(AgentError, 'invalid_decision'):
                await self.ask(decision)
            self.emit.assert_not_awaited()

    async def test_unknown_and_empty_refs(self):
        for refs in (['E9'], []):
            result = await self.ask(answer={'claims':[{'text':'无效', 'refs':refs}], 'gaps':[]})
            self.assertFalse(result['claims'])
            self.assertTrue(result['gaps'])

    async def test_timeout_and_denied(self):
        with self.assertRaisesRegex(AgentError, 'model_timeout'):
            await self.ask(TimeoutError())
        with self.assertRaisesRegex(AgentError, 'model_timeout'):
            await self.ask(deadline=monotonic()-1)
        with self.assertRaisesRegex(AgentError, 'tool_error'):
            await self.ask(allowed_kbs=frozenset())

    async def test_repair_once_and_second_round_has_no_tools(self):
        import json
        from types import SimpleNamespace
        from core.agent.model import ChatModel

        def reply(content):
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])

        create = AsyncMock(side_effect=[reply('not json'),
                           reply(json.dumps({'name':'search_docs', 'arguments':CALL['arguments']})),
                           reply(json.dumps(ANSWER))])
        client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
        result = await run_once('司母戊鼎', ChatModel(client, 'test', 'json'), ToolContext(1), AsyncMock())
        self.assertEqual(result['decision_mode'], 'json')
        self.assertEqual(result['claims'], ANSWER['claims'])
        self.assertEqual(create.await_count, 3)
        self.assertNotIn('tools', create.await_args.kwargs)

    async def test_model_decision_fallback_uses_original_question(self):
        import json
        from types import SimpleNamespace
        from core.agent.model import ChatModel

        def reply(content):
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])

        create = AsyncMock(side_effect=[reply('not json'), reply('still not json'), reply(json.dumps(ANSWER))])
        model = ChatModel(SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create))),
                          'test', 'json')
        result = await run_once('司母戊鼎有多重？', model, ToolContext(1, source=LEGACY_PUBLIC_SOURCE), AsyncMock())
        self.assertEqual(result['claims'], ANSWER['claims'])
        self.assertEqual(create.await_count, 3)

    async def test_overlong_answer_and_correction_limit(self):
        model = FakeModel(CALL)
        model.answer = AsyncMock(return_value={'claims':[{'text':'x'*401, 'refs':['E1']}], 'gaps':[]})
        result = await run_once('司母戊鼎', model, ToolContext(1), AsyncMock())
        self.assertFalse(result['claims'])
        self.assertEqual(model.answer.await_count, 2)

    def test_metadata_and_multiple_urls(self):
        from core.rag.sections import parse_sections
        text = '资料核对日期：2026年12月2日。\n【文物】甲\n正文\n来源：https://a.cn/　资料 https://b.cn/'
        item = parse_sections(text)['【文物】甲']
        self.assertEqual(item.body, '正文')
        self.assertEqual(item.urls, ('https://a.cn/', 'https://b.cn/'))
        self.assertEqual(item.locator, 'L2-L3')
        self.assertNotEqual(item.revision, parse_sections(text.replace('正文', '改版'))['【文物】甲'].revision)

    async def test_ref_in_prose_is_rejected(self):
        result = await self.ask(answer={'claims':[{'text':'伪造 [E9]', 'refs':['E1']}], 'gaps':[]})
        self.assertFalse(result['claims'])
