import argparse
import asyncio
import json
import random
from pathlib import Path
from unittest.mock import patch

from neo4j import READ_ACCESS, Query


REFERENCE_QUERY = """
MATCH (r:CulturalRelic)
WHERE r.name IS NOT NULL AND trim(r.name) <> ''
WITH r.name AS name, collect(r) AS relics
WHERE size(relics) = 1
WITH name, relics[0] AS r
MATCH (r)-[:`所在博物馆`]->(m:Museum)
WHERE m.museum_name IS NOT NULL AND trim(m.museum_name) <> ''
RETURN name, r.dynasty AS dynasty, r.type AS type, collect(DISTINCT m.museum_name) AS museums
"""


def build_cases(rows, per_type):
    missing_values = {"", "暂无"}
    candidates = sorted(
        (
            row
            for row in rows
            if row["name"] != "镂空模纹壶"
            and (row["dynasty"] or "").strip() not in missing_values
            and (row["type"] or "").strip() not in missing_values
            and len(row["museums"]) == 1
        ),
        key=lambda row: row["name"],
    )
    needed = per_type * 3
    if len(candidates) < needed:
        raise ValueError(f"图谱中符合条件的文物只有 {len(candidates)} 件，本次需要 {needed} 件。")

    selected = random.Random(42).sample(candidates, needed)
    cases = []
    for row in selected[:per_type]:
        cases.append({
            "category": "文物属性",
            "question": f"图谱中，文物「{row['name']}」是什么年代的？",
            "expected": {"年代": row["dynasty"]},
        })
    for row in selected[per_type:2 * per_type]:
        cases.append({
            "category": "馆藏关系",
            "question": f"图谱中，文物「{row['name']}」收藏在哪家博物馆？",
            "expected": {"博物馆": row["museums"][0]},
        })
    for row in selected[2 * per_type:]:
        cases.append({
            "category": "组合查询",
            "question": f"馆藏于「{row['museums'][0]}」的「{row['name']}」是什么年代、属于什么类别？",
            "expected": {"年代": row["dynasty"], "类别": row["type"]},
        })
    return cases


async def read_query(graph, cypher):
    async with graph.driver.session(default_access_mode=READ_ACCESS) as session:
        result = await session.run(Query(cypher, timeout=30))
        return await result.data()


async def evaluate_question(llm, graph_type, case):
    record = {
        **case,
        "cypher": None,
        "cypher_executed": False,
        "rows": None,
        "query_error": None,
        "answer": "",
        "response_error": None,
        "answer_correct": None,
    }

    async def trace_query(graph, cypher):
        record["cypher"] = cypher
        try:
            record["rows"] = await read_query(graph, cypher)
        except Exception as exc:
            record["query_error"] = str(exc)
            raise
        record["cypher_executed"] = True
        return record["rows"]

    messages = [{"role": "user", "content": case["question"]}]
    chunks = []
    with patch.object(graph_type, "execute_query", trace_query):
        try:
            async with asyncio.timeout(180):
                async for chunk in llm.get_kg_streaming_response(messages):
                    chunks.append(chunk)
        except TimeoutError:
            record["response_error"] = "单题超过 180 秒"
        except Exception as exc:
            record["response_error"] = str(exc)
    record["answer"] = "".join(chunks)
    return record


def summarize(results):
    return {
        "total": len(results),
        "cypher_executed": sum(row["cypher_executed"] for row in results),
        "answer_correct": sum(row["answer_correct"] for row in results),
    }


async def collect_results(per_type):
    from core.llm import AiHubMixLLM, KnowledgeGraph

    graph = KnowledgeGraph()
    try:
        await graph.driver.verify_connectivity()
        cases = build_cases(await read_query(graph, REFERENCE_QUERY), per_type)
    finally:
        await graph.close()

    llm = AiHubMixLLM()
    results = []
    try:
        for index, case in enumerate(cases, 1):
            print(f"[{index}/{len(cases)}] {case['question']}", flush=True)
            results.append(await evaluate_question(llm, KnowledgeGraph, case))
    finally:
        await llm.async_client.close()
        llm.client.close()
    return {"model": llm.model, "results": results, "summary": None}


def grade_answers(results):
    for index, row in enumerate(results, 1):
        if row["response_error"] or not row["answer"].strip():
            row["answer_correct"] = False
            continue
        print(f"\n[{index}/{len(results)}] {row['question']}")
        print("参考事实", json.dumps(row["expected"], ensure_ascii=False))
        print("模型回答", row["answer"])
        grade = input("必答事实完整且无冲突？输入 1 或 0 > ").strip()
        while grade not in {"0", "1"}:
            grade = input("请输入 1（正确）或 0（错误）> ").strip()
        row["answer_correct"] = grade == "1"


def main():
    parser = argparse.ArgumentParser(description="评测图谱问答的 Cypher 执行成功率与端到端答案正确率")
    parser.add_argument("--per-type", type=int, default=10, help="每类题数，默认 10")
    parser.add_argument("--output", type=Path, default=Path("kg_eval_results.json"), help="JSON 报告路径")
    args = parser.parse_args()
    if args.per_type < 1:
        parser.error("--per-type 必须大于 0")

    def save(report):
        args.output.write_text(
            json.dumps(report, ensure_ascii=False, indent=2, default=str),
            encoding="utf-8",
        )

    try:
        report = asyncio.run(collect_results(args.per_type))
    except Exception as exc:
        parser.exit(1, f"无法开始评测，请检查后端配置、Neo4j 连接及图谱数据。\n{exc}\n")

    save(report)
    print(f"\n查询与回答已写入 {args.output}，开始人工判分。")
    try:
        grade_answers(report["results"])
    except (EOFError, KeyboardInterrupt):
        save(report)
        parser.exit(1, f"\n判分已中断，评测记录与已判分结果保存在 {args.output}。\n")
    summary = summarize(report["results"])
    report["summary"] = summary
    save(report)
    total = summary["total"]
    for label, key in [("Cypher 执行成功率", "cypher_executed"), ("端到端答案正确率", "answer_correct")]:
        correct = summary[key]
        print(f"{label} {correct}/{total}（{correct / total:.1%}）")
    print(f"报告 {args.output.resolve()}")


if __name__ == "__main__":
    main()
