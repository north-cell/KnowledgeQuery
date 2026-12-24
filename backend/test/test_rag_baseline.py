import unittest

from rag_recall.baseline_bm25 import evaluate, parse_sections


CORPUS = """头部说明：序号
【乙】馆藏
铜鼎
来源：序号
【甲】馆藏
铜鼎
来源：序号
【丙】展览
玉璧
来源：序号
"""


class BM25BaselineTests(unittest.TestCase):
    def setUp(self):
        self.sections = parse_sections(CORPUS)

    def test_tied_scores_keep_corpus_order(self):
        report = evaluate(self.sections, [{"question": "铜鼎", "evidence": ["【甲】馆藏"]}])

        self.assertEqual(report["cases"][0]["retrieved"], ["【乙】馆藏", "【甲】馆藏"])

    def test_no_overlap_returns_no_sections(self):
        report = evaluate(self.sections, [{"question": "序号", "evidence": ["【乙】馆藏"]}])

        result = report["cases"][0]
        self.assertEqual(result["retrieved"], [])
        self.assertEqual(result["recall_at_3"], 0.0)
        self.assertFalse(result["all_hit"])

    def test_duplicate_titles_are_rejected(self):
        duplicate = CORPUS.replace("【甲】馆藏", "【乙】馆藏")

        with self.assertRaisesRegex(ValueError, "Duplicate section title.*【乙】馆藏"):
            parse_sections(duplicate)

    def test_title_keeps_multiple_paragraphs_together(self):
        text = ('【馆藏详情】陶器\n第一段提到来源：考古发掘。\n\n第二段描述纹饰。\n'
                '来源：https://example.org/a\n\n【馆藏目录】玉器\n玉璧\n来源：https://example.org/b')
        sections = parse_sections(text)
        self.assertEqual(list(sections), ['【馆藏详情】陶器', '【馆藏目录】玉器'])
        first = sections['【馆藏详情】陶器']
        self.assertEqual(first.body, '第一段提到来源：考古发掘。\n\n第二段描述纹饰。')
        self.assertEqual(first.urls, ('https://example.org/a',))
        self.assertEqual(first.locator, 'L1-L4')

    def test_missing_evidence_is_rejected(self):
        for invalid_case in (
            {"question": "铜鼎"},
            {"question": "铜鼎", "evidence": []},
            {"question": "铜鼎", "evidence": ["【丁】缺失"]},
        ):
            with self.subTest(case=invalid_case):
                with self.assertRaisesRegex(ValueError, "Case 01.*evidence"):
                    evaluate(self.sections, [invalid_case])

    def test_partial_hit_contributes_to_recall_but_not_all_hit_count(self):
        report = evaluate(self.sections, [
            {"question": "铜鼎", "evidence": ["【乙】馆藏", "【丙】展览"]},
            {"question": "玉璧", "evidence": ["【丙】展览"]},
        ])

        result = report["cases"][0]
        self.assertEqual(result["recall_at_3"], 0.5)
        self.assertFalse(result["all_hit"])
        self.assertEqual(report["summary"]["macro_recall_at_3"], 0.75)
        self.assertEqual(report["summary"]["all_hit_count"], 1)
