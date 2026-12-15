import unittest
from unittest.mock import patch

from evaluate_kg import build_cases, evaluate_question, summarize


class EvaluateKnowledgeGraphTests(unittest.IsolatedAsyncioTestCase):
    def test_fixed_cases_have_reference_facts_and_skip_ambiguous_records(self):
        rows = [
            {"name": f"文物{i}", "dynasty": "清代", "type": "绘画", "museums": ["某博物馆"]}
            for i in range(6)
        ]
        rows.append({"name": "多馆藏记录", "dynasty": "清代", "type": "绘画", "museums": ["甲馆", "乙馆"]})
        rows.append({"name": "年代缺失记录", "dynasty": " 暂无 ", "type": "绘画", "museums": ["某博物馆"]})

        cases = build_cases(rows, 2)

        self.assertEqual(cases, build_cases(list(reversed(rows)), 2))
        self.assertEqual(len(cases), 6)
        self.assertEqual(len({case["question"] for case in cases}), 6)
        self.assertEqual([len(case["expected"]) for case in cases], [1, 1, 1, 1, 2, 2])
        self.assertNotIn("多馆藏记录", str(cases))
        self.assertNotIn("年代缺失记录", str(build_cases([rows[-1], *rows[:3]], 1)))
        with self.assertRaises(ValueError):
            build_cases(rows, 3)

    async def test_empty_neo4j_result_is_an_execution_success(self):
        class Graph:
            async def execute_query(self, query):
                raise AssertionError("the benchmark must run via its read transaction")

        class LLM:
            async def get_kg_streaming_response(self, messages):
                await Graph().execute_query("MATCH (n) RETURN n LIMIT 0")
                yield "无"
                yield "结果"

        case = {"question": "这件文物是什么年代？"}
        with patch("evaluate_kg.read_query", return_value=[]):
            result = await evaluate_question(LLM(), Graph, case)

        self.assertTrue(result["cypher_executed"])
        self.assertEqual(result["rows"], [])
        self.assertEqual(result["answer"], "无结果")

    async def test_query_errors_remain_in_the_evaluation(self):
        class Graph:
            async def execute_query(self, query):
                raise AssertionError("the benchmark must run via its read transaction")

        class LLM:
            async def get_kg_streaming_response(self, messages):
                try:
                    await Graph().execute_query("Invalid Cypher")
                except RuntimeError:
                    yield "查询失败"

        with patch("evaluate_kg.read_query", side_effect=RuntimeError("Syntax error")):
            result = await evaluate_question(LLM(), Graph, {"question": "测试问题"})

        self.assertFalse(result["cypher_executed"])
        self.assertEqual(result["query_error"], "Syntax error")
        self.assertEqual(result["answer"], "查询失败")

    def test_both_metrics_use_all_questions_as_denominator(self):
        results = [
            {"cypher_executed": True, "answer_correct": False},
            {"cypher_executed": True, "answer_correct": True},
            {"cypher_executed": False, "answer_correct": False},
        ]

        self.assertEqual(summarize(results), {"total": 3, "cypher_executed": 2, "answer_correct": 1})
