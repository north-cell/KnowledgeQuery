import asyncio
import json
import re
from time import monotonic

from .contracts import AgentError, Answer, Decision, SearchDocsArgs
from .tools import TOOLS, search_docs


async def _generate(method, messages, inputs, validate, context, failure):
    for attempt in range(2):
        try:
            raw = await asyncio.wait_for(method(messages, inputs), context.deadline - monotonic())
            return validate(raw)
        except (ValueError, TypeError, KeyError):
            if attempt:
                raise AgentError(failure) from None
            messages = [*messages, {'role': 'user', 'content': '格式或引用无效，请严格按约定重新输出一次。'}]
        except asyncio.TimeoutError:
            raise AgentError('model_timeout') from None


def _validate_call(raw):
    call = Decision.model_validate(raw)
    if call.name == 'search_docs':
        SearchDocsArgs.model_validate(call.arguments)
    elif call.arguments:
        raise ValueError('unexpected arguments')
    return call


async def run_once(content, model, context, emit):
    messages = [{'role': 'user', 'content': content}]
    try:
        call = await _generate(model.decide, messages, TOOLS, _validate_call, context, 'invalid_decision')
    except AgentError as exc:
        fallback = getattr(model, 'fallback_decision', None)
        if exc.code != 'invalid_decision' or fallback is None or not content.strip():
            raise
        call = _validate_call(fallback(content))
    await emit('decision.finished', {'name': call.name})
    response = dict(claims=[], gaps=[], evidence=[], decision_mode=model.decision_mode)
    if call.name != 'search_docs':
        response['gaps'] = ['你好！想了解文档中的什么内容？' if call.name == 'greet' else '请补充文档中的主题或具体问题。']
        return response

    await emit('tool.started', {'name': call.name})
    result = await search_docs(SearchDocsArgs.model_validate(call.arguments), context)
    await emit('tool.finished', dict(name=call.name, status=result.status, hits=len(result.evidence)))
    if result.status in ('error', 'timeout'):
        raise AgentError(result.error_code)
    if not result.evidence:
        return dict(response, gaps=['资料不足，未找到相关依据。'])
    for i, item in enumerate(result.evidence, 1):
        item.ref = f'E{i}'
    evidence = result.model_dump()['evidence']
    messages.extend([
        {'role': 'assistant', 'tool_calls': [{'id': call.tool_call_id, 'type': 'function',
         'function': {'name': call.name, 'arguments': json.dumps(call.arguments, ensure_ascii=False)}}]},
        {'role': 'tool', 'tool_call_id': call.tool_call_id, 'content': result.model_dump_json()},
    ])
    refs = {entry.ref for entry in result.evidence}

    def validate(raw):
        answer = Answer.model_validate(raw)
        if any(not refs.issuperset(claim.refs) or re.search(r'[\[【]\s*[Ee]?\d+\s*[\]】]', claim.text)
               for claim in answer.claims):
            raise ValueError('unknown reference')
        return answer

    await emit('answer.started', {})
    try:
        answer = await _generate(model.answer, messages, evidence, validate, context, 'invalid_answer')
    except AgentError as exc:
        if exc.code != 'invalid_answer':
            raise
        await emit('answer.rejected', {})
        return dict(response, gaps=['资料不足，未能核验回答。'])
    # A specific gap can be displayed only when it quotes the original question.
    claims = [claim.model_dump() for claim in answer.claims]
    used = {ref for claim in answer.claims for ref in claim.refs}
    await emit('answer.validated', {'hits': len(used)})
    gaps = []
    if answer.gaps or not claims:
        missing = [gap for gap in answer.gaps if gap in content]
        gaps = ['资料不足，未找到相关依据：' + '；'.join(missing)] if missing else ['资料不足，未找到相关依据。']
    return dict(response, claims=claims, gaps=gaps,
                evidence=[item for item in evidence if item['ref'] in used])
