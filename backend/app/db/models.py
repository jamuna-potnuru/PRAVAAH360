"""SQLAlchemy ORM models for PRAVAAH 360 Milestone 1 (GIS, Terminals, Fleet, Auth, Routes)."""

from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base, SpatialLineString, SpatialPoint


def utcnow() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


def wkt_point(lat: float, lng: float) -> str:
    """Format latitude/longitude as SRID 4326 WKT POINT string."""
    return f"SRID=4326;POINT({lng} {lat})"


def wkt_linestring(coords: list[list[float]]) -> str:
    """Format [[lat, lng], ...] coordinates as SRID 4326 WKT LINESTRING."""
    pts = ", ".join(f"{lng} {lat}" for lat, lng in coords)
    return f"SRID=4326;LINESTRING({pts})"


class StaffUser(Base):
    """Authenticated control room, RTO, conductor, and driver accounts."""

    __tablename__ = "staff_users"

    user_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    employee_code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(100), nullable=False)
    role: Mapped[str] = mapped_column(
        String(20),
        CheckConstraint("role IN ('ADMIN', 'RTO', 'CONDUCTOR', 'DRIVER')"),
        nullable=False,
    )
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    assigned_bus_id: Mapped[int | None] = mapped_column(ForeignKey("buses.bus_id"), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class Location(Base):
    """Unified geospatial node supertype for ghats, stations, temp terminals, temples, and parking."""

    __tablename__ = "locations"

    location_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    name_en: Mapped[str] = mapped_column(String(120), nullable=False)
    name_te: Mapped[str] = mapped_column(String(160), nullable=False)
    location_type: Mapped[str] = mapped_column(
        String(30),
        CheckConstraint(
            "location_type IN ('GHAT','RAILWAY_STATION','BUS_STATION','TEMP_TERMINAL',"
            "'PARKING','TEMPLE','ACCOMMODATION','HOLDING_YARD','EMERGENCY_ACCESS')"
        ),
        nullable=False,
    )
    tier: Mapped[int] = mapped_column(Integer, CheckConstraint("tier IN (1, 2, 3)"), nullable=False)
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lng: Mapped[float] = mapped_column(Float, nullable=False)
    geom: Mapped[str] = mapped_column(SpatialPoint(), nullable=False)
    address: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    ghat: Mapped["Ghat | None"] = relationship(
        back_populates="location", foreign_keys="Ghat.ghat_id", uselist=False
    )
    temporary_terminal: Mapped["TemporaryTerminal | None"] = relationship(
        back_populates="location", foreign_keys="TemporaryTerminal.terminal_id", uselist=False
    )


class Ghat(Base):
    """Bathing ghat capacity and crowd status metadata."""

    __tablename__ = "ghats"

    ghat_id: Mapped[int] = mapped_column(ForeignKey("locations.location_id", ondelete="CASCADE"), primary_key=True)
    capacity_pax: Mapped[int] = mapped_column(Integer, CheckConstraint("capacity_pax > 0"), nullable=False)
    bathing_zone_count: Mapped[int] = mapped_column(Integer, default=4, nullable=False)
    crowd_status: Mapped[str] = mapped_column(
        String(10), CheckConstraint("crowd_status IN ('GREEN', 'YELLOW', 'RED')"), default="GREEN", nullable=False
    )
    emergency_access_point_id: Mapped[int | None] = mapped_column(ForeignKey("locations.location_id"), nullable=True)

    location: Mapped["Location"] = relationship(back_populates="ghat", foreign_keys=[ghat_id])


class RailwayStation(Base):
    """Railway trunk junction metadata for train-arrival demand sync."""

    __tablename__ = "railway_stations"

    station_id: Mapped[int] = mapped_column(ForeignKey("locations.location_id", ondelete="CASCADE"), primary_key=True)
    station_code: Mapped[str] = mapped_column(String(10), unique=True, nullable=False)
    platform_count: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    peak_train_frequency: Mapped[int] = mapped_column(Integer, default=12, nullable=False)


class BusStation(Base):
    """Permanent APSRTC bus stations."""

    __tablename__ = "bus_stations"

    bus_station_id: Mapped[int] = mapped_column(ForeignKey("locations.location_id", ondelete="CASCADE"), primary_key=True)
    is_permanent: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    total_bays: Mapped[int] = mapped_column(Integer, default=12, nullable=False)


class ParkingArea(Base):
    """Outer RTO private vehicle parking lots connected to shuttle bays."""

    __tablename__ = "parking_areas"

    parking_id: Mapped[int] = mapped_column(ForeignKey("locations.location_id", ondelete="CASCADE"), primary_key=True)
    vehicle_capacity: Mapped[int] = mapped_column(Integer, nullable=False)
    occupied_slots: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class TemporaryTerminal(Base):
    """RTO Temporary Bus Complex with bay capacity and holding-yard buffer."""

    __tablename__ = "temporary_terminals"

    terminal_id: Mapped[int] = mapped_column(ForeignKey("locations.location_id", ondelete="CASCADE"), primary_key=True)
    total_bays: Mapped[int] = mapped_column(Integer, CheckConstraint("total_bays > 0"), nullable=False)
    holding_yard_capacity: Mapped[int] = mapped_column(Integer, CheckConstraint("holding_yard_capacity >= 0"), nullable=False)
    current_holding_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    entry_gate_geom: Mapped[str | None] = mapped_column(SpatialPoint(), nullable=True)
    exit_gate_geom: Mapped[str | None] = mapped_column(SpatialPoint(), nullable=True)
    linked_parking_id: Mapped[int | None] = mapped_column(ForeignKey("parking_areas.parking_id"), nullable=True)

    location: Mapped["Location"] = relationship(back_populates="temporary_terminal", foreign_keys=[terminal_id])
    bays: Mapped[list["BoardingBay"]] = relationship(back_populates="terminal", cascade="all, delete-orphan")


class Temple(Base):
    """Post-bath temple shuttle destinations."""

    __tablename__ = "temples"

    temple_id: Mapped[int] = mapped_column(ForeignKey("locations.location_id", ondelete="CASCADE"), primary_key=True)
    opening_hours: Mapped[str] = mapped_column(String(60), default="04:00-22:00", nullable=False)
    is_post_bath_hub: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class AccommodationArea(Base):
    """Pilgrim tent cities, choultry clusters, and stay zones."""

    __tablename__ = "accommodation_areas"

    accommodation_id: Mapped[int] = mapped_column(ForeignKey("locations.location_id", ondelete="CASCADE"), primary_key=True)
    area_type: Mapped[str] = mapped_column(
        String(20), CheckConstraint("area_type IN ('CHOULTRY', 'TENT_CITY', 'HOTEL_ZONE')"), nullable=False
    )
    estimated_capacity: Mapped[int] = mapped_column(Integer, nullable=False)


class Route(Base):
    """3-Tier transit routes linking terminals, ghats, villages, and railway junctions."""

    __tablename__ = "routes"

    route_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    route_code: Mapped[str] = mapped_column(String(24), unique=True, nullable=False, index=True)
    route_name_en: Mapped[str] = mapped_column(String(160), nullable=False)
    route_name_te: Mapped[str] = mapped_column(String(200), nullable=False)
    tier: Mapped[int] = mapped_column(Integer, CheckConstraint("tier IN (1, 2, 3)"), nullable=False)
    origin_location_id: Mapped[int] = mapped_column(ForeignKey("locations.location_id"), nullable=False)
    destination_location_id: Mapped[int] = mapped_column(ForeignKey("locations.location_id"), nullable=False)
    distance_km: Mapped[float] = mapped_column(Float, CheckConstraint("distance_km > 0"), nullable=False)
    base_travel_min: Mapped[int] = mapped_column(Integer, CheckConstraint("base_travel_min > 0"), nullable=False)
    min_required_buses: Mapped[int] = mapped_column(Integer, CheckConstraint("min_required_buses >= 0"), default=1, nullable=False)
    max_headway_min: Mapped[int] = mapped_column(Integer, default=15, nullable=False)
    fill_and_go_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    route_geojson: Mapped[list] = mapped_column(JSON, nullable=False)
    route_geom: Mapped[str] = mapped_column(SpatialLineString(), nullable=False)

    alternative_routes: Mapped[list["AlternativeRoute"]] = relationship(
        back_populates="primary_route", cascade="all, delete-orphan"
    )


class BoardingBay(Base):
    """Individual boarding bay slots inside temporary bus complexes."""

    __tablename__ = "boarding_bays"
    __table_args__ = (UniqueConstraint("terminal_id", "bay_number", name="uq_terminal_bay_num"),)

    bay_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    terminal_id: Mapped[int] = mapped_column(ForeignKey("temporary_terminals.terminal_id", ondelete="CASCADE"), nullable=False)
    bay_number: Mapped[str] = mapped_column(String(12), nullable=False)
    assigned_route_id: Mapped[int | None] = mapped_column(ForeignKey("routes.route_id"), nullable=True)
    status: Mapped[str] = mapped_column(
        String(15), CheckConstraint("status IN ('FREE', 'BOARDING', 'BLOCKED')"), default="FREE", nullable=False
    )

    terminal: Mapped["TemporaryTerminal"] = relationship(back_populates="bays")


class RoadRestriction(Base):
    """Active road closures, one-way rules, or congestion zones."""

    __tablename__ = "road_restrictions"

    restriction_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    route_id: Mapped[int | None] = mapped_column(ForeignKey("routes.route_id"), nullable=True)
    restriction_type: Mapped[str] = mapped_column(
        String(25),
        CheckConstraint("restriction_type IN ('ONE_WAY','NO_ENTRY','HEAVY_CONGESTION','FLOODED','VIP_CLOSURE')"),
        nullable=False,
    )
    segment_geojson: Mapped[list] = mapped_column(JSON, nullable=False)
    segment_geom: Mapped[str] = mapped_column(SpatialLineString(), nullable=False)
    active_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    active_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class AlternativeRoute(Base):
    """Pre-mapped diversion corridors used during road closures or Red-ghat redirection."""

    __tablename__ = "alternative_routes"

    alt_route_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    primary_route_id: Mapped[int] = mapped_column(ForeignKey("routes.route_id", ondelete="CASCADE"), nullable=False)
    alt_name: Mapped[str] = mapped_column(String(140), nullable=False)
    extra_distance_km: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    extra_time_min: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    alt_geojson: Mapped[list] = mapped_column(JSON, nullable=False)
    alt_geom: Mapped[str] = mapped_column(SpatialLineString(), nullable=False)
    priority_rank: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    primary_route: Mapped["Route"] = relationship(back_populates="alternative_routes")


class Bus(Base):
    """Unified APSRTC, RTO-requisitioned private/school, and electric fleet registry."""

    __tablename__ = "buses"

    bus_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    registration_no: Mapped[str] = mapped_column(String(24), unique=True, nullable=False)
    fleet_code: Mapped[str] = mapped_column(String(24), unique=True, nullable=False, index=True)
    operator_type: Mapped[str] = mapped_column(
        String(20), CheckConstraint("operator_type IN ('APSRTC', 'RTO_PRIVATE', 'RTO_SCHOOL')"), nullable=False
    )
    bus_type: Mapped[str] = mapped_column(
        String(20), CheckConstraint("bus_type IN ('PALLEVELUGU', 'EXPRESS', 'CITY_SHUTTLE', 'E_BUS')"), nullable=False
    )
    seating_capacity: Mapped[int] = mapped_column(Integer, CheckConstraint("seating_capacity > 0"), nullable=False)
    crush_capacity: Mapped[int] = mapped_column(Integer, CheckConstraint("crush_capacity > 0"), nullable=False)
    is_electric: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    battery_soc_pct: Mapped[float] = mapped_column(
        Float, CheckConstraint("battery_soc_pct >= 0 AND battery_soc_pct <= 100"), default=100.0, nullable=False
    )
    operational_status: Mapped[str] = mapped_column(
        String(24),
        CheckConstraint(
            "operational_status IN ('ACTIVE', 'AVAILABLE', 'OCCUPIED', 'IDLE', 'RESERVE', 'REASSIGNED', 'UNDER_MAINTENANCE', 'OUT_OF_SERVICE', 'CHARGING')"
        ),
        default="RESERVE",
        nullable=False,
    )
    home_terminal_id: Mapped[int | None] = mapped_column(ForeignKey("locations.location_id"), nullable=True)
    current_route_id: Mapped[int | None] = mapped_column(ForeignKey("routes.route_id"), nullable=True)
    current_location_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    reassigned_dest_id: Mapped[int | None] = mapped_column(ForeignKey("locations.location_id"), nullable=True)
    reassigned_eta_min: Mapped[float | None] = mapped_column(Float, nullable=True)
    route_progress: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    speed_kmph: Mapped[float] = mapped_column(Float, default=26.0, nullable=False)
    last_gps_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    current_lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    current_lng: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class Driver(Base):
    """Registered bus drivers with 8-hour duty tracking."""

    __tablename__ = "drivers"

    driver_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    employee_code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    phone: Mapped[str] = mapped_column(String(20), nullable=False)
    license_type: Mapped[str] = mapped_column(String(20), default="HTV", nullable=False)
    max_duty_hours: Mapped[int] = mapped_column(Integer, default=8, nullable=False)
    status: Mapped[str] = mapped_column(
        String(15), CheckConstraint("status IN ('AVAILABLE', 'ON_TRIP', 'RESTING')"), default="AVAILABLE", nullable=False
    )


class Conductor(Base):
    """Registered bus conductors operating the occupancy & shortage PWA."""

    __tablename__ = "conductors"

    conductor_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    employee_code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    phone: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(
        String(15), CheckConstraint("status IN ('AVAILABLE', 'ON_TRIP', 'RESTING')"), default="AVAILABLE", nullable=False
    )


class DriverShift(Base):
    """Active 8-hour slip-shift roster for driver swap enforcement."""

    __tablename__ = "driver_shifts"

    shift_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    driver_id: Mapped[int] = mapped_column(ForeignKey("drivers.driver_id"), nullable=False)
    bus_id: Mapped[int] = mapped_column(ForeignKey("buses.bus_id"), nullable=False)
    shift_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    shift_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    hours_worked: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    relief_terminal_id: Mapped[int | None] = mapped_column(ForeignKey("locations.location_id"), nullable=True)


class GpsTelemetry(Base):
    """Time-series bus GPS breadcrumbs."""

    __tablename__ = "gps_telemetry"
    __table_args__ = (Index("ix_gps_bus_recorded", "bus_id", "recorded_at"),)

    gps_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bus_id: Mapped[int] = mapped_column(ForeignKey("buses.bus_id", ondelete="CASCADE"), nullable=False)
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lng: Mapped[float] = mapped_column(Float, nullable=False)
    geom: Mapped[str] = mapped_column(SpatialPoint(), nullable=False)
    speed_kmph: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    heading_deg: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class Trip(Base):
    """Active or scheduled bus trip linking bus, route, driver, conductor, and bay."""

    __tablename__ = "trips"

    trip_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    route_id: Mapped[int] = mapped_column(ForeignKey("routes.route_id"), nullable=False)
    bus_id: Mapped[int] = mapped_column(ForeignKey("buses.bus_id"), nullable=False)
    driver_id: Mapped[int | None] = mapped_column(ForeignKey("drivers.driver_id"), nullable=True)
    conductor_id: Mapped[int | None] = mapped_column(ForeignKey("conductors.conductor_id"), nullable=True)
    bay_id: Mapped[int | None] = mapped_column(ForeignKey("boarding_bays.bay_id"), nullable=True)
    trip_status: Mapped[str] = mapped_column(
        String(20),
        CheckConstraint("trip_status IN ('SCHEDULED', 'BOARDING', 'IN_TRANSIT', 'COMPLETED', 'CANCELLED', 'REROUTED')"),
        default="IN_TRANSIT",
        nullable=False,
    )
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_reallocated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class OccupancySnapshot(Base):
    """Latest live/simulated passenger count and occupancy state per bus."""

    __tablename__ = "occupancy_snapshots"

    snapshot_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bus_id: Mapped[int] = mapped_column(ForeignKey("buses.bus_id", ondelete="CASCADE"), unique=True, nullable=False)
    trip_id: Mapped[int | None] = mapped_column(ForeignKey("trips.trip_id"), nullable=True)
    current_passengers: Mapped[int] = mapped_column(Integer, CheckConstraint("current_passengers >= 0"), default=0, nullable=False)
    occupancy_pct: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    occupancy_status: Mapped[str] = mapped_column(
        String(20),
        CheckConstraint("occupancy_status IN ('EMPTY', 'PARTIALLY_EMPTY', 'PARTIALLY_FULL', 'FULL')"),
        default="PARTIALLY_EMPTY",
        nullable=False,
    )
    alert_state: Mapped[str] = mapped_column(
        String(15), CheckConstraint("alert_state IN ('NORMAL', 'NEARLY_FULL', 'FULL')"), default="NORMAL", nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class QueueRecord(Base):
    """Observed waiting passenger queue at a ghat, terminal, or bay."""

    __tablename__ = "queue_records"

    queue_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    location_id: Mapped[int] = mapped_column(ForeignKey("locations.location_id", ondelete="CASCADE"), nullable=False)
    route_id: Mapped[int | None] = mapped_column(ForeignKey("routes.route_id"), nullable=True)
    waiting_pax: Mapped[int] = mapped_column(Integer, CheckConstraint("waiting_pax >= 0"), default=0, nullable=False)
    crowd_level: Mapped[str] = mapped_column(
        String(10), CheckConstraint("crowd_level IN ('GREEN', 'YELLOW', 'RED')"), default="GREEN", nullable=False
    )
    queue_crowd_level: Mapped[str] = mapped_column(
        String(10), CheckConstraint("queue_crowd_level IN ('LOW', 'MEDIUM', 'HIGH')"), default="LOW", nullable=False
    )
    is_estimate: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    source: Mapped[str] = mapped_column(String(20), default="SIMULATOR", nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class DemandForecast(Base):
    """Hourly LightGBM predicted vs actual passenger demand per location/route."""

    __tablename__ = "demand_forecasts"

    forecast_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    location_id: Mapped[int] = mapped_column(ForeignKey("locations.location_id"), nullable=False)
    route_id: Mapped[int | None] = mapped_column(ForeignKey("routes.route_id"), nullable=True)
    slot_hour: Mapped[int] = mapped_column(Integer, default=6, nullable=False)
    slot_label: Mapped[str] = mapped_column(String(20), nullable=False)
    predicted_pax: Mapped[int] = mapped_column(Integer, nullable=False)
    calibrated_pax: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    actual_pax: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    surge_flag: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    data_source: Mapped[str] = mapped_column(String(40), default="SYNTHETIC_2015_SCALED", nullable=False)
    model_version: Mapped[str] = mapped_column(String(40), default="lightgbm-v1", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class ShortageAlert(Base):
    """Conductor-triggered passenger shortage request entering Engine 3 & Admin Approval."""

    __tablename__ = "shortage_alerts"

    alert_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bus_id: Mapped[int] = mapped_column(ForeignKey("buses.bus_id"), nullable=False)
    conductor_id: Mapped[int | None] = mapped_column(ForeignKey("conductors.conductor_id"), nullable=True)
    conductor_code: Mapped[str] = mapped_column(String(32), nullable=False)
    location_id: Mapped[int] = mapped_column(ForeignKey("locations.location_id"), nullable=False)
    location_name: Mapped[str] = mapped_column(String(120), nullable=False)
    route_id: Mapped[int] = mapped_column(ForeignKey("routes.route_id"), nullable=False)
    current_occupancy: Mapped[int] = mapped_column(Integer, nullable=False)
    occupancy_status: Mapped[str] = mapped_column(String(20), default="PARTIALLY_FULL", nullable=False)
    remaining_capacity: Mapped[int] = mapped_column(Integer, nullable=False)
    waiting_passengers: Mapped[int] = mapped_column(Integer, nullable=False)
    crowd_level: Mapped[str] = mapped_column(
        String(10), CheckConstraint("crowd_level IN ('LOW', 'MEDIUM', 'HIGH')"), default="HIGH", nullable=False
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    severity_score: Mapped[float] = mapped_column(Float, nullable=False)
    severity_level: Mapped[str] = mapped_column(
        String(15), CheckConstraint("severity_level IN ('LOW', 'MEDIUM', 'HIGH', 'CRITICAL')"), nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(30),
        CheckConstraint(
            "status IN ('PENDING', 'UNDER_ANALYSIS', 'RECOMMENDATION_GENERATED', 'APPROVED', 'REJECTED', 'DISPATCHED', 'EN_ROUTE', 'RESOLVED', 'PARTIALLY_RESOLVED', 'COMPLETED')"
        ),
        default="PENDING",
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class ReallocationRecommendation(Base):
    """Engine 3 ranked bus reallocation proposal with explainability and source-route protection."""

    __tablename__ = "reallocation_recommendations"

    rec_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    alert_id: Mapped[int | None] = mapped_column(ForeignKey("shortage_alerts.alert_id", ondelete="CASCADE"), nullable=True)
    recommended_bus_id: Mapped[int] = mapped_column(ForeignKey("buses.bus_id"), nullable=False)
    bus_fleet_code: Mapped[str] = mapped_column(String(24), nullable=False)
    bus_registration_no: Mapped[str] = mapped_column(String(24), default="", nullable=False)
    occupancy_status: Mapped[str] = mapped_column(String(20), default="EMPTY", nullable=False)
    current_bus_location: Mapped[str] = mapped_column(String(120), nullable=False)
    destination_location_id: Mapped[int | None] = mapped_column(ForeignKey("locations.location_id"), nullable=True)
    proposed_destination: Mapped[str] = mapped_column(String(120), nullable=False)
    distance_km: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    source_route_id: Mapped[int | None] = mapped_column(ForeignKey("routes.route_id"), nullable=True)
    source_route_impact: Mapped[str] = mapped_column(String(180), nullable=False)
    source_min_lock_passed: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    eta_minutes: Mapped[float] = mapped_column(Float, nullable=False)
    utility_score: Mapped[float] = mapped_column(Float, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    rank_order: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    is_selected: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class OfficerApproval(Base):
    """Audit trail of Admin/RTO Approve/Reject/Modify decision & verification."""

    __tablename__ = "officer_approvals"

    approval_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    alert_id: Mapped[int] = mapped_column(ForeignKey("shortage_alerts.alert_id"), nullable=False)
    rec_id: Mapped[int | None] = mapped_column(ForeignKey("reallocation_recommendations.rec_id"), nullable=True)
    officer_code: Mapped[str] = mapped_column(String(32), nullable=False)
    decision: Mapped[str] = mapped_column(
        String(15), CheckConstraint("decision IN ('APPROVED', 'REJECTED', 'MODIFIED')"), nullable=False
    )
    selected_bus_id: Mapped[int | None] = mapped_column(ForeignKey("buses.bus_id"), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    response_min: Mapped[float | None] = mapped_column(Float, nullable=True)
    queue_before: Mapped[int | None] = mapped_column(Integer, nullable=True)
    queue_after: Mapped[int | None] = mapped_column(Integer, nullable=True)
    effectiveness_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Incident(Base):
    """Bus breakdown, delay, or road-closure incident log."""

    __tablename__ = "incidents"

    incident_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_type: Mapped[str] = mapped_column(
        String(25), CheckConstraint("incident_type IN ('BREAKDOWN', 'DELAY', 'ACCIDENT', 'ROAD_CLOSURE', 'MEDICAL')"), nullable=False
    )
    bus_id: Mapped[int | None] = mapped_column(ForeignKey("buses.bus_id"), nullable=True)
    route_id: Mapped[int | None] = mapped_column(ForeignKey("routes.route_id"), nullable=True)
    reported_by: Mapped[str] = mapped_column(String(40), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    severity: Mapped[str] = mapped_column(
        String(15), CheckConstraint("severity IN ('LOW', 'HIGH', 'CRITICAL')"), default="HIGH", nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(20), CheckConstraint("status IN ('OPEN', 'RESOLVED')"), default="OPEN", nullable=False
    )
    reported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class FleetAllocationBatch(Base):
    """Engine 2 OR-Tools fleet allocation run summary."""

    __tablename__ = "fleet_allocation_batches"

    batch_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    total_available_buses: Mapped[int] = mapped_column(Integer, nullable=False)
    allocated_buses: Mapped[int] = mapped_column(Integer, nullable=False)
    reserve_buses: Mapped[int] = mapped_column(Integer, nullable=False)
    unallocated_buses: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    reserve_pct: Mapped[float] = mapped_column(Float, default=15.0, nullable=False)
    planning_hour: Mapped[int] = mapped_column(Integer, default=6, nullable=False)
    solver_status: Mapped[str] = mapped_column(String(30), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class RouteAllocation(Base):
    """Per-route bus allocation computed by Engine 2 OR-Tools solver."""

    __tablename__ = "route_allocations"

    route_alloc_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey("fleet_allocation_batches.batch_id", ondelete="CASCADE"), nullable=False)
    route_id: Mapped[int] = mapped_column(ForeignKey("routes.route_id"), nullable=False)
    predicted_hourly_pax: Mapped[int] = mapped_column(Integer, nullable=False)
    required_buses: Mapped[int] = mapped_column(Integer, nullable=False)
    allocated_buses: Mapped[int] = mapped_column(Integer, nullable=False)
    headway_min: Mapped[float] = mapped_column(Float, nullable=False)
    turnaround_min: Mapped[int] = mapped_column(Integer, nullable=False)


class TimetableSlot(Base):
    """Non-overlapping bus-to-route trip schedule generated by Engine 2."""

    __tablename__ = "timetable_slots"

    slot_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey("fleet_allocation_batches.batch_id", ondelete="CASCADE"), nullable=False)
    route_id: Mapped[int] = mapped_column(ForeignKey("routes.route_id"), nullable=False)
    bus_label: Mapped[str] = mapped_column(String(24), nullable=False)
    bay_number: Mapped[str] = mapped_column(String(12), nullable=False)
    departure_time: Mapped[str] = mapped_column(String(10), nullable=False)
    arrival_time: Mapped[str] = mapped_column(String(10), nullable=False)
    slot_type: Mapped[str] = mapped_column(String(20), default="SCHEDULED", nullable=False)


class ConductorNotification(Base):
    """Real-time dispatch notification sent to the specific conductor of a reallocated bus."""

    __tablename__ = "conductor_notifications"

    notification_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    alert_id: Mapped[int | None] = mapped_column(ForeignKey("shortage_alerts.alert_id", ondelete="CASCADE"), nullable=True)
    bus_id: Mapped[int] = mapped_column(ForeignKey("buses.bus_id"), nullable=False)
    conductor_code: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    destination_location_id: Mapped[int] = mapped_column(ForeignKey("locations.location_id"), nullable=False)
    destination_name: Mapped[str] = mapped_column(String(140), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    eta_minutes: Mapped[float] = mapped_column(Float, nullable=False)
    approval_status: Mapped[str] = mapped_column(String(20), default="APPROVED", nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), CheckConstraint("status IN ('SENT', 'ACKNOWLEDGED', 'ARRIVED')"), default="SENT", nullable=False
    )
    dispatched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    arrived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ShuttleSchedule(Base):
    """On-demand return shuttle aggregated from post-bath pilgrim requests."""

    __tablename__ = "shuttle_schedules"

    shuttle_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    origin_ghat_id: Mapped[int] = mapped_column(ForeignKey("locations.location_id"), nullable=False)
    destination_location_id: Mapped[int] = mapped_column(ForeignKey("locations.location_id"), nullable=False)
    bus_id: Mapped[int | None] = mapped_column(ForeignKey("buses.bus_id"), nullable=True)
    bay_number: Mapped[str] = mapped_column(String(12), default="B1", nullable=False)
    aggregated_pax: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    scheduled_departure: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), CheckConstraint("status IN ('AGGREGATING', 'DISPATCHED', 'DEPARTED')"), default="AGGREGATING", nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class DestinationRequest(Base):
    """Anonymous (zero-PII) post-bath onward shuttle request from a pilgrim."""

    __tablename__ = "destination_requests"

    request_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    origin_ghat_id: Mapped[int] = mapped_column(ForeignKey("locations.location_id"), nullable=False)
    destination_location_id: Mapped[int] = mapped_column(ForeignKey("locations.location_id"), nullable=False)
    destination_type: Mapped[str] = mapped_column(String(30), nullable=False)
    passenger_group_size: Mapped[int] = mapped_column(
        Integer, CheckConstraint("passenger_group_size BETWEEN 1 AND 20"), default=1, nullable=False
    )
    shuttle_id: Mapped[int | None] = mapped_column(ForeignKey("shuttle_schedules.shuttle_id"), nullable=True)
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class TouristPlace(Base):
    """Verified tourist, temple, spiritual, and historical places around Rajamahendravaram & Godavari."""

    __tablename__ = "tourist_places"

    place_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    name_en: Mapped[str] = mapped_column(String(140), nullable=False)
    name_te: Mapped[str] = mapped_column(String(180), nullable=False)
    category: Mapped[str] = mapped_column(
        String(20), CheckConstraint("category IN ('TEMPLE', 'SPIRITUAL', 'HISTORICAL', 'TOURIST')"), nullable=False
    )
    description_en: Mapped[str] = mapped_column(Text, nullable=False)
    description_te: Mapped[str] = mapped_column(Text, nullable=False)
    image_url: Mapped[str] = mapped_column(String(255), nullable=False)
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lng: Mapped[float] = mapped_column(Float, nullable=False)
    geom: Mapped[str] = mapped_column(SpatialPoint(), nullable=False)
    nearest_location_id: Mapped[int] = mapped_column(ForeignKey("locations.location_id"), nullable=False)


class RouteStop(Base):
    """Ordered stop sequence along a route (1 = origin, N = destination) for directional matching."""

    __tablename__ = "route_stops"
    __table_args__ = (UniqueConstraint("route_id", "stop_order", name="uq_route_stop_order"),)

    route_stop_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    route_id: Mapped[int] = mapped_column(ForeignKey("routes.route_id", ondelete="CASCADE"), nullable=False)
    location_id: Mapped[int] = mapped_column(ForeignKey("locations.location_id"), nullable=False)
    stop_order: Mapped[int] = mapped_column(Integer, CheckConstraint("stop_order >= 1"), nullable=False)
    travel_min_from_origin: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
