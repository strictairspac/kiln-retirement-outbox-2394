from sqlalchemy import BigInteger, Column, ForeignKey, String, Table, Text
from .base import metadata


# A copy captured at signing time (or supplied by the archive). A copy may only be
# used to restore the scroll when its batch number and content digest agree with
# the signed receipt record.
receipt_backups = Table(
    "receipt_backups", metadata,
    Column("run_id", ForeignKey("runs.id"), primary_key=True),
    Column("batch_no", String(72), nullable=False),
    Column("digest", String(64), nullable=False),
    Column("content", Text, nullable=False),
    Column("source", String(160), nullable=False),
    Column("created_at", BigInteger, nullable=False),
)
