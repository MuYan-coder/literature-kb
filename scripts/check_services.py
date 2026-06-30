from __future__ import annotations

from dataclasses import asdict, dataclass
import json
from pathlib import Path
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.config import Settings, get_settings
from db.app_mysql import check_app_connection
from db.source_mysql import ConnectionStatus, check_source_connection
from grobid.client import GrobidClient


@dataclass(frozen=True)
class ServiceCheckResult:
    name: str
    ok: bool
    detail: str

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def check_all_services(settings: Settings | None = None) -> list[ServiceCheckResult]:
    active_settings = settings or get_settings()
    results = [
        check_database_service("source_mysql", check_source_connection, active_settings),
        check_database_service("app_mysql", check_app_connection, active_settings),
        check_grobid_service(active_settings),
    ]
    return results


def check_database_service(name: str, checker, settings: Settings) -> ServiceCheckResult:
    try:
        status = checker(settings)
    except Exception as exc:
        return ServiceCheckResult(name=name, ok=False, detail=f"{exc.__class__.__name__}: {exc}")
    return ServiceCheckResult(name=name, ok=status.ok, detail=database_detail(status))


def database_detail(status: ConnectionStatus) -> str:
    if status.ok:
        database = status.current_database or "unknown"
        return f"SELECT 1={status.select_one}; database={database}"
    return status.error_type or "connection failed"


def check_grobid_service(settings: Settings) -> ServiceCheckResult:
    try:
        with GrobidClient.from_settings(settings) as client:
            ok = client.is_alive()
    except Exception as exc:
        return ServiceCheckResult(name="grobid", ok=False, detail=f"{exc.__class__.__name__}: {exc}")
    detail = f"{settings.grobid_base_url.rstrip('/')}/api/isalive"
    return ServiceCheckResult(name="grobid", ok=ok, detail=detail)


def main() -> int:
    results = check_all_services()
    print(json.dumps([result.to_dict() for result in results], ensure_ascii=False, indent=2))
    return 0 if all(result.ok for result in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
