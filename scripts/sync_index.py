from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from pipelines.sync_opensearch import sync_chunks_to_opensearch


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Sync evidence chunks to OpenSearch.")
    parser.add_argument("--limit", type=int, default=100, help="Maximum number of chunks to sync.")
    parser.add_argument("--reindex", action="store_true", help="Reindex chunks even if they already have success jobs.")
    parser.add_argument("--index", default=None, help="Override OPENSEARCH_INDEX for this run.")
    args = parser.parse_args(argv)

    try:
        result = sync_chunks_to_opensearch(limit=args.limit, reindex=args.reindex, index_name=args.index)
    except Exception as exc:
        payload = {
            "status": "failed",
            "error_type": exc.__class__.__name__,
            "error_message": str(exc),
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1

    payload = result.to_dict()
    payload["status"] = "success" if result.failed == 0 else "partial_failure"
    print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))
    return 0 if result.failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
