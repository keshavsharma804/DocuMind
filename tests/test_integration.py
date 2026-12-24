import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from app.core.config import get_settings
from app.db import create_engine
from app.main import create_app
from fastapi.testclient import TestClient
from sqlalchemy import text

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("RUN_INTEGRATION_TESTS") != "1",
        reason="Set RUN_INTEGRATION_TESTS=1 with Compose services running",
    ),
]


def test_real_dependency_readiness():
    with TestClient(create_app()) as client:
        response = client.get("/api/v1/health/ready")
    assert response.status_code == 200, response.text
    assert response.json()["checks"] == {"postgres": "ok", "redis": "ok"}


async def test_postgres_16_migration_and_deferred_vector():
    engine = create_engine(get_settings())
    try:
        async with engine.connect() as connection:
            assert (
                await connection.scalar(text("SELECT current_database()")) == "documind"
            )
            version = await connection.scalar(text("SHOW server_version_num"))
            assert 160000 <= int(version) < 170000
            assert await connection.scalar(
                text("SELECT version_num FROM alembic_version")
            ) == ("0007_phase_7_productization")
            assert (
                await connection.scalar(
                    text("SELECT count(*) FROM pg_extension WHERE extname = 'vector'")
                )
                == 1
            )
            assert (
                await connection.scalar(
                    text(
                        "SELECT count(*) FROM pg_available_extensions WHERE name = 'vector'"
                    )
                )
                == 1
            )
            ingestion_tables = set(
                (
                    await connection.scalars(
                        text(
                            "SELECT table_name FROM information_schema.tables "
                            "WHERE table_schema = 'public' AND table_name IN "
                            "('sources', 'source_blocks', 'source_extraction_jobs')"
                        )
                    )
                ).all()
            )
            assert ingestion_tables == {
                "sources",
                "source_blocks",
                "source_extraction_jobs",
            }
            ingestion_indexes = set(
                (
                    await connection.scalars(
                        text(
                            "SELECT indexname FROM pg_indexes "
                            "WHERE schemaname = 'public' AND tablename IN "
                            "('sources', 'source_blocks', 'source_extraction_jobs')"
                        )
                    )
                ).all()
            )
            assert {
                "ix_sources_project_id",
                "ix_sources_project_created_at",
                "ix_sources_content_hash",
                "ix_source_blocks_source_id",
                "ix_source_extraction_jobs_source_id",
            }.issubset(ingestion_indexes)
            ingestion_constraints = set(
                (
                    await connection.scalars(
                        text(
                            "SELECT conname FROM pg_constraint WHERE conname IN "
                            "('pk_sources', 'uq_sources_project_idempotency', "
                            "'ck_sources_extraction_status', 'pk_source_blocks', "
                            "'uq_source_blocks_source_order', "
                            "'fk_source_blocks_source_id_sources', "
                            "'ck_source_extraction_jobs_status', "
                            "'fk_source_extraction_jobs_source_id_sources', "
                            "'pk_source_extraction_jobs')"
                        )
                    )
                ).all()
            )
            assert ingestion_constraints == {
                "pk_sources",
                "uq_sources_project_idempotency",
                "ck_sources_extraction_status",
                "pk_source_blocks",
                "uq_source_blocks_source_order",
                "fk_source_blocks_source_id_sources",
                "ck_source_extraction_jobs_status",
                "fk_source_extraction_jobs_source_id_sources",
                "pk_source_extraction_jobs",
            }

            planning_tables = set(
                (
                    await connection.scalars(
                        text(
                            "SELECT table_name FROM information_schema.tables "
                            "WHERE table_schema = 'public' AND table_name IN "
                            "('document_plans', 'document_plan_revisions')"
                        )
                    )
                ).all()
            )
            assert planning_tables == {"document_plans", "document_plan_revisions"}
            planning_indexes = set(
                (
                    await connection.scalars(
                        text(
                            "SELECT indexname FROM pg_indexes "
                            "WHERE schemaname = 'public' AND tablename IN "
                            "('document_plans', 'document_plan_revisions')"
                        )
                    )
                ).all()
            )
            assert {
                "ix_document_plans_project_id",
                "ix_document_plans_project_updated",
                "ix_document_plan_revisions_plan_id",
                "ix_document_plan_revisions_project_id",
            }.issubset(planning_indexes)
            planning_constraints = set(
                (
                    await connection.scalars(
                        text(
                            "SELECT conname FROM pg_constraint WHERE conname IN "
                            "('pk_document_plans', 'ck_document_plans_status', "
                            "'ck_document_plans_current_revision_positive', "
                            "'pk_document_plan_revisions', "
                            "'ck_document_plan_revisions_action', "
                            "'ck_document_plan_revisions_revision_number_positive', "
                            "'fk_document_plan_revisions_plan_id_document_plans', "
                            "'uq_document_plan_revisions_plan_revision')"
                        )
                    )
                ).all()
            )
            assert planning_constraints == {
                "pk_document_plans",
                "ck_document_plans_status",
                "ck_document_plans_current_revision_positive",
                "pk_document_plan_revisions",
                "ck_document_plan_revisions_action",
                "ck_document_plan_revisions_revision_number_positive",
                "fk_document_plan_revisions_plan_id_document_plans",
                "uq_document_plan_revisions_plan_revision",
            }

            generation_tables = set(
                (
                    await connection.scalars(
                        text(
                            "SELECT table_name FROM information_schema.tables "
                            "WHERE table_schema = 'public' AND table_name IN "
                            "('document_generations', 'knowledge_extractions', "
                            "'generated_sections', 'generated_documents')"
                        )
                    )
                ).all()
            )
            assert generation_tables == {
                "document_generations",
                "knowledge_extractions",
                "generated_sections",
                "generated_documents",
            }
            generation_indexes = set(
                (
                    await connection.scalars(
                        text(
                            "SELECT indexname FROM pg_indexes "
                            "WHERE schemaname = 'public' AND tablename IN "
                            "('document_generations', 'knowledge_extractions', "
                            "'generated_sections', 'generated_documents')"
                        )
                    )
                ).all()
            )
            assert {
                "ix_document_generations_project_id",
                "ix_document_generations_plan_id",
                "ix_document_generations_project_created",
                "ix_knowledge_extractions_project_id",
                "ix_knowledge_extractions_plan_id",
                "ix_generated_sections_generation_id",
                "ix_generated_sections_project_id",
                "ix_generated_documents_project_id",
                "ix_generated_documents_plan_id",
                "ix_generated_documents_project_created",
            }.issubset(generation_indexes)
            generation_constraints = set(
                (
                    await connection.scalars(
                        text(
                            "SELECT conname FROM pg_constraint WHERE conname IN "
                            "('pk_document_generations', "
                            "'ck_document_generations_status', "
                            "'ck_document_generations_stage', "
                            "'fk_document_generations_plan_id_document_plans', "
                            "'pk_knowledge_extractions', "
                            "'uq_knowledge_extractions_generation_id', "
                            "'fk_knowledge_extractions_generation_id_document_generations', "
                            "'ck_knowledge_extractions_status', "
                            "'ck_knowledge_extractions_duration_ms_non_negative', "
                            "'pk_generated_sections', "
                            "'uq_generated_sections_generation_section', "
                            "'fk_generated_sections_generation_id_document_generations', "
                            "'ck_generated_sections_status', "
                            "'ck_generated_sections_order_index_non_negative', "
                            "'pk_generated_documents', "
                            "'fk_generated_documents_plan_id_document_plans', "
                            "'fk_generated_documents_generation_id_document_generations', "
                            "'uq_generated_documents_generation_id', "
                            "'uq_generated_documents_plan_version', "
                            "'ck_generated_documents_version_positive', "
                            "'ck_generated_documents_section_count_non_negative', "
                            "'ck_generated_documents_status')"
                        )
                    )
                ).all()
            )
            assert generation_constraints == {
                "pk_document_generations",
                "ck_document_generations_status",
                "ck_document_generations_stage",
                "fk_document_generations_plan_id_document_plans",
                "pk_knowledge_extractions",
                "uq_knowledge_extractions_generation_id",
                "fk_knowledge_extractions_generation_id_document_generations",
                "ck_knowledge_extractions_status",
                "ck_knowledge_extractions_duration_ms_non_negative",
                "pk_generated_sections",
                "uq_generated_sections_generation_section",
                "fk_generated_sections_generation_id_document_generations",
                "ck_generated_sections_status",
                "ck_generated_sections_order_index_non_negative",
                "pk_generated_documents",
                "fk_generated_documents_plan_id_document_plans",
                "fk_generated_documents_generation_id_document_generations",
                "uq_generated_documents_generation_id",
                "uq_generated_documents_plan_version",
                "ck_generated_documents_version_positive",
                "ck_generated_documents_section_count_non_negative",
                "ck_generated_documents_status",
            }

            retrieval_tables = set(
                (
                    await connection.scalars(
                        text(
                            "SELECT table_name FROM information_schema.tables "
                            "WHERE table_schema = 'public' AND table_name IN "
                            "('retrieval_configs', 'document_chunks', "
                            "'chunk_embeddings', 'source_indexing_jobs')"
                        )
                    )
                ).all()
            )
            assert retrieval_tables == {
                "retrieval_configs",
                "document_chunks",
                "chunk_embeddings",
                "source_indexing_jobs",
            }
            retrieval_indexes = set(
                (
                    await connection.scalars(
                        text(
                            "SELECT indexname FROM pg_indexes "
                            "WHERE schemaname = 'public' AND tablename IN "
                            "('retrieval_configs', 'document_chunks', "
                            "'chunk_embeddings', 'source_indexing_jobs')"
                        )
                    )
                ).all()
            )
            assert {
                "ix_document_chunks_project_id",
                "ix_document_chunks_source_id",
                "ix_document_chunks_search_vector",
                "ix_chunk_embeddings_project_id",
                "ix_chunk_embeddings_model_dims",
                "ix_source_indexing_jobs_source_id",
            }.issubset(retrieval_indexes)

            intelligence_tables = set(
                (
                    await connection.scalars(
                        text(
                            "SELECT table_name FROM information_schema.tables "
                            "WHERE table_schema = 'public' AND table_name IN "
                            "('knowledge_entities', 'knowledge_relationships', "
                            "'consistency_findings', 'source_changes', 'impact_reports', "
                            "'document_update_proposals', 'section_version_history')"
                        )
                    )
                ).all()
            )
            assert intelligence_tables == {
                "knowledge_entities",
                "knowledge_relationships",
                "consistency_findings",
                "source_changes",
                "impact_reports",
                "document_update_proposals",
                "section_version_history",
            }

            phase7_tables = set(
                (
                    await connection.scalars(
                        text(
                            "SELECT table_name FROM information_schema.tables "
                            "WHERE table_schema = 'public' AND table_name IN "
                            "('users', 'auth_sessions', 'projects', 'background_jobs')"
                        )
                    )
                ).all()
            )
            assert phase7_tables == {
                "users",
                "auth_sessions",
                "projects",
                "background_jobs",
            }
    finally:
        await engine.dispose()


def test_migration_upgrade_is_repeatable_and_schema_has_no_drift():
    # Read-only relative to application data; never downgrade a shared database in tests.
    config = Config(
        str(Path(__file__).resolve().parents[1] / "backend" / "alembic.ini")
    )
    if not Path(config.config_file_name).exists():
        config = Config("alembic.ini")  # container layout
    command.upgrade(config, "head")
    command.upgrade(config, "head")
    command.check(config)
