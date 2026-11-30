from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from core.errors import DomainError


class BarrelRegistration(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    code: str = Field(pattern=r"^[A-Z][A-Z0-9-]{2,23}$")
    bench: str = Field(min_length=2, max_length=50)
    timber: Literal["oak", "cedar", "chestnut"]
    capacity_l: Decimal = Field(ge=10, le=600, decimal_places=2)


class SeamMark(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    tag: str = Field(pattern=r"^[A-Z][A-Z0-9-]{1,19}$")
    angle_deg: Decimal = Field(ge=0, lt=360, decimal_places=2)


def barrel(conn, code, *, lock=False):
    query = "SELECT * FROM workshop_barrels WHERE code=%s"
    result = conn.execute(query + (" FOR UPDATE" if lock else ""), (code,)).fetchone()
    if result is None:
        raise DomainError(404, "Workshop barrel not found")
    return result


def register(conn, form):
    return conn.execute(
        """INSERT INTO workshop_barrels (code,bench,timber,capacity_l)
           VALUES (%(code)s,%(bench)s,%(timber)s,%(capacity_l)s) RETURNING *""", form.model_dump(),
    ).fetchone()


def seams(conn, code):
    return conn.execute(
        "SELECT * FROM barrel_seams WHERE barrel_code=%s ORDER BY angle_deg", (code,),
    ).fetchall()


def angular_distance(left, right):
    delta = abs(left - right)
    return min(delta, 360 - delta)


def mirror_angle(angle):
    """Barrel angle of a raw reading when the gauge is mounted reversed.

    The zero mark remains on the barrel datum, so the scale flips across it:
    a reversed reading a corresponds to (360 - a) mod 360 on the barrel.
    """
    return (Decimal(360) - Decimal(angle)) % Decimal(360)


def add_mark(conn, code, form):
    barrel(conn, code, lock=True)
    if conn.execute("SELECT 1 FROM ring_soaks WHERE barrel_code=%s LIMIT 1", (code,)).fetchone():
        raise DomainError(409, "The datum ring is frozen after the first barrel soak")
    entries = seams(conn, code)
    if len(entries) >= 48:
        raise DomainError(409, "A datum ring accepts at most 48 seam marks")
    if any(angular_distance(form.angle_deg, entry["angle_deg"]) < 5 for entry in entries):
        raise DomainError(409, "Adjacent seam marks must be at least five degrees apart")
    return conn.execute(
        "INSERT INTO barrel_seams (barrel_code,tag,angle_deg) VALUES (%s,%s,%s) RETURNING *",
        (code, form.tag, form.angle_deg),
    ).fetchone()
