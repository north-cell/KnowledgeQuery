"""Retrieval operates on an already authorized snapshot of passages."""
from dataclasses import dataclass
from hashlib import sha256
from itertools import zip_longest
import re

from .lexical import build_index, rank


@dataclass(frozen=True)
class Passage:
    id: str
    source_id: str
    revision: str
    title: str
    text: str
    locator: str
    urls: tuple = ()
    checked_at: str | None = None
    source_type: str = 'knowledge'


@dataclass(frozen=True)
class Hit:
    chunk_id: str
    rank: int
    raw_score: float
    metric: str
    channel: str


def passage_id(document_id, ordinal):
    return sha256(f'{document_id}:{ordinal}'.encode()).hexdigest()


def split_queries(query):
    # Commas often separate background information from a question.
    parts = [p.strip() for p in re.split(r'[？?；;]', query) if p.strip()]
    if len(parts) == 2:
        # A follow-up clause about the same object needs its original subject.
        if re.match(r'^(?:它|其|该|这件|这幅|这座|冠上|器身|器腹|鼎身|鼎内|剑身|剑格|盖上|底部)', parts[1]):
            parts[1] = parts[0] + '，' + parts[1]
        return parts
    clauses = [p.strip() for p in re.split(r'[，,]', query) if p.strip()]
    question_words = r'多少|多重|几点|什么|哪[里个件座儿]|怎么|如何|何时|是否|能否|几[张件个]'
    if len(clauses) == 2 and all(re.search(question_words, part) for part in clauses):
        return clauses
    return [query]


def expand_query(query):
    """Bridge common conversational terms to museum service terminology."""
    synonyms = (
        (('进去', '进馆'), '入馆'),
        (('最晚几点', '最迟几点'), '截止时间'),
        (('去不了', '取消预约', '取消', '退订'), '退票'),
        (('没去', '未到场', '不去'), '未履约 爽约'),
        (('手机语音', '语音讲解'), '语音导览'),
        (('行李箱', '旅行箱', '拉杆箱', '大箱子'), '行李寄存'),
        (('哪个厅', '哪个展厅', '在哪个厅'), '展厅'),
    )
    terms = [formal for variants, formal in synonyms if any(word in query for word in variants)]
    if any(word in query for word in ('进馆', '入馆', '进去')) and any(
            word in query for word in ('最晚', '最迟', '几点')):
        terms.append('停止入馆 开放时间')
    return ' '.join([query, *terms])


def retrieve(query, passages, k=3, mode='lexical', dense=None, rerank=None, queries=None, expand=False,
             candidate_k=10, rerank_k=10):
    """Return final passages and diagnostic rankings, keeping scores in their native metric."""
    if not passages:
        return [], []
    by_id = {p.id: p for p in passages}
    index = (build_index({p.id: p.title + '\n' + p.text for p in passages})
             if mode in ('lexical', 'hybrid') else None)
    candidate_k = max(candidate_k, k)
    diagnostics = []
    rankings = []
    for subquery in queries or split_queries(query):
        channels = []
        if mode in ('lexical', 'hybrid'):
            lexical_query = expand_query(subquery) if expand else subquery
            channels.append([Hit(key, i, score, 'BM25', 'lexical')
                             for i, (key, score) in enumerate(rank(lexical_query, *index, k=candidate_k), 1)])
        if mode in ('dense', 'hybrid'):
            if dense is None:
                raise ValueError('Dense index unavailable')
            channels.append(dense.search(subquery, list(by_id), candidate_k))
        scores = {}
        for channel in channels:
            for hit in channel:
                if hit.chunk_id in by_id:
                    scores[hit.chunk_id] = scores.get(hit.chunk_id, 0) + 1 / (60 + hit.rank)
        ordered = sorted(scores, key=lambda key: -scores[key])
        rerank_scores = []
        if rerank and ordered:
            candidates = ordered[:max(rerank_k, k)]
            values = rerank(subquery, [by_id[key] for key in candidates])
            rerank_scores = sorted(zip(candidates, values), key=lambda pair: -pair[1])
            ordered = [key for key, _ in rerank_scores]
        diagnostics.append(dict(query=subquery, channels=[[vars(h) for h in c] for c in channels],
                                ranked=ordered, rerank_scores=rerank_scores))
        rankings.append(ordered)
    # Reserve one result for each explicit question, then fill remaining slots.
    merged = list(dict.fromkeys(row[0] for row in rankings if row))
    for row in zip_longest(*rankings):
        merged.extend(key for key in row if key and key not in merged)
    return [by_id[key] for key in merged[:k]], diagnostics
