from fastapi import APIRouter
from pydantic import BaseModel, Field

from pipelines.sync_opensearch import sync_chunks_to_opensearch
from search.opensearch_client import init_chunk_index


router = APIRouter(prefix="/api/index", tags=["index"])


class IndexInitRequest(BaseModel):
    index: str | None = None


class IndexSyncRequest(BaseModel):
    limit: int = Field(default=100, ge=1)
    reindex: bool = False
    index: str | None = None


@router.post("/init")
def initialize_index(request: IndexInitRequest) -> dict:
    result = init_chunk_index(index_name=request.index)
    payload = result.to_dict()
    payload["status"] = "created" if result.created else "exists"
    return payload


@router.post("/sync")
def sync_index(request: IndexSyncRequest) -> dict:
    result = sync_chunks_to_opensearch(
        limit=request.limit,
        reindex=request.reindex,
        index_name=request.index,
    )
    payload = result.to_dict()
    payload["status"] = "success" if result.failed == 0 else "partial_failure"
    return payload