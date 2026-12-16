"""Run from backend with python -m core.agent.probe. Uses only public fixture data."""
import asyncio
import json

from .contracts import AgentError, Answer, ToolContext
from .model import create_model
from .runner import run_once


async def probe():
    question = '司母戊鼎有多重？'
    report = {'native_tool': 'unverified', 'structured_json': 'unverified'}

    async def emit(kind, payload):
        if kind == 'tool.started':
            report[model.decision_mode + '_tool'] = 'pass'

    for mode in ('native', 'json'):
        model = create_model(decision_mode=mode)
        try:
            result = await run_once(question, model, ToolContext(0), emit)
            if result['claims'] and any('832.84' in c['text'] for c in result['claims']):
                report.update(structured_json='pass', decision_mode=mode, cited_weight='pass')
                break
            report[mode + '_result'] = 'missing_cited_weight'
        except AgentError as error:
            report[mode + '_result'] = error.code
        if report['native_tool'] == 'pass':
            break
    if report['structured_json'] != 'pass':
        try:
            model = create_model(decision_mode='json')
            raw = await model.answer([{'role':'user', 'content':question}],
                                     [{'ref':'E1', 'excerpt':'司母戊鼎重量为832.84千克。'}])
            answer = Answer.model_validate(raw)
            report['structured_json'] = 'pass' if answer.claims and all(
                c.refs == ['E1'] for c in answer.claims) else 'failed'
        except AgentError as error:
            report['structured_json'] = error.code
        except (ValueError, TypeError):
            report['structured_json'] = 'invalid'
    print(json.dumps(report))


if __name__ == '__main__':
    asyncio.run(probe())
