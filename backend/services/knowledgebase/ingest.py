"""Import the public museum corpus from the backend directory."""
import argparse
from pathlib import Path
from core.rag.public import PUBLIC_SOURCE, LEGACY_PUBLIC_SOURCE, public_source

PUBLIC_ID = 'public'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=PUBLIC_SOURCE)
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--rebuild-dense', action='store_true',
                        help='Also rebuild missing vectors for all ready documents in the configured collection')
    args = parser.parse_args()
    source, size = public_source(args.source)
    print(f'条目数: {len(source.chunks)}; 缺来源: {sum(not c["urls"] for c in source.chunks)}; '
          f'超过500字: {sum(len(c["text"]) > 500 for c in source.chunks)}; SHA256: {source.revision}')
    if not args.dry_run:
        from services.knowledgebase import knowledge
        replacements = (LEGACY_PUBLIC_SOURCE.name,) if source.filename == PUBLIC_SOURCE.name else ()
        result = knowledge.ingest(0, PUBLIC_ID, source, size, admin=True, replace_filenames=replacements)
        print(result)
        if result['status'] != 'ready':
            raise SystemExit(1)
        if args.rebuild_dense:
            print(f'重建其他文档向量: {knowledge.rebuild_dense()}')


if __name__ == '__main__':
    main()
