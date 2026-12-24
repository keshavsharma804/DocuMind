"""Deterministic request classification and explicit diagram detection."""

import re
from dataclasses import dataclass, field

from app.planning.errors import PlanningError
from app.planning.registry import DocumentTypeRegistry, get_document_type_registry
from app.planning.schemas import DiagramType, TaskType

_DOC_TYPE_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "product_requirements_document",
        re.compile(
            r"\b(?:prd|product\s+requirements?(?:\s+document)?|requirements\s+(?:document|spec|specification))\b",
            re.I,
        ),
    ),
    (
        "api_documentation",
        re.compile(
            r"\b(?:api\s+documentation|api\s+docs?|api\s+reference|openapi|swagger|"
            r"endpoint\s+documentation)\b",
            re.I,
        ),
    ),
    (
        "database_design_document",
        re.compile(
            r"\b(?:database\s+design(?:\s+document)?|database\s+schema\s+design|"
            r"data\s+model\s+design|db\s+design)\b",
            re.I,
        ),
    ),
    (
        "technical_research_report",
        re.compile(
            r"\b(?:technical\s+research\s+report|research\s+report|technical\s+research|"
            r"research\s+document|literature\s+review|market\s+analysis)\b",
            re.I,
        ),
    ),
    (
        "deployment_runbook",
        re.compile(
            r"\b(?:deployment\s+runbook|deploy(?:ment)?\s+guide|release\s+runbook|"
            r"operations\s+runbook|deployment\s+plan)\b",
            re.I,
        ),
    ),
    (
        "troubleshooting_guide",
        re.compile(
            r"\b(?:troubleshooting\s+guide|troubleshooting\s+runbook|troubleshooting|"
            r"debug(?:ging)?\s+guide)\b",
            re.I,
        ),
    ),
    (
        "test_plan",
        re.compile(r"\b(?:test\s+plan|test\s+strategy|qa\s+plan|testing\s+plan)\b", re.I),
    ),
    (
        "implementation_plan",
        re.compile(
            r"\b(?:implementation\s+plan|delivery\s+plan|rollout\s+plan|project\s+plan)\b",
            re.I,
        ),
    ),
    (
        "software_architecture_document",
        re.compile(
            r"\b(?:architecture\s+document|software\s+architecture|system\s+architecture|"
            r"architecture\s+overview|architecture\s+spec(?:ification)?)\b",
            re.I,
        ),
    ),
    (
        "technical_design_document",
        re.compile(
            r"\b(?:technical\s+design(?:\s+document)?|design\s+document|design\s+doc|"
            r"\btdd\b|technical\s+spec(?:ification)?|tech\s+spec)\b",
            re.I,
        ),
    ),
]

_SUMMARIZE_RE = re.compile(r"\b(?:summari[sz]e|summary|condense|recap)\b", re.I)
_TRANSFORM_RE = re.compile(
    r"\b(?:transform|convert|rewrite|restructure|reformat|revise|update)\b", re.I
)
_COMBINE_RE = re.compile(r"\b(?:combine|merge|consolidate|synthesi[sz]e)\b", re.I)
_RESEARCH_RE = re.compile(
    r"\b(?:research\s+report|technical\s+research|research\s+document|literature\s+review|"
    r"market\s+analysis)\b",
    re.I,
)
_STRUCTURED_RE = re.compile(
    r"\b(?:checklist|checklists|template\s+pack|worksheet|structured\s+deliverables?|"
    r"tracker\s+pack|questionnaire)\b",
    re.I,
)
_TECH_DOC_RE = re.compile(
    r"\b(?:technical\s+documentation|technical\s+docs|developer\s+documentation|"
    r"developer\s+docs|api\s+documentation|api\s+docs|documentation\s+from\s+an?\s+openapi)\b",
    re.I,
)
_SOURCE_WORDS_RE = re.compile(
    r"\b(?:source|sources|attached|uploaded|provided\s+(?:documents?|files?|sources?|pdfs?)|"
    r"existing\s+(?:document|doc|file|spec|design)|these\s+(?:documents?|docs?|files?|pdfs?|sources?)|"
    r"multiple\s+(?:pdfs?|documents?|sources?)|from\s+(?:the\s+)?(?:pdfs?|docs?|documents?|files?|sources?))\b",
    re.I,
)
_CREATE_RE = re.compile(
    r"\b(?:create|write|draft|generate|produce|build|prepare|develop|compose|design|document)\b",
    re.I,
)
_GENERIC_ACTION_RE = re.compile(r"\b(?:make|help|do|turn|give)\b", re.I)
_DELIVERABLE_RE = re.compile(
    r"\b(?:document|doc|documentation|spec|specification|prd|report|plan|guide|runbook|"
    r"architecture|design|requirements|overview|manual|playbook|checklist|template)\b",
    re.I,
)
_UNSUPPORTED_RE = re.compile(
    r"\b(?:poem|song|lyrics|recipe|flight|weather\s+forecast|tweet|social\s+media\s+post|"
    r"cover\s+letter|resume|horoscope|joke|story)\b",
    re.I,
)
_GENERIC_AMBIGUOUS_RE = re.compile(r"\b(?:document|doc|content)\s+about\b", re.I)

_DEFAULT_DOC_TYPES: dict[TaskType, str] = {
    "generate_from_prompt": "product_requirements_document",
    "generate_from_sources": "technical_design_document",
    "transform_source": "technical_design_document",
    "summarize_source": "technical_design_document",
    "combine_sources": "technical_design_document",
    "technical_documentation": "technical_design_document",
    "research_report": "technical_research_report",
    "create_structured_deliverables": "implementation_plan",
}

_DIAGRAM_PATTERNS: list[tuple[DiagramType, re.Pattern[str]]] = [
    (
        "data_flow",
        re.compile(r"\b(?:data[\s-]?flow(?:\s+diagrams?)?|dfds?)\b", re.I),
    ),
    (
        "architecture",
        re.compile(r"\b(?:architecture|system|software)\s+diagrams?\b", re.I),
    ),
    ("sequence", re.compile(r"\bsequence\s+diagrams?\b", re.I)),
    (
        "er",
        re.compile(r"\b(?:er|e-r|entity[\s-]?relationship)\s+diagrams?\b", re.I),
    ),
    ("class", re.compile(r"\bclass\s+diagrams?\b", re.I)),
    ("deployment", re.compile(r"\bdeployment\s+diagrams?\b", re.I)),
    (
        "flowchart",
        re.compile(r"\b(?:flow\s?charts?|process\s+diagrams?|decision\s+flows?)\b", re.I),
    ),
]


@dataclass(slots=True)
class ClassificationDecision:
    task_type: TaskType
    document_type: str
    task_reason: str
    document_type_reason: str
    ambiguous: bool = False
    clarification_questions: list[str] = field(default_factory=list)
    unsupported_reason: str | None = None


SOURCE_ORIENTED_TASKS: frozenset[str] = frozenset(
    {
        "generate_from_sources",
        "transform_source",
        "summarize_source",
        "combine_sources",
    }
)


def requires_source_material(request_text: str, task_type: str) -> bool:
    return task_type in SOURCE_ORIENTED_TASKS or bool(_SOURCE_WORDS_RE.search(request_text))


def detect_requested_diagrams(text: str) -> list[DiagramType]:
    detected: list[DiagramType] = []
    for diagram_type, pattern in _DIAGRAM_PATTERNS:
        if pattern.search(text):
            detected.append(diagram_type)
    return detected


def _classify_task(
    text: str,
    task_type: TaskType | None,
) -> tuple[TaskType, str]:
    if task_type is not None:
        return task_type, f"Explicit task_type override: {task_type}."
    if _SUMMARIZE_RE.search(text):
        return "summarize_source", "Request asks to summarize or condense source material."
    if _TRANSFORM_RE.search(text):
        return "transform_source", "Request asks to transform or restructure a document."
    if _COMBINE_RE.search(text):
        return "combine_sources", "Request asks to combine or merge multiple sources."
    if _RESEARCH_RE.search(text):
        return "research_report", "Request asks for a research report."
    if _STRUCTURED_RE.search(text):
        return (
            "create_structured_deliverables",
            "Request asks for structured deliverables such as checklists or templates.",
        )
    if _TECH_DOC_RE.search(text):
        return (
            "technical_documentation",
            "Request asks for technical or developer documentation.",
        )
    if _SOURCE_WORDS_RE.search(text) and (_CREATE_RE.search(text) or _DELIVERABLE_RE.search(text)):
        return (
            "generate_from_sources",
            "Request references provided/attached source material.",
        )
    if _CREATE_RE.search(text):
        return "generate_from_prompt", "Request asks to create a document from its prompt."
    return "generate_from_prompt", "Defaulted to prompt-based generation."


def classify_request(
    request_text: str,
    *,
    task_type: TaskType | None = None,
    document_type: str | None = None,
    registry: DocumentTypeRegistry | None = None,
) -> ClassificationDecision:
    registry = registry or get_document_type_registry()
    text = " ".join(request_text.split())

    if document_type is not None:
        registry.get(document_type)  # validates and raises unknown_document_type
    if task_type is not None and task_type not in _DEFAULT_DOC_TYPES:
        raise PlanningError("unsupported_task_type", f"Unsupported task type: {task_type}.")

    if _UNSUPPORTED_RE.search(text) and not document_type and not task_type:
        if not re.search(
            r"\b(?:document|documentation|technical|spec|plan|report|guide)\b", text, re.I
        ):
            raise PlanningError(
                "unsupported_request",
                "This request is outside DocuMind's document planning scope.",
                status_code=422,
            )

    resolved_doc_type: str | None = document_type
    matched_doc_types = [
        identifier for identifier, pattern in _DOC_TYPE_PATTERNS if pattern.search(text)
    ]
    if len(matched_doc_types) > 1:
        # Ignore keyword matches nested inside a longer, more specific type
        # mention (for example "design document" inside "database design document").
        spans: dict[str, tuple[int, int]] = {}
        for identifier, pattern in _DOC_TYPE_PATTERNS:
            match = pattern.search(text)
            if match is not None and identifier in matched_doc_types:
                spans[identifier] = match.span()
        matched_doc_types = [
            identifier
            for identifier in matched_doc_types
            if not any(
                other != identifier
                and other_span[0] <= spans[identifier][0]
                and spans[identifier][1] <= other_span[1]
                and other_span != spans[identifier]
                for other, other_span in spans.items()
            )
        ]
    doc_reason: str
    if resolved_doc_type is not None:
        doc_reason = f"Explicit document_type override: {resolved_doc_type}."
    elif matched_doc_types:
        # Specific identifiers earlier in the pattern list win deterministic ties.
        resolved_doc_type = matched_doc_types[0]
        doc_reason = f"Request mentions document type keywords for {resolved_doc_type}."
    else:
        resolved_doc_type = None
        doc_reason = ""

    resolved_task, task_reason = _classify_task(text, task_type)

    if resolved_doc_type is None:
        if resolved_task == "technical_documentation" and re.search(
            r"\b(?:openapi|swagger|api)\b", text, re.I
        ):
            resolved_doc_type = "api_documentation"
            doc_reason = "Technical documentation request mentions API/OpenAPI material."
        else:
            resolved_doc_type = _DEFAULT_DOC_TYPES[resolved_task]
            doc_reason = f"Defaulted to {resolved_doc_type} for task {resolved_task}."

    registry.get(resolved_doc_type)

    has_create_or_deliverable = bool(
        _CREATE_RE.search(text) or _DELIVERABLE_RE.search(text) or _GENERIC_ACTION_RE.search(text)
    )
    has_doc_type_signal = bool(matched_doc_types) or document_type is not None
    has_specific_task_signal = bool(
        task_type
        or _SUMMARIZE_RE.search(text)
        or _TRANSFORM_RE.search(text)
        or _COMBINE_RE.search(text)
        or _RESEARCH_RE.search(text)
        or _STRUCTURED_RE.search(text)
        or _TECH_DOC_RE.search(text)
    )

    if not has_create_or_deliverable and not has_doc_type_signal and not has_specific_task_signal:
        raise PlanningError(
            "unsupported_request",
            "The request does not describe a supported document planning task.",
            status_code=422,
        )

    ambiguous = False
    questions: list[str] = []
    if len(set(matched_doc_types)) > 1 and document_type is None:
        ambiguous = True
        questions.append(
            "Multiple document types match the request. Which document type should be planned: "
            + ", ".join(
                registry.get(item).display_name for item in dict.fromkeys(matched_doc_types)
            )
            + "?"
        )
    elif (
        not has_doc_type_signal
        and not has_specific_task_signal
        and _GENERIC_AMBIGUOUS_RE.search(text)
    ):
        ambiguous = True
        questions.append(
            "Which document type should be produced? Supported types include "
            "Product Requirements Document, Software Architecture Document, "
            "Technical Design Document, API Documentation and others."
        )
    elif (
        not has_doc_type_signal
        and not has_specific_task_signal
        and not matched_doc_types
        and len(text.split()) <= 8
    ):
        ambiguous = True
        questions.append("What type of document and scope should the plan cover for this request?")

    return ClassificationDecision(
        task_type=resolved_task,
        document_type=resolved_doc_type,
        task_reason=task_reason,
        document_type_reason=doc_reason,
        ambiguous=ambiguous,
        clarification_questions=questions,
    )
