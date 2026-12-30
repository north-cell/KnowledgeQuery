"""Build the same numbered sources for generation, streaming and replay."""
import json
import re
from urllib.parse import urlsplit

OFFICIAL = {'britishmuseum.org', 'www.britishmuseum.org', 'artmuseum.princeton.edu',
            'harvardartmuseums.org', 'www.harvardartmuseums.org'}
SOURCE_NAMES = {'knowledge': '个人知识库', 'public_knowledge': '中国国家博物馆公共资料库',
                'knowledge_graph': '海外三馆文物知识图谱'}


def passage_evidence(hits):
    return [dict(ref=str(i), title=p.title, locator=p.locator, source_id=p.source_id,
                 revision=p.revision, source_type=p.source_type, excerpt=p.text[:500],
                 urls=list(p.urls), checked_at=p.checked_at) for i, p in enumerate(hits, 1)]


def tool_documents(hits):
    return [dict(title=p.title, locator=p.locator, source_id=p.source_id,
                 text=p.text[:500], urls=p.urls) for p in hits]


def numbered(evidence):
    lines = []
    for item in evidence:
        fields = {'标题': item['title'], '摘录': item['excerpt']}
        if item['checked_at']:
            fields['核对日期'] = item['checked_at']
        if item['locator'] and item['source_type'] != 'knowledge_graph':
            fields['定位'] = item['locator']
        prefix = f"[{item['ref']}] {SOURCE_NAMES[item['source_type']]}"
        lines.append(prefix + ' ' + json.dumps(fields, ensure_ascii=False))
    return '\n'.join(lines)


def sanitize_graph_snapshot(cypher, preview, max_bytes=65536):
    """Bound the UTF-8 size of the whole snapshot including query and metadata."""
    from core.llm.rag.knowledge_graph import is_trusted_image_url

    result = dict(nodes=[], relationships=[], rows=[], truncated=bool(preview.get('truncated')))
    graph = dict(cypher=cypher[:2000], result=result)

    def clean(value):
        if isinstance(value, dict):
            return {k: clean(v) for k, v in value.items()
                    if k not in ('source_key', 'source_row')
                    and (k != 'img_url' or is_trusted_image_url(v))
                    and not (isinstance(v, str) and 'github.com' in v.lower())}
        if isinstance(value, list):
            return [clean(v) for v in value]
        if isinstance(value, str):
            if len(value) > 400:
                result['truncated'] = True
            return '' if 'github.com' in value.lower() else value[:400]
        return value

    for key, limit in (('nodes', 30), ('relationships', 60), ('rows', 20)):
        items = preview.get(key, [])
        count = key[:-1] + '_count'
        result[count] = preview.get(count, len(items))
        result[key] = clean(items[:limit])

    def prune():
        ids = {n['id'] for n in result['nodes']}
        result['relationships'] = [r for r in result['relationships']
                                   if r.get('source') in ids and r.get('target') in ids]

    prune()
    for key in ('nodes', 'relationships', 'rows'):
        if len(result[key]) < result[key[:-1] + '_count']:
            result['truncated'] = True

    def too_large():
        return len(json.dumps(graph, ensure_ascii=False).encode()) > max_bytes

    if too_large():
        result.update(rows=[], truncated=True)
        while result['nodes'] and too_large():
            result['nodes'].pop()
            prune()
        if too_large():
            raise ValueError('Graph metadata exceeds byte limit')
    return graph


def official_page(value):
    if not isinstance(value, str):
        return False
    try:
        url = urlsplit(value)
        return (url.scheme in ('http', 'https') and url.hostname in OFFICIAL
                and not url.username and not url.password
                and not re.search(r'\.(jpe?g|png|gif|webp|svg|avif|tiff?|bmp)$', url.path, re.I))
    except ValueError:
        return False


FACT_NAMES = {
    'name': '名称', 'museum_name': '馆名', 'dynasty': '年代', 'type': '类别', 'size': '尺寸',
    'material_name': '材质', 'matrials': '材质', 'author': '作者', 'description': '描述',
    'location': '地点', 'established_year': '建馆时间', 'entry_time': '入藏时间', 'total_count': '匹配总数',
}


def build_graph_evidence(preview, start_ref=1, max_items=8):
    nodes = preview.get('nodes', [])
    museums = {n['id']: n['properties'].get('museum_name') or n['properties'].get('name')
               for n in nodes if 'Museum' in n.get('labels', [])}
    locations = {r['source']: museums[r['target']] for r in preview.get('relationships', [])
                 if r['target'] in museums}
    candidates = [(n['id'], n['properties']) for label in ('CulturalRelic', 'Museum')
                  for n in nodes if label in n.get('labels', [])]
    rows = preview.get('rows', [])
    if not candidates:
        unique = {}
        for row in rows:
            unique.setdefault(json.dumps(row, sort_keys=True, ensure_ascii=False), row)
        candidates = [(f'row-{i}', row) for i, row in enumerate(unique.values(), 1)]
    total = next((row['total_count'] for row in rows if 'total_count' in row), None)
    evidence, seen = [], set()
    for node_id, props in candidates:
        if len(evidence) >= min(max_items, 8):
            break
        if node_id in seen:
            continue
        seen.add(node_id)
        props = {k: v for k, v in props.items() if v is not None and k not in ('source_key', 'source_row', 'img_url')
                 and not re.search(r'github\.com|source_key|source_row', str(v), re.I)}
        title = props.get('name') or props.get('museum_name') or '图谱查询结果'
        museum = props.get('museum_name') or locations.get(node_id) or props.get('museum')
        locator = dict(museum=museum, dynasty=props.get('dynasty'), type=props.get('type'), node_id=node_id)
        facts = {'馆藏': locations.get(node_id), '匹配总数': total}
        for key in ('name', 'museum_name', 'dynasty', 'type', 'size', 'material_name', 'matrials', 'author', *props):
            value = props.get(key)
            if value is not None and 'url' not in key.lower() and not re.search(r'https?://|img_url', str(value), re.I):
                facts.setdefault(FACT_NAMES.get(key, key), value)
        excerpt = '；'.join(f'{k}：{v}' for k, v in facts.items() if v is not None)
        evidence.append(dict(ref=str(start_ref + len(evidence)), source_type='knowledge_graph',
                             source_id=f'kg:{node_id}'[:256], revision='neo4j', locator=locator,
                             title=str(title)[:512], excerpt=excerpt[:500], checked_at=None,
                             urls=[v for v in props.values() if official_page(v)]))
    return evidence
