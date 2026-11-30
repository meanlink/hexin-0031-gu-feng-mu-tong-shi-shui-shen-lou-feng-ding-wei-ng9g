"""Gauge-direction (forward/reversed) localization, repair and retest rules."""
from decimal import Decimal

from core.db import transaction

from tests.conftest import drain_jobs
from tests.helpers import (
    add_drops,
    open_soak,
    orientation_map,
    readings_with_wet_peak,
    seal_and_localize,
    seed_barrel,
)
from domain.barrels import mirror_angle


def localize(client, headers, ref):
    client.post(f"/soaks/{ref}/localization", headers=headers)
    return drain_jobs()[0]["result"]


def confirm(client, headers, ref, direction):
    response = client.post(
        f"/soaks/{ref}/gauge-direction", headers=headers, json={"direction": direction}
    )
    assert response.status_code == 202, response.text
    return drain_jobs()[0]


def test_raw_readings_are_localized_in_both_orientations(client, accounts, login):
    headers = login("operator", accounts["operator"])
    # Wet peak recorded around 90 deg on the raw gauge. If the gauge is reversed
    # the true barrel seam is its mirror image around 270 deg.
    with transaction() as conn:
        seed_barrel(conn)
        open_soak(conn, "RING-D1-01")
        add_drops(conn, "RING-D1-01", readings_with_wet_peak(90))

    summary = seal_and_localize(client, headers, "RING-D1-01")
    orientations = orientation_map(summary)
    assert orientations["forward"]["seam_tag"] == "K-03"       # 90 deg
    assert orientations["reversed"]["seam_tag"] == "K-07"      # mirror -> 270 deg
    assert orientations["forward"]["outcome"] == "located"
    assert orientations["reversed"]["outcome"] == "located"
    # The two interpretations must point at different seams here.
    assert orientations["forward"]["seam_tag"] != orientations["reversed"]["seam_tag"]


def test_no_canonical_localization_before_confirmation(client, accounts, login):
    headers = login("operator", accounts["operator"])
    with transaction() as conn:
        seed_barrel(conn)
        open_soak(conn, "RING-D2-01")
        add_drops(conn, "RING-D2-01", readings_with_wet_peak(90))

    seal_and_localize(client, headers, "RING-D2-01")
    detail = client.get("/soaks/RING-D2-01/localization", headers=headers).json()
    assert detail["confirmed_direction"] is None
    assert detail["canonical"] is None


def test_repair_rejected_before_confirmation_when_orientations_diverge(client, accounts, login):
    headers = login("operator", accounts["operator"])
    with transaction() as conn:
        seed_barrel(conn)
        open_soak(conn, "RING-D3-01")
        add_drops(conn, "RING-D3-01", readings_with_wet_peak(90))

    summary = seal_and_localize(client, headers, "RING-D3-01")
    forward_tag = orientation_map(summary)["forward"]["seam_tag"]
    response = client.post("/repairs", headers=headers, json={
        "ticket": "REP-D3-01", "baseline_ref": "RING-D3-01", "seam_tag": forward_tag,
    })
    assert response.status_code == 409


def test_confirmation_materializes_canonical_localization_and_allows_ticket(client, accounts, login):
    headers = login("operator", accounts["operator"])
    with transaction() as conn:
        seed_barrel(conn)
        open_soak(conn, "RING-D4-01")
        add_drops(conn, "RING-D4-01", readings_with_wet_peak(90))

    summary = seal_and_localize(client, headers, "RING-D4-01")
    expected_tag = orientation_map(summary)["reversed"]["seam_tag"]

    confirmed = confirm(client, headers, "RING-D4-01", "reversed")["result"]
    assert confirmed["confirmed_direction"] == "reversed"
    assert confirmed["confirmed_by"] == "operator"
    assert confirmed["canonical"]["seam_tag"] == expected_tag

    detail = client.get("/soaks/RING-D4-01/localization", headers=headers).json()
    assert detail["canonical"]["seam_tag"] == expected_tag

    ticket = client.post("/repairs", headers=headers, json={
        "ticket": "REP-D4-01", "baseline_ref": "RING-D4-01", "seam_tag": expected_tag,
    })
    assert ticket.status_code == 201, ticket.text
    body = ticket.json()
    assert body["gauge_direction"] == "reversed"
    assert [b["orientation"] for b in body["localization_basis"]] == ["reversed"]


def test_ticket_seam_must_match_confirmed_orientation(client, accounts, login):
    headers = login("operator", accounts["operator"])
    with transaction() as conn:
        seed_barrel(conn)
        open_soak(conn, "RING-D5-01")
        add_drops(conn, "RING-D5-01", readings_with_wet_peak(90))

    summary = seal_and_localize(client, headers, "RING-D5-01")
    tags = orientation_map(summary)
    confirm(client, headers, "RING-D5-01", "reversed")
    response = client.post("/repairs", headers=headers, json={
        "ticket": "REP-D5-01", "baseline_ref": "RING-D5-01",
        "seam_tag": tags["forward"]["seam_tag"],
    })
    assert response.status_code == 409


def test_retrying_same_confirmation_is_idempotent_and_adds_no_version(client, accounts, login):
    headers = login("operator", accounts["operator"])
    with transaction() as conn:
        seed_barrel(conn)
        open_soak(conn, "RING-D6-01")
        add_drops(conn, "RING-D6-01", readings_with_wet_peak(180))

    seal_and_localize(client, headers, "RING-D6-01")
    first = confirm(client, headers, "RING-D6-01", "forward")["result"]
    second = confirm(client, headers, "RING-D6-01", "forward")["result"]
    assert first["orientations"] == second["orientations"]
    assert [o["version_no"] for o in second["orientations"]] == [1, 2]
    with transaction() as conn:
        count = conn.execute(
            "SELECT count(*) AS n FROM gauge_orientations WHERE test_ref='RING-D6-01'"
        ).fetchone()["n"]
        assert count == 2


def test_conflicting_confirmation_is_rejected_and_first_direction_stands(client, accounts, login):
    headers = login("operator", accounts["operator"])
    with transaction() as conn:
        seed_barrel(conn)
        open_soak(conn, "RING-D7-01")
        add_drops(conn, "RING-D7-01", readings_with_wet_peak(180))

    seal_and_localize(client, headers, "RING-D7-01")
    confirm(client, headers, "RING-D7-01", "forward")
    response = client.post(
        "/soaks/RING-D7-01/gauge-direction", headers=headers, json={"direction": "reversed"}
    )
    assert response.status_code == 202
    failed = drain_jobs()[0]
    assert failed["status"] == "failed"
    assert "already confirmed" in failed["error"]
    detail = client.get("/soaks/RING-D7-01/localization", headers=headers).json()
    assert detail["confirmed_direction"] == "forward"


def test_confirming_an_orientation_without_located_seam_is_rejected(client, accounts, login):
    headers = login("operator", accounts["operator"])
    with transaction() as conn:
        seed_barrel(conn)
        open_soak(conn, "RING-D8-01")
        # Two competing wet peaks 180 deg apart -> ambiguous under both
        # orientations (mirroring swaps but keeps both peaks).
        wet_first = [(358, 4.5), (0, 6.0), (2, 3.9)]
        wet_second = [(178, 4.5), (180, 6.0), (182, 3.9)]
        dry = [(45, 0.02), (90, 0.02), (135, 0.02), (225, 0.02), (270, 0.02), (315, 0.02)]
        add_drops(conn, "RING-D8-01", wet_first + wet_second + dry)

    seal_and_localize(client, headers, "RING-D8-01")
    response = client.post(
        "/soaks/RING-D8-01/gauge-direction", headers=headers, json={"direction": "forward"}
    )
    assert response.status_code == 202
    drain_jobs()
    detail = client.get("/soaks/RING-D8-01/localization", headers=headers).json()
    assert detail["confirmed_direction"] is None


def test_convergent_orientations_allow_ticket_without_confirmation(client, accounts, login):
    headers = login("operator", accounts["operator"])
    with transaction() as conn:
        # Place seams so the 0 deg reading and its mirror both land on seam K-01
        # (mirror of 0 is 0 itself, i.e. the datum seam).
        seed_barrel(conn)
        open_soak(conn, "RING-D9-01")
        add_drops(conn, "RING-D9-01", readings_with_wet_peak(0))

    summary = seal_and_localize(client, headers, "RING-D9-01")
    tags = orientation_map(summary)
    assert tags["forward"]["seam_tag"] == tags["reversed"]["seam_tag"] == "K-01"

    ticket = client.post("/repairs", headers=headers, json={
        "ticket": "REP-D9-01", "baseline_ref": "RING-D9-01", "seam_tag": "K-01",
    })
    assert ticket.status_code == 201, ticket.text
    body = ticket.json()
    assert body["gauge_direction"] is None
    assert sorted(b["orientation"] for b in body["localization_basis"]) == ["forward", "reversed"]


def test_retest_uses_mirrored_angles_for_reversed_confirmation(client, accounts, login):
    headers = login("operator", accounts["operator"])
    with transaction() as conn:
        seed_barrel(conn)
        open_soak(conn, "RING-D10-01")
        baseline = readings_with_wet_peak(90)
        add_drops(conn, "RING-D10-01", baseline)

    summary = seal_and_localize(client, headers, "RING-D10-01")
    seam_tag = orientation_map(summary)["reversed"]["seam_tag"]
    confirm(client, headers, "RING-D10-01", "reversed")
    assert client.post("/repairs", headers=headers, json={
        "ticket": "REP-D10-01", "baseline_ref": "RING-D10-01", "seam_tag": seam_tag,
    }).status_code == 201
    client.post("/repairs/REP-D10-01/work", headers=headers, json={
        "technique": "dress-seam", "note": "redress the mirrored seam area",
    })
    started = client.post("/repairs/REP-D10-01/retests", headers=headers, json={
        "test_ref": "RING-D10-R1",
    }).json()
    assert started["retest_orientations"] == ["reversed"]

    # The retest must reproduce mirrored barrel angles, not the raw gauge angles.
    required = set(started["required_angles"])
    expected = {mirror_angle(a) for a, _ in baseline}
    assert required == expected

    # A raw (un-mirrored) angle that is not part of the mirrored set is rejected.
    raw_angles = {Decimal(str(a)) for a, _ in baseline}
    foreign = next(iter(raw_angles - required))
    rejected = client.post("/soaks/RING-D10-R1/drops", headers=headers, json={
        "angle_deg": str(foreign), "recovered_ml": "0.04",
    })
    assert rejected.status_code == 409

    for angle in sorted(required):
        ok = client.post("/soaks/RING-D10-R1/drops", headers=headers, json={
            "angle_deg": str(angle), "recovered_ml": "0.04",
        })
        assert ok.status_code == 201, ok.text
    sealed = client.post("/soaks/RING-D10-R1/seal", headers=headers)
    assert sealed.status_code == 200, sealed.text


def test_retest_seal_rejects_missing_or_extra_points(client, accounts, login):
    headers = login("operator", accounts["operator"])
    with transaction() as conn:
        seed_barrel(conn)
        open_soak(conn, "RING-D11-01")
        add_drops(conn, "RING-D11-01", readings_with_wet_peak(0))

    summary = seal_and_localize(client, headers, "RING-D11-01")
    seam_tag = orientation_map(summary)["forward"]["seam_tag"]
    confirm(client, headers, "RING-D11-01", "forward")
    assert client.post("/repairs", headers=headers, json={
        "ticket": "REP-D11-01", "baseline_ref": "RING-D11-01", "seam_tag": seam_tag,
    }).status_code == 201
    client.post("/repairs/REP-D11-01/work", headers=headers, json={
        "technique": "seat-hoop", "note": "reseat hoop along the datum seam",
    })
    started = client.post("/repairs/REP-D11-01/retests", headers=headers, json={
        "test_ref": "RING-D11-R1",
    }).json()
    angles = started["required_angles"][:-1]  # omit the last required point
    for angle in angles:
        client.post("/soaks/RING-D11-R1/drops", headers=headers, json={
            "angle_deg": str(angle), "recovered_ml": "0.04",
        })
    response = client.post("/soaks/RING-D11-R1/seal", headers=headers)
    assert response.status_code == 409


def test_ticket_query_exposes_basis_and_retest_points(client, accounts, login):
    headers = login("operator", accounts["operator"])
    with transaction() as conn:
        seed_barrel(conn)
        open_soak(conn, "RING-D12-01")
        add_drops(conn, "RING-D12-01", readings_with_wet_peak(0))

    summary = seal_and_localize(client, headers, "RING-D12-01")
    seam_tag = orientation_map(summary)["forward"]["seam_tag"]
    confirm(client, headers, "RING-D12-01", "forward")
    assert client.post("/repairs", headers=headers, json={
        "ticket": "REP-D12-01", "baseline_ref": "RING-D12-01", "seam_tag": seam_tag,
    }).status_code == 201
    client.post("/repairs/REP-D12-01/work", headers=headers, json={
        "technique": "replace-rush", "note": "replace rush behind the leaking seam",
    })
    started = client.post("/repairs/REP-D12-01/retests", headers=headers, json={
        "test_ref": "RING-D12-R1",
    }).json()
    for angle in started["required_angles"]:
        client.post("/soaks/RING-D12-R1/drops", headers=headers, json={
            "angle_deg": str(angle), "recovered_ml": "0.04",
        })
    client.post("/soaks/RING-D12-R1/seal", headers=headers)

    viewer = login("viewer", accounts["viewer"])
    detail = client.get("/repairs/REP-D12-01", headers=viewer).json()
    assert detail["localization_basis"][0]["orientation"] == "forward"
    assert detail["localization_basis"][0]["seam_tag"] == seam_tag
    attempt = detail["attempts"][0]
    assert len(attempt["retest_points"]) == len(started["required_angles"])
    assert attempt["outcome"] == "watertight"


def test_rerunning_localization_does_not_add_versions(client, accounts, login):
    headers = login("operator", accounts["operator"])
    with transaction() as conn:
        seed_barrel(conn)
        open_soak(conn, "RING-D13-01")
        add_drops(conn, "RING-D13-01", readings_with_wet_peak(270))

    seal_and_localize(client, headers, "RING-D13-01")
    localize(client, headers, "RING-D13-01")
    detail = client.get("/soaks/RING-D13-01/localization", headers=headers).json()
    assert [o["version_no"] for o in detail["orientations"]] == [1, 2]


def test_viewer_cannot_confirm_direction(client, accounts, login):
    headers = login("viewer", accounts["viewer"])
    response = client.post("/soaks/RING-X/gauge-direction", headers=headers,
                           json={"direction": "forward"})
    assert response.status_code == 403


def test_confirmation_calculates_orientations_on_demand(client, accounts, login):
    """Confirming before any localization job still produces both versions."""
    headers = login("operator", accounts["operator"])
    with transaction() as conn:
        seed_barrel(conn)
        open_soak(conn, "RING-D14-01")
        add_drops(conn, "RING-D14-01", readings_with_wet_peak(135))
    assert client.post("/soaks/RING-D14-01/seal", headers=headers).status_code == 200

    # No /localization call has happened; the confirmation must calculate first.
    result = confirm(client, headers, "RING-D14-01", "forward")["result"]
    assert [o["orientation"] for o in result["orientations"]] == ["forward", "reversed"]
    assert result["confirmed_direction"] == "forward"
    assert result["canonical"] is not None


def test_concurrent_confirmations_accept_only_one_direction(client, accounts, login):
    """Two directions confirmed in one batch: first wins, second fails."""
    headers = login("operator", accounts["operator"])
    with transaction() as conn:
        seed_barrel(conn)
        open_soak(conn, "RING-D15-01")
        add_drops(conn, "RING-D15-01", readings_with_wet_peak(45))
    seal_and_localize(client, headers, "RING-D15-01")

    first = client.post("/soaks/RING-D15-01/gauge-direction", headers=headers,
                        json={"direction": "forward"})
    second = client.post("/soaks/RING-D15-01/gauge-direction", headers=headers,
                         json={"direction": "reversed"})
    assert first.status_code == second.status_code == 202
    outcomes = drain_jobs()
    statuses = sorted(job["status"] for job in outcomes)
    assert statuses == ["failed", "succeeded"]
    detail = client.get("/soaks/RING-D15-01/localization", headers=headers).json()
    assert detail["confirmed_direction"] == "forward"
