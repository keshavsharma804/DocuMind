"""Deterministic cross-document consistency analysis engine."""

from __future__ import annotations

import re
from uuid import UUID, uuid5

from app.intelligence.schemas import (
    ConsistencyFindingRecord,
    EvidenceLink,
    KnowledgeEntityRecord,
    KnowledgeRelationshipRecord,
)

_FINDING_NS = UUID("7a6b5c4d-3e2f-4a1b-9c8d-7e6f5a4b3c2d")
_API_METHOD_PATH_RE = re.compile(
    r"\b(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)\s+(/[A-Za-z0-9_{}./:-]+)", re.I
)
_TIMEOUT_RE = re.compile(
    r"\b(?:timeout|deadline)\b[^.\n]{0,40}?(\d+(?:\.\d+)?)\s*(ms|milliseconds?|s|secs?|seconds?|m|mins?|minutes?)\b",
    re.I,
)
_AUTH_SCHEME_RE = re.compile(r"\b(jwt|oauth2?|session\s+cookie|api\s*key|mtls|hmac)\b", re.I)


def _finding_id(project_id: UUID, category: str, signature: str) -> UUID:
    return uuid5(_FINDING_NS, f"{project_id}|{category}|{signature}")


def _to_seconds(value: float, unit: str) -> float:
    u = unit.lower()
    if u.startswith("ms") or "millisecond" in u:
        return value / 1000.0
    if u.startswith("m"):
        return value * 60.0
    return value


def analyze_consistency(
    *,
    project_id: UUID,
    entities: list[KnowledgeEntityRecord],
    relationships: list[KnowledgeRelationshipRecord],
) -> list[ConsistencyFindingRecord]:
    """Run deterministic structural checks across project knowledge entities."""
    scoped = [e for e in entities if e.project_id == project_id]
    by_id = {e.entity_id: e for e in scoped}
    scoped_rels = [
        r
        for r in relationships
        if r.project_id == project_id and r.from_entity_id in by_id and r.to_entity_id in by_id
    ]
    findings: list[ConsistencyFindingRecord] = []

    def add_finding(
        *,
        category: str,
        severity: str,
        signature: str,
        affected_documents: list[str],
        affected_sections: list[str],
        claims: list[str],
        evidence: list[EvidenceLink],
        explanation: str,
        suggested_resolution: str,
        confidence: float = 0.9,
    ) -> None:
        findings.append(
            ConsistencyFindingRecord(
                finding_id=_finding_id(project_id, category, signature),
                project_id=project_id,
                category=category,  # type: ignore[arg-type]
                severity=severity,  # type: ignore[arg-type]
                affected_documents=sorted(set(d for d in affected_documents if d)),
                affected_sections=sorted(set(s for s in affected_sections if s)),
                claims=claims,
                evidence=evidence,
                explanation=explanation,
                confidence=confidence,
                suggested_resolution=suggested_resolution,
                status="open",
                check_kind="deterministic",
            )
        )

    # 1. Explicit contradiction relationships
    for rel in scoped_rels:
        if rel.relationship_type == "contradicts":
            a = by_id[rel.from_entity_id]
            b = by_id[rel.to_entity_id]
            add_finding(
                category="contradiction",
                severity="high",
                signature=(
                    f"rel:{min(str(a.entity_id), str(b.entity_id))}:"
                    f"{max(str(a.entity_id), str(b.entity_id))}"
                ),
                affected_documents=[
                    str(a.attributes.get("document_title", "")),
                    str(b.attributes.get("document_title", "")),
                ],
                affected_sections=[
                    str(a.attributes.get("section_id", a.name)),
                    str(b.attributes.get("section_id", b.name)),
                ],
                claims=[f"{a.name}: {a.description}", f"{b.name}: {b.description}"],
                evidence=[*a.provenance, *b.provenance, *rel.evidence],
                explanation=rel.description or f"'{a.name}' contradicts '{b.name}'.",
                suggested_resolution=(
                    "Review both sources with the owner and record an approved decision; "
                    "do not arbitrarily pick one."
                ),
                confidence=rel.confidence,
            )

    # 2. API method/path contradictions (e.g. GET vs POST on same path)
    endpoints_by_path: dict[str, list[tuple[str, KnowledgeEntityRecord]]] = {}
    for ent in scoped:
        text_blob = f"{ent.name} {ent.description}"
        method_attr = ent.attributes.get("method")
        path_attr = ent.attributes.get("path")
        if method_attr and path_attr:
            endpoints_by_path.setdefault(str(path_attr).lower(), []).append(
                (str(method_attr).upper(), ent)
            )
        for match in _API_METHOD_PATH_RE.finditer(text_blob):
            method, path = match.group(1).upper(), match.group(2).lower()
            endpoints_by_path.setdefault(path, []).append((method, ent))

    for path, entries in sorted(endpoints_by_path.items()):
        methods = sorted({m for m, _ in entries})
        if len(methods) > 1:
            ents = [e for _, e in entries]
            add_finding(
                category="contradiction",
                severity="critical",
                signature=f"api_method:{path}:{'/'.join(methods)}",
                affected_documents=[str(e.attributes.get("document_title", "")) for e in ents],
                affected_sections=[str(e.attributes.get("section_id", e.name)) for e in ents],
                claims=[f"{m} {path} ({e.name})" for m, e in entries],
                evidence=[ev for e in ents for ev in e.provenance],
                explanation=(
                    f"API path '{path}' is documented with conflicting HTTP methods: "
                    f"{', '.join(methods)}."
                ),
                suggested_resolution=(
                    "Confirm the canonical HTTP method against the OpenAPI contract and "
                    "propose an update to the conflicting document section."
                ),
                confidence=0.95,
            )

    # 3. Database schema inconsistencies (architecture references field absent from SQL table)
    sql_tables: dict[str, set[str]] = {}
    for ent in scoped:
        if ent.entity_type == "database_entity":
            table = str(ent.attributes.get("table_name", ent.name)).lower()
            cols = {str(c).lower() for c in ent.attributes.get("columns", [])}
            sql_tables.setdefault(table, set()).update(cols)

    for ent in scoped:
        if ent.entity_type in {"architecture_component", "document_section", "api_endpoint"}:
            referenced_table = ent.attributes.get("references_table")
            expected_fields = ent.attributes.get("expected_fields", [])
            if referenced_table and expected_fields:
                tkey = str(referenced_table).lower()
                actual_cols = sql_tables.get(tkey)
                if actual_cols is not None:
                    missing = sorted(
                        f for f in (str(x).lower() for x in expected_fields) if f not in actual_cols
                    )
                    if missing:
                        add_finding(
                            category="contradiction",
                            severity="high",
                            signature=f"db_missing:{tkey}:{','.join(missing)}",
                            affected_documents=[
                                str(ent.attributes.get("document_title", "")),
                                f"database:{tkey}",
                            ],
                            affected_sections=[str(ent.attributes.get("section_id", ent.name))],
                            claims=[
                                f"{ent.name} expects field(s) {', '.join(missing)} on '{tkey}'",
                                f"SQL schema for '{tkey}' defines: "
                                f"{', '.join(sorted(actual_cols))}",
                            ],
                            evidence=list(ent.provenance),
                            explanation=(
                                f"Document/component '{ent.name}' references field(s) "
                                f"{', '.join(missing)} absent from SQL table '{tkey}'."
                            ),
                            suggested_resolution=(
                                "Either add the missing column(s) to the database design/schema "
                                "or update the referencing architecture section."
                            ),
                            confidence=0.95,
                        )

    # 4. Conflicting timeout / authentication constraints
    timeout_claims: list[tuple[float, str, KnowledgeEntityRecord]] = []
    auth_claims: dict[str, list[KnowledgeEntityRecord]] = {}
    for ent in scoped:
        if ent.entity_type not in {
            "constraint",
            "requirement",
            "technical_decision",
            "document_section",
        }:
            continue
        text_blob = f"{ent.name} {ent.description}"
        for m in _TIMEOUT_RE.finditer(text_blob):
            secs = _to_seconds(float(m.group(1)), m.group(2))
            timeout_claims.append((secs, f"{m.group(1)} {m.group(2)}", ent))
        if ent.entity_type == "constraint" and "auth" in text_blob.lower():
            for m in _AUTH_SCHEME_RE.finditer(text_blob):
                auth_claims.setdefault(m.group(1).lower(), []).append(ent)

    unique_timeouts = sorted({round(val, 3) for val, _, _ in timeout_claims})
    if len(unique_timeouts) > 1:
        ents = [e for _, _, e in timeout_claims]
        add_finding(
            category="contradiction",
            severity="high",
            signature=f"timeout_conflict:{unique_timeouts}",
            affected_documents=[str(e.attributes.get("document_title", "")) for e in ents],
            affected_sections=[str(e.attributes.get("section_id", e.name)) for e in ents],
            claims=[f"{e.name}: {raw}" for _, raw, e in timeout_claims],
            evidence=[ev for e in ents for ev in e.provenance],
            explanation=(
                f"Conflicting timeout values found across sources: "
                f"{', '.join(f'{v}s' for v in unique_timeouts)}."
            ),
            suggested_resolution=(
                "Keep both claims unresolved and request clarification from the service owner."
            ),
            confidence=0.88,
        )

    if len(auth_claims) > 1:
        schemes = sorted(auth_claims.keys())
        ents = [e for grp in auth_claims.values() for e in grp]
        add_finding(
            category="contradiction",
            severity="high",
            signature=f"auth_conflict:{','.join(schemes)}",
            affected_documents=[str(e.attributes.get("document_title", "")) for e in ents],
            affected_sections=[str(e.attributes.get("section_id", e.name)) for e in ents],
            claims=[
                f"{scheme}: {e.name}" for scheme, grp in sorted(auth_claims.items()) for e in grp
            ],
            evidence=[ev for e in ents for ev in e.provenance],
            explanation=f"Conflicting authentication schemes specified: {', '.join(schemes)}.",
            suggested_resolution=(
                "Clarify the primary authentication scheme and update conflicting docs."
            ),
            confidence=0.85,
        )

    # 5. Stale information (entities/sections referencing superseded entities)
    superseded_ids = {r.to_entity_id for r in scoped_rels if r.relationship_type == "supersedes"}
    for rel in scoped_rels:
        if rel.to_entity_id in superseded_ids and rel.relationship_type in {
            "references",
            "documents",
            "implements",
        }:
            holder = by_id[rel.from_entity_id]
            old_ent = by_id[rel.to_entity_id]
            add_finding(
                category="stale_info",
                severity="medium",
                signature=f"stale:{holder.entity_id}:{old_ent.entity_id}",
                affected_documents=[str(holder.attributes.get("document_title", ""))],
                affected_sections=[str(holder.attributes.get("section_id", holder.name))],
                claims=[f"{holder.name} still references superseded '{old_ent.name}'"],
                evidence=[*holder.provenance, *old_ent.provenance],
                explanation=(
                    f"'{holder.name}' still {rel.relationship_type} '{old_ent.name}', "
                    "which has been superseded by a newer decision/requirement."
                ),
                suggested_resolution=(
                    f"Propose a selective update to replace references to '{old_ent.name}'."
                ),
                confidence=0.9,
            )

    # 6. Unsupported claims (no evidence or assumption-only)
    for ent in scoped:
        if ent.entity_type in {"document_section", "requirement", "technical_decision"}:
            if ent.verification_status == "unsupported" or (
                ent.attributes.get("requires_evidence") and not ent.provenance
            ):
                add_finding(
                    category="unsupported_claim",
                    severity="medium",
                    signature=f"unsupported:{ent.entity_id}",
                    affected_documents=[str(ent.attributes.get("document_title", ""))],
                    affected_sections=[str(ent.attributes.get("section_id", ent.name))],
                    claims=[f"{ent.name}: {ent.description}"],
                    evidence=[],
                    explanation=(
                        f"'{ent.name}' contains a claim with no supporting source evidence."
                    ),
                    suggested_resolution=(
                        "Retrieve supporting evidence via Phase 5 RAG or mark the claim "
                        "explicitly as unresolved. Never fabricate citations."
                    ),
                    confidence=0.92,
                )

    # 7. Missing traceability information (requirements lacking design or tests)
    connected: dict[UUID, set[UUID]] = {}
    for rel in scoped_rels:
        connected.setdefault(rel.from_entity_id, set()).add(rel.to_entity_id)
        connected.setdefault(rel.to_entity_id, set()).add(rel.from_entity_id)

    for ent in scoped:
        if ent.entity_type == "requirement":
            linked_types = {by_id[nid].entity_type for nid in connected.get(ent.entity_id, set())}
            if not (linked_types & {"architecture_component", "api_endpoint", "document_section"}):
                add_finding(
                    category="missing_info",
                    severity="medium",
                    signature=f"missing_design:{ent.entity_id}",
                    affected_documents=[str(ent.attributes.get("document_title", ""))],
                    affected_sections=[str(ent.attributes.get("section_id", ent.name))],
                    claims=[f"Requirement '{ent.name}' has no linked design or API coverage."],
                    evidence=list(ent.provenance),
                    explanation=(
                        f"Requirement '{ent.name}' is not linked to any architecture component, "
                        "API endpoint, or technical design section."
                    ),
                    suggested_resolution=(
                        "Link existing design artifacts or document the missing design."
                    ),
                    confidence=0.9,
                )

    # Deduplicate by finding_id and return sorted deterministically.
    dedup = {f.finding_id: f for f in findings}
    severity_rank = {"critical": 0, "high": 1, "medium": 2, "low": 3, "informational": 4}
    return sorted(
        dedup.values(), key=lambda f: (severity_rank[f.severity], f.category, str(f.finding_id))
    )
