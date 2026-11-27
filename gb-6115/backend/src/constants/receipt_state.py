from enum import StrEnum


class ReceiptState(StrEnum):
    ACTIVE = "active"
    CORRUPTED = "corrupted"
    REPAIRING = "repairing"


class RepairState(StrEnum):
    REPAIRING = "repairing"
    RESTORED = "restored"
    FAILED = "failed"
