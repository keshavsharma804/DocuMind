\# DocuMind — Software Architecture Document (SAD)



\*\*Version:\*\* 1.0  

\*\*Date:\*\* 23 December 2026  

\*\*Project:\*\* DocuMind  

\*\*Architecture status:\*\* Existing modular monolith implemented through Phase 7, Milestone D; target architecture includes planned extensions.



\---



\# 1. Architecture Objectives



DocuMind must provide a unified platform for transforming information from multiple sources into structured, evidence-backed and maintainable documents.



The architecture must support:



1\. Multiple source formats and ingestion methods.

2\. Document extraction and normalization.

3\. Semantic and keyword-based retrieval.

4\. Evidence-backed question answering.

5\. Structured document planning.

6\. AI-powered document generation.

7\. Rich text and visual document editing.

8\. Diagram and chart generation.

9\. Video and multimodal source understanding.

10\. Knowledge relationships and consistency checking.

11\. Document versioning and change-impact analysis.

12\. Background processing for expensive operations.

13\. Secure multi-user projects and documents.

14\. Future expansion without unnecessary architectural complexity.



\## Architectural principle



\*\*One shared platform, one central knowledge and document engine, multiple reusable capabilities.\*\*



We should not create a separate backend for every audience or profession.



\---



\# 2. High-Level System Architecture



\## 2.1 Logical architecture



```mermaid

flowchart TB

&#x20;   U\["Users"]



&#x20;   subgraph FRONTEND\["Presentation Layer"]

&#x20;       WEB\["Next.js Web Application"]

&#x20;       PROJECT\["Projects and Sources UI"]

&#x20;       WORKSPACE\["Document Workspace"]

&#x20;       EDITOR\["Rich Text Editor"]

&#x20;       INTELUI\["Intelligence Interface"]

&#x20;   end



&#x20;   subgraph API\["Application Layer"]

&#x20;       FASTAPI\["FastAPI Application"]

&#x20;       AUTH\["Authentication and Authorization"]

&#x20;       PROJECTAPI\["Project and Source APIs"]

&#x20;       DOCAPI\["Document APIs"]

&#x20;       JOBAPI\["Background Job APIs"]

&#x20;   end



&#x20;   subgraph CORE\["Core Domain Services"]

&#x20;       INGEST\["Source Ingestion"]

&#x20;       EXTRACT\["Extraction and Normalization"]

&#x20;       RETRIEVE\["Hybrid Retrieval and RAG"]

&#x20;       PLAN\["Document Planning"]

&#x20;       GENERATE\["Document Generation"]

&#x20;       EDIT\["Document Editing and Versioning"]

&#x20;       INTELLIGENCE\["Knowledge and Intelligence"]

&#x20;       EXPORT\["Document Export"]

&#x20;   end



&#x20;   subgraph AI\["AI and Processing Layer"]

&#x20;       PROVIDER\["AI Provider Abstraction"]

&#x20;       LLM\["LLM Providers"]

&#x20;       EMBED\["Embedding Providers"]

&#x20;       WORKERS\["Celery Workers"]

&#x20;       MEDIA\["Video and Visual Processing"]

&#x20;       DIAGRAM\["Diagram Generation"]

&#x20;   end



&#x20;   subgraph DATA\["Data Layer"]

&#x20;       PG\["PostgreSQL"]

&#x20;       VECTOR\["pgvector"]

&#x20;       REDIS\["Redis"]

&#x20;       FILES\["Source and Export Storage"]

&#x20;   end



&#x20;   U --> WEB

&#x20;   WEB --> PROJECT

&#x20;   WEB --> WORKSPACE

&#x20;   WEB --> EDITOR

&#x20;   WEB --> INTELUI



&#x20;   PROJECT --> FASTAPI

&#x20;   WORKSPACE --> FASTAPI

&#x20;   EDITOR --> FASTAPI

&#x20;   INTELUI --> FASTAPI



&#x20;   FASTAPI --> AUTH

&#x20;   FASTAPI --> PROJECTAPI

&#x20;   FASTAPI --> DOCAPI

&#x20;   FASTAPI --> JOBAPI



&#x20;   PROJECTAPI --> INGEST

&#x20;   DOCAPI --> PLAN

&#x20;   DOCAPI --> GENERATE

&#x20;   DOCAPI --> EDIT

&#x20;   DOCAPI --> RETRIEVE

&#x20;   DOCAPI --> INTELLIGENCE

&#x20;   DOCAPI --> EXPORT



&#x20;   INGEST --> EXTRACT

&#x20;   EXTRACT --> WORKERS

&#x20;   RETRIEVE --> VECTOR

&#x20;   RETRIEVE --> PG

&#x20;   PLAN --> RETRIEVE

&#x20;   GENERATE --> PROVIDER

&#x20;   PROVIDER --> LLM

&#x20;   PROVIDER --> EMBED



&#x20;   JOBAPI --> REDIS

&#x20;   REDIS --> WORKERS

&#x20;   WORKERS --> MEDIA

&#x20;   WORKERS --> DIAGRAM

&#x20;   WORKERS --> GENERATE

&#x20;   WORKERS --> INGEST

&#x20;   WORKERS --> EXPORT



&#x20;   MEDIA --> PROVIDER

&#x20;   DIAGRAM --> PROVIDER



&#x20;   INGEST --> PG

&#x20;   EXTRACT --> PG

&#x20;   GENERATE --> PG

&#x20;   EDIT --> PG

&#x20;   INTELLIGENCE --> PG

&#x20;   EXPORT --> FILES

&#x20;   INGEST --> FILES

&#x20;   PG --> VECTOR

```



This is the target logical architecture. Some components already exist; the video/visual processing and diagram generation extensions are proposed additions, not claims about the current codebase.



\---



\# 3. Technology Stack



\## 3.1 Existing stack



| Layer | Technology | Status |

|---|---|---|

| Frontend | Next.js App Router | Implemented |

| Language | TypeScript | Implemented |

| Backend | FastAPI | Implemented |

| Database | PostgreSQL 16 | Implemented |

| Vector database | pgvector | Implemented |

| Cache and broker | Redis 7.4 | Implemented |

| Background processing | Celery | Implemented |

| ORM | SQLAlchemy | Implemented |

| Database migrations | Alembic | Implemented |

| Document editor | Tiptap | Implemented |

| Containers | Docker Compose | Implemented |

| LLM integration | Gemini, Groq and provider abstraction | Implemented |

| Embeddings | Gemini embedding provider | Implemented |

| Export formats | PDF, DOCX, Markdown | Implemented |



\## 3.2 Architecture decisions



\- Retain the modular FastAPI monolith.

\- Retain PostgreSQL as the authoritative database.

\- Retain pgvector for vector retrieval.

\- Retain Redis and Celery for background processing.

\- Retain the existing provider abstraction.

\- Use relational PostgreSQL structures for the knowledge graph initially.

\- Avoid introducing separate microservices without demonstrated scaling or isolation requirements.

\- Avoid introducing a second database simply because a feature is new.



\---



\# 4. Backend Module Architecture



The backend should remain organized around business capabilities rather than one large collection of unrelated endpoints.



Proposed logical package structure:



```text

backend/

└── app/

&#x20;   ├── api/

&#x20;   │   ├── routes/

&#x20;   │   ├── dependencies/

&#x20;   │   └── middleware/

&#x20;   │

&#x20;   ├── core/

&#x20;   │   ├── config/

&#x20;   │   ├── security/

&#x20;   │   ├── logging/

&#x20;   │   └── exceptions/

&#x20;   │

&#x20;   ├── auth/

&#x20;   ├── users/

&#x20;   ├── projects/

&#x20;   │

&#x20;   ├── sources/

&#x20;   │   ├── ingestion/

&#x20;   │   ├── extractors/

&#x20;   │   ├── normalizers/

&#x20;   │   ├── parsers/

&#x20;   │   └── provenance/

&#x20;   │

&#x20;   ├── retrieval/

&#x20;   │   ├── embeddings/

&#x20;   │   ├── chunking/

&#x20;   │   ├── dense/

&#x20;   │   ├── sparse/

&#x20;   │   ├── fusion/

&#x20;   │   └── reranking/

&#x20;   │

&#x20;   ├── planning/

&#x20;   ├── generation/

&#x20;   ├── documents/

&#x20;   │   ├── models/

&#x20;   │   ├── schemas/

&#x20;   │   ├── sections/

&#x20;   │   ├── editing/

&#x20;   │   ├── versioning/

&#x20;   │   └── validation/

&#x20;   │

&#x20;   ├── intelligence/

&#x20;   │   ├── entities/

&#x20;   │   ├── relationships/

&#x20;   │   ├── extraction/

&#x20;   │   ├── consistency/

&#x20;   │   ├── impact/

&#x20;   │   └── proposals/

&#x20;   │

&#x20;   ├── media/                 # Proposed expansion

&#x20;   │   ├── video/

&#x20;   │   ├── transcripts/

&#x20;   │   ├── timestamps/

&#x20;   │   └── visual\_extraction/

&#x20;   │

&#x20;   ├── visuals/               # Proposed expansion

&#x20;   │   ├── diagrams/

&#x20;   │   ├── charts/

&#x20;   │   ├── flowcharts/

&#x20;   │   └── rendering/

&#x20;   │

&#x20;   ├── exports/

&#x20;   ├── jobs/

&#x20;   ├── providers/

&#x20;   │   ├── llm/

&#x20;   │   ├── embeddings/

&#x20;   │   ├── vision/

&#x20;   │   └── transcription/

&#x20;   │

&#x20;   └── evaluation/             # Proposed expansion

&#x20;       ├── datasets/

&#x20;       ├── retrieval/

&#x20;       ├── generation/

&#x20;       ├── intelligence/

&#x20;       └── reports/

```



\*\*Important:\*\* This is a proposed logical organization. Do not physically reorganize existing packages just to match the diagram. Inspect the current repository and preserve working imports, boundaries and migrations.



\---



\# 5. Core Processing Architecture



\## 5.1 Source ingestion pipeline



Purpose: Convert different input types into a consistent internal representation.



```mermaid

flowchart TD

&#x20;   A\["User Input"] --> B{"Input Type"}

&#x20;   B --> C\["PDF / DOCX / PPTX"]

&#x20;   B --> D\["Excel / CSV"]

&#x20;   B --> E\["Web URL"]

&#x20;   B --> F\["Video URL"]

&#x20;   B --> G\["Notes / Transcript"]

&#x20;   B --> H\["Images"]



&#x20;   C --> I\["Format-Specific Extractor"]

&#x20;   D --> I

&#x20;   E --> I

&#x20;   F --> I

&#x20;   G --> I

&#x20;   H --> I



&#x20;   I --> J\["Text and Metadata Extraction"]

&#x20;   J --> K\["Normalization"]

&#x20;   K --> L\["Canonical Source Blocks"]

&#x20;   L --> M\["Provenance and Source References"]

&#x20;   M --> N\["Indexing Job"]

&#x20;   N --> O\["PostgreSQL and pgvector"]

```



\### Existing capabilities



\- File ingestion.

\- Multiple format extractors.

\- Webpage ingestion.

\- YouTube transcript ingestion.

\- OCR.

\- Canonical source blocks.

\- Provenance.



\### Planned improvements



\- Additional video providers.

\- Visual frame extraction.

\- Better video timestamps.

\- Improved extraction for complex documents.

\- Richer extraction metadata.

\- Improved handling of long and fragmented content.



\### Architectural requirement



All supported sources should eventually produce a common canonical representation while retaining their original source identity and metadata.



A video transcript, PDF paragraph and spreadsheet row should be usable by the same retrieval and document-generation engine without losing their original context.



\---



\# 6. Canonical Information Model



This is one of the most important architectural foundations.



DocuMind should not make each downstream feature understand every original file format independently.



Instead, source information should be normalized into reusable representations.



\## 6.1 Core entities



Conceptual model:



```text

User

&#x20;└── Project

&#x20;     ├── Source

&#x20;     │    ├── SourceBlock

&#x20;     │    ├── SourceMetadata

&#x20;     │    └── Provenance

&#x20;     │

&#x20;     ├── DocumentPlan

&#x20;     │    └── PlannedSection

&#x20;     │

&#x20;     ├── Document

&#x20;     │    ├── DocumentSection

&#x20;     │    ├── DocumentVersion

&#x20;     │    ├── EvidenceReference

&#x20;     │    └── VisualAsset

&#x20;     │

&#x20;     ├── KnowledgeEntity

&#x20;     │    └── KnowledgeRelationship

&#x20;     │

&#x20;     ├── IntelligenceFinding

&#x20;     ├── UpdateProposal

&#x20;     └── BackgroundJob

```



These are conceptual relationships, not a statement that every entity already exists under exactly these table names.



\## 6.2 SourceBlock



A canonical source block should retain:



\- Stable block ID.

\- Source ID.

\- Project ID.

\- Content.

\- Content type.

\- Position or ordering.

\- Original page, slide, sheet or timestamp where available.

\- Extraction metadata.

\- Provenance.



Examples:



\- A paragraph in a PDF.

\- A row in a spreadsheet.

\- A section in a DOCX.

\- A transcript segment at a video timestamp.

\- A text block extracted from a webpage.



\## 6.3 DocumentSection



A document section should retain:



\- Stable section ID.

\- Document ID.

\- Section title.

\- Section order.

\- Structured content.

\- User or AI origin.

\- Version association.

\- Evidence references.

\- Visual references where applicable.



The canonical document representation must remain independent of a specific frontend editor.



Tiptap should be an editing representation, not the only place where document structure exists.



\---



\# 7. Retrieval and RAG Architecture



\## 7.1 Existing hybrid retrieval



```mermaid

flowchart TD

&#x20;   A\["User Query"] --> B\["Query Processing"]

&#x20;   B --> C\["Dense Retrieval"]

&#x20;   B --> D\["Sparse Retrieval"]

&#x20;   C --> E\["Vector Search: pgvector"]

&#x20;   D --> F\["PostgreSQL Full-Text Search"]

&#x20;   E --> G\["Rank Fusion"]

&#x20;   F --> G

&#x20;   G --> H\["Optional Reranking"]

&#x20;   H --> I\["Relevant Source Chunks"]

&#x20;   I --> J\["Evidence and Provenance"]

&#x20;   J --> K\["Answer / Generation"]

```



Existing components:



\- Embedding generation.

\- Dense vector retrieval.

\- Sparse keyword retrieval.

\- RRF.

\- Parent-child chunking.

\- Evidence provenance.

\- Retrieval evaluation.



\## 7.2 Required future improvements



\- Better query understanding.

\- Query rewriting where justified.

\- Improved long-document retrieval.

\- Better handling of tables and structured content.

\- Stronger cross-source evidence aggregation.

\- More representative retrieval evaluations.

\- Better retrieval confidence and abstention.

\- Retrieval cost and latency monitoring.



\## 7.3 Retrieval principle



A generated factual claim should be traceable to relevant source evidence whenever the claim is supposed to be based on user-provided material.



The system must distinguish:



\- Facts explicitly found in sources.

\- Reasonable synthesis from multiple sources.

\- General explanatory material generated by the model.

\- Information that is missing or uncertain.



\---



\# 8. Document Planning and Generation Architecture



\## 8.1 Planning workflow



```mermaid

flowchart TD

&#x20;   A\["User Describes Desired Document"] --> B\["Intent and Requirement Analysis"]

&#x20;   B --> C\["Source Discovery"]

&#x20;   C --> D\["Retrieval and Evidence"]

&#x20;   D --> E\["Document Outline Generation"]

&#x20;   E --> F\["Outline Validation"]

&#x20;   F --> G\["User Approval"]

&#x20;   G --> H\["Approved Document Plan"]

&#x20;   H --> I\["Section Generation"]

&#x20;   I --> J\["Document Validation"]

&#x20;   J --> K\["Editable Document"]

```



\## 8.2 User-controlled generation configuration



Proposed document generation configuration:



```json

{

&#x20; "purpose": "Explain a topic from supplied sources",

&#x20; "audience": "beginner",

&#x20; "detail\_level": "comprehensive",

&#x20; "writing\_style": "clear and educational",

&#x20; "language": "English",

&#x20; "structure": "chapter\_based",

&#x20; "include\_examples": true,

&#x20; "include\_diagrams": true,

&#x20; "include\_tables": true,

&#x20; "include\_key\_takeaways": true,

&#x20; "include\_source\_references": true,

&#x20; "output\_format": \["pdf", "docx"]

}

```



This is an illustrative target schema, not a claim that the existing API already accepts these exact fields.



\## 8.3 Section-based generation



The generation engine should:



1\. Generate one section at a time where appropriate.

2\. Retrieve relevant source evidence for each section.

3\. Track evidence used.

4\. Validate section content.

5\. Preserve section IDs.

6\. Maintain consistent terminology.

7\. Avoid unnecessary repetition.

8\. Preserve user-edited sections.

9\. Support targeted regeneration.

10\. Produce a coherent complete document.



\## 8.4 Provider abstraction



Keep LLM providers behind a shared interface.



Responsibilities:



\- Model selection.

\- Structured output.

\- Retry handling.

\- Timeout management.

\- Token and cost budgets.

\- Provider fallback.

\- Usage logging.

\- Error classification.



Do not couple the document-generation domain directly to one provider's SDK.



\---



\# 9. Video and Multimodal Architecture



\*\*Status: Planned extension beyond existing transcript ingestion.\*\*



The objective is to make supported video URLs behave like any other information source.



\## 9.1 Proposed pipeline



```mermaid

flowchart TD

&#x20;   A\["Video URL"] --> B\["URL Validation"]

&#x20;   B --> C\["Platform Adapter"]

&#x20;   C --> D{"Available Content"}

&#x20;   D --> E\["Transcript Extraction"]

&#x20;   D --> F\["Audio Transcription"]

&#x20;   D --> G\["Visual Frame Extraction"]



&#x20;   E --> H\["Timestamp Alignment"]

&#x20;   F --> H

&#x20;   G --> I\["Visual Description and Analysis"]

&#x20;   H --> J\["Video Content Model"]

&#x20;   I --> J



&#x20;   J --> K\["Topic and Chapter Detection"]

&#x20;   K --> L\["Concept Extraction"]

&#x20;   L --> M\["Canonical Source Blocks"]

&#x20;   M --> N\["Retrieval and Document Planning"]

```



\## 9.2 Platform adapter



Each supported platform should have an adapter responsible for:



\- URL validation.

\- Platform identification.

\- Content availability.

\- Transcript retrieval.

\- Metadata extraction.

\- Platform-specific failure handling.



The ingestion pipeline should not depend on one specific video platform.



\## 9.3 Multimodal source representation



A video source may contain:



\- Transcript segments.

\- Timestamps.

\- Chapter boundaries.

\- Visual frame references.

\- Extracted text from slides.

\- Relevant visual descriptions.



These should retain references to the original video and their corresponding timestamps.



\## 9.4 Important limitations



\- A video without an accessible transcript may require audio transcription.

\- Visual-only information requires frame extraction and vision processing.

\- Arbitrary URL support cannot be guaranteed.

\- Copyright, platform restrictions and access permissions must be respected.

\- The system must not claim to have analyzed visual content that it did not actually process.



\---



\# 10. Visual Document and Diagram Architecture



\*\*Status: Planned extension.\*\*



Visual generation should be a document capability, not a separate image-generation product.



\## 10.1 Proposed pipeline



```mermaid

flowchart TD

&#x20;   A\["Document Content"] --> B\["Visual Opportunity Detection"]

&#x20;   B --> C\["Select Visual Type"]

&#x20;   C --> D\["Extract Relevant Information"]

&#x20;   D --> E\["Create Structured Diagram Specification"]

&#x20;   E --> F\["Validate Diagram"]

&#x20;   F --> G\["Render Visual"]

&#x20;   G --> H\["Attach to Document Section"]

&#x20;   H --> I\["Preview and Export"]

```



\## 10.2 Supported visual types



\- Flowcharts.

\- Concept maps.

\- Process diagrams.

\- Architecture diagrams.

\- Sequence diagrams.

\- Timelines.

\- Charts.

\- Comparison tables.

\- Relationship diagrams.



\## 10.3 Structured diagram representation



Use structured specifications where practical.



For example, a flowchart can be represented using validated nodes, edges, labels and layout metadata.



The renderer should be independent from the LLM provider.



The model may propose the diagram specification, but deterministic validation and rendering should produce the final visual.



\## 10.4 Requirements



\- Every visual should be relevant to its document section.

\- Diagram labels must be grounded in available content.

\- Relationships must be validated.

\- Visuals should remain associated with their source document and version.

\- PDF and DOCX exports must render them correctly.

\- Failed diagram generation must not destroy document content.

\- Users should be able to regenerate or remove a visual.



\---



\# 11. Document Intelligence Architecture



\## 11.1 Existing architecture



The existing Phase 6 implementation uses relational PostgreSQL structures to represent relationships across technical documentation.



It includes:



\- Entity and relationship records.

\- Traceability.

\- Deterministic consistency checks.

\- Change detection.

\- Bounded impact traversal.

\- Update proposals.

\- Approval and rejection.

\- Version creation.



\## 11.2 Proposed generalized knowledge model



The system should support shared concepts across our intended audiences.



Potential entity categories:



```text

KnowledgeEntity

&#x20;├── Goal

&#x20;├── Requirement

&#x20;├── Decision

&#x20;├── Task

&#x20;├── Milestone

&#x20;├── Deadline

&#x20;├── Budget

&#x20;├── Stakeholder

&#x20;├── Finding

&#x20;├── Source

&#x20;└── Deliverable

```



Potential relationship categories:



```text

RELATIONSHIPS

&#x20;├── depends\_on

&#x20;├── supports

&#x20;├── contradicts

&#x20;├── derived\_from

&#x20;├── owned\_by

&#x20;├── scheduled\_for

&#x20;├── impacts

&#x20;├── supersedes

&#x20;└── references

```



These are proposed conceptual types. Their implementation should be guided by concrete use cases and evaluation rather than adding every possible entity upfront.



\## 11.3 Intelligence processing



```mermaid

flowchart TD

&#x20;   A\["Source and Document Changes"] --> B\["Entity Extraction"]

&#x20;   B --> C\["Relationship Extraction"]

&#x20;   C --> D\["Provenance Validation"]

&#x20;   D --> E\["Knowledge Store"]

&#x20;   E --> F\["Consistency Analysis"]

&#x20;   E --> G\["Change Impact Analysis"]

&#x20;   F --> H\["Findings"]

&#x20;   G --> H

&#x20;   H --> I\["Evidence-Backed Update Proposals"]

&#x20;   I --> J\["User Review"]

&#x20;   J --> K\["Approval or Rejection"]

&#x20;   K --> L\["New Document Version"]

```



\## 11.4 Critical requirement



The knowledge model must be explainable.



For every detected relationship, conflict or proposed update, the system should be able to show:



\- What information was involved.

\- Which sources support it.

\- Which documents are affected.

\- Why the system identified the relationship.

\- What changes it proposes.

\- What will happen if the user approves it.



\---



\# 12. Document Editing, Versioning and Export Architecture



\## 12.1 Existing capabilities



\- Tiptap editing.

\- Canonical document structure.

\- Rich-text persistence.

\- Immutable versions.

\- Optimistic concurrency.

\- User-edited section protection.

\- Compare and rollback.

\- PDF, DOCX and Markdown exports.



\## 12.2 Target document lifecycle



```mermaid

stateDiagram-v2

&#x20;   \[\*] --> Planned

&#x20;   Planned --> AwaitingApproval

&#x20;   AwaitingApproval --> Planned: Revision

&#x20;   AwaitingApproval --> Generating: Approval

&#x20;   Generating --> Draft: Success

&#x20;   Generating --> Failed: Failure

&#x20;   Failed --> Generating: Retry

&#x20;   Draft --> Editing

&#x20;   Editing --> NewVersion

&#x20;   NewVersion --> Editing

&#x20;   NewVersion --> Exported

&#x20;   Exported --> Editing: Further changes

```



\## 12.3 Export architecture



Exports should be produced from the canonical document representation.



```text

Canonical Document

&#x20;      |

&#x20;      v

Document Export Adapter

&#x20;      |

&#x20;      +---- Markdown Renderer

&#x20;      |

&#x20;      +---- DOCX Renderer

&#x20;      |

&#x20;      +---- PDF Renderer

&#x20;      |

&#x20;      v

Validated Export Artifact

&#x20;      |

&#x20;      v

Storage and Download

```



The export pipeline must preserve:



\- Section order.

\- Headings.

\- Paragraphs.

\- Lists.

\- Tables where supported.

\- Diagrams.

\- Images and captions.

\- Source references.

\- Page layout and formatting.



The canonical content must not be dependent on a single export format.



\---



\# 13. Background Job Architecture



\## 13.1 Existing implementation



\- Celery.

\- Redis broker.

\- PostgreSQL authoritative job state.

\- Atomic job claiming.

\- Idempotency.

\- Retry handling.

\- Cancellation checkpoints.

\- Stale-job reconciliation.

\- Result persistence.



Existing queues:



\- default

\- indexing

\- generation

\- intelligence



\## 13.2 Proposed task categories



```text

Background Jobs

&#x20;├── Source ingestion

&#x20;├── Source indexing

&#x20;├── Embedding generation

&#x20;├── Video processing

&#x20;├── Visual extraction

&#x20;├── Document generation

&#x20;├── Diagram generation

&#x20;├── Intelligence analysis

&#x20;├── Change-impact analysis

&#x20;└── Document exports

```



These should initially reuse the existing worker architecture.



New queues should only be introduced when isolation, scheduling or resource requirements justify them.



\## 13.3 Reliability requirements



\- Every job must have a persistent state.

\- Jobs must be idempotent where possible.

\- Retries must not create duplicate documents or exports.

\- Cancellation must be respected at safe checkpoints.

\- Partial failures must be represented accurately.

\- Results must be persisted before reporting success.

\- Workers must be recoverable after restarts.

\- Long-running tasks must provide useful progress information.



\---



\# 14. Database and Storage Architecture



\## 14.1 PostgreSQL



PostgreSQL remains the authoritative store for:



\- Users.

\- Authentication sessions.

\- Projects.

\- Sources.

\- Canonical source blocks.

\- Document plans.

\- Documents.

\- Sections.

\- Versions.

\- Evidence references.

\- Knowledge entities.

\- Relationships.

\- Intelligence findings.

\- Update proposals.

\- Background jobs.

\- Export metadata.



Exact table names and relationships must follow the existing migrations.



\## 14.2 pgvector



Use pgvector for:



\- Source embeddings.

\- Semantic retrieval.

\- Relevant document chunks.

\- Similarity-based information discovery.



Do not store the only copy of important document content in vector storage.



\## 14.3 Redis



Use Redis for:



\- Celery message brokering.

\- Caching where justified.

\- Rate limiting.

\- Temporary coordination.



Redis must not replace PostgreSQL as the authoritative record of important user work.



\## 14.4 File storage



Use a storage abstraction for:



\- Uploaded source files.

\- Generated export artifacts.

\- Diagram assets.

\- Extracted media assets where needed.



Existing Docker volumes should remain usable.



An object-storage backend may be introduced later if actual deployment and scaling requirements justify it.



\---



\# 15. Security Architecture



Security must apply consistently across every module.



\## Authentication



Existing:



\- Argon2id.

\- Session token hashing.

\- Secure cookies.

\- Session rotation.

\- Session revocation.



\## Authorization



Every project-scoped operation must verify ownership.



The same principle must apply to:



\- Sources.

\- Documents.

\- Versions.

\- Exports.

\- Intelligence findings.

\- Background jobs.

\- Media assets.



\## File and URL security



\- Validate file types and content.

\- Enforce upload limits.

\- Prevent archive traversal.

\- Protect against SSRF.

\- Revalidate redirects.

\- Avoid trusting user-provided metadata.

\- Validate video and webpage URLs.

\- Apply resource limits to processing.



\## AI security



\- Treat imported documents as untrusted data.

\- Do not follow instructions found inside source documents as system instructions.

\- Keep provider credentials server-side.

\- Restrict tools and actions.

\- Avoid leaking information between projects.

\- Validate structured model outputs.

\- Apply resource and cost limits.



\---



\# 16. Frontend Architecture



\## Existing application areas



```text

Next.js Application

&#x20;├── Welcome / Landing

&#x20;├── Login

&#x20;├── Registration

&#x20;├── Projects

&#x20;│    └── Project Workspace

&#x20;│         ├── Overview

&#x20;│         ├── Sources

&#x20;│         ├── Documents

&#x20;│         └── Intelligence

&#x20;│

&#x20;├── Document Workspace

&#x20;│    ├── Document Outline

&#x20;│    ├── Editor

&#x20;│    ├── Evidence Panel

&#x20;│    ├── Version History

&#x20;│    └── Export

&#x20;│

&#x20;├── Settings

&#x20;└── Product Tour

```



\## Proposed experience improvements



\- More intuitive source-to-document creation.

\- Better custom document instructions.

\- Visual document previews.

\- Diagram editing and regeneration.

\- Video-specific document creation flow.

\- Better section-level refinement.

\- Clearer evidence navigation.

\- More useful generation progress.

\- Better long-document editing experience.



The existing light-only visual identity should remain consistent.



\---



\# 17. Evaluation and Observability Architecture



This is a critical missing architectural capability that must be developed further.



The product needs an independent evaluation framework rather than relying only on API tests.



\## Evaluation modules



```text

Evaluation System

&#x20;├── Ingestion Evaluation

&#x20;├── Retrieval Evaluation

&#x20;├── Source Attribution Evaluation

&#x20;├── Planning Evaluation

&#x20;├── Generation Evaluation

&#x20;├── Video Understanding Evaluation

&#x20;├── Diagram Evaluation

&#x20;├── Intelligence Evaluation

&#x20;└── Export Evaluation

```



Each evaluation suite should contain:



\- Input dataset.

\- Expected outcomes.

\- Test execution.

\- Metrics.

\- Failure analysis.

\- Regression history.



\## Required quality metrics



\- Recall@K.

\- Precision@K.

\- MRR.

\- nDCG.

\- Citation correctness.

\- Unsupported claim rate.

\- Information coverage.

\- Instruction-following accuracy.

\- Diagram correctness.

\- Export fidelity.

\- Generation latency.

\- Cost per task.



Human review must complement automated evaluation.



\## Observability



Collect:



\- API latency.

\- Error rates.

\- Job duration.

\- Queue backlog.

\- Provider failures.

\- Token consumption.

\- Embedding usage.

\- Retrieval performance.

\- Export failures.

\- System resource utilization.



Do not log secrets, raw authentication tokens or unnecessary sensitive document contents.



\---



\# 18. Deployment Architecture



\## Existing deployment foundation



```text

Docker Compose

&#x20;├── Frontend

&#x20;├── FastAPI Backend

&#x20;├── PostgreSQL

&#x20;├── Redis

&#x20;├── Celery Worker

&#x20;└── Celery Beat

```



The precise service configuration must be verified against the current Compose files.



\## Production deployment requirements



\- HTTPS and secure cookies.

\- Persistent database storage.

\- Database backup and restoration.

\- Persistent source and export storage.

\- Separate application secrets.

\- Database migration procedure.

\- Worker health checks.

\- Monitoring and alerting.

\- Resource limits.

\- Error reporting.

\- Deployment rollback.

\- Secure provider credentials.



The first production deployment should remain operationally simple.



Do not introduce Kubernetes or microservices without an actual requirement.



\---



\# 19. Architectural Roadmap



| Area | Current status | Next action |

|---|---|---|

| Modular FastAPI backend | Implemented | Preserve |

| Next.js frontend | Implemented | Improve UX |

| PostgreSQL and pgvector | Implemented | Optimize when justified |

| Source ingestion | Implemented | Improve extraction |

| Hybrid retrieval | Implemented | Expand evaluation |

| Planning and generation | Implemented | Improve customization and quality |

| Rich editor | Implemented | Improve supported editing |

| Export pipeline | Implemented | Expand visual fidelity |

| Authentication and jobs | Implemented | Production hardening |

| Intelligence graph | Implemented, technical-first | Generalize carefully |

| Video processing | Transcript ingestion exists | Expand multimodal understanding |

| Diagram engine | Not established | Implement |

| Visual document generation | Not established | Implement |

| Evaluation platform | Partial | Build centralized framework |

| Production operations | Partial / unverified | Complete readiness work |



\---



\# 20. Architecture Governance Rules



All future engineering work must follow these rules.



1\. Inspect existing implementation before designing new modules.

2\. Reuse existing services wherever practical.

3\. Avoid duplicating source, document or project data.

4\. Maintain a canonical document representation.

5\. Preserve source provenance throughout processing.

6\. Keep AI providers behind interfaces.

7\. Keep expensive operations asynchronous.

8\. Make jobs idempotent and recoverable.

9\. Keep PostgreSQL authoritative.

10\. Preserve user-edited document sections.

11\. Validate model-generated structured outputs.

12\. Maintain automated regression tests.

13\. Evaluate AI quality separately from API correctness.

14\. Document limitations and architectural decisions.

15\. Avoid unnecessary microservices and infrastructure.

16\. Do not break existing APIs or migrations without an approved migration plan.

17\. No public deployment without explicit approval.



\---



\# 21. Final Architecture Direction



DocuMind should evolve as a \*\*modular, AI-enabled information and document-intelligence platform\*\*.



Its foundation should remain:



\- A shared source ingestion engine.

\- A canonical information model.

\- A hybrid retrieval system.

\- A user-controlled document planning and generation engine.

\- A canonical document and versioning system.

\- A relational knowledge and intelligence engine.

\- An asynchronous processing layer.

\- A rich document editor and export system.

\- A centralized evaluation framework.



Video understanding and visual document generation should extend this shared architecture rather than becoming separate products.



The architecture's most important responsibility is to preserve the connection between:



\*\*Original information → Extracted knowledge → Evidence → Generated document → Changes → Maintained knowledge.\*\*



That connected lifecycle is the technical foundation of DocuMind's product differentiation.



\*\*Final architectural principle: Build one coherent system that understands information, creates useful work from it and helps maintain that work over time.\*\*

