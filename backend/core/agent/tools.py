import asyncio
from functools import lru_cache
from hashlib import sha256
from time import monotonic

from core.rag.lexical import build_index, search
from core.rag.sections import parse_sections
from .contracts import Evidence, SearchDocsArgs, ToolResult


TOOLS = [
    {'type': 'function', 'function': {'name': name, 'description': description, 'parameters': schema}}
    for name, description, schema in (
        ('search_docs', '涉及事实时必须搜索中国国家博物馆公开资料。用藏品名、别名和关键词查询。',
         SearchDocsArgs.model_json_schema()),
        ('greet', '仅用于简单问候。', {'type': 'object', 'properties': {}, 'additionalProperties': False}),
        ('clarify', '需要补充对象才能检索时使用。', {'type': 'object', 'properties': {}, 'additionalProperties': False}),
    )
]


@lru_cache(maxsize=2)
def _load(path, modified):
    sections = parse_sections(path.read_text(encoding='utf-8-sig'))
    return sections, build_index(sections)


def _lookup(args, path):
    sections, index = _load(path, path.stat().st_mtime_ns)
    hits = []
    for title in search(args.query, *index, k=args.k):
        section = sections[title]
        if section.body:
            hits.append(Evidence(ref='', source_type='doc', source_id='public:' + sha256(title.encode()).hexdigest(),
                                 revision=section.revision, title=title, locator=section.locator,
                                 excerpt=section.body[:500], urls=list(section.urls), checked_at=section.checked_at))
    return ToolResult(status='ok' if hits else 'empty', evidence=hits)


async def search_docs(args, context):
    if 'public' not in context.allowed_kbs:
        return ToolResult(status='error', error_code='tool_error')
    try:
        return await asyncio.wait_for(asyncio.to_thread(_lookup, args, context.source), context.deadline - monotonic())
    except asyncio.TimeoutError:
        return ToolResult(status='timeout', error_code='tool_timeout')
    except (OSError, ValueError):
        return ToolResult(status='error', error_code='tool_error')
