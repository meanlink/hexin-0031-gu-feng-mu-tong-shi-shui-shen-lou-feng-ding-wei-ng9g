from hashlib import sha256
import json

from core.errors import DomainError
from domain.barrels import mirror_angle, seams
from domain.drops import points
from domain.kernel import BANDWIDTH_DEG, estimate
from domain.soaks import soak

ORIENTATIONS = ("forward", "reversed")


def canonical(conn, ref, *, lock=False):
    query = "SELECT * FROM seam_localizations WHERE test_ref=%s"
    row = conn.execute(query + (" FOR UPDATE" if lock else ""), (ref,)).fetchone()
    if row is None:
        raise DomainError(404, "No confirmed localization for this ring soak")
    row["scores"] = conn.execute(
        """SELECT s.seam_tag,b.angle_deg,s.density,s.supporting_drops
           FROM seam_scores s JOIN barrel_seams b ON (s.barrel_code,s.seam_tag)=(b.barrel_code,b.tag)
           WHERE s.test_ref=%s ORDER BY s.density DESC,b.angle_deg""", (ref,),
    ).fetchall()
    return row


def orientation_rows(conn, ref):
    rows = conn.execute(
        "SELECT * FROM gauge_orientations WHERE test_ref=%s ORDER BY version_no", (ref,),
    ).fetchall()
    for row in rows:
        row["scores"] = conn.execute(
            """SELECT s.seam_tag,b.angle_deg,s.density,s.supporting_drops
               FROM gauge_orientation_scores s
               JOIN gauge_orientations o ON o.id=s.orientation_id
               JOIN barrel_seams b ON (s.barrel_code,s.seam_tag)=(b.barrel_code,b.tag)
               WHERE o.test_ref=%s AND s.orientation_id=o.id
               ORDER BY s.density DESC,b.angle_deg""", (ref,),
        ).fetchall()
    return rows


def direction_record(conn, ref):
    return conn.execute("SELECT * FROM gauge_directions WHERE test_ref=%s", (ref,)).fetchone()


def summary(conn, ref):
    soak(conn, ref)
    confirmed = direction_record(conn, ref)
    result = {
        "test_ref": ref,
        "confirmed_direction": confirmed["direction"] if confirmed else None,
        "confirmed_by": confirmed["confirmed_by"] if confirmed else None,
        "confirmed_at": confirmed["confirmed_at"] if confirmed else None,
        "canonical": None,
        "orientations": [],
    }
    rows = orientation_rows(conn, ref)
    if rows:
        result["orientations"] = rows
    try:
        result["canonical"] = canonical(conn, ref)
    except DomainError as exc:
        if exc.status != 404:
            raise
    return result


def _oriented_drops(measured, orientation):
    if orientation == "forward":
        return [(row["angle_deg"], row["recovered_ml"]) for row in measured]
    return [(mirror_angle(row["angle_deg"]), row["recovered_ml"]) for row in measured]


def _digest(surveyed, measured, orientation):
    datum = [(row["tag"], str(row["angle_deg"])) for row in surveyed]
    droplets = [(str(angle), str(volume)) for angle, volume in measured]
    payload = [orientation, datum, droplets, BANDWIDTH_DEG]
    return sha256(json.dumps(payload, separators=(",", ":")).encode()).hexdigest()


def calculate(conn, ref):
    """Locate the leak once per possible gauge mounting direction.

    Re-running never adds a new version: the same sealed raw readings always
    produce the same forward and reversed orientation rows.
    """
    trial = soak(conn, ref, lock=True)
    if trial["kind"] != "baseline" or trial["phase"] != "sealed":
        raise DomainError(409, "Localize a sealed baseline soak; rechecks follow the recorded seam")
    existing = conn.execute(
        "SELECT orientation FROM gauge_orientations WHERE test_ref=%s", (ref,),
    ).fetchall()
    if {row["orientation"] for row in existing} == set(ORIENTATIONS):
        return summary(conn, ref)

    measured = points(conn, ref)
    surveyed = seams(conn, trial["barrel_code"])
    code = trial["barrel_code"]
    next_version = conn.execute(
        "SELECT coalesce(max(version_no),0)+1 AS n FROM gauge_orientations WHERE test_ref=%s", (ref,),
    ).fetchone()["n"]
    for orientation in ORIENTATIONS:
        if any(row["orientation"] == orientation for row in existing):
            continue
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
            (ref, code, next_version, orientation, result.outcome, result.seam_tag,
             result.peak_deg, digest, len(measured), result.wet_count, BANDWIDTH_DEG),
        ).fetchone()
        next_version += 1
        with conn.cursor() as cursor:
            cursor.executemany(
                """INSERT INTO gauge_orientation_scores
                   (orientation_id,barrel_code,seam_tag,density,supporting_drops)
                   VALUES (%s,%s,%s,%s,%s)""",
                [(row["id"], code, item.tag, item.probability, item.support)
                 for item in result.scores],
            )
    return summary(conn, ref)


def _materialize_canonical(conn, ref, code, chosen):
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
    conn.execute("DELETE FROM seam_scores WHERE test_ref=%s", (ref,))
    with conn.cursor() as cursor:
        cursor.executemany(
            """INSERT INTO seam_scores (test_ref,barrel_code,seam_tag,density,supporting_drops)
               SELECT %s, barrel_code, seam_tag, density, supporting_drops
               FROM gauge_orientation_scores WHERE orientation_id=%s""",
            [(ref, chosen["id"])],
        )


def confirm_direction(conn, ref, direction, actor):
    """Freeze the gauge mounting direction; only one confirmation is accepted."""
    trial = soak(conn, ref, lock=True)
    if trial["kind"] != "baseline" or trial["phase"] != "sealed":
        raise DomainError(409, "Confirm the gauge direction of a sealed baseline soak")
    confirmed = direction_record(conn, ref)
    if confirmed is not None:
        # Retrying the same confirmation is idempotent and never versions again.
        if confirmed["direction"] != direction:
            raise DomainError(
                409,
                f"The gauge direction was already confirmed as {confirmed['direction']}; "
                "the old localization cannot be reopened",
            )
        return summary(conn, ref)

    if conn.execute(
        "SELECT 1 FROM gauge_orientations WHERE test_ref=%s LIMIT 1", (ref,),
    ).fetchone() is None:
        calculate(conn, ref)

    chosen = conn.execute(
        "SELECT * FROM gauge_orientations WHERE test_ref=%s AND orientation=%s FOR UPDATE",
        (ref, direction),
    ).fetchone()
    if chosen["outcome"] != "located":
        raise DomainError(
            409,
            f"The {direction} interpretation does not point at a single seam; "
            "no repair ticket can be issued from it",
        )
    _materialize_canonical(conn, ref, trial["barrel_code"], chosen)
    conn.execute(
        "INSERT INTO gauge_directions (test_ref,direction,confirmed_by) VALUES (%s,%s,%s)",
        (ref, direction, actor),
    )
    return summary(conn, ref)


def repair_evidence(conn, ref):
    """Return the orientation versions that may justify a repair ticket.

    After confirmation only the confirmed direction is admitted. Without a
    confirmation both orientations must have localized the same seam.
    """
    confirmed = direction_record(conn, ref)
    rows = orientation_rows(conn, ref)
    if confirmed is not None:
        chosen = next((row for row in rows if row["orientation"] == confirmed["direction"]), None)
        if chosen is None or chosen["outcome"] != "located":
            raise DomainError(409, "The confirmed gauge direction does not locate a seam")
        return [chosen]
    located = [row for row in rows if row["outcome"] == "located"]
    tags = {row["seam_tag"] for row in located}
    if len(rows) < 2 or len(located) != 2 or len(tags) != 1:
        raise DomainError(
            409,
            "Confirm the gauge direction, or require both orientations to point at the same seam",
        )
    return located
