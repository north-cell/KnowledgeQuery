import unittest
from unittest.mock import Mock
from types import SimpleNamespace

from core.rag.base import Hit, Passage, expand_query, retrieve, split_queries
from core.rag.dense import DenseIndex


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

    def test_search_reformulation_keeps_subject_and_expands_aliases(self):
        questions = split_queries('孝端皇后的凤冠在哪个厅？冠上有多少珍珠？')
        self.assertIn('孝端皇后的凤冠', questions[1])
        self.assertIn('冠上有多少珍珠', questions[1])
        self.assertIn('展厅', expand_query(questions[0]))
        self.assertIn('行李寄存', expand_query('旅行箱放在哪里'))

    def test_candidate_limit_is_distinct_from_final_limit(self):
        dense = Mock()
        dense.search.return_value = [Hit('a', 1, .9, 'COSINE', 'dense')]
        hits, _ = retrieve('开放时间', [self.a, self.b], 1, 'dense', dense, candidate_k=20)
        self.assertEqual([self.a], hits)
        dense.search.assert_called_once_with('开放时间', ['a', 'b'], 20)

    def test_dense_index_checks_current_collection_ids(self):
        dense = DenseIndex(SimpleNamespace(RAG_COLLECTION='bge_test', RAG_EMBEDDING_MODEL='bge',
                                           RAG_EMBEDDING_DIMENSION=768, RAG_QUERY_PREFIX='检索：'))
        dense.client = Mock()
        dense.client.get.return_value = [{'id': 'a'}]
        self.assertFalse(dense.has_ids(['a', 'b']))
        self.assertTrue(dense.has_ids(['a']))
        dense.client.get.assert_called_with('bge_test', ids=['a'], output_fields=['id'])

    def test_empty_and_rerank(self):
        self.assertEqual(retrieve('zzxx', [self.a, self.b])[0], [])
        rerank = Mock(return_value=[0.1, 0.9])
        hits, traces = retrieve('开放时间行李寄存', [self.a, self.b], 2, rerank=rerank)
        args = rerank.call_args.args
        self.assertEqual(hits[0], args[1][1])
        self.assertEqual(traces[0]['rerank_scores'][0][1], .9)
