from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from core.errors import DomainError
from domain.localization import repair_evidence


class RepairRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    ticket: str = Field(pattern=r"^[A-Z][A-Z0-9-]{2,29}$")
    baseline_ref: str = Field(pattern=r"^[A-Z][A-Z0-9-]{2,29}$")
    seam_tag: str = Field(pattern=r"^[A-Z][A-Z0-9-]{1,19}$")


class WorkshopNote(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    technique: Literal["seat-hoop", "replace-rush", "dress-seam"]
    note: str = Field(min_length=8, max_length=240)


def repair(conn, ticket, *, lock=False):
    sql = "SELECT * FROM seam_repairs WHERE ticket=%s"
    row = conn.execute(sql + (" FOR UPDATE" if lock else ""), (ticket,)).fetchone()
    if row is None:
        raise DomainError(404, "Seam repair ticket not found")
    return row


def open_ticket(conn, form, actor):
    evidence = repair_evidence(conn, form.baseline_ref)
    tags = {row["seam_tag"] for row in evidence}
    if form.seam_tag not in tags:
        raise DomainError(409, "The repair seam must match the localized mark")
    direction = evidence[0]["orientation"] if len(evidence) == 1 else None
    code = evidence[0]["barrel_code"]
    ticket = conn.execute(
        """INSERT INTO seam_repairs (ticket,baseline_ref,barrel_code,seam_tag,gauge_direction,opened_by)
           VALUES (%s,%s,%s,%s,%s,%s) RETURNING *""",
        (form.ticket, form.baseline_ref, code, form.seam_tag, direction, actor),
    ).fetchone()
    with conn.cursor() as cursor:
        cursor.executemany(
            """INSERT INTO seam_repair_basis (ticket,test_ref,barrel_code,orientation,seam_tag)
               VALUES (%s,%s,%s,%s,%s)""",
            [(form.ticket, form.baseline_ref, code, row["orientation"], row["seam_tag"])
             for row in evidence],
        )
    ticket["localization_basis"] = basis(conn, form.ticket)
    return ticket


def basis(conn, ticket):
    return conn.execute(
        """SELECT b.test_ref,b.orientation,b.seam_tag,b.barrel_code,
                  o.outcome,o.peak_deg,o.sample_digest,o.version_no
           FROM seam_repair_basis b
           JOIN gauge_orientations o
             ON o.test_ref=b.test_ref AND o.orientation=b.orientation
           WHERE b.ticket=%s ORDER BY b.orientation""",
        (ticket,),
    ).fetchall()


def transition(conn, ticket, phase, signer=None):
    return conn.execute(
        "UPDATE seam_repairs SET phase=%s,signed_by=%s WHERE ticket=%s RETURNING *",
        (phase, signer, ticket),
    ).fetchone()


def work(conn, ticket, form, actor):
    row = repair(conn, ticket, lock=True)
    if row["phase"] not in ("open", "rework"):
        raise DomainError(409, "Record new work only for an open or leaked repair")
    turn = conn.execute(
        "SELECT coalesce(max(turn_no),0)+1 AS n FROM seam_work WHERE ticket=%s", (ticket,),
    ).fetchone()["n"]
    note = conn.execute(
        """INSERT INTO seam_work (ticket,turn_no,technique,note,operator)
           VALUES (%s,%s,%s,%s,%s) RETURNING *""", (ticket, turn, form.technique, form.note, actor),
    ).fetchone()
    return {**transition(conn, ticket, "ready_for_retest"), "work": note}


def sign(conn, ticket, actor):
    current = repair(conn, ticket, lock=True)
    if current["phase"] == "signed":
        return current
    if current["phase"] != "ready_to_sign":
        raise DomainError(409, "A watertight measured retest is required before sign-off")
    return transition(conn, ticket, "signed", actor)


def history(conn, ticket):
    row = repair(conn, ticket)
    row["localization_basis"] = basis(conn, ticket)
    attempts = conn.execute(
        """SELECT w.turn_no,w.technique,w.note,w.operator,r.test_ref,r.outcome,r.maximum_ml,r.total_ml
           FROM seam_work w LEFT JOIN seam_retests r ON r.work_id=w.id
           WHERE w.ticket=%s ORDER BY w.turn_no""", (ticket,),
    ).fetchall()
    for attempt in attempts:
        if attempt["test_ref"]:
            attempt["retest_points"] = conn.execute(
                "SELECT angle_deg,recovered_ml,operator FROM soak_drops WHERE test_ref=%s "
                "ORDER BY angle_deg",
                (attempt["test_ref"],),
            ).fetchall()
    row["attempts"] = attempts
    return row
