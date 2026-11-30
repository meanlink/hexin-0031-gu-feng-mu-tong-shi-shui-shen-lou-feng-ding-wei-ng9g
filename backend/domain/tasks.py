from fastapi.encoders import jsonable_encoder

from core.errors import DomainError
from domain.localization import calculate, confirm_direction


def run(conn, kind, payload):
    if kind == "localize_barrel_seam":
        return jsonable_encoder(calculate(conn, payload["test_ref"]))
    if kind == "confirm_gauge_direction":
        return jsonable_encoder(
            confirm_direction(conn, payload["test_ref"], payload["direction"], payload["actor"])
        )
    raise DomainError(400, "Worker action is unavailable")
