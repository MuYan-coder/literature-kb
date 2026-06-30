from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from search.opensearch_client import init_chunk_index


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Initialize the OpenSearch chunk index.")
    parser.add_argument("--index", default=None, help="Override OPENSEARCH_INDEX for this run.")
    args = parser.parse_args(argv)

    try:
        result = init_chunk_index(index_name=args.index)
    except Exception as exc:
        payload = {
            "status": "failed",
            "error_type": exc.__class__.__name__,
            "error_message": str(exc),
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1

    payload = result.to_dict()
    payload["status"] = "created" if result.created else "exists"
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
