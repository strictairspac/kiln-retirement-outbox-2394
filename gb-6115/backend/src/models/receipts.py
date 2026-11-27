from sqlalchemy import BigInteger, Column, ForeignKey, String, Table
from .base import metadata


# Archived certificate receipt for a signed submission batch (a run). The signed
# digest is stored alongside the archived scroll so a copied-in damaged file can
# never pass for a good one.
receipts = Table(
    "receipts", metadata,
    Column("run_id", ForeignKey("runs.id"), primary_key=True),
    Column("batch_no", String(72), nullable=False, unique=True),
    Column("digest", String(64), nullable=False),
    Column("signed_by", String(48), nullable=False),
    Column("signed_at", BigInteger, nullable=False),
    Column("status", String(16), nullable=False, index=True),
    Column("damage_digest", String(64), nullable=True),
    Column("damage_note", String(160), nullable=True),
    Column("damage_at", BigInteger, nullable=True),
    Column("backup_source", String(160), nullable=True),
)
