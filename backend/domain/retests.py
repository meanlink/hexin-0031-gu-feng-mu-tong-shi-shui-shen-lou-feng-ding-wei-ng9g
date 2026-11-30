from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from core.errors import DomainError
from domain.drops import points
from domain.repairs import repair, transition
from domain.soaks import check_collecting, create, seal, soak

MAXIMUM_ML = Decimal("0.30")
TOTAL_ML = Decimal("1.20")


class RetestRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    test_ref: str = Field(pattern=r"^[A-Z][A-Z0-9-]{2,29}$")


def begin(conn, ticket, form, actor):
    current = repair(conn, ticket, lock=True)
    if current["phase"] != "ready_for_retest":
        raise DomainError(409, "Log work on the localized seam before starting its next retest")
    baseline = soak(conn, current["baseline_ref"])
    note = conn.execute(
        "SELECT id FROM seam_work WHERE ticket=%s ORDER BY turn_no DESC LIMIT 1", (ticket,),
    ).fetchone()
    trial = create(conn, form.test_ref, baseline["barrel_code"], "retest", baseline["fill_l"],
                   baseline["hold_minutes"], actor)
    conn.execute(
        "INSERT INTO seam_retests (test_ref,ticket,work_id) VALUES (%s,%s,%s)",
        (form.test_ref, ticket, note["id"]),
    )
    return {"soak": trial, "repair": transition(conn, ticket, "in_retest")}


def close_retest(conn, ref):
    schedule = conn.execute("SELECT * FROM seam_retests WHERE test_ref=%s", (ref,)).fetchone()
    current = repair(conn, schedule["ticket"], lock=True)
    item = soak(conn, ref, lock=True)
    check_collecting(item)
    original = [p["angle_deg"] for p in points(conn, current["baseline_ref"])]
    observed = points(conn, ref)
    if original != [p["angle_deg"] for p in observed]:
        raise DomainError(409, "Retest requires all original datum angles before sealing")
    drops = [p["recovered_ml"] for p in observed]
    maximum, total = max(drops), sum(drops)
    passed = maximum <= MAXIMUM_ML and total <= TOTAL_ML
    result = conn.execute(
        """UPDATE seam_retests SET outcome=%s,maximum_ml=%s,total_ml=%s
           WHERE test_ref=%s RETURNING *""", ("watertight" if passed else "still-leaks", maximum, total, ref),
    ).fetchone()
    return {"soak": seal(conn, ref), "result": result,
            "repair": transition(conn, current["ticket"], "ready_to_sign" if passed else "rework")}
