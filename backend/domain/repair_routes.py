from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain.repairs import RepairRequest, WorkshopNote, history, open_ticket, sign, work
from domain.retests import RetestRequest, begin

router = APIRouter(prefix="/repairs", tags=["Seam repair ledger"])


@router.get("/{ticket}")
def repair_detail(ticket: str, _user=Depends(allow())):
    with transaction() as conn:
        return history(conn, ticket)


@router.post("", status_code=201)
def register_ticket(form: RepairRequest, user=Depends(allow("operator"))):
    with transaction() as conn:
        return open_ticket(conn, form, user["username"])


@router.post("/{ticket}/work", status_code=201)
def log_repair(ticket: str, form: WorkshopNote, user=Depends(allow("operator"))):
    with transaction() as conn:
        return work(conn, ticket, form, user["username"])


@router.post("/{ticket}/retests", status_code=201)
def start_retest(ticket: str, form: RetestRequest, user=Depends(allow("operator"))):
    with transaction() as conn:
        return begin(conn, ticket, form, user["username"])


@router.post("/{ticket}/sign")
def sign_ticket(ticket: str, user=Depends(allow("admin"))):
    with transaction() as conn:
        return sign(conn, ticket, user["username"])
