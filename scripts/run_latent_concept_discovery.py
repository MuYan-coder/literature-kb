from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from extraction.latent_concepts import discover_latent_concepts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Discover latent technical concepts from knowledge units.")
    parser.add_argument("--limit", type=int, default=None, help="Maximum number of knowledge units to scan.")
    parser.add_argument("--dry-run", action="store_true", help="Discover concepts without writing latent tables.")
    args = parser.parse_args(argv)

    stats = discover_latent_concepts(limit=args.limit, dry_run=args.dry_run)
    print(json.dumps(stats.to_dict(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
