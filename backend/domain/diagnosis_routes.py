from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict

from core.access import allow
from core.db import transaction
from core.jobs import enqueue
from domain.localization import summary
from domain.soaks import soak

router = APIRouter(prefix="/soaks", tags=["Circular density localization"])


class GaugeDirectionForm(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    direction: Literal["forward", "reversed"]


@router.get("/{ref}/localization")
def localized_result(ref: str, _user=Depends(allow())):
    with transaction() as conn:
        return summary(conn, ref)


@router.post("/{ref}/localization", status_code=202)
def schedule_localization(ref: str, _user=Depends(allow("admin", "operator"))):
    with transaction() as conn:
        soak(conn, ref)
        return enqueue(conn, "localize_barrel_seam", {"test_ref": ref})


@router.post("/{ref}/gauge-direction", status_code=202)
def confirm_gauge_direction(
    ref: str, form: GaugeDirectionForm, user=Depends(allow("admin", "operator"))
):
    with transaction() as conn:
        soak(conn, ref)
        return enqueue(
            conn, "confirm_gauge_direction",
            {"test_ref": ref, "direction": form.direction, "actor": user["username"]},
        )
