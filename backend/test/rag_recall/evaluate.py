r"""Run from backend: .\venv\Scripts\python.exe test/rag_recall/evaluate.py"""

import asyncio
import json
import sys
from functools import cache
from pathlib import Path
from statistics import mean
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

COLLECTION = "gugong_museum_1"
TOP_K = 3


def load_cases(collection):
    cases = json.loads(Path(__file__).with_name("cases.json").read_text(encoding="utf-8"))
    titles = {title for case in cases for title in case["evidence"]}
    chunk_ids = {}
    total_chunks = 0
    iterator = collection.query_iterator(output_fields=["pk", "text"], batch_size=256)
    try:
        while rows := iterator.next():
            total_chunks += len(rows)
            for row in rows:
                for title in titles.intersection(row["text"].splitlines()):
                    if title in chunk_ids:
                        raise ValueError(f"证据标题对应多个文本块：{title}")
                    chunk_ids[title] = row["pk"]
    finally:
        iterator.close()
    if missing := titles.difference(chunk_ids):
        raise ValueError(f"集合缺少标注证据：{sorted(missing)}")
    if not cases or len({case["question"] for case in cases}) != len(cases):
        raise ValueError("测试题必须非空且问题不能重复")
    if any(not case["evidence"] for case in cases):
        raise ValueError("每道题至少需要标注一个证据块")
    labeled_cases = [
        (case["question"], {chunk_ids[title] for title in case["evidence"]})
        for case in cases
    ]
    return labeled_cases, total_chunks


async def empty_completion(**kwargs):
    async def stream():
        yield SimpleNamespace(choices=[])

    return stream()


async def evaluate():
    import torch
    from langchain_huggingface import HuggingFaceEmbeddings
    from langchain_milvus import Milvus
    from pymilvus import Collection, connections

    from config.config_info import settings
    from core.llm import AiHubMixLLM

    torch.set_num_threads(2)
    connections.connect(
        host=settings.MILVUS_HOST,
        port=settings.MILVUS_PORT,
        db_name=settings.MILVUS_DATABASE,
        timeout=5,
    )
    cases, total_chunks = load_cases(Collection(COLLECTION))
    llm = AiHubMixLLM()
    search = Milvus.similarity_search_with_score
    recalled_ids = None
    scores = []

    def capture_search(vectorstore, query, k):
        nonlocal recalled_ids
        results = search(vectorstore, query, k=k, timeout=15)
        recalled_ids = {document.metadata["pk"] for document, _ in results}
        return results

    try:
        # Reuse the real model across questions and intercept only the generation request.
        with (
            patch("langchain_huggingface.HuggingFaceEmbeddings", cache(HuggingFaceEmbeddings)),
            patch.object(Milvus, "similarity_search_with_score", capture_search),
            patch.object(llm.async_client.chat.completions, "create", empty_completion),
        ):
            for question, expected in cases:
                recalled_ids = None
                answer = []
                async for part in llm.get_kb_streaming_response(
                    [{"role": "user", "content": question}],
                    collection_name=COLLECTION,
                    top_k=TOP_K,
                ):
                    answer.append(part)
                if recalled_ids is None or answer:
                    raise RuntimeError(f"检索失败：{question} {' '.join(answer)}")
                scores.append(len(recalled_ids & expected) / len(expected))
    finally:
        await llm.async_client.close()
        llm.client.close()
        llm._executor.shutdown()

    print(f"Recall@{TOP_K} {mean(scores):.2%}（{len(scores)} 题，{total_chunks} 个文本块，{COLLECTION}）")


if __name__ == "__main__":
    asyncio.run(evaluate())
