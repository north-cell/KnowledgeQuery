from collections import Counter
import math
import re

from .sections import Section


K1 = 1.2
B = 0.75
TOP_K = 3


def _bigrams(text):
    normalized = re.sub(r"[^\u4e00-\u9fff0-9a-z]", "", text.lower())
    return [normalized[i:i + 2] for i in range(len(normalized) - 1)]


def build_index(sections):
    documents = {}
    for title, section in sections.items():
        content = title + section.body if isinstance(section, Section) else section
        documents[title] = Counter(_bigrams(content))
    document_frequency = Counter(term for frequencies in documents.values() for term in frequencies)
    average_length = sum(frequencies.total() for frequencies in documents.values()) / max(1, len(documents))
    inverse_document_frequency = {
        term: math.log(1 + (len(documents) - count + 0.5) / (count + 0.5))
        for term, count in document_frequency.items()
    }

    return documents, inverse_document_frequency, average_length


def rank(question, documents, inverse_document_frequency, average_length, k=TOP_K):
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

    ranked = sorted(((title, score(counts)) for title, counts in documents.items()),
                    key=lambda item: -item[1])
    return [(title, value) for title, value in ranked[:k] if value > 0]


def search(question, documents, inverse_document_frequency, average_length, k=TOP_K):
    """Rank indexed titles and return up to k with positive scores."""
    return [title for title, _ in rank(question, documents, inverse_document_frequency, average_length, k)]
