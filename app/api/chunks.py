from fastapi import APIRouter, HTTPException

from pipelines.build_chunks import BuildChunksError, build_chunks_for_paper


router = APIRouter(prefix="/api/chunks", tags=["chunks"])


@router.post("/{paper_id}/build")
def build_chunks(paper_id: str) -> dict:
    try:
        result = build_chunks_for_paper(paper_id)
    except BuildChunksError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return result.to_dict()