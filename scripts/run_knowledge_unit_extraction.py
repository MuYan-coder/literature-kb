from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from pipelines.extract_knowledge_units import extract_knowledge_units_from_chunks


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Extract technical knowledge units from literature chunks.")
    parser.add_argument("--limit", type=int, default=None, help="Maximum number of chunks to process.")
    parser.add_argument("--paper-id", default=None, help="Only process chunks for this paper_id.")
    parser.add_argument("--dry-run", action="store_true", help="Count extraction results without writing tables.")
    parser.add_argument("--reprocess", action="store_true", help="Process chunks even when a success job exists.")
    args = parser.parse_args(argv)

    stats = extract_knowledge_units_from_chunks(
        limit=args.limit,
        paper_id=args.paper_id,
        dry_run=args.dry_run,
        reprocess=args.reprocess,
    )
    print(json.dumps(stats.to_dict(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
