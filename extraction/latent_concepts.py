from __future__ import annotations

from collections import OrderedDict
from dataclasses import asdict, dataclass, field
from datetime import datetime
import json
import math
from typing import Any, Mapping

from sqlalchemy import text

from core.config import Settings, get_settings
from db.app_mysql import create_app_engine
from embeddings.local_embedder import SentenceTransformerEmbedder
from extraction.constants import KNOWLEDGE_UNIT_TYPES
from extraction.llm_client import OpenAICompatibleClient
from extraction.normalizer import stable_id
from extraction.repositories import prefixed_table


LATENT_STAGE = "latent"
LATENT_SOURCE_UNIT_TYPES: tuple[str, ...] = (
    KNOWLEDGE_UNIT_TYPES[0],
    KNOWLEDGE_UNIT_TYPES[1],
    KNOWLEDGE_UNIT_TYPES[4],
    KNOWLEDGE_UNIT_TYPES[5],
    KNOWLEDGE_UNIT_TYPES[6],
)
MIN_PAPERS_PER_CLUSTER = 2
LATENT_PREVIEW_COLLECTIONS = ("latent_concepts", "latent_concept_units")


@dataclass(frozen=True)
class LatentKnowledgeUnit:
    unit_id: str
    paper_id: str
    unit_type: str
    content: str
    confidence: float | None = None


@dataclass(frozen=True)
class LatentConceptName:
    concept_name: str
    description: str | None = None
    confidence: float | None = None


@dataclass(frozen=True)
class LatentConceptRecord:
    concept_id: str
    concept_name: str
    description: str | None
    source_unit_count: int
    paper_count: int
    confidence: float | None = None
    review_status: str = "candidate"


@dataclass(frozen=True)
class LatentConceptUnitLink:
    concept_id: str
    unit_id: str
    paper_id: str
    unit_type: str
    similarity: float | None = None


@dataclass
class LatentDiscoveryStats:
    stage: str = LATENT_STAGE
    scanned_units: int = 0
    embedded_units: int = 0
    candidate_clusters: int = 0
    discovered_concepts: int = 0
    inserted_concepts: int = 0
    inserted_links: int = 0
    skipped_clusters: int = 0

    def to_dict(self) -> dict[str, int | str]:
        return asdict(self)


@dataclass
class LatentConceptPreview:
    max_items: int = 200
    latent_concepts: list[dict[str, Any]] = field(default_factory=list)
    latent_concept_units: list[dict[str, Any]] = field(default_factory=list)
    truncated: dict[str, bool] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.max_items = int(self.max_items)
        for collection in LATENT_PREVIEW_COLLECTIONS:
            self.truncated.setdefault(collection, False)

    def add_concept(self, concept: LatentConceptRecord) -> None:
        self._add(
            "latent_concepts",
            {
                "concept_id": concept.concept_id,
                "concept_name": concept.concept_name,
                "description": concept.description,
                "source_unit_count": concept.source_unit_count,
                "paper_count": concept.paper_count,
                "confidence": concept.confidence,
                "review_status": concept.review_status,
            },
        )

    def add_link(self, link: LatentConceptUnitLink) -> None:
        self._add(
            "latent_concept_units",
            {
                "concept_id": link.concept_id,
                "unit_id": link.unit_id,
                "paper_id": link.paper_id,
                "unit_type": link.unit_type,
                "similarity": link.similarity,
            },
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "latent_concepts": list(self.latent_concepts),
            "latent_concept_units": list(self.latent_concept_units),
            "truncated": {collection: bool(self.truncated.get(collection)) for collection in LATENT_PREVIEW_COLLECTIONS},
        }

    def _add(self, collection: str, item: dict[str, Any]) -> None:
        rows = getattr(self, collection)
        if self.max_items <= 0 or len(rows) >= self.max_items:
            self.truncated[collection] = True
            return
        rows.append(item)


class SklearnClusterer:
    def __init__(self, similarity_threshold: float) -> None:
        self.similarity_threshold = similarity_threshold

    def cluster(self, vectors: list[list[float]]) -> list[int]:
        if not vectors:
            return []
        if len(vectors) == 1:
            return [0]
        try:
            from sklearn.cluster import AgglomerativeClustering
        except ImportError as exc:
            raise RuntimeError("scikit-learn is required for latent concept discovery") from exc

        distance_threshold = 1.0 - float(self.similarity_threshold)
        try:
            model = AgglomerativeClustering(
                n_clusters=None,
                metric="cosine",
                linkage="average",
                distance_threshold=distance_threshold,
            )
        except TypeError:
            model = AgglomerativeClustering(
                n_clusters=None,
                affinity="cosine",
                linkage="average",
                distance_threshold=distance_threshold,
            )
        return [int(label) for label in model.fit_predict(vectors)]


class LatentConceptNamer:
    def __init__(self, client: Any | None = None) -> None:
        self.client = client or OpenAICompatibleClient()

    def name_cluster(self, units: list[LatentKnowledgeUnit]) -> LatentConceptName:
        content = self.client.complete_json(_build_naming_messages(units))
        payload = json.loads(content)
        concept_name = str(payload.get("concept_name") or "").strip()
        if not concept_name:
            raise ValueError("LLM response must include concept_name")
        description_value = payload.get("description")
        description = str(description_value).strip() if description_value is not None else None
        confidence = _optional_float(payload.get("confidence"))
        return LatentConceptName(
            concept_name=concept_name,
            description=description,
            confidence=confidence,
        )


class LatentConceptWriter:
    def upsert_latent_concept(
        self,
        connection,
        table_prefix: str,
        concept: LatentConceptRecord,
    ) -> None:
        table_name = prefixed_table(table_prefix, "latent_tech_concepts")
        now = datetime.now()
        connection.execute(
            text(
                f"""
INSERT INTO {table_name} (
    concept_id,
    concept_name,
    description,
    source_unit_count,
    paper_count,
    confidence,
    review_status,
    created_at,
    updated_at
) VALUES (
    :concept_id,
    :concept_name,
    :description,
    :source_unit_count,
    :paper_count,
    :confidence,
    :review_status,
    :created_at,
    :updated_at
)
ON DUPLICATE KEY UPDATE
    concept_name = VALUES(concept_name),
    description = VALUES(description),
    source_unit_count = VALUES(source_unit_count),
    paper_count = VALUES(paper_count),
    confidence = VALUES(confidence),
    review_status = VALUES(review_status),
    updated_at = VALUES(updated_at)
""".strip()
            ),
            {
                "concept_id": concept.concept_id,
                "concept_name": concept.concept_name,
                "description": concept.description,
                "source_unit_count": concept.source_unit_count,
                "paper_count": concept.paper_count,
                "confidence": concept.confidence,
                "review_status": concept.review_status,
                "created_at": now,
                "updated_at": now,
            },
        )

    def insert_latent_concept_unit(
        self,
        connection,
        table_prefix: str,
        link: LatentConceptUnitLink,
    ) -> None:
        table_name = prefixed_table(table_prefix, "latent_concept_units")
        connection.execute(
            text(
                f"""
INSERT INTO {table_name} (
    concept_id,
    unit_id,
    paper_id,
    unit_type,
    similarity,
    created_at
) VALUES (
    :concept_id,
    :unit_id,
    :paper_id,
    :unit_type,
    :similarity,
    :created_at
)
ON DUPLICATE KEY UPDATE
    paper_id = VALUES(paper_id),
    unit_type = VALUES(unit_type),
    similarity = VALUES(similarity)
""".strip()
            ),
            {
                "concept_id": link.concept_id,
                "unit_id": link.unit_id,
                "paper_id": link.paper_id,
                "unit_type": link.unit_type,
                "similarity": link.similarity,
                "created_at": datetime.now(),
            },
        )


def discover_latent_concepts(
    *,
    settings: Settings | None = None,
    app_engine: Any | None = None,
    connection: Any | None = None,
    unit_reader: Any | None = None,
    embedder: Any | None = None,
    clusterer: Any | None = None,
    namer: Any | None = None,
    writer: Any | None = None,
    limit: int | None = None,
    dry_run: bool = False,
    preview: LatentConceptPreview | None = None,
) -> LatentDiscoveryStats:
    active_settings = settings or get_settings()
    active_reader = unit_reader or read_latent_source_units
    active_embedder = embedder or SentenceTransformerEmbedder.from_settings(active_settings)
    active_clusterer = clusterer or SklearnClusterer(active_settings.latent_similarity_threshold)
    active_namer = namer or LatentConceptNamer(client=OpenAICompatibleClient(settings=active_settings))
    active_writer = writer or LatentConceptWriter()

    if connection is not None:
        return _discover_latent_concepts_with_connection(
            connection=connection,
            settings=active_settings,
            unit_reader=active_reader,
            embedder=active_embedder,
            clusterer=active_clusterer,
            namer=active_namer,
            writer=active_writer,
            limit=limit,
            dry_run=dry_run,
            preview=preview,
        )

    engine = app_engine or create_app_engine(active_settings)
    owns_engine = app_engine is None
    try:
        with engine.begin() as active_connection:
            return _discover_latent_concepts_with_connection(
                connection=active_connection,
                settings=active_settings,
                unit_reader=active_reader,
                embedder=active_embedder,
                clusterer=active_clusterer,
                namer=active_namer,
                writer=active_writer,
                limit=limit,
                dry_run=dry_run,
                preview=preview,
            )
    finally:
        if owns_engine:
            engine.dispose()


def read_latent_source_units(
    connection,
    table_prefix: str,
    limit: int | None = None,
) -> list[LatentKnowledgeUnit]:
    table_name = prefixed_table(table_prefix, "knowledge_units")
    params: dict[str, Any] = {}
    placeholders: list[str] = []
    for index, unit_type in enumerate(LATENT_SOURCE_UNIT_TYPES):
        key = f"unit_type_{index}"
        params[key] = unit_type
        placeholders.append(f":{key}")

    sql = f"""
SELECT
    unit_id,
    paper_id,
    unit_type,
    content,
    confidence
FROM {table_name}
WHERE unit_type IN ({', '.join(placeholders)})
ORDER BY paper_id, unit_id
""".strip()
    if limit is not None:
        sql += "\nLIMIT :limit"
        params["limit"] = int(limit)

    rows = connection.execute(text(sql), params).mappings().all()
    return [_latent_unit_from_mapping(row) for row in rows]


def _discover_latent_concepts_with_connection(
    *,
    connection: Any,
    settings: Settings,
    unit_reader: Any,
    embedder: Any,
    clusterer: Any,
    namer: Any,
    writer: Any,
    limit: int | None,
    dry_run: bool,
    preview: LatentConceptPreview | None,
) -> LatentDiscoveryStats:
    table_prefix = settings.app_table_prefix
    units = list(unit_reader(connection, table_prefix, limit=limit))
    stats = LatentDiscoveryStats(scanned_units=len(units))
    if not units:
        return stats

    vectors = [list(vector) for vector in embedder.embed_texts([unit.content for unit in units])]
    stats.embedded_units = len(vectors)
    if len(vectors) != len(units):
        raise ValueError("embedder returned a different number of vectors than input units")

    labels = list(clusterer.cluster(vectors))
    if len(labels) != len(units):
        raise ValueError("clusterer returned a different number of labels than input units")

    clusters = _group_cluster_indices(labels)
    stats.candidate_clusters = len(clusters)
    min_cluster_size = max(1, int(settings.latent_min_cluster_size))

    for indices in clusters.values():
        cluster_units = [units[index] for index in indices]
        paper_count = len({unit.paper_id for unit in cluster_units})
        if len(cluster_units) < min_cluster_size or paper_count < MIN_PAPERS_PER_CLUSTER:
            stats.skipped_clusters += 1
            continue

        concept_name = namer.name_cluster(cluster_units)
        concept_id = stable_id("latent_concept", concept_name.concept_name)
        concept = LatentConceptRecord(
            concept_id=concept_id,
            concept_name=concept_name.concept_name,
            description=concept_name.description,
            source_unit_count=len(cluster_units),
            paper_count=paper_count,
            confidence=concept_name.confidence,
        )
        links = _build_links(concept_id, cluster_units, [vectors[index] for index in indices])

        stats.discovered_concepts += 1
        stats.inserted_concepts += 1
        stats.inserted_links += len(links)
        if dry_run:
            if preview is not None:
                preview.add_concept(concept)
                for link in links:
                    preview.add_link(link)
            continue

        writer.upsert_latent_concept(connection, table_prefix, concept)
        if preview is not None:
            preview.add_concept(concept)
        for link in links:
            writer.insert_latent_concept_unit(connection, table_prefix, link)
            if preview is not None:
                preview.add_link(link)

    return stats


def _build_naming_messages(units: list[LatentKnowledgeUnit]) -> list[dict[str, str]]:
    examples = "\n".join(
        f"- unit_id={unit.unit_id}; paper_id={unit.paper_id}; type={unit.unit_type}; content={unit.content}"
        for unit in units
    )
    return [
        {
            "role": "system",
            "content": (
                "You name recurring latent technical concepts across scientific literature. "
                "Use concise technical terminology and avoid inventing unsupported claims."
            ),
        },
        {
            "role": "user",
            "content": (
                "Return JSON with keys concept_name, description, confidence. "
                "Name the shared implicit technical concept supported by these knowledge units:\n"
                f"{examples}"
            ),
        },
    ]


def _group_cluster_indices(labels: list[int]) -> "OrderedDict[int, list[int]]":
    groups: "OrderedDict[int, list[int]]" = OrderedDict()
    for index, label in enumerate(labels):
        if int(label) < 0:
            continue
        groups.setdefault(int(label), []).append(index)
    return groups


def _build_links(
    concept_id: str,
    units: list[LatentKnowledgeUnit],
    vectors: list[list[float]],
) -> list[LatentConceptUnitLink]:
    centroid = _centroid(vectors)
    links: list[LatentConceptUnitLink] = []
    for unit, vector in zip(units, vectors):
        links.append(
            LatentConceptUnitLink(
                concept_id=concept_id,
                unit_id=unit.unit_id,
                paper_id=unit.paper_id,
                unit_type=unit.unit_type,
                similarity=_cosine_similarity(vector, centroid),
            )
        )
    return links


def _centroid(vectors: list[list[float]]) -> list[float]:
    if not vectors:
        return []
    dimension = len(vectors[0])
    return [sum(vector[index] for vector in vectors) / len(vectors) for index in range(dimension)]


def _cosine_similarity(left: list[float], right: list[float]) -> float | None:
    if not left or not right or len(left) != len(right):
        return None
    dot = sum(a * b for a, b in zip(left, right))
    left_norm = math.sqrt(sum(value * value for value in left))
    right_norm = math.sqrt(sum(value * value for value in right))
    if left_norm == 0 or right_norm == 0:
        return None
    return dot / (left_norm * right_norm)


def _latent_unit_from_mapping(row: Mapping[str, Any]) -> LatentKnowledgeUnit:
    return LatentKnowledgeUnit(
        unit_id=str(row["unit_id"]),
        paper_id=str(row["paper_id"]),
        unit_type=str(row["unit_type"]),
        content=str(row["content"]),
        confidence=_optional_float(row.get("confidence")),
    )


def _optional_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    return float(value)
