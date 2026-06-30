from fastapi import FastAPI

from app.api.chunks import router as chunks_router
from app.api.extraction import router as extraction_router
from app.api.health import router as health_router
from app.api.index import router as index_router
from app.api.papers import router as papers_router
from app.api.parse import router as parse_router
from app.api.search import router as search_router
from core.logging import configure_logging


def create_app() -> FastAPI:
    configure_logging()
    application = FastAPI(title="literature-kb")
    application.include_router(health_router)
    application.include_router(papers_router)
    application.include_router(parse_router)
    application.include_router(chunks_router)
    application.include_router(index_router)
    application.include_router(search_router)
    application.include_router(extraction_router)
    return application


app = create_app()
