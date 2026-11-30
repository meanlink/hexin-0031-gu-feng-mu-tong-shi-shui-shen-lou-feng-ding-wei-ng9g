from decimal import Decimal

from pydantic import BaseModel, Field

from core.errors import DomainError
from domain.soaks import check_collecting, soak


class DropPoint(BaseModel):
    angle_deg: Decimal = Field(ge=0, lt=360, decimal_places=2)
    recovered_ml: Decimal = Field(ge=0, le=300, decimal_places=2)


def points(conn, ref):
    return conn.execute(
        "SELECT * FROM soak_drops WHERE test_ref=%s ORDER BY angle_deg", (ref,),
    ).fetchall()


def record(conn, ref, form, actor):
    item = soak(conn, ref, lock=True)
    check_collecting(item)
    if item["kind"] == "retest":
        permitted = conn.execute(
            """SELECT 1
               FROM seam_retests r
               JOIN seam_repairs t USING (ticket)
               JOIN seam_repair_basis b ON b.ticket=t.ticket
               JOIN soak_drops d ON d.test_ref=t.baseline_ref
               WHERE r.test_ref=%s
                 AND (
                      (b.orientation='forward' AND %s = d.angle_deg)
                   OR (b.orientation='reversed' AND %s = (360 - d.angle_deg) %% 360)
                 )
               LIMIT 1""",
            (ref, form.angle_deg, form.angle_deg),
        ).fetchone()
        if not permitted:
            raise DomainError(
                409,
                "Retest points must reproduce the barrel angles captured by every "
                "orientation on the repair ticket",
            )
    elif len(points(conn, ref)) >= 36:
        raise DomainError(409, "A soak supports at most 36 water readings")
    return conn.execute(
        """INSERT INTO soak_drops (test_ref,angle_deg,recovered_ml,operator)
           VALUES (%s,%s,%s,%s) RETURNING *""", (ref, form.angle_deg, form.recovered_ml, actor),
    ).fetchone()


def verify_coverage(recorded):
    quadrants = {int(row["angle_deg"]) // 90 for row in recorded}
    if len(recorded) < 8 or len(quadrants) != 4:
        raise DomainError(409, "Seal requires at least eight original angles across all four quadrants")
