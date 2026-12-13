from fastapi import APIRouter

from app.api.v1 import annotations, auth, datasets, evaluation, ml, projects, reports

api_router = APIRouter(prefix="/api/v1")
for module in (auth, projects, datasets, ml, annotations, evaluation, reports):
    api_router.include_router(module.router)
