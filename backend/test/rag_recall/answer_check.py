"""Live model evaluation on public data only. Run from backend; makes model calls."""
import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from compare import NEGATIVES
from config.config_info import settings
from core.agent.contracts import AgentError, ToolContext
from core.agent.model import create_model
from core.agent.runner import run_once
from services.knowledgebase import knowledge
from core.rag.public import PUBLIC_SOURCE, public_source


async def main():
    source, _ = public_source(PUBLIC_SOURCE)
    with knowledge.db() as db:
        matches = [doc['id'] for doc in knowledge.documents(0, 'public')
                   if doc['status'] == 'ready' and doc['checksum'] == source.revision]
        passages = tuple(p for p in knowledge.snapshot(db, 0, 'public') if p.source_id in matches)
    if len(passages) != len(source.chunks):
        raise RuntimeError('Import the exact public sample before evaluation')
    model = create_model(decision_mode=settings.AGENT_DECISION_MODE)
    rows = []
    async def emit(kind, payload):
        if kind == 'tool.finished':
            row['tool_status'] = payload.get('status')
    for i, question in enumerate(NEGATIVES + ['司母戊鼎有多重，明天还能预约几张票？'], 1):
        row = dict(id=i, question=question)
        try:
            result = await run_once(question, model, ToolContext(0, passages=passages,
                                    retriever=knowledge.search), emit)
            row.update(result)
            if i <= len(NEGATIVES):
                row['correct_refusal'] = not result['claims'] and any('资料不足' in gap for gap in result['gaps'])
        except AgentError as exc:
            row['error'] = exc.code
            row['correct_refusal'] = False
        rows.append(row)
        print(i, row.get('correct_refusal', 'partial'), row.get('error', ''), flush=True)
    summary = dict(corpus_sha256=source.revision, mode=knowledge.mode,
                   decision_mode=settings.AGENT_DECISION_MODE, model=settings.AIHUBMIX_MODEL,
                   correctly_refused=sum(r.get('correct_refusal', False) for r in rows[:len(NEGATIVES)]),
                   negative_count=len(NEGATIVES), errors=sum('error' in r for r in rows))
    output = Path(f'reports/m2_answers_{datetime.now(timezone.utc):%Y%m%dT%H%M%S%fZ}.json')
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(dict(summary=summary, cases=rows), ensure_ascii=False, indent=2), encoding='utf-8')
    print(summary, output)


if __name__ == '__main__':
    asyncio.run(main())
