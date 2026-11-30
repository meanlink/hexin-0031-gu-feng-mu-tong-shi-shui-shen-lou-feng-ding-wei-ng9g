from decimal import Decimal

from domain.kernel import BANDWIDTH_DEG, estimate
from domain.localization import ORIENTATIONS, _digest, _oriented_drops

BARREL = "OAK-Q17"
SINGLE = "RING-Q17-01"
DOUBLE = "RING-Q17-02"
REVERSED = "RING-Q17-03"


def seed(conn):
    with conn.cursor() as cursor:
        cursor.executemany(
            """INSERT INTO workshop_barrels (code,bench,timber,capacity_l)
               VALUES (%s,%s,%s,%s) ON CONFLICT (code) DO NOTHING""",
            [(BARREL, "East stave bench", "oak", 65),
             ("CEDAR-K08", "West hoop vise", "cedar", 40)],
        )
        cursor.executemany(
            """INSERT INTO barrel_seams (barrel_code,tag,angle_deg)
               VALUES (%s,%s,%s) ON CONFLICT (barrel_code,tag) DO NOTHING""",
            [(BARREL, f"K-{step+1:02d}", step * 45) for step in range(8)],
        )
        cursor.executemany(
            """INSERT INTO ring_soaks (test_ref,barrel_code,kind,fill_l,hold_minutes,opened_by)
               VALUES (%s,%s,'baseline',42,45,'bench-seed') ON CONFLICT (test_ref) DO NOTHING""",
            [(SINGLE, BARREL), (DOUBLE, BARREL), (REVERSED, BARREL)],
        )
        first_peak = [(Decimal("0.4"), Decimal("6.0")), (3, Decimal("3.9")), (358, Decimal("4.5"))]
        second_peak = [(178, Decimal("4.5")), (Decimal("180.4"), Decimal("6.0")), (183, Decimal("3.9"))]
        # A gauge mounted reversed: the wet cluster is recorded near 270 deg but
        # the real barrel seam is its mirror image near 90 deg (K-03).
        reversed_peak = [
            (268, Decimal("4.5")), (Decimal("270.4"), Decimal("6.0")), (273, Decimal("3.9")),
        ]
        dry_volume = Decimal("0.02")
        neutral = [(angle, dry_volume) for angle in (45, 90, 135, 225, 270, 315)]
        cursor.executemany(
            """INSERT INTO soak_drops (test_ref,angle_deg,recovered_ml,operator)
               VALUES (%s,%s,%s,'bench-seed') ON CONFLICT (test_ref,angle_deg) DO NOTHING""",
            [(SINGLE, angle, volume) for angle, volume in first_peak + neutral + [(180, dry_volume)]]
            + [(DOUBLE, angle, volume) for angle, volume in first_peak + second_peak + neutral]
            + [(REVERSED, angle, volume)
               for angle, volume in reversed_peak + neutral + [(180, dry_volume)]],
        )
        # Baselines are sealed before any localization can run.
        cursor.execute(
            "UPDATE ring_soaks SET phase='sealed' WHERE test_ref = ANY(%s)",
            ([SINGLE, DOUBLE, REVERSED],),
        )

    _seed_localizations(conn, BARREL, [SINGLE, DOUBLE, REVERSED])
    _seed_confirmed_repair(conn, BARREL, SINGLE)
    _seed_reversed_confirmation(conn, BARREL, REVERSED)


def _surveyed_and_measured(conn, code, ref):
    surveyed = conn.execute(
        "SELECT * FROM barrel_seams WHERE barrel_code=%s ORDER BY angle_deg", (code,),
    ).fetchall()
    measured = conn.execute(
        "SELECT * FROM soak_drops WHERE test_ref=%s ORDER BY angle_deg", (ref,),
    ).fetchall()
    return surveyed, measured


def _seed_localizations(conn, code, refs):
    """Materialize the forward/reversed orientation versions for sealed demos."""
    for ref in refs:
        if conn.execute("SELECT 1 FROM gauge_orientations WHERE test_ref=%s LIMIT 1", (ref,)).fetchone():
            continue
        surveyed, measured = _surveyed_and_measured(conn, code, ref)
        version = 1
        for orientation in ORIENTATIONS:
            oriented = _oriented_drops(measured, orientation)
            result = estimate(surveyed, [
                {"angle_deg": angle, "recovered_ml": volume} for angle, volume in oriented
            ])
            digest = _digest(surveyed, oriented, orientation)
            row = conn.execute(
                """INSERT INTO gauge_orientations
                   (test_ref,barrel_code,version_no,orientation,outcome,seam_tag,peak_deg,
                    sample_digest,sample_count,wet_count,bandwidth_deg)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
                (ref, code, version, orientation, result.outcome, result.seam_tag,
                 result.peak_deg, digest, len(measured), result.wet_count, BANDWIDTH_DEG),
            ).fetchone()
            version += 1
            with conn.cursor() as cursor:
                cursor.executemany(
                    """INSERT INTO gauge_orientation_scores
                       (orientation_id,barrel_code,seam_tag,density,supporting_drops)
                       VALUES (%s,%s,%s,%s,%s)""",
                    [(row["id"], code, item.tag, item.probability, item.support)
                     for item in result.scores],
                )


def _promote_canonical(conn, ref, code, orientation):
    chosen = conn.execute(
        "SELECT * FROM gauge_orientations WHERE test_ref=%s AND orientation=%s",
        (ref, orientation),
    ).fetchone()
    conn.execute(
        """INSERT INTO seam_localizations
           (test_ref,barrel_code,seam_tag,outcome,peak_deg,sample_digest,sample_count,
            wet_count,bandwidth_deg)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
           ON CONFLICT (test_ref) DO UPDATE SET
             barrel_code=EXCLUDED.barrel_code, seam_tag=EXCLUDED.seam_tag,
             outcome=EXCLUDED.outcome, peak_deg=EXCLUDED.peak_deg,
             sample_digest=EXCLUDED.sample_digest, sample_count=EXCLUDED.sample_count,
             wet_count=EXCLUDED.wet_count, bandwidth_deg=EXCLUDED.bandwidth_deg""",
        (ref, code, chosen["seam_tag"], chosen["outcome"], chosen["peak_deg"],
         chosen["sample_digest"], chosen["sample_count"], chosen["wet_count"],
         chosen["bandwidth_deg"]),
    )
    with conn.cursor() as cursor:
        cursor.executemany(
            """INSERT INTO seam_scores (test_ref,barrel_code,seam_tag,density,supporting_drops)
               SELECT %s, barrel_code, seam_tag, density, supporting_drops
               FROM gauge_orientation_scores WHERE orientation_id=%s""",
            [(ref, chosen["id"])],
        )
    return chosen


def _seed_confirmed_repair(conn, code, ref):
    """First demo soak: forward gauge confirmed, with a signed repair history."""
    if conn.execute("SELECT 1 FROM gauge_directions WHERE test_ref=%s", (ref,)).fetchone():
        return
    chosen = _promote_canonical(conn, ref, code, "forward")
    conn.execute(
        "INSERT INTO gauge_directions (test_ref,direction,confirmed_by) VALUES (%s,'forward','bench-seed')",
        (ref,),
    )
    if conn.execute("SELECT 1 FROM seam_repairs WHERE ticket='REP-Q17-01'").fetchone():
        return
    conn.execute(
        """INSERT INTO seam_repairs
           (ticket,baseline_ref,barrel_code,seam_tag,gauge_direction,phase,opened_by,signed_by)
           VALUES ('REP-Q17-01',%s,%s,%s,'forward','signed','bench-seed','bench-seed')""",
        (ref, code, chosen["seam_tag"]),
    )
    conn.execute(
        """INSERT INTO seam_repair_basis (ticket,test_ref,barrel_code,orientation,seam_tag)
           VALUES ('REP-Q17-01',%s,%s,'forward',%s)""",
        (ref, code, chosen["seam_tag"]),
    )
    work = conn.execute(
        """INSERT INTO seam_work (ticket,turn_no,technique,note,operator)
           VALUES ('REP-Q17-01',1,'seat-hoop','reseat hoop and dress the datum seam','bench-seed')
           RETURNING id""",
    ).fetchone()
    # The watertight retest reproduces the forward (raw) barrel angles.
    retest_ref = "RING-Q17-R1"
    measured = conn.execute("SELECT * FROM soak_drops WHERE test_ref=%s", (ref,)).fetchall()
    conn.execute(
        "INSERT INTO ring_soaks (test_ref,barrel_code,kind,fill_l,hold_minutes,phase,opened_by) "
        "VALUES (%s,%s,'retest',42,45,'sealed','bench-seed') ON CONFLICT (test_ref) DO NOTHING",
        (retest_ref, code),
    )
    with conn.cursor() as cursor:
        cursor.executemany(
            """INSERT INTO soak_drops (test_ref,angle_deg,recovered_ml,operator)
               VALUES (%s,%s,0.04,'bench-seed')
               ON CONFLICT (test_ref,angle_deg) DO NOTHING""",
            [(retest_ref, row["angle_deg"]) for row in measured],
        )
    total = Decimal("0.04") * len(measured)
    conn.execute(
        """INSERT INTO seam_retests (test_ref,ticket,work_id,outcome,maximum_ml,total_ml)
           VALUES (%s,'REP-Q17-01',%s,'watertight',0.04,%s)
           ON CONFLICT (test_ref) DO NOTHING""",
        (retest_ref, work["id"], total),
    )


def _seed_reversed_confirmation(conn, code, ref):
    """Third demo soak: the reversed interpretation is confirmed, no ticket yet."""
    if conn.execute("SELECT 1 FROM gauge_directions WHERE test_ref=%s", (ref,)).fetchone():
        return
    _promote_canonical(conn, ref, code, "reversed")
    conn.execute(
        "INSERT INTO gauge_directions (test_ref,direction,confirmed_by) VALUES (%s,'reversed','bench-seed')",
        (ref,),
    )
