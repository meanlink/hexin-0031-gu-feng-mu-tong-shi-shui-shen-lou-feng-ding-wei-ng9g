"""End-to-end regression of the legacy happy path under the gauge-direction rules."""
from core.db import transaction

from tests.conftest import drain_jobs


def seed_barrel(conn, code="OAK-T1", seams=None):
    conn.execute(
        "INSERT INTO workshop_barrels (code,bench,timber,capacity_l) VALUES (%s,%s,'oak',65)",
        (code, "Test bench"),
    )
    marks = seams if seams is not None else [(f"K-{i+1:02d}", i * 45) for i in range(8)]
    with conn.cursor() as cursor:
        cursor.executemany(
            "INSERT INTO barrel_seams (barrel_code,tag,angle_deg) VALUES (%s,%s,%s)",
            [(code, tag, angle) for tag, angle in marks],
        )


def open_soak(conn, ref, code="OAK-T1", kind="baseline"):
    conn.execute(
        "INSERT INTO ring_soaks (test_ref,barrel_code,kind,fill_l,hold_minutes,opened_by) "
        "VALUES (%s,%s,%s,42,45,'tester')",
        (ref, code, kind),
    )


def add_drops(conn, ref, readings):
    with conn.cursor() as cursor:
        cursor.executemany(
            "INSERT INTO soak_drops (test_ref,angle_deg,recovered_ml,operator) VALUES (%s,%s,%s,'tester')",
            [(ref, angle, volume) for angle, volume in readings],
        )


BASELINE_READINGS = [
    (358, 4.5), (0.4, 6.0), (3, 3.9),
    (45, 0.02), (90, 0.02), (135, 0.02), (180, 0.02),
    (225, 0.02), (270, 0.02), (315, 0.02),
]


def test_full_baseline_confirm_repair_retest_flow(client, accounts, login):
    headers = login("operator", accounts["operator"])
    with transaction() as conn:
        seed_barrel(conn)
        open_soak(conn, "RING-T1-01")
        add_drops(conn, "RING-T1-01", BASELINE_READINGS)

    assert client.post("/soaks/RING-T1-01/seal", headers=headers).status_code == 200
    assert client.post("/soaks/RING-T1-01/localization", headers=headers).status_code == 202
    summary = drain_jobs()[0]["result"]
    assert {o["orientation"] for o in summary["orientations"]} == {"forward", "reversed"}

    # Confirm the forward mounting, then the canonical localization appears.
    assert client.post("/soaks/RING-T1-01/gauge-direction", headers=headers,
                       json={"direction": "forward"}).status_code == 202
    confirmed = drain_jobs()[0]["result"]
    seam_tag = confirmed["canonical"]["seam_tag"]
    assert confirmed["confirmed_direction"] == "forward"

    ticket = client.post("/repairs", headers=headers, json={
        "ticket": "REP-T1-01", "baseline_ref": "RING-T1-01", "seam_tag": seam_tag,
    })
    assert ticket.status_code == 201, ticket.text
    assert ticket.json()["gauge_direction"] == "forward"

    assert client.post("/repairs/REP-T1-01/work", headers=headers, json={
        "technique": "seat-hoop", "note": "reseat the hoop around the wet seam",
    }).status_code == 201
    started = client.post("/repairs/REP-T1-01/retests", headers=headers, json={
        "test_ref": "RING-T1-R1",
    })
    assert started.status_code == 201
    required = [str(a) for a in started.json()["required_angles"]]

    with transaction() as conn:
        add_drops(conn, "RING-T1-R1", [(angle, 0.04) for angle in required])
    assert client.post("/soaks/RING-T1-R1/seal", headers=headers).status_code == 200

    admin = login("admin", accounts["admin"])
    assert client.post("/repairs/REP-T1-01/sign", headers=admin).status_code == 200
    detail = client.get("/repairs/REP-T1-01", headers=headers).json()
    assert detail["phase"] == "signed"
    assert detail["localization_basis"][0]["orientation"] == "forward"
    assert len(detail["attempts"][0]["retest_points"]) == len(required)
