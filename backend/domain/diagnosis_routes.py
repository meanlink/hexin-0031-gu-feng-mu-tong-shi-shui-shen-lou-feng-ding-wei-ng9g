from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from core.jobs import enqueue
from domain.localization import latest
from domain.soaks import soak

router = APIRouter(prefix="/soaks", tags=["Circular density localization"])


@router.get("/{ref}/localization")
def localized_result(ref: str, _user=Depends(allow())):
    with transaction() as conn:
        return latest(conn, ref)


@router.post("/{ref}/localization", status_code=202)
def schedule_localization(ref: str, _user=Depends(allow("admin", "operator"))):
    with transaction() as conn:
        soak(conn, ref)
        return enqueue(conn, "localize_barrel_seam", {"test_ref": ref})
