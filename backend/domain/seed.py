from decimal import Decimal

BARREL = "OAK-Q17"
SINGLE = "RING-Q17-01"
DOUBLE = "RING-Q17-02"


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
            [(SINGLE, BARREL), (DOUBLE, BARREL)],
        )
        first_peak = [(Decimal("0.4"), Decimal("6.0")), (3, Decimal("3.9")), (358, Decimal("4.5"))]
        second_peak = [(178, Decimal("4.5")), (Decimal("180.4"), Decimal("6.0")), (183, Decimal("3.9"))]
        dry_volume = Decimal("0.02")
        neutral = [(angle, dry_volume) for angle in (45, 90, 135, 225, 270, 315)]
        cursor.executemany(
            """INSERT INTO soak_drops (test_ref,angle_deg,recovered_ml,operator)
               VALUES (%s,%s,%s,'bench-seed') ON CONFLICT (test_ref,angle_deg) DO NOTHING""",
            [(SINGLE, angle, volume) for angle, volume in first_peak + neutral + [(180, dry_volume)]]
            + [(DOUBLE, angle, volume) for angle, volume in first_peak + second_peak + neutral],
        )
