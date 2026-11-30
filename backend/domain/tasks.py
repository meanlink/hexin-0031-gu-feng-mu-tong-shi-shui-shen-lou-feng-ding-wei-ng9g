from fastapi.encoders import jsonable_encoder

from core.errors import DomainError
from domain.localization import calculate


def run(conn, kind, payload):
    if kind != "localize_barrel_seam":
        raise DomainError(400, "Worker action is unavailable")
    return jsonable_encoder(calculate(conn, payload["test_ref"]))
