"""Integration: core.agent.model.create_model(model=None, decision_mode='native')
core.agent.model.DemoModel() for offline. Pass ToolContext(user_id=uid) to run_once.
"""
from dataclasses import dataclass, field
from pathlib import Path
from time import monotonic
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from core.rag.documents import DocumentSource
from core.rag.base import Passage


class AgentError(Exception):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


@dataclass(frozen=True)
class ToolContext:
    user_id: int
    allowed_kbs: frozenset[str] = frozenset({'public'})
    deadline: float = field(default_factory=lambda: monotonic() + 60)
    source: Path = Path(__file__).resolve().parents[3] / 'algorithm/Demo_RAG_v2/故宫国博.txt'
    documents: tuple[DocumentSource, ...] | None = None
    passages: tuple[Passage, ...] | None = None
    retriever: object | None = None


class Contract(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True, str_strip_whitespace=True)


class SearchDocsArgs(Contract):
    query: str = Field(min_length=1, max_length=300)
    k: int = Field(default=3, ge=1, le=5)
    queries: list[Annotated[str, StringConstraints(min_length=1, max_length=300)]] | None = Field(default=None, min_length=2, max_length=2)


class Decision(Contract):
    name: Literal['search_docs', 'greet', 'clarify']
    arguments: dict
    tool_call_id: str = Field(min_length=1, max_length=256)


class Evidence(Contract):
    ref: str
    source_type: str
    source_id: str
    revision: str
    title: str
    locator: str
    excerpt: str = Field(min_length=1, max_length=500)
    urls: list[str]
    checked_at: str | None


class ToolResult(Contract):
    status: Literal['ok', 'empty', 'timeout', 'error']
    evidence: list[Evidence] = Field(default_factory=list)
    error_code: str | None = None


class Claim(Contract):
    text: str = Field(min_length=1, max_length=400)
    refs: list[str] = Field(min_length=1, max_length=5)


class Answer(Contract):
    claims: list[Claim] = Field(max_length=8)
    gaps: list[Annotated[str, StringConstraints(min_length=1, max_length=200)]] = Field(max_length=4)
