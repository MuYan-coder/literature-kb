from fastapi import APIRouter
from pydantic import BaseModel, Field

from pipelines.sync_papers_from_mysql import result_to_dict, sync_papers_from_mysql


router = APIRouter(prefix="/api/papers", tags=["papers"])


class PaperSyncRequest(BaseModel):
    limit: int | None = Field(default=100, ge=1)
    only_with_pdf: bool = True
    dry_run: bool = False
    new_only: bool = False


@router.post("/sync")
def sync_papers(request: PaperSyncRequest) -> dict:
    result = sync_papers_from_mysql(
        limit=request.limit,
        only_with_pdf=request.only_with_pdf,
        dry_run=request.dry_run,
        new_only=request.new_only,
    )
    return result_to_dict(result)
