from fastapi import APIRouter, Depends, HTTPException, Response

from src.config.resources import engine
from src.controllers.access import archive_staff, identity
from src.schemas.receipts import ReceiptStatus, RepairEntry, RestoreInput
from src.services import archive, audit
from src.services import runs
from src.constants.job_state import JobState

router = APIRouter(prefix="/receipts", tags=["Certificates"])


@router.get("/{run_id}", response_model=ReceiptStatus, dependencies=[Depends(identity)])
def receipt_status(run_id: int):
    with engine.begin() as db:
        runs.get(db, run_id)
        return archive.snapshot(db, run_id)


@router.get("/{run_id}/download", dependencies=[Depends(identity)])
def download(run_id: int):
    with engine.connect() as db:
        runs.get(db, run_id)
    content = archive.verify_before_download(run_id)
    return Response(content, media_type="application/json", headers={
        "Content-Disposition": f"attachment; filename=receipt-{run_id}.json",
        "Cache-Control": "no-store",
    })


@router.post("/{run_id}/verify", response_model=ReceiptStatus, dependencies=[Depends(identity)])
def verify(run_id: int):
    with engine.begin() as db:
        runs.get(db, run_id)
        return archive.snapshot(db, run_id)


@router.post("/{run_id}/restore", response_model=ReceiptStatus, status_code=202)
def restore(run_id: int, form: RestoreInput, user=Depends(archive_staff)):
    with engine.begin() as db:
        run = runs.get(db, run_id)
        if run["status"] != JobState.DONE:
            raise HTTPException(409, "批次执行成功后才能补回归档原件")
        supplied = form.supplied() if form.content is not None or form.batch_no else None
        outcome = archive.begin_repair(db, run_id, supplied, user["username"])
        if not outcome["in_progress"]:
            audit.record(db, "receipt_repair_start", user["username"], "run", run_id)
        result = archive.snapshot(db, run_id)
    return result


@router.get("/{run_id}/repairs", response_model=list[RepairEntry], dependencies=[Depends(identity)])
def repairs(run_id: int):
    with engine.connect() as db:
        runs.get(db, run_id)
        return archive.repair_history(db, run_id)
