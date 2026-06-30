from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

from core.config import Settings, get_settings


ModelFactory = Callable[[str], Any]


def load_sentence_transformer(model_name: str):
    try:
        from sentence_transformers import SentenceTransformer
    except ImportError as exc:
        raise RuntimeError("sentence-transformers is required to generate embeddings") from exc
    return SentenceTransformer(model_name)


class SentenceTransformerEmbedder:
    def __init__(
        self,
        model_name: str,
        dimension: int,
        batch_size: int = 32,
        model_factory: ModelFactory | None = None,
    ) -> None:
        if dimension <= 0:
            raise ValueError("dimension must be positive")
        if batch_size <= 0:
            raise ValueError("batch_size must be positive")
        self.model_name = model_name
        self.dimension = dimension
        self.batch_size = batch_size
        self._model_factory = model_factory or load_sentence_transformer
        self._model = None

    @classmethod
    def from_settings(cls, settings: Settings | None = None) -> "SentenceTransformerEmbedder":
        active_settings = settings or get_settings()
        return cls(
            model_name=active_settings.embedding_model_name,
            dimension=active_settings.embedding_dim,
            batch_size=active_settings.embedding_batch_size,
        )

    @property
    def model(self):
        if self._model is None:
            self._model = self._model_factory(self.model_name)
        return self._model

    def embed_texts(self, texts: Sequence[str]) -> list[list[float]]:
        clean_texts = [str(text or "") for text in texts]
        if not clean_texts:
            return []

        encoded = self.model.encode(
            clean_texts,
            batch_size=self.batch_size,
            show_progress_bar=False,
            convert_to_numpy=False,
        )
        vectors = [self._coerce_vector(vector) for vector in encoded]
        for vector in vectors:
            if len(vector) != self.dimension:
                raise ValueError(f"embedding dimension mismatch: expected {self.dimension}, got {len(vector)}")
        return vectors

    def embed_text(self, text: str) -> list[float]:
        return self.embed_texts([text])[0]

    def _coerce_vector(self, vector) -> list[float]:
        if hasattr(vector, "tolist"):
            vector = vector.tolist()
        return [float(value) for value in vector]
