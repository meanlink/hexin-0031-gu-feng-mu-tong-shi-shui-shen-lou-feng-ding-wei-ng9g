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


def seal_and_localize(client, headers, ref):
    assert client.post(f"/soaks/{ref}/seal", headers=headers).status_code == 200
    assert client.post(f"/soaks/{ref}/localization", headers=headers).status_code == 202
    job = drain_jobs()[0]
    assert job["status"] == "succeeded", job
    summary = job["result"]
    assert [o["orientation"] for o in summary["orientations"]] == ["forward", "reversed"]
    assert summary["canonical"] is None
    return summary


def readings_with_wet_peak(peak_angle):
    """Wet points clustered near peak_angle; the rest stay below the 0.50 mL threshold."""
    peak = float(peak_angle)
    raw = [(round((peak + offset) % 360, 2), volume)
           for offset, volume in ((-2, 4.5), (0, 6.0), (2, 3.9))]
    unique = {}
    for angle, volume in raw:
        # Mirror-symmetric peaks (0 or 180 deg) collapse two offsets onto one angle.
        unique[angle] = max(unique.get(angle, 0), volume)
    readings = list(unique.items())
    wet_angles = set(unique)
    # Dry ring points chosen well away from the wet cluster and its mirror.
    for angle in (45, 90, 135, 180, 225, 270, 315):
        if all(abs(angle - wet) > 15 and abs(angle - ((360 - wet) % 360)) > 15
               for wet in wet_angles):
            readings.append((angle, 0.02))
    return readings


def orientation_map(summary):
    return {o["orientation"]: o for o in summary["orientations"]}
