"""Compare the production retriever on the same public corpus. Run from backend."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
from statistics import mean
import sys
from time import perf_counter
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from core.rag.base import Passage, retrieve, passage_id, split_queries
from core.rag.dense import DenseIndex, Reranker, EMBEDDING_MODEL, DIMENSION
from core.rag.public import LEGACY_PUBLIC_SOURCE, public_source


NEGATIVES = [
    '唐代长安城李白宅邸的具体门牌号是多少？', '秦始皇陵地宫内的水银含量是多少吨？', '火星上的第一座博物馆何时开放？',
    '青鳞铜鲸的出土地点在哪里？', '琉璃星盘甲号的重量是多少？', '月桂玉凤七号的纹饰是什么？',
    '明天国博上午还有多少张预约票？', '今天下午三点的讲解还剩几个名额？', '现在馆内还有多少个空储物柜？',
    '司母戊鼎的精确合金元素百分比是多少？', '四羊方尊目前展柜的具体温度是多少？', '国博开放大厅昨天下午的客流人数是多少？'
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode', choices=['lexical', 'dense', 'hybrid'], action='append', required=True)
    parser.add_argument('--source', type=Path, default=LEGACY_PUBLIC_SOURCE)
    parser.add_argument('--cases', type=Path, default=Path(__file__).with_name('cases.json'))
    parser.add_argument('--embedding-model', default=EMBEDDING_MODEL)
    parser.add_argument('--dimension', type=int, default=DIMENSION)
    parser.add_argument('--query-prefix', default='')
    parser.add_argument('--index-type', choices=['', 'FLAT'], default='')
    parser.add_argument('--candidate-k', type=int, default=10)
    parser.add_argument('--rerank-k', type=int, default=10)
    parser.add_argument('--reuse-index', action='store_true', help='Reuse a verified experiment collection')
    parser.add_argument('--split', action='store_true')
    parser.add_argument('--expand', action='store_true')
    parser.add_argument('--rerank-model')
    parser.add_argument('--milvus-uri', default='reports/m2_experiment.db')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if args.output and len(args.mode) != 1:
        parser.error('--output requires exactly one --mode')
    source, _ = public_source(args.source)
    passages = [Passage(passage_id(source.revision, i), source.revision, c['revision'], c['title'],
                        c['text'], c['locator'], tuple(c['urls']), c['checked_at'])
                for i, c in enumerate(source.chunks)]
    cases_path = args.cases
    cases = json.loads(cases_path.read_text(encoding='utf-8'))
    titles = {p.title for p in passages}
    assert all(set(c['evidence']) <= titles for c in cases)
    dense = None
    if any(mode != 'lexical' for mode in args.mode):
        model_key = sha256(f'{args.embedding_model}:{args.dimension}:{args.index_type}'.encode()).hexdigest()[:12]
        dense = DenseIndex(SimpleNamespace(RAG_COLLECTION='experiment_' + source.revision[:12] + '_' + model_key,
                          RAG_MILVUS_URI=args.milvus_uri, MILVUS_HOST='', MILVUS_PORT='', MILVUS_DATABASE='',
                          RAG_EMBEDDING_MODEL=args.embedding_model, RAG_EMBEDDING_DIMENSION=args.dimension,
                          RAG_QUERY_PREFIX=args.query_prefix, RAG_INDEX_TYPE=args.index_type))
        started = perf_counter()
        if not args.reuse_index or not dense.has_ids([p.id for p in passages]):
            dense.upsert(passages)
        print(f'Vector index ready: {(perf_counter()-started):.2f}s')
    rerank = Reranker(args.rerank_model) if args.rerank_model else None
    if all(case['evidence'] for case in cases):
        cases += [{'question': q, 'evidence': []} for q in NEGATIVES]
    for mode in args.mode:
        evaluate(args, mode, source, passages, cases, cases_path, dense, rerank)


def evaluate(args, mode, source, passages, cases, cases_path, dense, rerank):
    rows = []
    by_id = {p.id: p.title for p in passages}
    for i, case in enumerate(cases, 1):
        question = case['question']
        start = perf_counter()
        hits, diagnostics = retrieve(question, passages, 3, mode, dense, rerank,
                                     split_queries(question) if args.split else [question], args.expand,
                                     candidate_k=args.candidate_k, rerank_k=args.rerank_k)
        elapsed = (perf_counter() - start) * 1000
        expected = set(case['evidence'])
        retrieved = [p.title for p in hits]
        candidates = {by_id[hit['chunk_id']] for trace in diagnostics for channel in trace['channels']
                      for hit in channel if hit['chunk_id'] in by_id}
        rows.append(dict(id=i, question=question, expected=case['evidence'], retrieved=retrieved,
                         reference_answer=case.get('answer'),
                         candidate_recall=len(expected.intersection(candidates))/len(expected) if expected else None,
                         recall_at_3=len(expected.intersection(retrieved))/len(expected) if expected else None,
                         all_hit=expected <= set(retrieved) if expected else None,
                         elapsed_ms=elapsed, rankings=diagnostics))
    positive = [row for row in rows if row['expected']]
    negative = [row for row in rows if not row['expected']]
    double = [r for r in positive if len(r['expected']) == 2]
    times = sorted(r['elapsed_ms'] for r in positive[1:])
    summary = dict(mode=mode, split=args.split, expand=args.expand, rerank_model=args.rerank_model,
                   embedding_model=args.embedding_model if mode != 'lexical' else None,
                   candidate_k=args.candidate_k, rerank_k=args.rerank_k, index_type=args.index_type,
                   corpus_sha256=source.revision,
                   cases_sha256=sha256(cases_path.read_bytes()).hexdigest(),
                   recall_at_3=mean(r['recall_at_3'] for r in positive),
                   candidate_recall=mean(r['candidate_recall'] for r in positive),
                   all_hit=sum(r['all_hit'] for r in positive), case_count=len(positive),
                   double_all_hit=sum(r['all_hit'] for r in double), double_count=len(double),
                   cold_ms=positive[0]['elapsed_ms'], p50_ms=times[len(times)//2],
                   p95_ms=times[min(len(times)-1, int(len(times)*.95))],
                   negative_no_hit=sum(not r['retrieved'] for r in negative),
                   negative_count=len(negative))
    output = args.output or Path(f'reports/m2_{mode}_{datetime.now(timezone.utc):%Y%m%dT%H%M%S%fZ}.json')
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('x', encoding='utf-8') as handle:
        json.dump(dict(summary=summary, titles=by_id, cases=rows), handle, ensure_ascii=False, indent=2)
    print(json.dumps(summary, ensure_ascii=False))
    print(output)


if __name__ == '__main__':
    main()
