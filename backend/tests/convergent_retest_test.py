"""Retest angle coverage when a ticket carries both orientation evidence."""
from core.db import transaction

from tests.helpers import add_drops, open_soak, orientation_map, seal_and_localize, seed_barrel
from domain.barrels import mirror_angle


def test_convergent_ticket_retest_covers_forward_and_mirrored_angles(client, accounts, login):
    headers = login("operator", accounts["operator"])
    # Peak on the datum seam: both orientations converge on K-01, no confirmation.
    readings = [
        (358, 4.5), (0, 6.0), (2, 3.9),
        (45, 0.02), (90, 0.02), (135, 0.02), (180, 0.02),
        (225, 0.02), (270, 0.02), (315, 0.02),
    ]
    with transaction() as conn:
        seed_barrel(conn)
        open_soak(conn, "RING-C1-01")
        add_drops(conn, "RING-C1-01", readings)

    summary = seal_and_localize(client, headers, "RING-C1-01")
    assert orientation_map(summary)["forward"]["seam_tag"] == "K-01"
    assert orientation_map(summary)["reversed"]["seam_tag"] == "K-01"

    # No gauge-direction confirmation; ticket opens on convergent dual evidence.
    ticket = client.post("/repairs", headers=headers, json={
        "ticket": "REP-C1-01", "baseline_ref": "RING-C1-01", "seam_tag": "K-01",
    })
    assert ticket.status_code == 201
    assert ticket.json()["gauge_direction"] is None
    assert sorted(b["orientation"] for b in ticket.json()["localization_basis"]) == [
        "forward", "reversed",
    ]

    assert client.post("/repairs/REP-C1-01/work", headers=headers, json={
        "technique": "dress-seam", "note": "dress the datum seam from both gauge readings",
    }).status_code == 201
    started = client.post("/repairs/REP-C1-01/retests", headers=headers, json={
        "test_ref": "RING-C1-R1",
    }).json()
    assert sorted(started["retest_orientations"]) == ["forward", "reversed"]

    raw = {a for a, _ in readings}
    mirrored = {mirror_angle(a) for a, _ in readings}
    expected = raw | mirrored
    assert set(started["required_angles"]) == expected
    # The union has fewer points than 2x because the datum seam mirrors onto itself.
    assert len(started["required_angles"]) < 2 * len(readings)

    # A point outside the union is rejected.
    foreign = client.post("/soaks/RING-C1-R1/drops", headers=headers, json={
        "angle_deg": "10.00", "recovered_ml": "0.04",
    })
    assert foreign.status_code == 409

    for angle in started["required_angles"]:
        ok = client.post("/soaks/RING-C1-R1/drops", headers=headers, json={
            "angle_deg": str(angle), "recovered_ml": "0.04",
        })
        assert ok.status_code == 201, ok.text
    assert client.post("/soaks/RING-C1-R1/seal", headers=headers).status_code == 200

    detail = client.get("/repairs/REP-C1-01", headers=headers).json()
    assert len(detail["attempts"][0]["retest_points"]) == len(expected)
    # The dual-orientation basis remains visible on the signed-ready ticket.
    assert {b["orientation"] for b in detail["localization_basis"]} == {"forward", "reversed"}
