from pydantic import BaseModel, Field, field_validator


class RestoreInput(BaseModel):
    """An archive-provided backup scroll. Omit to use the backup captured at signing."""
    batch_no: str | None = Field(default=None, max_length=72)
    content: dict | list | str | None = None
    source: str | None = Field(default=None, max_length=160)

    @field_validator("batch_no")
    @classmethod
    def trim_batch(cls, value):
        return value.strip() if isinstance(value, str) else value

    def supplied(self):
        return {"batch_no": self.batch_no, "content": self.content,
                "source": self.source or "档案室备份"}


class RepairEntry(BaseModel):
    id: int
    run_id: int
    damage_digest: str
    backup_batch: str
    backup_digest: str
    backup_source: str
    status: str
    actor: str
    started_at: int
    finished_at: int | None


class ReceiptStatus(BaseModel):
    run_id: int
    batch_no: str
    digest: str
    signed_by: str
    signed_at: int
    status: str
    intact: bool
    actual_digest: str
    damage_digest: str | None
    damage_note: str | None
    damage_at: int | None
    backup_source: str | None
    downloadable: bool
    repair: RepairEntry | None
    repairs: list[RepairEntry]
