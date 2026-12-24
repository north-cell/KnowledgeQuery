"""Parse the public museum text without indexing the header or source lines."""
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
import re


@dataclass(frozen=True)
class Section:
    title: str
    body: str
    urls: tuple[str, ...]
    checked_at: str | None
    locator: str
    revision: str
    header: str


def parse_sections(text):
    """Keep each titled entry intact, including paragraphs within its body."""
    lines = text.splitlines()
    starts = [i for i, line in enumerate(lines) if re.match(r'^【[^】]+】', line)]
    if not starts:
        raise ValueError('Corpus has no titled sections')
    header = '\n'.join(lines[:starts[0]]).strip()
    date = re.search(r'资料核对日期：\s*(\d+年\d+月\d+日)', header)
    checked = datetime.strptime(date[1], '%Y年%m月%d日').date().isoformat() if date else None
    sections = {}
    for start, end in zip(starts, starts[1:] + [len(lines)]):
        title = lines[start]
        if title in sections:
            raise ValueError(f'Duplicate section title: {title}')
        raw = '\n'.join(lines[start:end]).strip()
        # Only a source line ends the body. Mentions of 来源： in prose are content.
        content, _, source = raw.partition('\n来源：')
        body = content.partition('\n')[2].strip()
        urls = tuple(re.findall(r'https?://[^\s，。；、）]+', source))
        locator = f'L{start + 1}-L{start + len(content.rstrip().splitlines())}'
        revision = sha256((header + '\n' + raw).encode()).hexdigest()
        sections[title] = Section(title, body, urls, checked, locator, revision, header)
    return sections
