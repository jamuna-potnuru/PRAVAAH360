"""PRAVAAH 360 FastAPI application entrypoint."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import router as api_v1_router
from app.core.config import get_settings
from app.db.models import FleetAllocationBatch
from app.db.seed import seed_milestone1
from app.db.session import SessionLocal, init_db
from app.services.allocation import run_initial_allocation
from app.services.forecasting import run_hourly_forecast


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize DB, seed data, and run Engine 1 & 2 baseline on startup."""
    init_db()
    with SessionLocal() as db:
        seed_milestone1(db)
        if db.query(FleetAllocationBatch).count() == 0:
            run_hourly_forecast(db)
            run_initial_allocation(db, total_available_buses=54, reserve_pct=15.0, planning_hour=6, apply_to_live_fleet=True)
    yield


def create_app() -> FastAPI:
    """Build and configure the FastAPI application."""
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="Intelligent Pilgrim Transportation Management System for Godavari Pushkaralu 2027",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_origin_regex=settings.cors_origin_regex,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/health", tags=["Health"])
    def health_check():
        return {
            "status": "ok",
            "version": settings.app_version,
        }

    app.include_router(api_v1_router)
    return app


app = create_app()
