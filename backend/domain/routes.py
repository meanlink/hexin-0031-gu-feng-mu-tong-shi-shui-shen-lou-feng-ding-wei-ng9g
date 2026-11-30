from fastapi import APIRouter

from domain import barrel_routes, diagnosis_routes, repair_routes, soak_routes

router = APIRouter()
for endpoints in (barrel_routes, soak_routes, diagnosis_routes, repair_routes):
    router.include_router(endpoints.router)
