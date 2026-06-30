from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from extraction.latent_concepts import discover_latent_concepts
from pipelines.run_extraction import run_extraction_pipeline


router = APIRouter(prefix="/api/extraction", tags=["extraction"])


class ExtractionRunRequest(BaseModel):
    stage: Literal["entities", "units", "all"] = "all"
    limit: int | None = Field(default=None, ge=1)
    paper_id: str | None = None
    dry_run: bool = True
    reprocess: bool = False


class LatentDiscoveryRequest(BaseModel):
    limit: int | None = Field(default=None, ge=1)
    dry_run: bool = True


@router.post("/run")
def run_extraction(request: ExtractionRunRequest) -> dict:
    try:
        stats = run_extraction_pipeline(
            stage=request.stage,
            limit=request.limit,
            paper_id=_clean_optional_string(request.paper_id),
            dry_run=request.dry_run,
            reprocess=request.reprocess,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"extraction failed: {exc.__class__.__name__}: {exc}") from exc
    return stats.to_dict()


@router.post("/latent")
def discover_latent(request: LatentDiscoveryRequest) -> dict:
    try:
        stats = discover_latent_concepts(limit=request.limit, dry_run=request.dry_run)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"latent discovery failed: {exc.__class__.__name__}: {exc}") from exc
    return stats.to_dict()


def _clean_optional_string(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None
