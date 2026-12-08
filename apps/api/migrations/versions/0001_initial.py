"""initial DateLoop metadata schema

Revision ID: 0001
Revises:
Create Date: 2026-11-05

The statements use IF NOT EXISTS so the migration can baseline an existing
local database that was previously created by the bootstrap schema.
"""
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

UPGRADE = [
    """
    CREATE TABLE IF NOT EXISTS objects (
        object_type text NOT NULL,
        object_id text NOT NULL,
        payload jsonb NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now(),
        updated_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (object_type, object_id)
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS objects_type_created_idx
        ON objects(object_type, created_at DESC)
    """,
    """
    CREATE TABLE IF NOT EXISTS feedback_index (
        feedback_id text PRIMARY KEY,
        dedup_key text UNIQUE NOT NULL,
        status text NOT NULL,
        priority double precision NOT NULL,
        next_retry_at timestamptz,
        created_at timestamptz NOT NULL,
        updated_at timestamptz NOT NULL
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS feedback_due_idx
        ON feedback_index(status, next_retry_at, priority DESC, created_at ASC)
    """,
    """
    CREATE TABLE IF NOT EXISTS idempotency (
        key text PRIMARY KEY,
        payload_hash text NOT NULL,
        feedback_id text NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS system_state (
        key text PRIMARY KEY,
        value text NOT NULL
    )
    """,
]

DOWNGRADE = [
    "DROP TABLE IF EXISTS system_state",
    "DROP TABLE IF EXISTS idempotency",
    "DROP INDEX IF EXISTS feedback_due_idx",
    "DROP TABLE IF EXISTS feedback_index",
    "DROP INDEX IF EXISTS objects_type_created_idx",
    "DROP TABLE IF EXISTS objects",
]


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
