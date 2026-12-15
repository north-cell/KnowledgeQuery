"""Offline BM25 baseline. Run this script from the project root."""

import argparse
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
import json
import math
from pathlib import Path
import re
from time import perf_counter


CORPUS_PATH = Path("algorithm/Demo_RAG_v2/故宫国博.txt")
CASES_PATH = Path("backend/test/rag_recall/cases.json")
K1 = 1.2
B = 0.75
TOP_K = 3


def parse_sections(text):
    """Return title-to-content mappings in the original corpus order."""
    sections = {}
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    for part in re.split(r"(?m)(?=^【[^】\n]+】)", text)[1:]:
        title = part.splitlines()[0]
        if title in sections:
            raise ValueError(f"Duplicate section title: {title}")
        sections[title] = part.partition("来源：")[0]
    if not sections:
        raise ValueError("Corpus has no titled sections")
    return sections


def _bigrams(text):
    normalized = re.sub(r"[^\u4e00-\u9fff0-9a-z]", "", text.lower())
    return [normalized[i:i + 2] for i in range(len(normalized) - 1)]


def search(question, documents, inverse_document_frequency, average_length):
    """Rank indexed titles and return up to three with positive scores."""
    terms = sorted(set(_bigrams(question)))
    if not terms or not average_length:
        return []

    def score(frequencies):
        norm = K1 * (1 - B + B * frequencies.total() / average_length)
        return sum(
            inverse_document_frequency[term] * frequencies[term] * (K1 + 1)
            / (frequencies[term] + norm)
            for term in terms if frequencies[term]
        )

    ranked = sorted(documents, key=lambda title: -score(documents[title]))
    return [title for title in ranked[:TOP_K] if score(documents[title]) > 0]


def evaluate(sections, cases):
    """Validate all annotations before scoring and return per-case results."""
    if not sections:
        raise ValueError("Corpus has no titled sections")
    if not isinstance(cases, list) or not cases:
        raise ValueError("Cases must be a non-empty list")

    seen_questions = set()
    for number, case in enumerate(cases, 1):
        if not isinstance(case, dict):
            raise ValueError(f"Case {number:02d} must be an object")
        question = case.get("question")
        if not isinstance(question, str) or not question.strip():
            raise ValueError(f"Case {number:02d} requires a non-empty question")
        if question in seen_questions:
            raise ValueError(f"Case {number:02d} has a duplicate question: {question}")
        seen_questions.add(question)
        expected = case.get("evidence")
        if not isinstance(expected, list) or not expected or not all(
            isinstance(title, str) and title.strip() for title in expected
        ):
            raise ValueError(f"Case {number:02d} requires a non-empty list of evidence titles")
        if len(set(expected)) != len(expected):
            raise ValueError(f"Case {number:02d} has duplicate evidence titles")
        missing = sorted(set(expected).difference(sections))
        if missing:
            raise ValueError(f"Case {number:02d} has unknown evidence titles: {missing}")

    documents = {title: Counter(_bigrams(content)) for title, content in sections.items()}
    document_frequency = Counter(term for frequencies in documents.values() for term in frequencies)
    average_length = sum(frequencies.total() for frequencies in documents.values()) / len(documents)
    inverse_document_frequency = {
        term: math.log(1 + (len(documents) - count + 0.5) / (count + 0.5))
        for term, count in document_frequency.items()
    }

    results = []
    for number, case in enumerate(cases, 1):
        started = perf_counter()
        retrieved = search(case["question"], documents, inverse_document_frequency, average_length)
        elapsed_ms = (perf_counter() - started) * 1000
        expected = case["evidence"]
        hits = len(set(expected).intersection(retrieved))
        results.append({
            "id": f"{number:02d}",
            "question": case["question"],
            "expected": expected,
            "retrieved": retrieved,
            "recall_at_3": hits / len(expected),
            "all_hit": hits == len(expected),
            "elapsed_ms": elapsed_ms,
        })

    return {
        "summary": {
            "section_count": len(sections),
            "case_count": len(results),
            "parameters": {"k1": K1, "b": B, "top_k": TOP_K},
            "macro_recall_at_3": sum(row["recall_at_3"] for row in results) / len(results),
            "all_hit_count": sum(row["all_hit"] for row in results),
        },
        "cases": results,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="New JSON file (default: under backend/reports/)")
    args = parser.parse_args()
    output = args.output or Path(f"backend/reports/baseline_bm25_{datetime.now(timezone.utc):%Y%m%dT%H%M%S%fZ}.json")

    try:
        corpus_bytes = CORPUS_PATH.read_bytes()
        case_bytes = CASES_PATH.read_bytes()
        sections = parse_sections(corpus_bytes.decode("utf-8-sig"))
        report = evaluate(sections, json.loads(case_bytes.decode("utf-8")))
        summary = report["summary"]
        summary.update(corpus_sha256=sha256(corpus_bytes).hexdigest(), cases_sha256=sha256(case_bytes).hexdigest())
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("x", encoding="utf-8") as handle:
            json.dump(report, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")

    for row in report["cases"]:
        if not row["all_hit"]:
            missing = sorted(set(row["expected"]).difference(row["retrieved"]))
            print(row["id"], row["question"], "缺", missing, "召回", row["retrieved"])
    print(f"JSON: {output.as_posix()}")
    print(summary["section_count"], summary["case_count"], summary["macro_recall_at_3"], summary["all_hit_count"])


if __name__ == "__main__":
    main()
