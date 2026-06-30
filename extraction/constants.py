from __future__ import annotations


ENTITY_LABELS_BY_TYPE: dict[str, tuple[str, ...]] = {
    "技术对象": (
        "specific technology",
        "technical approach",
        "research technology",
        "engineering technology",
    ),
    "技术方法": (
        "algorithm",
        "method",
        "model",
        "framework",
        "control method",
        "analysis method",
    ),
    "材料对象": (
        "material",
        "sample",
        "substance",
        "component",
        "powder",
        "alloy",
        "polymer",
    ),
    "系统平台": (
        "system",
        "platform",
        "device",
        "equipment",
        "instrument",
        "prototype",
    ),
    "工艺过程": (
        "manufacturing process",
        "fabrication process",
        "experimental process",
        "workflow",
    ),
    "性能指标": (
        "performance metric",
        "evaluation metric",
        "measurement indicator",
    ),
    "应用场景": (
        "application scenario",
        "use case",
        "mission scenario",
        "operating environment",
    ),
    "技术问题": (
        "technical problem",
        "bottleneck",
        "limitation",
        "challenge",
    ),
}

ENTITY_TYPES: tuple[str, ...] = tuple(ENTITY_LABELS_BY_TYPE.keys())

GLINER_LABELS: tuple[str, ...] = tuple(
    label for labels in ENTITY_LABELS_BY_TYPE.values() for label in labels
)

ENTITY_TYPE_BY_GLINER_LABEL: dict[str, str] = {
    label: entity_type
    for entity_type, labels in ENTITY_LABELS_BY_TYPE.items()
    for label in labels
}

KNOWLEDGE_UNIT_TYPES: tuple[str, ...] = (
    "研究问题",
    "技术方法",
    "实验条件",
    "性能指标",
    "关键瓶颈",
    "未来方向",
    "结论判断",
)

CLAIM_SCOPES: tuple[str, ...] = (
    "文献事实",
    "实验结果",
    "作者观点",
    "未来展望",
    "模型归纳",
    "不确定",
)

UNIT_ENTITY_ROLES: tuple[str, ...] = (
    "研究对象",
    "采用方法",
    "使用材料",
    "评价指标",
    "应用场景",
    "面临瓶颈",
    "解决问题",
    "未来方向",
)

UNIT_TYPE_ROLE_MAP: dict[str, str] = {
    "研究问题": "解决问题",
    "技术方法": "采用方法",
    "实验条件": "使用材料",
    "性能指标": "评价指标",
    "关键瓶颈": "面临瓶颈",
    "未来方向": "未来方向",
    "结论判断": "研究对象",
}

EXTRACTION_JOB_STAGES: tuple[str, ...] = ("entities", "units", "latent")
