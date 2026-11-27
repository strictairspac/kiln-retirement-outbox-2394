from sqlalchemy import BigInteger, Column, ForeignKey, Integer, String, Table, Text, UniqueConstraint
from .base import metadata


# One repair record per damaged receipt. The unique key (run_id, damage_digest)
# makes concurrent restores and retries collapse into a single record. The
# validated backup content is stored so the restore can be completed even if the
# original backup source later goes away.
receipt_repairs = Table(
    "receipt_repairs", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("run_id", ForeignKey("runs.id"), nullable=False, index=True),
    Column("damage_digest", String(64), nullable=False),
    Column("backup_batch", String(72), nullable=False),
    Column("backup_digest", String(64), nullable=False),
    Column("backup_content", Text, nullable=False),
    Column("backup_source", String(160), nullable=False),
    Column("status", String(16), nullable=False),
    Column("actor", String(48), nullable=False),
    Column("started_at", BigInteger, nullable=False),
    Column("finished_at", BigInteger, nullable=True),
    UniqueConstraint("run_id", "damage_digest", name="uq_receipt_repair"),
)
