"""Safe selective section update proposal builder and version diffing."""

from __future__ import annotations

from typing import Any
from uuid import UUID, uuid4

from app.intelligence.schemas import (
    ContentOrigin,
    EvidenceLink,
    SectionDiffItem,
    UpdateProposalRecord,
)


def extract_section_text(section: dict[str, Any]) -> str:
    """Flatten a CanonicalDocument 1.0 section's blocks to readable text for diffs."""
    parts: list[str] = []
    for block in section.get("blocks", []):
        if not isinstance(block, dict):
            continue
        if block.get("text"):
            parts.append(str(block["text"]))
        elif block.get("items"):
            parts.extend(f"- {item}" for item in block["items"])
        elif block.get("code"):
            parts.append(str(block["code"]))
        elif block.get("expression"):
            parts.append(str(block["expression"]))
    return "\n".join(parts).strip()


def build_section_proposal(
    *,
    project_id: UUID,
    document_id: UUID,
    base_document_version: int,
    section_id: str,
    section_title: str,
    original_content: str,
    proposed_content: str,
    reason: str,
    evidence: list[EvidenceLink],
    original_origin: ContentOrigin = "ai_generated",
    impact_report_id: UUID | None = None,
) -> UpdateProposalRecord:
    """Build a validated section-level proposal without mutating the document."""
    issues: list[str] = []
    if not evidence:
        issues.append("Proposal has no supporting evidence references.")
    if original_origin == "user_edited":
        issues.append("Section contains manual user edits; explicit override required to apply.")

    what_changed = (
        f"Updated section '{section_title}' "
        f"({len(original_content)} -> {len(proposed_content)} chars)."
        if original_content != proposed_content
        else "No content change proposed."
    )
    return UpdateProposalRecord(
        proposal_id=uuid4(),
        project_id=project_id,
        document_id=document_id,
        section_id=section_id,
        section_title=section_title,
        proposal_type="patch_section" if original_content else "replace_section",
        status="pending",
        base_document_version=base_document_version,
        original_content=original_content,
        proposed_content=proposed_content,
        original_origin=original_origin,
        reason=reason,
        what_changed=what_changed,
        evidence=evidence,
        validation_passed=bool(evidence),
        validation_issues=issues,
        impact_report_id=impact_report_id,
        manual_edit_preserved=(original_origin != "user_edited"),
    )


def compare_canonical_documents(
    *,
    old_doc: dict[str, Any],
    new_doc: dict[str, Any],
) -> tuple[int, int, list[SectionDiffItem]]:
    """Compare two CanonicalDocument 1.0 payloads section-by-section."""
    old_secs = {
        str(s.get("section_id")): s
        for s in old_doc.get("sections", [])
        if isinstance(s, dict) and s.get("section_id")
    }
    new_secs = {
        str(s.get("section_id")): s
        for s in new_doc.get("sections", [])
        if isinstance(s, dict) and s.get("section_id")
    }
    all_ids = list(dict.fromkeys([*old_secs.keys(), *new_secs.keys()]))
    diffs: list[SectionDiffItem] = []
    changed = 0
    unchanged = 0
    for sid in all_ids:
        o = old_secs.get(sid)
        n = new_secs.get(sid)
        if o is None and n is not None:
            changed += 1
            diffs.append(
                SectionDiffItem(
                    section_id=sid,
                    title=str(n.get("title", sid)),
                    status="added",
                    old_text="",
                    new_text=extract_section_text(n),
                )
            )
        elif n is None and o is not None:
            changed += 1
            diffs.append(
                SectionDiffItem(
                    section_id=sid,
                    title=str(o.get("title", sid)),
                    status="removed",
                    old_text=extract_section_text(o),
                    new_text="",
                )
            )
        elif o is not None and n is not None:
            ot = extract_section_text(o)
            nt = extract_section_text(n)
            title = str(n.get("title", o.get("title", sid)))
            if ot == nt:
                unchanged += 1
                diffs.append(
                    SectionDiffItem(
                        section_id=sid, title=title, status="unchanged", old_text=ot, new_text=nt
                    )
                )
            else:
                changed += 1
                diffs.append(
                    SectionDiffItem(
                        section_id=sid, title=title, status="modified", old_text=ot, new_text=nt
                    )
                )
    return changed, unchanged, diffs
