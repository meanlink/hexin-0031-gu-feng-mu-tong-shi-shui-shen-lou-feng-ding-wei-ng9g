from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from core.errors import DomainError
from domain.barrels import barrel, seams


class SoakRegistration(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    test_ref: str = Field(pattern=r"^[A-Z][A-Z0-9-]{2,29}$")
    barrel_code: str = Field(pattern=r"^[A-Z][A-Z0-9-]{2,23}$")
    fill_l: Decimal = Field(ge=1, le=600, decimal_places=2)
    hold_minutes: int = Field(ge=10, le=240)


def soak(conn, ref, *, lock=False):
    query = "SELECT * FROM ring_soaks WHERE test_ref=%s"
    row = conn.execute(query + (" FOR UPDATE" if lock else ""), (ref,)).fetchone()
    if row is None:
        raise DomainError(404, "Ring soak not found")
    return row


def open_baseline(conn, form, actor):
    tank = barrel(conn, form.barrel_code, lock=True)
    if len(seams(conn, form.barrel_code)) < 4:
        raise DomainError(409, "Map at least four seams on the datum ring before soaking")
    if form.fill_l > tank["capacity_l"]:
        raise DomainError(409, "Fill exceeds the surveyed barrel volume")
    return create(conn, form.test_ref, form.barrel_code, "baseline", form.fill_l, form.hold_minutes, actor)


def create(conn, ref, code, kind, fill, duration, actor):
    return conn.execute(
        """INSERT INTO ring_soaks (test_ref,barrel_code,kind,fill_l,hold_minutes,opened_by)
           VALUES (%s,%s,%s,%s,%s,%s) RETURNING *""", (ref, code, kind, fill, duration, actor),
    ).fetchone()


def check_collecting(row):
    if row["phase"] != "collecting":
        raise DomainError(409, "The soak is sealed; original water readings are immutable")


def seal(conn, ref):
    return conn.execute(
        "UPDATE ring_soaks SET phase='sealed' WHERE test_ref=%s RETURNING *", (ref,),
    ).fetchone()
