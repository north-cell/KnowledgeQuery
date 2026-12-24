from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from .documents import DocumentSource
from .sections import parse_sections

BACKEND_DIR = Path(__file__).resolve().parents[2]
PUBLIC_SOURCE = BACKEND_DIR / 'resources/knowledgebase/中国国家博物馆_RAG初始语料.txt'
LEGACY_PUBLIC_SOURCE = BACKEND_DIR.parent / 'algorithm/Demo_RAG_v2/故宫国博.txt'


def public_source(path):
    data = path.read_bytes()
    return parse_public(path.name, data), len(data)


def parse_public(filename, data):
    """Create one searchable chunk per title, retaining its source metadata."""
    sections = parse_sections(data.decode('utf-8-sig'))
    chunks = [dict(title=s.title, text=s.body, locator=s.locator, urls=list(s.urls),
                   checked_at=s.checked_at, header=s.header, revision=s.revision,
                   section_id=sha256(s.title.encode()).hexdigest())
              for s in sections.values() if s.body]
    return DocumentSource(uuid4().hex, filename, sha256(data).hexdigest(), chunks)
