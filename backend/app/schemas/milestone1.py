"""Pydantic request and response schemas for Milestone 1 endpoints."""

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    employee_code: str
    password: str


class UserSummary(BaseModel):
    user_id: int
    employee_code: str
    full_name: str
    role: str
    assigned_bus_id: int | None = None


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserSummary


class BoardingBayOut(BaseModel):
    bay_id: int
    bay_number: str
    assigned_route_id: int | None
    status: str


class LocationOut(BaseModel):
    location_id: int
    code: str
    name_en: str
    name_te: str
    location_type: str
    tier: int
    lat: float
    lng: float
    crowd_status: str | None = None
    total_bays: int | None = None
    holding_yard_capacity: int | None = None
    current_holding_count: int | None = None
    bays: list[BoardingBayOut] = []
    distance_km: float | None = None


class RouteCreate(BaseModel):
    route_code: str = Field(..., min_length=2, max_length=24)
    route_name_en: str
    route_name_te: str
    tier: int = Field(..., ge=1, le=3)
    origin_location_id: int
    destination_location_id: int
    distance_km: float = Field(..., gt=0)
    base_travel_min: int = Field(..., gt=0)
    min_required_buses: int = Field(default=1, ge=0)
    max_headway_min: int = Field(default=15, gt=0)
    fill_and_go_enabled: bool = False


class RouteOut(BaseModel):
    route_id: int
    route_code: str
    route_name_en: str
    route_name_te: str
    tier: int
    origin_location_id: int
    destination_location_id: int
    distance_km: float
    base_travel_min: int
    min_required_buses: int
    max_headway_min: int
    fill_and_go_enabled: bool
    route_geojson: list[list[float]]


class BusCreate(BaseModel):
    registration_no: str
    fleet_code: str
    operator_type: str
    bus_type: str
    seating_capacity: int = Field(..., gt=0)
    crush_capacity: int = Field(..., gt=0)
    is_electric: bool = False
    battery_soc_pct: float = Field(default=100.0, ge=0, le=100)
    home_terminal_id: int | None = None


class BusOut(BaseModel):
    bus_id: int
    registration_no: str
    fleet_code: str
    operator_type: str
    bus_type: str
    seating_capacity: int
    crush_capacity: int
    is_electric: bool
    battery_soc_pct: float
    operational_status: str
    home_terminal_id: int | None
    current_route_id: int | None
    current_lat: float | None
    current_lng: float | None
    is_simulated: bool


class BusDetailOut(BusOut):
    route_code: str | None = None
    route_name_en: str | None = None
    route_name_te: str | None = None
    current_location_name: str | None = None
    current_passengers: int = 0
    remaining_capacity: int = 50
    occupancy_pct: float = 0.0
    occupancy_status: str = "PARTIALLY_EMPTY"
    alert_state: str = "NORMAL"
    reassigned_dest_id: int | None = None
    reassigned_eta_min: float | None = None
    route_progress: float = 0.0
    speed_kmph: float = 26.0
    last_gps_at: str | None = None


class GpsTelemetryIn(BaseModel):
    bus_id: int
    lat: float
    lng: float
    speed_kmph: float = Field(default=26.0, ge=0.0, le=120.0)


class OccupancyUpdateRequest(BaseModel):
    occupancy_status: str | None = Field(default=None, pattern="^(EMPTY|PARTIALLY_EMPTY|PARTIALLY_FULL|FULL)$")
    boarded_delta: int = 0
    alighted_delta: int = 0
    waiting_passengers: int | None = Field(default=None, ge=0)
    crowd_level: str | None = Field(default=None, pattern="^(LOW|MEDIUM|HIGH)$")
    location_id: int | None = None


class ShortageAlertCreate(BaseModel):
    waiting_passengers: int = Field(..., ge=1)
    crowd_level: str = Field(default="HIGH", pattern="^(LOW|MEDIUM|HIGH)$")
    occupancy_status: str | None = Field(default=None, pattern="^(EMPTY|PARTIALLY_EMPTY|PARTIALLY_FULL|FULL)$")
    location_id: int | None = None
    notes: str | None = None


class ReallocationRecOut(BaseModel):
    rec_id: int
    recommended_bus_id: int
    bus_fleet_code: str
    bus_registration_no: str
    occupancy_status: str
    current_bus_location: str
    destination_location_id: int | None
    proposed_destination: str
    distance_km: float
    source_route_impact: str
    source_min_lock_passed: bool
    eta_minutes: float
    utility_score: float
    reason: str
    rank_order: int
    is_selected: bool


class ShortageAlertOut(BaseModel):
    alert_id: int
    bus_id: int
    bus_fleet_code: str
    conductor_code: str
    location_id: int
    location_name: str
    route_id: int
    route_code: str
    current_occupancy: int
    occupancy_status: str
    remaining_capacity: int
    waiting_passengers: int
    crowd_level: str
    notes: str | None = None
    severity_score: float
    severity_level: str
    status: str
    created_at: str
    recommendations: list[ReallocationRecOut] = []


class OfficerDecisionRequest(BaseModel):
    decision: str = Field(..., pattern="^(APPROVED|REJECTED|MODIFIED)$")
    selected_rec_id: int | None = None
    modified_bus_id: int | None = None
    modified_location_id: int | None = None
    notes: str | None = None
    notes: str | None = None


class IncidentCreate(BaseModel):
    incident_type: str = Field(..., pattern="^(BREAKDOWN|DELAY|ACCIDENT|ROAD_CLOSURE|MEDICAL)$")
    bus_id: int | None = None
    route_id: int | None = None
    description: str = Field(..., min_length=3)
    severity: str = Field(default="HIGH", pattern="^(LOW|HIGH|CRITICAL)$")


class ForecastRunRequest(BaseModel):
    day_of_festival: int = Field(default=6, ge=1, le=12)
    auspicious_weight: float = Field(default=1.8, ge=1.0, le=2.5)
    rain_flag: int = Field(default=0, ge=0, le=1)
    train_surge_bonus: int = Field(default=0, ge=0, le=5)
    force_retrain: bool = False


class AllocationGenerateRequest(BaseModel):
    total_available_buses: int = Field(default=54, ge=15, le=5000)
    reserve_pct: float = Field(default=15.0, ge=5.0, le=30.0)
    planning_hour: int = Field(default=6, ge=4, le=20)
    bus_seating_capacity: int = Field(default=50, ge=30, le=70)
    apply_to_live_fleet: bool = True


class PostBathRequestIn(BaseModel):
    origin_ghat_id: int
    destination_location_id: int
    group_size: int = Field(default=1, ge=1, le=20)


class PostBathShuttleDispatchIn(BaseModel):
    shuttle_id: int
    bus_id: int | None = None


class VoiceSearchRequest(BaseModel):
    query: str = Field(..., min_length=1)
    lang: str = Field(default="en", pattern="^(en|te|hi)$")
    lat: float | None = None
    lng: float | None = None
    gps_granted: bool = False
    origin_id: int | None = None
    dest_id: int | None = None
