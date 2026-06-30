from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from core.config import Settings, get_settings
from search.index_schema import build_chunk_index_mapping


@dataclass(frozen=True)
class IndexInitResult:
    index_name: str
    created: bool
    acknowledged: bool | None = None

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def create_opensearch_client(settings: Settings | None = None):
    active_settings = settings or get_settings()

    try:
        from opensearchpy import OpenSearch
    except ImportError as exc:
        raise RuntimeError("opensearch-py is required to initialize the OpenSearch index") from exc

    client_options: dict[str, Any] = {
        "hosts": [active_settings.opensearch_host],
        "verify_certs": active_settings.opensearch_verify_certs,
    }
    if not active_settings.opensearch_verify_certs:
        client_options["ssl_show_warn"] = False
    if active_settings.opensearch_username:
        client_options["http_auth"] = (
            active_settings.opensearch_username,
            active_settings.opensearch_password,
        )

    return OpenSearch(**client_options)


def ensure_chunk_index(client, index_name: str, mapping: dict[str, object]) -> IndexInitResult:
    if client.indices.exists(index=index_name):
        return IndexInitResult(index_name=index_name, created=False)

    response = client.indices.create(index=index_name, body=mapping)
    acknowledged = response.get("acknowledged") if isinstance(response, dict) else None
    return IndexInitResult(index_name=index_name, created=True, acknowledged=acknowledged)


def init_chunk_index(
    settings: Settings | None = None,
    client=None,
    index_name: str | None = None,
) -> IndexInitResult:
    active_settings = settings or get_settings()
    target_index = index_name or active_settings.opensearch_index
    mapping = build_chunk_index_mapping(active_settings.embedding_dim)

    owns_client = client is None
    active_client = client or create_opensearch_client(active_settings)
    try:
        return ensure_chunk_index(active_client, target_index, mapping)
    finally:
        if owns_client and hasattr(active_client, "close"):
            active_client.close()
