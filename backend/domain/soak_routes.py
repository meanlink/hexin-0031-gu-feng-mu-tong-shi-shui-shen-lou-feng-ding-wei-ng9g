from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain.drops import DropPoint, points, record, verify_coverage
from domain.retests import close_retest
from domain.soaks import SoakRegistration, check_collecting, open_baseline, seal, soak

router = APIRouter(prefix="/soaks", tags=["Ring soak measurements"])


@router.get("/{ref}")
def details(ref: str, _user=Depends(allow())):
    with transaction() as conn:
        return soak(conn, ref)


@router.post("", status_code=201)
def register_soak(form: SoakRegistration, user=Depends(allow("admin", "operator"))):
    with transaction() as conn:
        return open_baseline(conn, form, user["username"])


@router.get("/{ref}/drops")
def drop_history(ref: str, _user=Depends(allow())):
    with transaction() as conn:
        soak(conn, ref)
        return points(conn, ref)


@router.post("/{ref}/drops", status_code=201)
def record_drop(ref: str, form: DropPoint, user=Depends(allow("admin", "operator"))):
    with transaction() as conn:
        return record(conn, ref, form, user["username"])


@router.post("/{ref}/seal")
def freeze_soak(ref: str, _user=Depends(allow("admin", "operator"))):
    with transaction() as conn:
        initial = soak(conn, ref)
        if initial["kind"] == "retest":
            return close_retest(conn, ref)
        check_collecting(soak(conn, ref, lock=True))
        verify_coverage(points(conn, ref))
        return seal(conn, ref)
