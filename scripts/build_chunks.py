from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from pipelines.build_chunks import BuildChunksError, build_chunks_for_paper


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build evidence chunks for one parsed paper.")
    parser.add_argument("--paper-id", required=True, help="paper_id from literature_kb_papers, for example P-123.")
    args = parser.parse_args(argv)

    try:
        result = build_chunks_for_paper(args.paper_id)
    except BuildChunksError as exc:
        print(json.dumps({"paper_id": args.paper_id, "status": "failed", "error_message": str(exc)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1
    print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
