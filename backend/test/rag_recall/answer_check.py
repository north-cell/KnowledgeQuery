"""Live model evaluation on public data only. Run from backend; makes model calls."""
import asyncio
import argparse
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
from core.rag.public import LEGACY_PUBLIC_SOURCE, public_source


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=LEGACY_PUBLIC_SOURCE)
    parser.add_argument('--cases', type=Path)
    parser.add_argument('--case-ids', type=int, nargs='+', help='One-based case numbers from the selected case file')
    args = parser.parse_args()
    source, _ = public_source(args.source)
    with knowledge.db() as db:
        matches = [doc['id'] for doc in knowledge.documents(0, 'public')
                   if doc['status'] == 'ready' and doc['checksum'] == source.revision]
        passages = tuple(p for p in knowledge.snapshot(db, 0, 'public') if p.source_id in matches)
    if len(passages) != len(source.chunks):
        raise RuntimeError('Import the exact public sample before evaluation')
    model = create_model(decision_mode=settings.AGENT_DECISION_MODE)
    rows = []
    if args.cases:
        cases = json.loads(args.cases.read_text(encoding='utf-8'))
    else:
        cases = [{'question': question, 'evidence': []} for question in NEGATIVES]
        cases.append({'question': '司母戊鼎有多重，明天还能预约几张票？', 'evidence': None})
    selected = [(i, case) for i, case in enumerate(cases, 1) if not args.case_ids or i in args.case_ids]
    if not selected or (args.case_ids and len(selected) != len(set(args.case_ids))):
        parser.error('case number out of range')
    for i, case in selected:
        question = case['question']
        expected = case['evidence']
        row = dict(id=i, question=question, expected=expected, reference_answer=case.get('answer'))
        async def emit(kind, payload):
            if kind == 'tool.finished':
                row['tool_status'] = payload.get('status')
        try:
            result = await run_once(question, model, ToolContext(0, passages=passages,
                                    retriever=knowledge.search), emit)
            row.update(result)
            if expected == []:
                row['correct_refusal'] = not result['claims'] and any('资料不足' in gap for gap in result['gaps'])
            elif expected:
                cited = {item['title'] for item in result['evidence']}
                row['all_expected_cited'] = set(expected) <= cited
        except AgentError as exc:
            row['error'] = exc.code
            if expected == []:
                row['correct_refusal'] = False
        rows.append(row)
        print(i, row.get('correct_refusal', row.get('all_expected_cited', 'partial')), row.get('error', ''), flush=True)
    negatives = [row for row in rows if row['expected'] == []]
    summary = dict(corpus_sha256=source.revision, mode=knowledge.mode,
                   decision_mode=settings.AGENT_DECISION_MODE, model=settings.AIHUBMIX_MODEL,
                   correctly_refused=sum(r.get('correct_refusal', False) for r in negatives),
                   negative_count=len(negatives), positive_count=sum(bool(r['expected']) for r in rows),
                   all_expected_cited=sum(r.get('all_expected_cited', False) for r in rows),
                   errors=sum('error' in r for r in rows))
    output = Path(f'reports/m2_answers_{datetime.now(timezone.utc):%Y%m%dT%H%M%S%fZ}.json')
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(dict(summary=summary, cases=rows), ensure_ascii=False, indent=2), encoding='utf-8')
    print(summary, output)


if __name__ == '__main__':
    asyncio.run(main())
