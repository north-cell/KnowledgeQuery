"""Extract searchable text from session uploads without retaining binary files."""
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from pathlib import PurePath
from uuid import uuid4
from zipfile import ZipFile

MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_TEXT_CHARS = 300_000
MAX_DOCUMENTS = 5
CHUNK_SIZE = 480
OVERLAP = 80


class DocumentError(ValueError):
    def __init__(self, code, status=422):
        self.code = code
        self.status = status
        super().__init__(code)


@dataclass(frozen=True)
class DocumentSource:
    id: str
    filename: str
    revision: str
    chunks: list[dict[str, str]]


def _extract(suffix, data):
    if suffix in ('.txt', '.md'):
        try:
            text = data.decode('utf-8-sig')
        except UnicodeDecodeError:
            text = data.decode('gb18030')
        if any(ord(c) < 32 and c not in '\t\r\n\f' for c in text):
            raise DocumentError('invalid_document')
        yield '全文', text
    elif suffix == '.pdf':
        from PyPDF2 import PdfReader
        reader = PdfReader(BytesIO(data))
        if reader.is_encrypted:
            raise DocumentError('encrypted_document')
        if len(reader.pages) > 300:
            raise DocumentError('document_too_long')
        for i, page in enumerate(reader.pages, 1):
            yield f'第 {i} 页', page.extract_text() or ''
    elif suffix == '.docx':
        import docx2txt
        with ZipFile(BytesIO(data)) as archive:
            if sum(info.file_size for info in archive.infolist()) > 30 * 1024 * 1024:
                raise DocumentError('document_too_long')
        yield '全文', docx2txt.process(BytesIO(data))
    else:
        raise DocumentError('unsupported_file_type', 415)


def parse_document(filename, data):
    # A filename is display metadata only. Never use it as a filesystem path.
    filename = PurePath((filename or '').replace('\\', '/')).name
    if not filename or len(filename) > 255 or any(ord(c) < 32 for c in filename):
        raise DocumentError('invalid_filename')
    if len(data) > MAX_FILE_BYTES:
        raise DocumentError('file_too_large', 413)
    chunks = []
    total = 0
    try:
        for label, text in _extract(PurePath(filename).suffix.lower(), data):
            text = text.replace('\r\n', '\n').replace('\r', '\n').strip()
            total += len(text)
            if total > MAX_TEXT_CHARS:
                raise DocumentError('document_too_long')
            for start in range(0, len(text), CHUNK_SIZE - OVERLAP):
                end = min(start + CHUNK_SIZE, len(text))
                excerpt = text[start:end].strip()
                if excerpt:
                    chunks.append({'locator': f'{label} · 字符 {start + 1}–{end}', 'text': excerpt})
                if end == len(text):
                    break
    except DocumentError:
        raise
    except Exception:
        raise DocumentError('invalid_document') from None
    if not chunks:
        raise DocumentError('no_extractable_text')
    return DocumentSource(uuid4().hex, filename, sha256(data).hexdigest(), chunks)
