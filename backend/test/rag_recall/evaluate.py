r"""Run from backend: .\venv\Scripts\python.exe test/rag_recall/evaluate.py"""

import asyncio
import json
import sys
from pathlib import Path
from statistics import mean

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


async def evaluate():
    import torch
    from langchain_huggingface import HuggingFaceEmbeddings
    from langchain_milvus import Milvus
    from pymilvus import Collection, connections

    from config.config_info import settings

    torch.set_num_threads(2)
    connections.connect(
        host=settings.MILVUS_HOST,
        port=settings.MILVUS_PORT,
        db_name=settings.MILVUS_DATABASE,
        timeout=5,
    )
    cases, total_chunks = load_cases(Collection(COLLECTION))
    embedding = HuggingFaceEmbeddings(model_name="sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2")
    store = Milvus(embedding_function=embedding, collection_name=COLLECTION,
                   connection_args={"host": settings.MILVUS_HOST, "port": settings.MILVUS_PORT,
                                    "db_name": settings.MILVUS_DATABASE})
    scores = []
    for question, expected in cases:
        results = store.similarity_search_with_score(question, k=TOP_K, timeout=15)
        recalled_ids = {document.metadata["pk"] for document, _ in results}
        scores.append(len(recalled_ids & expected) / len(expected))

    print(f"Recall@{TOP_K} {mean(scores):.2%}（{len(scores)} 题，{total_chunks} 个文本块，{COLLECTION}）")


if __name__ == "__main__":
    asyncio.run(evaluate())
