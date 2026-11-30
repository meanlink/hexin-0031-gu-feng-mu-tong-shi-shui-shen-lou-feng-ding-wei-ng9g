from fastapi import APIRouter, Depends, Query

from core.access import allow
from core.db import transaction
from domain.barrels import BarrelRegistration, SeamMark, add_mark, barrel, register, seams

router = APIRouter(prefix="/barrels", tags=["Barrel datum rings"])


@router.get("")
def list_barrels(limit: int = Query(40, ge=1, le=100), _user=Depends(allow())):
    with transaction() as conn:
        return conn.execute("SELECT * FROM workshop_barrels ORDER BY code LIMIT %s", (limit,)).fetchall()


@router.get("/{code}")
def ring(code: str, _user=Depends(allow())):
    with transaction() as conn:
        return {**barrel(conn, code), "seams": seams(conn, code)}


@router.post("", status_code=201)
def register_barrel(form: BarrelRegistration, _user=Depends(allow("admin"))):
    with transaction() as conn:
        return register(conn, form)


@router.post("/{code}/seams", status_code=201)
def add_seam(code: str, form: SeamMark, _user=Depends(allow("admin"))):
    with transaction() as conn:
        return add_mark(conn, code, form)
