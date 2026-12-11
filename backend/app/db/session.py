"""Database engine, session factory, and PostGIS/SQLite compatibility utilities."""

from collections.abc import Generator

from geoalchemy2 import Geometry
from sqlalchemy import Text, create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.types import TypeDecorator

from app.core.config import get_settings


class SpatialPoint(TypeDecorator):
    """Stores PostGIS POINT(4326) on PostgreSQL and WKT text on SQLite."""

    impl = Text
    cache_ok = True

    def load_dialect_impl(self, dialect):
        if dialect.name == "postgresql":
            return dialect.type_descriptor(Geometry(geometry_type="POINT", srid=4326, spatial_index=False))
        return dialect.type_descriptor(Text())


class SpatialLineString(TypeDecorator):
    """Stores PostGIS LINESTRING(4326) on PostgreSQL and WKT text on SQLite."""

    impl = Text
    cache_ok = True

    def load_dialect_impl(self, dialect):
        if dialect.name == "postgresql":
            return dialect.type_descriptor(Geometry(geometry_type="LINESTRING", srid=4326, spatial_index=False))
        return dialect.type_descriptor(Text())


class Base(DeclarativeBase):
    """SQLAlchemy declarative base class."""


def build_engine(database_url: str | None = None):
    """Create SQLAlchemy engine with dialect-appropriate connection settings."""
    url = database_url or get_settings().database_url
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    eng = create_engine(url, connect_args=connect_args, future=True)

    if url.startswith("sqlite"):
        @event.listens_for(eng, "connect")
        def _enable_sqlite_fk(dbapi_conn, _conn_record):
            cursor = dbapi_conn.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return eng


engine = build_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def init_db(target_engine=None) -> None:
    """Create tables and enable PostGIS + spatial indexes when connected to PostgreSQL."""
    eng = target_engine or engine
    if eng.dialect.name == "postgresql":
        with eng.begin() as conn:
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS postgis"))
    Base.metadata.create_all(bind=eng)
    if eng.dialect.name == "postgresql":
        spatial_indexes = [
            "CREATE INDEX IF NOT EXISTS ix_locations_geom_gist ON locations USING GIST (geom)",
            "CREATE INDEX IF NOT EXISTS ix_temp_terminals_entry_gist ON temporary_terminals USING GIST (entry_gate_geom)",
            "CREATE INDEX IF NOT EXISTS ix_routes_geom_gist ON routes USING GIST (route_geom)",
            "CREATE INDEX IF NOT EXISTS ix_alt_routes_geom_gist ON alternative_routes USING GIST (alt_geom)",
            "CREATE INDEX IF NOT EXISTS ix_road_restrictions_geom_gist ON road_restrictions USING GIST (segment_geom)",
            "CREATE INDEX IF NOT EXISTS ix_gps_telemetry_geom_gist ON gps_telemetry USING GIST (geom)",
        ]
        with eng.begin() as conn:
            for stmt in spatial_indexes:
                conn.execute(text(stmt))


def get_db() -> Generator[Session, None, None]:
    """Yield a request-scoped database session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
