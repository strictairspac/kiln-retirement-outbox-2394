import json
import logging
import os
import tempfile
from pathlib import Path
from time import time

from fastapi import HTTPException
from sqlalchemy import insert, select, update
from sqlalchemy.exc import IntegrityError

from src.config.resources import engine
from src.config.settings import ARCHIVE_DIR
from src.constants.receipt_state import ReceiptState, RepairState
from src.models.receipt_backups import receipt_backups
from src.models.receipt_repairs import receipt_repairs
from src.models.receipts import receipts
from src.utils.serial import bytes_digest, canonical_json

SIGNING_SOURCE = "签发时备份"
MISSING_DIGEST = "missing"  # distinct sentinel: never confusable with a real SHA-256
logger = logging.getLogger(__name__)


def canonical_evidence(run, review):
    document = {key: value for key, value in run.items() if key != "review"}
    document["review"] = review
    return canonical_json(document)


def scroll_path(run_id):
    return Path(ARCHIVE_DIR) / f"receipt-{int(run_id):06d}.json"


def batch_number(run_id):
    return f"ARCH-{int(run_id):06d}"


def _write_atomically(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


def _scroll_state(run_id):
    path = scroll_path(run_id)
    if not path.exists():
        return MISSING_DIGEST, False
    return bytes_digest(path.read_bytes()), True


def _same(left, right):
    return len(left) == len(right) and left == right


def latest(db, run_id):
    return db.execute(select(receipts).where(receipts.c.run_id == run_id)).mappings().first()


def backup_for(db, run_id):
    return db.execute(select(receipt_backups).where(receipt_backups.c.run_id == run_id)).mappings().first()


def repair_history(db, run_id):
    rows = db.execute(
        select(receipt_repairs).where(receipt_repairs.c.run_id == run_id).order_by(receipt_repairs.c.id)
    ).mappings()
    # The stored backup body is used only for the restore itself, never returned.
    return [{key: value for key, value in dict(row).items() if key != "backup_content"} for row in rows]


def register(db, run_id, run, review, actor):
    """Snapshot the signed evidence, archive the original scroll and keep a backup copy."""
    content = canonical_evidence(run, review)
    digest = bytes_digest(content)
    signed_at = int(time())
    batch = batch_number(run_id)
    _write_atomically(scroll_path(run_id), content)
    db.execute(insert(receipts).values(
        run_id=run_id, batch_no=batch, digest=digest, signed_by=actor,
        signed_at=signed_at, status=ReceiptState.ACTIVE,
    ))
    db.execute(insert(receipt_backups).values(
        run_id=run_id, batch_no=batch, digest=digest, content=content.decode("utf-8"),
        source=SIGNING_SOURCE, created_at=signed_at,
    ))
    return dict(db.execute(select(receipts).where(receipts.c.run_id == run_id)).mappings().one())


def ensure(db, run_id):
    """Return the signed receipt, archiving one lazily for a review signed before this feature."""
    receipt = latest(db, run_id)
    if receipt is not None:
        return dict(receipt)
    from src.services import reviews, runs
    review = reviews.get(db, run_id)
    if review is None:
        raise HTTPException(404, "该批次尚未签署复核，没有归档凭据")
    run = runs.get(db, run_id)
    try:
        with db.begin_nested():
            return register(db, run_id, run, review, review["actor"])
    except IntegrityError as exc:
        # Two page loads raced to archive the same signed receipt: keep the first copy.
        row = latest(db, run_id)
        if row is None:
            raise HTTPException(409, "归档凭据创建冲突，请重试") from exc
        return dict(row)


def _record_damage(db, receipt, actual):
    note = "归档原件缺失" if actual == MISSING_DIGEST else "归档原件摘要与签发记录不符"
    damage_at = int(time())
    db.execute(update(receipts).where(receipts.c.run_id == receipt["run_id"]).values(
        status=ReceiptState.CORRUPTED, damage_digest=actual, damage_note=note, damage_at=damage_at,
    ))
    changed = dict(receipt)
    changed.update({"status": ReceiptState.CORRUPTED.value, "damage_digest": actual,
                    "damage_note": note, "damage_at": damage_at})
    return changed


def verify(db, run_id, persist=True):
    """Recompute the archived scroll digest against the signed record.

    The damage digest and note are captured the first time a scroll is seen damaged
    and kept stable afterwards, so a later retry maps onto the same repair record.
    """
    receipt = ensure(db, run_id)
    actual, present = _scroll_state(run_id)
    if present and _same(actual, receipt["digest"]):
        if persist and receipt["status"] == ReceiptState.CORRUPTED:
            db.execute(update(receipts).where(receipts.c.run_id == run_id).values(status=ReceiptState.ACTIVE))
            receipt["status"] = ReceiptState.ACTIVE.value
        return {"intact": True, "receipt": receipt, "actual_digest": actual}
    note = "归档原件缺失" if not present else "归档原件摘要与签发记录不符"
    if persist and receipt["status"] == ReceiptState.ACTIVE:
        receipt = _record_damage(db, receipt, actual)
    return {
        "intact": False,
        "receipt": receipt,
        "actual_digest": actual,
        "damage_digest": receipt.get("damage_digest") or actual,
        "damage_note": receipt.get("damage_note") or note,
        "present": present,
    }


def verify_before_download(run_id):
    """Verify inside a committed transaction so a detected defect is retained before refusing."""
    with engine.begin() as db:
        receipt = ensure(db, run_id)
        result = verify(db, run_id)
        status = dict(latest(db, run_id))["status"]
    if status == ReceiptState.REPAIRING.value:
        raise HTTPException(423, "归档原件正在补回，暂不可下载，请稍后再试")
    if not result["intact"]:
        raise HTTPException(409, "归档原件校验失败，已暂停下载；请在证书回执页面核验并补回原卷")
    content = scroll_path(run_id).read_bytes()
    if not _same(bytes_digest(content), receipt["digest"]):
        with engine.begin() as db:
            _record_damage(db, dict(latest(db, run_id)), bytes_digest(content))
        raise HTTPException(409, "归档原件校验失败，已暂停下载；请在证书回执页面核验并补回原卷")
    return content


def _parse_content(content):
    if isinstance(content, (dict, list)):
        return canonical_json(content)
    if isinstance(content, str):
        try:
            return canonical_json(json.loads(content))
        except ValueError as exc:
            raise HTTPException(422, "备份凭据内容不是有效的 JSON") from exc
    raise HTTPException(422, "备份凭据内容格式不正确")


def _supplied_backup(receipt, supplied):
    batch = str(supplied.get("batch_no") or "").strip()
    source = str(supplied.get("source") or "档案室备份").strip() or "档案室备份"
    content = supplied.get("content")
    if not batch:
        raise HTTPException(422, "请提供与签发记录一致的备份批次号")
    if content is None:
        raise HTTPException(422, "备份凭据内容不能为空")
    raw = _parse_content(content)
    if batch != receipt["batch_no"]:
        raise HTTPException(422, "备份批次号与签发记录不一致，不能补回")
    if not _same(bytes_digest(raw), receipt["digest"]):
        raise HTTPException(422, "备份凭据内容摘要与签发记录不一致，不能补回")
    return {"batch_no": batch, "digest": receipt["digest"], "content": raw, "source": source[:160]}


def _signing_backup(db, receipt):
    row = backup_for(db, receipt["run_id"])
    if row is None:
        raise HTTPException(422, "没有可用的签发备份，请提供批次号匹配的档案备份")
    raw = row["content"].encode("utf-8")
    if row["batch_no"] != receipt["batch_no"] or not _same(bytes_digest(raw), receipt["digest"]):
        raise HTTPException(422, "签发备份与签发记录不一致，不能补回")
    return {"batch_no": row["batch_no"], "digest": row["digest"], "content": raw, "source": row["source"]}


def _repair_record(db, run_id, damage_digest):
    return db.execute(
        select(receipt_repairs).where(
            (receipt_repairs.c.run_id == run_id) & (receipt_repairs.c.damage_digest == damage_digest)
        ).with_for_update()
    ).mappings().first()


def begin_repair(db, run_id, supplied, actor):
    """Lock the receipt, validate the backup and claim the one repair record for this damage."""
    receipt = db.execute(select(receipts).where(receipts.c.run_id == run_id).with_for_update()).mappings().first()
    if receipt is None:
        receipt = ensure(db, run_id)
    receipt = dict(receipt)
    if receipt["status"] == ReceiptState.REPAIRING:
        # Another archivist already claimed this restore: report the same record.
        existing = _repair_record(db, run_id, receipt.get("damage_digest") or MISSING_DIGEST)
        return {"in_progress": True, "repair": dict(existing) if existing else None}

    assessment = verify(db, run_id)
    receipt = assessment["receipt"]
    if assessment["intact"]:
        raise HTTPException(409, "归档原件校验通过，无需补回")
    damage_digest = assessment["damage_digest"]
    backup = _supplied_backup(receipt, supplied) if supplied is not None else _signing_backup(db, receipt)

    existing = _repair_record(db, run_id, damage_digest)
    if existing is None:
        try:
            with db.begin_nested():
                repair_id = db.execute(insert(receipt_repairs).values(
                    run_id=run_id, damage_digest=damage_digest, backup_batch=backup["batch_no"],
                    backup_digest=backup["digest"], backup_content=backup["content"].decode("utf-8"),
                    backup_source=backup["source"],
                    status=RepairState.REPAIRING, actor=actor, started_at=int(time()),
                )).inserted_primary_key[0]
        except IntegrityError:
            # A concurrent archivist won the unique key; reuse their record.
            repair_id = _repair_record(db, run_id, damage_digest)["id"]
    else:
        repair_id = existing["id"]
        db.execute(update(receipt_repairs).where(receipt_repairs.c.id == repair_id).values(
            backup_batch=backup["batch_no"], backup_digest=backup["digest"],
            backup_content=backup["content"].decode("utf-8"), backup_source=backup["source"],
            status=RepairState.REPAIRING, actor=actor, started_at=int(time()), finished_at=None,
        ))
    db.execute(update(receipts).where(receipts.c.run_id == run_id).values(
        status=ReceiptState.REPAIRING, backup_source=backup["source"],
    ))
    return {"in_progress": False, "repair": {
        "id": repair_id, "run_id": run_id, "damage_digest": damage_digest,
        "backup_batch": backup["batch_no"], "backup_digest": backup["digest"],
        "backup_source": backup["source"], "status": RepairState.REPAIRING.value, "actor": actor,
        "started_at": int(time()), "finished_at": None,
    }, "backup": backup}


def write_restored(run_id, content):
    _write_atomically(scroll_path(run_id), content)


def finish_repair(db, run_id, repair_id, succeeded):
    now = int(time())
    status = RepairState.RESTORED if succeeded else RepairState.FAILED
    db.execute(update(receipt_repairs).where(receipt_repairs.c.id == repair_id).values(
        status=status, finished_at=now,
    ))
    db.execute(update(receipts).where(receipts.c.run_id == run_id).values(
        status=ReceiptState.ACTIVE if succeeded else ReceiptState.CORRUPTED,
    ))
    if succeeded:
        actual, present = _scroll_state(run_id)
        if not present or not _same(actual, dict(latest(db, run_id))["digest"]):
            db.execute(update(receipt_repairs).where(receipt_repairs.c.id == repair_id).values(
                status=RepairState.FAILED,
            ))
            db.execute(update(receipts).where(receipts.c.run_id == run_id).values(status=ReceiptState.CORRUPTED))


def complete_repair_once():
    """Restore one queued scroll whose repair window has elapsed. Runs in the worker."""
    from src.config.settings import REPAIR_DELAY_SECONDS

    with engine.begin() as db:
        now = int(time())
        repair = db.execute(
            select(receipt_repairs).where(
                (receipt_repairs.c.status == RepairState.REPAIRING)
                & (receipt_repairs.c.started_at <= now - REPAIR_DELAY_SECONDS)
            ).order_by(receipt_repairs.c.started_at, receipt_repairs.c.id)
            .limit(1).with_for_update(skip_locked=True)
        ).mappings().first()
        if repair is None:
            return False
        receipt = dict(latest(db, repair["run_id"]))
        content = repair["backup_content"].encode("utf-8")
        # Restore only when the backup's batch number and content still match the
        # signed record; otherwise the repair is abandoned as failed.
        ok = (
            receipt is not None
            and repair["backup_batch"] == receipt["batch_no"]
            and _same(bytes_digest(content), receipt["digest"])
            and _same(bytes_digest(content), repair["backup_digest"])
        )
        if ok:
            try:
                write_restored(repair["run_id"], content)
            except OSError:
                logger.exception("Could not write restored receipt for run %s", repair["run_id"])
                ok = False
        finish_repair(db, repair["run_id"], repair["id"], ok)
        return True


def snapshot(db, run_id):
    """Structured receipt status for the 证书回执 page."""
    receipt = ensure(db, run_id)
    assessment = verify(db, run_id, persist=True)
    repairs = repair_history(db, run_id)
    # The most recent repair record drives the page's state hints (repairing / failed).
    recent = repairs[-1] if repairs else None
    stored = backup_for(db, run_id)
    return {
        "run_id": run_id,
        "batch_no": receipt["batch_no"],
        "digest": receipt["digest"],
        "signed_by": receipt["signed_by"],
        "signed_at": receipt["signed_at"],
        "status": assessment["receipt"]["status"],
        "intact": assessment["intact"],
        "actual_digest": assessment["actual_digest"],
        "damage_digest": assessment.get("damage_digest"),
        "damage_note": assessment.get("damage_note"),
        "damage_at": assessment["receipt"].get("damage_at"),
        "backup_source": assessment["receipt"].get("backup_source") or (stored["source"] if stored else None),
        "downloadable": assessment["intact"] and assessment["receipt"]["status"] != ReceiptState.REPAIRING.value,
        "repair": recent,
        "repairs": repairs,
    }
