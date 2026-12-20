import unittest
from unittest.mock import Mock

from core.rag.base import Hit, Passage, retrieve, split_queries


class RetrieverTests(unittest.TestCase):
    def setUp(self):
        self.a = Passage('a', 'doc1', 'r1', '开放时间', '夏季最晚入馆时间为17时。', '1')
        self.b = Passage('b', 'doc2', 'r2', '行李寄存', '大件行李可以在服务台寄存。', '2')

    def test_split_and_merge(self):
        question = '夏季最晚几点能进去？大件行李去哪寄存？'
        self.assertEqual(len(split_queries(question)), 2)
        hits, traces = retrieve(question, [self.a, self.b], 2)
        self.assertEqual({p.id for p in hits}, {'a', 'b'})
        self.assertEqual(len(traces), 2)

    def test_hybrid_uses_scope_and_preserves_metrics(self):
        dense = Mock()
        dense.search.return_value = [Hit('secret', 1, .99, 'COSINE', 'dense'),
                                     Hit('b', 2, .82, 'COSINE', 'dense')]
        hits, traces = retrieve('行李寄存', [self.a, self.b], 3, 'hybrid', dense)
        self.assertEqual([h.id for h in hits], ['b'])
        self.assertEqual(dense.search.call_args.args[1], ['a', 'b'])
        self.assertEqual(traces[0]['channels'][1][1]['raw_score'], .82)

    def test_empty_and_rerank(self):
        self.assertEqual(retrieve('zzxx', [self.a, self.b])[0], [])
        rerank = Mock(return_value=[0.1, 0.9])
        hits, traces = retrieve('开放时间行李寄存', [self.a, self.b], 2, rerank=rerank)
        args = rerank.call_args.args
        self.assertEqual(hits[0], args[1][1])
        self.assertEqual(traces[0]['rerank_scores'][0][1], .9)
