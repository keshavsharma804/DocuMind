from uuid import uuid4

import pytest
from app.core.config import Settings
from app.planning.sources import BlockSnapshot, SourceSnapshot


@pytest.fixture
def make_block():
    def _make(
        content: str,
        *,
        block_id=None,
        order: int = 0,
        block_type: str = "paragraph",
        heading_path: list[str] | None = None,
    ) -> BlockSnapshot:
        return BlockSnapshot(
            block_id=block_id or uuid4(),
            block_type=block_type,
            content=content,
            order_index=order,
            heading_path=list(heading_path or []),
            metadata={},
        )

    return _make


@pytest.fixture
def make_source(make_block):
    def _make(
        display_name: str,
        blocks: list[BlockSnapshot] | None = None,
        *,
        source_id=None,
        source_type: str = "pdf",
        extraction_status: str = "completed",
        original_filename: str | None = None,
        source_url: str | None = None,
    ) -> SourceSnapshot:
        return SourceSnapshot(
            source_id=source_id or uuid4(),
            source_type=source_type,
            display_name=display_name,
            extraction_status=extraction_status,
            original_filename=original_filename,
            source_url=source_url,
            blocks=list(blocks or []),
        )

    return _make


@pytest.fixture
def make_settings():
    def _make(**overrides) -> Settings:
        values = {
            "_env_file": None,
            "environment": "test",
            "postgres_user": "test-user",
            "postgres_password": "test-password",
        }
        values.update(overrides)
        return Settings(**values)

    return _make
