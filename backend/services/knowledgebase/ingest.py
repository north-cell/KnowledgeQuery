"""Import the public museum corpus from the backend directory."""
import argparse
from pathlib import Path
from core.rag.public import PUBLIC_SOURCE, public_source

PUBLIC_ID = 'public'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=PUBLIC_SOURCE)
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    source, size = public_source(args.source)
    print(f'条目数: {len(source.chunks)}; 缺来源: {sum(not c["urls"] for c in source.chunks)}; '
          f'超过500字: {sum(len(c["text"]) > 500 for c in source.chunks)}; SHA256: {source.revision}')
    if not args.dry_run:
        from services.knowledgebase import knowledge
        result = knowledge.ingest(0, PUBLIC_ID, source, size, admin=True)
        print(result)
        if result['status'] != 'ready':
            raise SystemExit(1)


if __name__ == '__main__':
    main()
