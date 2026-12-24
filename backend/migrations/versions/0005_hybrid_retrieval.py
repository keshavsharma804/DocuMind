"""Phase 5 hybrid retrieval: pgvector extension, chunks, embeddings, FTS and indexing jobs.

Revision ID: 0005_hybrid_retrieval
Revises: 0004_document_generation
Create Date: 2026-12-23 04:40:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005_hybrid_retrieval"
down_revision: str | None = "0004_document_generation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Enable pgvector extension (available in pgvector/pgvector:pg16 image).
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    op.create_table(
        "retrieval_configs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("config_hash", sa.String(length=64), nullable=False),
        sa.Column("version", sa.String(length=32), nullable=False),
        sa.Column(
            "chunking_config",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("embedding_provider", sa.String(length=40), nullable=True),
        sa.Column("embedding_model", sa.String(length=120), nullable=True),
        sa.Column("embedding_dimensions", sa.Integer(), nullable=True),
        sa.Column("rrf_k", sa.Integer(), server_default="60", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_retrieval_configs")),
        sa.UniqueConstraint("config_hash", name="uq_retrieval_configs_hash"),
    )
    op.create_index("ix_retrieval_configs_created_at", "retrieval_configs", ["created_at"])

    op.create_table(
        "document_chunks",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("source_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("parent_chunk_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("level", sa.String(length=12), nullable=False),
        sa.Column("chunk_type", sa.String(length=24), nullable=False),
        sa.Column("order_index", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("token_count", sa.Integer(), nullable=False),
        sa.Column("token_count_method", sa.String(length=32), nullable=False),
        sa.Column("source_type", sa.String(length=40), nullable=False),
        sa.Column(
            "heading_path",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "source_block_ids",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("page_start", sa.Integer(), nullable=True),
        sa.Column("page_end", sa.Integer(), nullable=True),
        sa.Column("timestamp_start", sa.String(length=40), nullable=True),
        sa.Column("timestamp_end", sa.String(length=40), nullable=True),
        sa.Column(
            "provenance",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("search_vector", postgresql.TSVECTOR(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "level IN ('parent', 'child')",
            name=op.f("ck_document_chunks_level"),
        ),
        sa.CheckConstraint(
            "chunk_type IN ('section', 'paragraph', 'table', 'code', 'sql', "
            "'api_spec', 'structured', 'transcript', 'mixed')",
            name=op.f("ck_document_chunks_chunk_type"),
        ),
        sa.CheckConstraint(
            "order_index >= 0",
            name=op.f("ck_document_chunks_order_index_non_negative"),
        ),
        sa.CheckConstraint(
            "token_count >= 1",
            name=op.f("ck_document_chunks_token_count_positive"),
        ),
        sa.ForeignKeyConstraint(
            ["parent_chunk_id"],
            ["document_chunks.id"],
            name=op.f("fk_document_chunks_parent_chunk_id_document_chunks"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["sources.id"],
            name=op.f("fk_document_chunks_source_id_sources"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_document_chunks")),
    )
    op.create_index("ix_document_chunks_project_id", "document_chunks", ["project_id"])
    op.create_index("ix_document_chunks_source_id", "document_chunks", ["source_id"])
    op.create_index(
        "ix_document_chunks_project_source_level",
        "document_chunks",
        ["project_id", "source_id", "level"],
    )
    op.create_index(
        "ix_document_chunks_project_chunk_type",
        "document_chunks",
        ["project_id", "chunk_type"],
    )
    op.create_index(
        "ix_document_chunks_project_source_type",
        "document_chunks",
        ["project_id", "source_type"],
    )
    op.create_index("ix_document_chunks_parent_chunk_id", "document_chunks", ["parent_chunk_id"])
    op.create_index(
        "ix_document_chunks_search_vector",
        "document_chunks",
        ["search_vector"],
        postgresql_using="gin",
    )

    op.create_table(
        "chunk_embeddings",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("chunk_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("source_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("provider", sa.String(length=40), nullable=False),
        sa.Column("model", sa.String(length=120), nullable=False),
        sa.Column("dimensions", sa.Integer(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("embedding", sa.Text(), nullable=False),  # converted to vector below
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "dimensions >= 1",
            name=op.f("ck_chunk_embeddings_dimensions_positive"),
        ),
        sa.ForeignKeyConstraint(
            ["chunk_id"],
            ["document_chunks.id"],
            name=op.f("fk_chunk_embeddings_chunk_id_document_chunks"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["sources.id"],
            name=op.f("fk_chunk_embeddings_source_id_sources"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_chunk_embeddings")),
        sa.UniqueConstraint(
            "chunk_id",
            "provider",
            "model",
            "dimensions",
            name="uq_chunk_embeddings_identity",
        ),
    )
    # Use unparameterized pgvector column so different configured models/dimensions can coexist
    # and queries strictly filter by (provider, model, dimensions).
    op.execute(
        "ALTER TABLE chunk_embeddings ALTER COLUMN embedding TYPE vector USING embedding::vector"
    )
    op.create_index("ix_chunk_embeddings_project_id", "chunk_embeddings", ["project_id"])
    op.create_index("ix_chunk_embeddings_source_id", "chunk_embeddings", ["source_id"])
    op.create_index("ix_chunk_embeddings_chunk_id", "chunk_embeddings", ["chunk_id"])
    op.create_index(
        "ix_chunk_embeddings_model_dims",
        "chunk_embeddings",
        ["provider", "model", "dimensions"],
    )

    op.create_table(
        "source_indexing_jobs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("source_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "status",
            sa.String(length=20),
            server_default="pending",
            nullable=False,
        ),
        sa.Column("config_hash", sa.String(length=64), nullable=False),
        sa.Column(
            "chunking_config",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("chunk_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("parent_chunk_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("child_chunk_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("embedding_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("provider", sa.String(length=40), nullable=True),
        sa.Column("model", sa.String(length=120), nullable=True),
        sa.Column("dimensions", sa.Integer(), nullable=True),
        sa.Column("error_code", sa.String(length=80), nullable=True),
        sa.Column("error_message", sa.String(length=1000), nullable=True),
        sa.Column("duration_ms", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('pending', 'running', 'completed', 'failed')",
            name=op.f("ck_source_indexing_jobs_status"),
        ),
        sa.CheckConstraint(
            "duration_ms >= 0",
            name=op.f("ck_source_indexing_jobs_duration_ms_non_negative"),
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["sources.id"],
            name=op.f("fk_source_indexing_jobs_source_id_sources"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_source_indexing_jobs")),
    )
    op.create_index("ix_source_indexing_jobs_project_id", "source_indexing_jobs", ["project_id"])
    op.create_index("ix_source_indexing_jobs_source_id", "source_indexing_jobs", ["source_id"])
    op.create_index(
        "ix_source_indexing_jobs_source_created",
        "source_indexing_jobs",
        ["source_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_source_indexing_jobs_source_created", table_name="source_indexing_jobs")
    op.drop_index("ix_source_indexing_jobs_source_id", table_name="source_indexing_jobs")
    op.drop_index("ix_source_indexing_jobs_project_id", table_name="source_indexing_jobs")
    op.drop_table("source_indexing_jobs")

    op.drop_index("ix_chunk_embeddings_model_dims", table_name="chunk_embeddings")
    op.drop_index("ix_chunk_embeddings_chunk_id", table_name="chunk_embeddings")
    op.drop_index("ix_chunk_embeddings_source_id", table_name="chunk_embeddings")
    op.drop_index("ix_chunk_embeddings_project_id", table_name="chunk_embeddings")
    op.drop_table("chunk_embeddings")

    op.drop_index("ix_document_chunks_search_vector", table_name="document_chunks")
    op.drop_index("ix_document_chunks_parent_chunk_id", table_name="document_chunks")
    op.drop_index("ix_document_chunks_project_source_type", table_name="document_chunks")
    op.drop_index("ix_document_chunks_project_chunk_type", table_name="document_chunks")
    op.drop_index("ix_document_chunks_project_source_level", table_name="document_chunks")
    op.drop_index("ix_document_chunks_source_id", table_name="document_chunks")
    op.drop_index("ix_document_chunks_project_id", table_name="document_chunks")
    op.drop_table("document_chunks")

    op.drop_index("ix_retrieval_configs_created_at", table_name="retrieval_configs")
    op.drop_table("retrieval_configs")

    op.execute("DROP EXTENSION IF EXISTS vector")
