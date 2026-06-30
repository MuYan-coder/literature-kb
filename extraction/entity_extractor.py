from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

from extraction.constants import ENTITY_TYPE_BY_GLINER_LABEL, GLINER_LABELS
from extraction.models import EntityMentionCandidate
from extraction.normalizer import (
    deduplicate_mentions,
    is_valid_entity_mention,
    normalize_entity_name,
)


ModelFactory = Callable[[str], Any]


def load_gliner_model(model_name: str) -> Any:
    try:
        from gliner import GLiNER
    except ImportError as exc:
        raise RuntimeError("gliner is required for entity extraction") from exc
    return GLiNER.from_pretrained(model_name)


class GlinerEntityExtractor:
    def __init__(
        self,
        model_name: str = "urchade/gliner_medium-v2",
        threshold: float = 0.35,
        labels: Iterable[str] | None = None,
        model_factory: ModelFactory | None = None,
    ) -> None:
        self.model_name = model_name
        self.threshold = threshold
        self.labels = tuple(labels or GLINER_LABELS)
        self.model_factory = model_factory or load_gliner_model
        self._model: Any | None = None

    def extract(self, text: str | None) -> list[EntityMentionCandidate]:
        if not text:
            return []

        model = self._get_model()
        predictions = model.predict_entities(text, self.labels, self.threshold)
        candidates: list[EntityMentionCandidate] = []

        for prediction in predictions:
            label = _prediction_value(prediction, "label")
            entity_type = ENTITY_TYPE_BY_GLINER_LABEL.get(str(label))
            if not entity_type:
                continue

            mention_text = str(_prediction_value(prediction, "text") or "").strip()
            if not is_valid_entity_mention(mention_text):
                continue

            candidates.append(
                EntityMentionCandidate(
                    mention_text=mention_text,
                    normalized_name=normalize_entity_name(mention_text),
                    entity_type=entity_type,
                    start_char=_optional_int(_prediction_value(prediction, "start")),
                    end_char=_optional_int(_prediction_value(prediction, "end")),
                    confidence=_optional_float(_prediction_value(prediction, "score")),
                    source_label=str(label),
                )
            )

        return deduplicate_mentions(candidates)

    def _get_model(self) -> Any:
        if self._model is None:
            self._model = self.model_factory(self.model_name)
        return self._model


def _prediction_value(prediction: Any, key: str) -> Any:
    if isinstance(prediction, dict):
        return prediction.get(key)
    return getattr(prediction, key, None)


def _optional_int(value: Any) -> int | None:
    if value is None:
        return None
    return int(value)


def _optional_float(value: Any) -> float | None:
    if value is None:
        return None
    return float(value)
