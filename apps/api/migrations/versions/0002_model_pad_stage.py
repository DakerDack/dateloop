"""backfill pad_stage on persisted model payloads

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-06

Contract v0.3 requires `pad_stage` whenever `preprocess.pad_value` is set.
Models registered before v0.3 are still stored without it, which makes the
current Pydantic schema reject them at read time. This is a data migration:
detector becomes pixel_domain (114), recognizer becomes normalized_tensor (0).
"""
import json

from alembic import op
from sqlalchemy import text

from app.payload_compat import downgrade_model_payload, upgrade_model_payload

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def _rewrite(transform):
    connection = op.get_bind()
    rows = connection.execute(
        text("SELECT object_id, payload FROM objects WHERE object_type = 'model'")
    ).fetchall()
    for object_id, payload in rows:
        updated, changed = transform(payload)
        if not changed:
            continue
        connection.execute(
            text(
                "UPDATE objects "
                "SET payload = CAST(:payload AS jsonb), updated_at = now() "
                "WHERE object_type = 'model' AND object_id = :object_id"
            ),
            {
                "payload": json.dumps(updated, ensure_ascii=False),
                "object_id": object_id,
            },
        )


def upgrade() -> None:
    _rewrite(upgrade_model_payload)


def downgrade() -> None:
    _rewrite(downgrade_model_payload)
