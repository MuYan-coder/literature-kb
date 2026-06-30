from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "literature-kb"
    app_env: str = "dev"
    log_level: str = "INFO"

    source_database_url: str
    source_paper_table: str = "papers"

    app_database_url: str
    app_table_prefix: str = "literature_kb_"

    source_field_paper_id: str = "id"
    source_field_title: str = "title"
    source_field_abstract: str = "abstract"
    source_field_keywords: str = "keywords"
    source_field_authors: str = "authors"
    source_field_institutions: str = "institutions"
    source_field_year: str = "year"
    source_field_venue: str = "venue"
    source_field_doi: str = "doi"
    source_field_url: str = "url"
    source_field_pdf_path: str = "pdf_path"
    source_field_language: str = "language"
    source_paper_sql: str = ""

    grobid_base_url: str = "http://localhost:8070"
    grobid_timeout_seconds: int = 180
    grobid_consolidate_header: int = 1
    grobid_consolidate_citations: int = 0
    grobid_include_raw_citations: int = 1
    grobid_include_raw_affiliations: int = 1
    grobid_generate_ids: int = 1
    grobid_segment_sentences: int = 0
    grobid_tei_coordinates: str = "persName,figure,ref,biblStruct,formula,head,p"

    opensearch_host: str = "http://localhost:9200"
    opensearch_username: str = ""
    opensearch_password: str = ""
    opensearch_index: str = "literature_chunks_v1"
    opensearch_verify_certs: bool = False

    embedding_model_name: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_dim: int = 384
    embedding_batch_size: int = 32

    chunk_min_chars: int = 300
    chunk_target_chars: int = 1200
    chunk_max_chars: int = 2200
    chunk_overlap_chars: int = 200

    llm_api_key: str = ""
    llm_base_url: str = ""
    llm_model: str = ""
    llm_timeout_seconds: int = 120
    llm_temperature: float = 0.0

    entity_extractor_model_name: str = "urchade/gliner_medium-v2"
    entity_extractor_threshold: float = 0.35
    extraction_allowed_chunk_types: str = "abstract,body"
    extraction_allowed_section_types: str = (
        "abstract,introduction,related_work,method,methods,approach,"
        "experiment,experiments,results,discussion,conclusion,future_work"
    )
    knowledge_unit_max_per_chunk: int = 8
    latent_min_cluster_size: int = 3
    latent_similarity_threshold: float = 0.72

    data_dir: str = "./data"
    tei_dir: str = "./data/tei"
    pdf_cache_dir: str = "./data/pdf_cache"
    pdf_download_base_url: str = ""
    pdf_download_timeout_seconds: int = 120
    log_dir: str = "./logs"


@lru_cache
def get_settings() -> Settings:
    return Settings()



