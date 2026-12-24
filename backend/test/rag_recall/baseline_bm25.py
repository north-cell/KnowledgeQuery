"""Offline BM25 baseline. Run this script from the project root."""

import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import sys
from time import perf_counter


sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from core.rag.lexical import B, K1, TOP_K, build_index, search
from core.rag.public import LEGACY_PUBLIC_SOURCE
from core.rag.sections import parse_sections

CORPUS_PATH = LEGACY_PUBLIC_SOURCE
CASES_PATH = Path("backend/test/rag_recall/cases.json")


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

    index = build_index(sections)

    results = []
    for number, case in enumerate(cases, 1):
        started = perf_counter()
        retrieved = search(case["question"], *index)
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
