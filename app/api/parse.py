from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from scripts.parse_one import run_parse_one


router = APIRouter(prefix="/api/parse", tags=["parse"])


class ParsePaperRequest(BaseModel):
    force: bool = False


@router.post("/{paper_id}")
def parse_paper(paper_id: str, request: ParsePaperRequest) -> dict:
    result = run_parse_one(paper_id, force=request.force)
    payload = result.to_dict()
    if result.status == "not_found":
        raise HTTPException(status_code=404, detail=result.error_message or "paper_id was not found")
    return payload