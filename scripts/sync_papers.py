from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from pipelines.sync_papers_from_mysql import SyncPapersError, result_to_dict, sync_papers_from_mysql


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Sync paper metadata from source MySQL to app MySQL.")
    parser.add_argument("--limit", type=int, default=None, help="Maximum source rows to read.")
    parser.add_argument("--only-with-pdf", action="store_true", help="Read only rows with a non-empty pdf_path.")
    parser.add_argument("--dry-run", action="store_true", help="Read and summarize rows without upserting.")
    parser.add_argument("--new-only", action="store_true", help="Skip rows whose source_paper_id already exists locally.")
    args = parser.parse_args(argv)

    try:
        result = sync_papers_from_mysql(
            limit=args.limit,
            only_with_pdf=args.only_with_pdf,
            dry_run=args.dry_run,
            new_only=args.new_only,
        )
    except SyncPapersError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result_to_dict(result), ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
