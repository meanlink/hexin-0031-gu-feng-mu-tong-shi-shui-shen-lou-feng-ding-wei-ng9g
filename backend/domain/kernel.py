"""Volume-weighted circular density using a wrapped Gaussian kernel."""
from dataclasses import dataclass
from math import exp, pi, sqrt

from domain.barrels import angular_distance

BANDWIDTH_DEG = 7
WET_ML = 0.50
MIN_SEAM_MARGIN = 1.35
SUPPORT_RADIUS_DEG = 11


@dataclass(frozen=True)
class SeamScore:
    tag: str
    angle: float
    probability: float
    support: int


@dataclass(frozen=True)
class Localization:
    outcome: str
    seam_tag: str | None
    peak_deg: int | None
    wet_count: int
    scores: list[SeamScore]


def estimate(marks, observations):
    wet = [(float(row["angle_deg"]), float(row["recovered_ml"])) for row in observations
           if row["recovered_ml"] >= WET_ML]
    total = sum(weight for _, weight in wet)

    def density(query):
        if total == 0:
            return 0.0
        s = sum(
            weight * sum(exp(-0.5 * ((query - angle + shift) / BANDWIDTH_DEG) ** 2)
                         for shift in (-360, 0, 360))
            for angle, weight in wet
        )
        return s / (total * BANDWIDTH_DEG * sqrt(2 * pi))

    scores = []
    for mark in marks:
        angle = float(mark["angle_deg"])
        support = sum(angular_distance(angle, sample) <= SUPPORT_RADIUS_DEG for sample, _ in wet)
        scores.append(SeamScore(mark["tag"], angle, density(angle), support))
    scores.sort(key=lambda candidate: (-candidate.probability, candidate.angle))
    if len(wet) < 3:
        return Localization("insufficient-wet", None, None, len(wet), scores)
    peak = max(range(360), key=density)
    best, other = scores[:2]
    enough_support = best.support >= 3 and angular_distance(float(peak), best.angle) <= SUPPORT_RADIUS_DEG
    distinct_peak = best.probability > MIN_SEAM_MARGIN * other.probability
    if not enough_support or not distinct_peak:
        return Localization("ambiguous", None, peak, len(wet), scores)
    return Localization("located", best.tag, peak, len(wet), scores)
