from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from extraction.models import ExtractionPreview
from extraction.latent_concepts import LatentConceptPreview, discover_latent_concepts
from pipelines.run_extraction import run_extraction_pipeline


router = APIRouter(prefix="/api/extraction", tags=["extraction"])


class ExtractionRunRequest(BaseModel):
    stage: Literal["entities", "units", "all"] = "all"
    limit: int | None = Field(default=None, ge=1)
    paper_id: str | None = None
    dry_run: bool = True
    reprocess: bool = False
    preview_limit: int = Field(default=200, ge=1, le=1000)


class LatentDiscoveryRequest(BaseModel):
    limit: int | None = Field(default=None, ge=1)
    dry_run: bool = True
    preview_limit: int = Field(default=200, ge=1, le=1000)


@router.post("/run")
def run_extraction(request: ExtractionRunRequest) -> dict:
    preview = ExtractionPreview(max_items=request.preview_limit)
    try:
        stats = run_extraction_pipeline(
            stage=request.stage,
            limit=request.limit,
            paper_id=_clean_optional_string(request.paper_id),
            dry_run=request.dry_run,
            reprocess=request.reprocess,
            preview=preview,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"extraction failed: {exc.__class__.__name__}: {exc}") from exc
    payload = stats.to_dict()
    payload["preview"] = preview.to_dict()
    return payload


@router.post("/latent")
def discover_latent(request: LatentDiscoveryRequest) -> dict:
    preview = LatentConceptPreview(max_items=request.preview_limit)
    try:
        stats = discover_latent_concepts(limit=request.limit, dry_run=request.dry_run, preview=preview)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"latent discovery failed: {exc.__class__.__name__}: {exc}") from exc
    payload = stats.to_dict()
    payload["preview"] = preview.to_dict()
    return payload


def _clean_optional_string(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None
