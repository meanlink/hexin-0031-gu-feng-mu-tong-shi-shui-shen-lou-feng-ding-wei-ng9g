from hashlib import sha256
import json

from core.errors import DomainError
from domain.barrels import seams
from domain.drops import points
from domain.kernel import BANDWIDTH_DEG, estimate
from domain.soaks import soak


def latest(conn, ref):
    row = conn.execute("SELECT * FROM seam_localizations WHERE test_ref=%s", (ref,)).fetchone()
    if row is None:
        raise DomainError(404, "No localized seam result for this ring soak")
    row["scores"] = conn.execute(
        """SELECT s.seam_tag,b.angle_deg,s.density,s.supporting_drops
           FROM seam_scores s JOIN barrel_seams b ON (s.barrel_code,s.seam_tag)=(b.barrel_code,b.tag)
           WHERE s.test_ref=%s ORDER BY s.density DESC,b.angle_deg""", (ref,),
    ).fetchall()
    return row


def calculate(conn, ref):
    trial = soak(conn, ref, lock=True)
    if trial["kind"] != "baseline" or trial["phase"] != "sealed":
        raise DomainError(409, "Localize a sealed baseline soak; rechecks follow the recorded seam")
    if conn.execute("SELECT 1 FROM seam_localizations WHERE test_ref=%s", (ref,)).fetchone():
        return latest(conn, ref)
    measured = points(conn, ref)
    surveyed = seams(conn, trial["barrel_code"])
    result = estimate(surveyed, measured)
    datum = [(row["tag"], str(row["angle_deg"])) for row in surveyed]
    droplets = [(str(row["angle_deg"]), str(row["recovered_ml"])) for row in measured]
    digest = sha256(json.dumps([datum, droplets, BANDWIDTH_DEG], separators=(",", ":")).encode()).hexdigest()
    code = trial["barrel_code"]
    conn.execute(
        """INSERT INTO seam_localizations
           (test_ref,barrel_code,seam_tag,outcome,peak_deg,sample_digest,sample_count,wet_count,bandwidth_deg)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
        (ref, code, result.seam_tag, result.outcome, result.peak_deg, digest, len(measured),
         result.wet_count, BANDWIDTH_DEG),
    )
    with conn.cursor() as cursor:
        cursor.executemany(
            """INSERT INTO seam_scores (test_ref,barrel_code,seam_tag,density,supporting_drops)
               VALUES (%s,%s,%s,%s,%s)""",
            [(ref, code, item.tag, item.probability, item.support) for item in result.scores],
        )
    return latest(conn, ref)
