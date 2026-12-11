"""FastAPI REST and WebSocket routes for PRAVAAH 360 (Admin/RTO, Conductor, Pilgrim)."""

from datetime import datetime, timezone
import io
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, WebSocket, WebSocketDisconnect, status
import speech_recognition as sr
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import TokenPayload, create_access_token, get_current_user, require_roles, verify_password
from app.db.models import (
    BoardingBay,
    Bus,
    Conductor,
    ConductorNotification,
    DemandForecast,
    FleetAllocationBatch,
    Ghat,
    GpsTelemetry,
    Incident,
    Location,
    OccupancySnapshot,
    OfficerApproval,
    QueueRecord,
    ReallocationRecommendation,
    Route,
    RouteAllocation,
    RouteStop,
    ShortageAlert,
    StaffUser,
    TemporaryTerminal,
    TimetableSlot,
    TouristPlace,
    Trip,
    wkt_linestring,
)
from app.db.session import get_db
from app.schemas.milestone1 import (
    AllocationGenerateRequest,
    BoardingBayOut,
    BusCreate,
    BusDetailOut,
    BusOut,
    ForecastRunRequest,
    IncidentCreate,
    LocationOut,
    LoginRequest,
    LoginResponse,
    OccupancyUpdateRequest,
    OfficerDecisionRequest,
    PostBathRequestIn,
    PostBathShuttleDispatchIn,
    ReallocationRecOut,
    RouteCreate,
    RouteOut,
    ShortageAlertCreate,
    ShortageAlertOut,
    GpsTelemetryIn,
    UserSummary,
    VoiceSearchRequest,
)
from app.services.allocation import run_initial_allocation
from app.services.forecasting import ensure_trained_model, run_hourly_forecast
from app.services.post_bath import dispatch_post_bath_shuttle, list_post_bath_clusters, submit_post_bath_request
from app.services.voice_search import (
    build_spoken_summary,
    build_voice_prompt,
    detect_query_language,
    parse_voice_intent,
    resolve_nearest_ghat,
)
from app.services.reallocation import (
    compute_shortage_severity,
    generate_reallocation_recommendations,
    run_periodic_reallocation_sweep,
)
from app.services.spatial import haversine_km
from app.services.ws_hub import ws_manager

router = APIRouter(prefix="/api/v1")


def _serialize_location(loc: Location, distance_km: float | None = None) -> LocationOut:
    bays_out: list[BoardingBayOut] = []
    total_bays = None
    holding_cap = None
    holding_cnt = None
    if loc.temporary_terminal:
        tt = loc.temporary_terminal
        total_bays = tt.total_bays
        holding_cap = tt.holding_yard_capacity
        holding_cnt = tt.current_holding_count
        bays_out = [
            BoardingBayOut(
                bay_id=b.bay_id,
                bay_number=b.bay_number,
                assigned_route_id=b.assigned_route_id,
                status=b.status,
            )
            for b in tt.bays
        ]

    return LocationOut(
        location_id=loc.location_id,
        code=loc.code,
        name_en=loc.name_en,
        name_te=loc.name_te,
        location_type=loc.location_type,
        tier=loc.tier,
        lat=loc.lat,
        lng=loc.lng,
        crowd_status=loc.ghat.crowd_status if loc.ghat else None,
        total_bays=total_bays,
        holding_yard_capacity=holding_cap,
        current_holding_count=holding_cnt,
        bays=bays_out,
        distance_km=distance_km,
    )


def _serialize_bus_detail(bus: Bus, route: Route | None, occ: OccupancySnapshot | None) -> BusDetailOut:
    pax = occ.current_passengers if occ else 0
    occ_pct = occ.occupancy_pct if occ else 0.0
    occ_status = occ.occupancy_status if occ else "EMPTY"
    alert_st = occ.alert_state if occ else "NORMAL"
    return BusDetailOut(
        bus_id=bus.bus_id,
        registration_no=bus.registration_no,
        fleet_code=bus.fleet_code,
        operator_type=bus.operator_type,
        bus_type=bus.bus_type,
        seating_capacity=bus.seating_capacity,
        crush_capacity=bus.crush_capacity,
        is_electric=bus.is_electric,
        battery_soc_pct=bus.battery_soc_pct,
        operational_status=bus.operational_status,
        home_terminal_id=bus.home_terminal_id,
        current_route_id=bus.current_route_id,
        current_lat=bus.current_lat,
        current_lng=bus.current_lng,
        is_simulated=bus.is_simulated,
        route_code=route.route_code if route else None,
        route_name_en=route.route_name_en if route else None,
        route_name_te=route.route_name_te if route else None,
        current_location_name=bus.current_location_name,
        current_passengers=pax,
        remaining_capacity=max(0, bus.seating_capacity - pax),
        occupancy_pct=occ_pct,
        occupancy_status=occ_status,
        alert_state=alert_st,
        reassigned_dest_id=bus.reassigned_dest_id,
        reassigned_eta_min=bus.reassigned_eta_min,
        route_progress=bus.route_progress,
        speed_kmph=bus.speed_kmph,
        last_gps_at=bus.last_gps_at.isoformat() if bus.last_gps_at else None,
    )


# ---------------------------------------------------------------------------
# Auth & RBAC
# ---------------------------------------------------------------------------
@router.post("/auth/login", response_model=LoginResponse, tags=["Auth"])
def login(payload: LoginRequest, db: Annotated[Session, Depends(get_db)]):
    user = db.query(StaffUser).filter(StaffUser.employee_code == payload.employee_code).first()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid employee code or password")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account disabled")

    token = create_access_token(
        subject=user.employee_code,
        role=user.role,
        user_id=user.user_id,
        full_name=user.full_name,
        assigned_bus_id=user.assigned_bus_id,
    )
    return LoginResponse(
        access_token=token,
        user=UserSummary(
            user_id=user.user_id,
            employee_code=user.employee_code,
            full_name=user.full_name,
            role=user.role,
            assigned_bus_id=user.assigned_bus_id,
        ),
    )


@router.get("/auth/me", response_model=UserSummary, tags=["Auth"])
def get_me(current_user: Annotated[TokenPayload, Depends(get_current_user)]):
    return UserSummary(
        user_id=current_user.user_id,
        employee_code=current_user.sub,
        full_name=current_user.full_name,
        role=current_user.role,
        assigned_bus_id=current_user.assigned_bus_id,
    )


# ---------------------------------------------------------------------------
# GIS Locations, Routes & Fleet Monitoring
# ---------------------------------------------------------------------------
@router.get("/locations", response_model=list[LocationOut], tags=["GIS & Terminals"])
def list_locations(
    db: Annotated[Session, Depends(get_db)],
    location_type: str | None = Query(default=None),
    tier: int | None = Query(default=None, ge=1, le=3),
):
    q = db.query(Location).filter(Location.is_active.is_(True))
    if location_type:
        q = q.filter(Location.location_type == location_type)
    if tier:
        q = q.filter(Location.tier == tier)
    return [_serialize_location(loc) for loc in q.order_by(Location.location_id).all()]


@router.get("/locations/nearest", response_model=list[LocationOut], tags=["GIS & Terminals"])
def nearest_locations(
    db: Annotated[Session, Depends(get_db)],
    lat: float = Query(...),
    lng: float = Query(...),
    location_type: str | None = Query(default=None),
    limit: int = Query(default=5, ge=1, le=20),
):
    q = db.query(Location).filter(Location.is_active.is_(True))
    if location_type:
        q = q.filter(Location.location_type == location_type)
    locs = q.all()
    scored = [_serialize_location(loc, distance_km=haversine_km(lat, lng, loc.lat, loc.lng)) for loc in locs]
    scored.sort(key=lambda item: item.distance_km or 0.0)
    return scored[:limit]


@router.get("/routes", response_model=list[RouteOut], tags=["Routes"])
def list_routes(db: Annotated[Session, Depends(get_db)], tier: int | None = Query(default=None, ge=1, le=3)):
    q = db.query(Route)
    if tier:
        q = q.filter(Route.tier == tier)
    routes = q.order_by(Route.tier, Route.route_id).all()
    return [
        RouteOut(
            route_id=r.route_id,
            route_code=r.route_code,
            route_name_en=r.route_name_en,
            route_name_te=r.route_name_te,
            tier=r.tier,
            origin_location_id=r.origin_location_id,
            destination_location_id=r.destination_location_id,
            distance_km=r.distance_km,
            base_travel_min=r.base_travel_min,
            min_required_buses=r.min_required_buses,
            max_headway_min=r.max_headway_min,
            fill_and_go_enabled=r.fill_and_go_enabled,
            route_geojson=r.route_geojson,
        )
        for r in routes
    ]


@router.post("/routes", response_model=RouteOut, status_code=status.HTTP_201_CREATED, tags=["Routes"])
def create_route(
    payload: RouteCreate,
    db: Annotated[Session, Depends(get_db)],
    _user: Annotated[TokenPayload, Depends(require_roles("ADMIN", "RTO"))],
):
    orig = db.get(Location, payload.origin_location_id)
    dest = db.get(Location, payload.destination_location_id)
    if not orig or not dest:
        raise HTTPException(status_code=404, detail="Origin or destination location not found")
    coords = [[orig.lat, orig.lng], [dest.lat, dest.lng]]
    route = Route(
        route_code=payload.route_code,
        route_name_en=payload.route_name_en,
        route_name_te=payload.route_name_te,
        tier=payload.tier,
        origin_location_id=payload.origin_location_id,
        destination_location_id=payload.destination_location_id,
        distance_km=payload.distance_km,
        base_travel_min=payload.base_travel_min,
        min_required_buses=payload.min_required_buses,
        max_headway_min=payload.max_headway_min,
        fill_and_go_enabled=payload.fill_and_go_enabled,
        route_geojson=coords,
        route_geom=wkt_linestring(coords),
    )
    db.add(route)
    db.commit()
    db.refresh(route)
    return RouteOut(
        route_id=route.route_id,
        route_code=route.route_code,
        route_name_en=route.route_name_en,
        route_name_te=route.route_name_te,
        tier=route.tier,
        origin_location_id=route.origin_location_id,
        destination_location_id=route.destination_location_id,
        distance_km=route.distance_km,
        base_travel_min=route.base_travel_min,
        min_required_buses=route.min_required_buses,
        max_headway_min=route.max_headway_min,
        fill_and_go_enabled=route.fill_and_go_enabled,
        route_geojson=route.route_geojson,
    )


@router.get("/fleet/buses", response_model=list[BusDetailOut], tags=["Fleet"])
def list_buses(
    db: Annotated[Session, Depends(get_db)],
    operational_status: str | None = Query(default=None),
    operator_type: str | None = Query(default=None),
    route_id: int | None = Query(default=None),
    location_id: int | None = Query(default=None),
):
    q = db.query(Bus)
    if operational_status:
        q = q.filter(Bus.operational_status == operational_status)
    if operator_type:
        q = q.filter(Bus.operator_type == operator_type)
    if route_id:
        q = q.filter(Bus.current_route_id == route_id)
    if location_id:
        matching_route_ids = [
            r.route_id
            for r in db.query(Route)
            .filter((Route.origin_location_id == location_id) | (Route.destination_location_id == location_id))
            .all()
        ]
        q = q.filter((Bus.home_terminal_id == location_id) | (Bus.current_route_id.in_(matching_route_ids)))

    routes_by_id = {r.route_id: r for r in db.query(Route).all()}
    occ_by_bus = {o.bus_id: o for o in db.query(OccupancySnapshot).all()}
    buses = q.order_by(Bus.bus_id).all()
    return [_serialize_bus_detail(b, routes_by_id.get(b.current_route_id), occ_by_bus.get(b.bus_id)) for b in buses]


@router.post("/fleet/buses", response_model=BusOut, status_code=status.HTTP_201_CREATED, tags=["Fleet"])
def create_bus(
    payload: BusCreate,
    db: Annotated[Session, Depends(get_db)],
    _user: Annotated[TokenPayload, Depends(require_roles("ADMIN", "RTO"))],
):
    bus = Bus(
        registration_no=payload.registration_no,
        fleet_code=payload.fleet_code,
        operator_type=payload.operator_type,
        bus_type=payload.bus_type,
        seating_capacity=payload.seating_capacity,
        crush_capacity=payload.crush_capacity,
        is_electric=payload.is_electric,
        battery_soc_pct=payload.battery_soc_pct,
        home_terminal_id=payload.home_terminal_id,
        is_simulated=get_settings().demo_simulation_mode,
    )
    db.add(bus)
    db.commit()
    db.refresh(bus)
    return BusOut(
        bus_id=bus.bus_id,
        registration_no=bus.registration_no,
        fleet_code=bus.fleet_code,
        operator_type=bus.operator_type,
        bus_type=bus.bus_type,
        seating_capacity=bus.seating_capacity,
        crush_capacity=bus.crush_capacity,
        is_electric=bus.is_electric,
        battery_soc_pct=bus.battery_soc_pct,
        operational_status=bus.operational_status,
        home_terminal_id=bus.home_terminal_id,
        current_route_id=bus.current_route_id,
        current_lat=bus.current_lat,
        current_lng=bus.current_lng,
        is_simulated=bus.is_simulated,
    )


# ---------------------------------------------------------------------------
# Passenger Demand, Forecasts & KPI Analytics
# ---------------------------------------------------------------------------
@router.get("/analytics/demand", tags=["Analytics"])
def demand_analytics(db: Annotated[Session, Depends(get_db)]):
    """Return ghat/terminal queues, route-wise load, and predicted vs actual demand series."""
    locs = {l.location_id: l for l in db.query(Location).all()}
    queues = db.query(QueueRecord).order_by(QueueRecord.recorded_at.desc()).all()
    seen_locs: set[int] = set()
    location_demand = []
    for q in queues:
        if q.location_id in seen_locs:
            continue
        seen_locs.add(q.location_id)
        loc = locs.get(q.location_id)
        if not loc:
            continue
        util_tag = "OVERCROWDED" if q.waiting_pax >= 120 else ("UNDERUTILIZED" if q.waiting_pax <= 45 else "BALANCED")
        location_demand.append(
            {
                "location_id": loc.location_id,
                "name_en": loc.name_en,
                "location_type": loc.location_type,
                "waiting_pax": q.waiting_pax,
                "crowd_level": q.crowd_level,
                "utilization_status": util_tag,
                "recorded_at": q.recorded_at.isoformat(),
            }
        )

    routes = db.query(Route).all()
    buses = db.query(Bus).all()
    occ_by_bus = {o.bus_id: o for o in db.query(OccupancySnapshot).all()}
    route_flow = []
    for r in routes:
        r_buses = [b for b in buses if b.current_route_id == r.route_id and b.operational_status in ("ACTIVE", "OCCUPIED", "AVAILABLE")]
        total_pax = sum((occ_by_bus[b.bus_id].current_passengers if b.bus_id in occ_by_bus else 0) for b in r_buses)
        total_cap = sum(b.seating_capacity for b in r_buses)
        route_flow.append(
            {
                "route_id": r.route_id,
                "route_code": r.route_code,
                "route_name_en": r.route_name_en,
                "tier": r.tier,
                "active_buses": len(r_buses),
                "min_required_buses": r.min_required_buses,
                "current_passengers": total_pax,
                "total_capacity": total_cap,
                "load_pct": round((total_pax / total_cap) * 100.0, 1) if total_cap else 0.0,
            }
        )

    forecasts_raw = db.query(DemandForecast).all()
    slot_agg: dict[str, dict] = {}
    for f in forecasts_raw:
        entry = slot_agg.setdefault(f.slot_label, {"slot": f.slot_label, "predicted_pax": 0, "actual_pax": 0})
        entry["predicted_pax"] += f.predicted_pax
        entry["actual_pax"] += f.actual_pax
    forecast_series = sorted(slot_agg.values(), key=lambda x: x["slot"])

    return {
        "location_demand": location_demand,
        "route_flow": route_flow,
        "forecast_series": forecast_series,
    }


@router.post("/forecasts/run", tags=["Engine 1: AI Demand Forecasting"])
def trigger_forecast_run(
    payload: ForecastRunRequest,
    db: Annotated[Session, Depends(get_db)],
    _user: Annotated[TokenPayload, Depends(require_roles("ADMIN", "RTO"))],
):
    """Train/run LightGBM demand forecaster across all routes, ghats & terminals."""
    return run_hourly_forecast(
        db,
        day_of_festival=payload.day_of_festival,
        auspicious_weight=payload.auspicious_weight,
        rain_flag=payload.rain_flag,
        train_surge_bonus=payload.train_surge_bonus,
        force_retrain=payload.force_retrain,
    )


@router.get("/forecasts/latest", tags=["Engine 1: AI Demand Forecasting"])
def get_latest_forecasts(db: Annotated[Session, Depends(get_db)]):
    """Return LightGBM model metrics and latest hourly demand predictions."""
    state = ensure_trained_model(db)
    rows = db.query(DemandForecast).order_by(DemandForecast.slot_hour, DemandForecast.forecast_id).all()
    routes_by_id = {r.route_id: r for r in db.query(Route).all()}
    locs_by_id = {l.location_id: l for l in db.query(Location).all()}
    return {
        "metrics": state["metrics"],
        "trained_at": state["trained_at"],
        "dataset_rows": state["dataset_rows"],
        "predictions": [
            {
                "forecast_id": f.forecast_id,
                "route_code": routes_by_id[f.route_id].route_code if f.route_id in routes_by_id else None,
                "location_name": locs_by_id[f.location_id].name_en if f.location_id in locs_by_id else "",
                "location_type": locs_by_id[f.location_id].location_type if f.location_id in locs_by_id else "",
                "slot_hour": f.slot_hour,
                "slot_label": f.slot_label,
                "predicted_pax": f.predicted_pax,
                "calibrated_pax": f.calibrated_pax,
                "actual_pax": f.actual_pax,
                "surge_flag": f.surge_flag,
                "data_source": f.data_source,
            }
            for f in rows
        ],
    }


@router.post("/allocations/generate", tags=["Engine 2: OR-Tools Fleet Allocation"])
def generate_fleet_allocation(
    payload: AllocationGenerateRequest,
    db: Annotated[Session, Depends(get_db)],
    _user: Annotated[TokenPayload, Depends(require_roles("ADMIN", "RTO"))],
):
    """Run Google OR-Tools CP-SAT optimizer using Engine 1 forecasts."""
    return run_initial_allocation(
        db,
        total_available_buses=payload.total_available_buses,
        reserve_pct=payload.reserve_pct,
        planning_hour=payload.planning_hour,
        bus_seating_capacity=payload.bus_seating_capacity,
        apply_to_live_fleet=payload.apply_to_live_fleet,
    )


@router.get("/allocations/latest", tags=["Engine 2: OR-Tools Fleet Allocation"])
def get_latest_allocation(db: Annotated[Session, Depends(get_db)]):
    """Return the most recent Engine 2 OR-Tools fleet allocation and timetable slots."""
    batch = db.query(FleetAllocationBatch).order_by(FleetAllocationBatch.batch_id.desc()).first()
    if not batch:
        return None
    routes_by_id = {r.route_id: r for r in db.query(Route).all()}
    locs_by_id = {l.location_id: l for l in db.query(Location).all()}
    r_allocs = db.query(RouteAllocation).filter(RouteAllocation.batch_id == batch.batch_id).all()
    slots = db.query(TimetableSlot).filter(TimetableSlot.batch_id == batch.batch_id).limit(30).all()

    ghat_summary: dict[str, int] = {}
    terminal_summary: dict[str, int] = {}
    route_alloc_out = []
    for ra in r_allocs:
        r = routes_by_id.get(ra.route_id)
        if not r:
            continue
        dest = locs_by_id.get(r.destination_location_id)
        orig = locs_by_id.get(r.origin_location_id)
        if dest and dest.location_type == "GHAT":
            ghat_summary[dest.name_en] = ghat_summary.get(dest.name_en, 0) + ra.allocated_buses
        if orig and orig.location_type == "TEMP_TERMINAL":
            terminal_summary[orig.name_en] = terminal_summary.get(orig.name_en, 0) + ra.allocated_buses
        route_alloc_out.append(
            {
                "route_id": r.route_id,
                "route_code": r.route_code,
                "route_name_en": r.route_name_en,
                "tier": r.tier,
                "predicted_hourly_pax": ra.predicted_hourly_pax,
                "required_buses": ra.required_buses,
                "allocated_buses": ra.allocated_buses,
                "headway_min": ra.headway_min,
                "turnaround_min": ra.turnaround_min,
            }
        )

    return {
        "batch_id": batch.batch_id,
        "solver_status": batch.solver_status,
        "planning_hour": f"{batch.planning_hour:02d}:00 - {batch.planning_hour + 1:02d}:00",
        "total_available_buses": batch.total_available_buses,
        "allocated_buses": batch.allocated_buses,
        "reserve_buses": batch.reserve_buses,
        "unallocated_buses": batch.unallocated_buses,
        "route_allocations": route_alloc_out,
        "ghat_allocations": ghat_summary,
        "terminal_allocations": terminal_summary,
        "timetable_slots": [
            {
                "route_code": routes_by_id[s.route_id].route_code if s.route_id in routes_by_id else "",
                "bus_label": s.bus_label,
                "bay_number": s.bay_number,
                "departure_time": s.departure_time,
                "arrival_time": s.arrival_time,
                "slot_type": s.slot_type,
            }
            for s in slots
        ],
    }


@router.post("/reallocations/sweep", tags=["Shortage & Reallocation"])
def trigger_reallocation_sweep(
    db: Annotated[Session, Depends(get_db)],
    _user: Annotated[TokenPayload, Depends(require_roles("ADMIN", "RTO"))],
):
    """Run Engine 3 15-minute proactive sweep & effectiveness verification."""
    return run_periodic_reallocation_sweep(db)


@router.get("/kpis", tags=["Analytics"])
def get_kpis(db: Annotated[Session, Depends(get_db)]):
    """Compute all 9 live operational KPIs directly from database records."""
    buses = db.query(Bus).all()
    occs = db.query(OccupancySnapshot).all()
    queues = db.query(QueueRecord).all()
    alerts = db.query(ShortageAlert).all()
    approvals = db.query(OfficerApproval).all()
    routes = db.query(Route).all()

    active_buses = [b for b in buses if b.operational_status in ("ACTIVE", "OCCUPIED", "AVAILABLE")]
    avail_fleet = [b for b in buses if b.operational_status not in ("UNDER_MAINTENANCE", "OUT_OF_SERVICE")]
    active_occs = [o for o in occs if any(b.bus_id == o.bus_id for b in active_buses)]
    avg_occ = round(sum(o.occupancy_pct for o in active_occs) / len(active_occs), 1) if active_occs else 0.0
    empty_trips = sum(1 for o in active_occs if o.current_passengers == 0)
    empty_pct = round((empty_trips / len(active_occs)) * 100.0, 1) if active_occs else 0.0
    util_pct = round((len(active_buses) / len(avail_fleet)) * 100.0, 1) if avail_fleet else 0.0

    # Derive waiting time from latest queue per location & hourly route capacity
    latest_q_by_loc: dict[int, QueueRecord] = {}
    for q in sorted(queues, key=lambda x: x.recorded_at):
        latest_q_by_loc[q.location_id] = q
    avg_q_pax = sum(q.waiting_pax for q in latest_q_by_loc.values()) / max(1, len(latest_q_by_loc))
    avg_wait = round(max(1.5, (avg_q_pax / max(1, len(active_buses) * 0.45))), 1)

    turnaround_vals = [r.base_travel_min * 2 + 10 for r in routes]
    avg_turnaround = round(sum(turnaround_vals) / len(turnaround_vals), 1) if turnaround_vals else 0.0

    resp_vals = [a.response_min for a in approvals if a.response_min is not None]
    avg_resp = round(sum(resp_vals) / len(resp_vals), 1) if resp_vals else 0.0

    verified_approvals = [a for a in approvals if a.verified_at is not None and a.effectiveness_pct is not None]
    avg_clearance = round(
        sum(max(4.0, (100.0 - a.effectiveness_pct) * 0.25) for a in verified_approvals) / len(verified_approvals), 1
    ) if verified_approvals else 0.0

    compliant_routes = 0
    for r in routes:
        cnt = sum(1 for b in active_buses if b.current_route_id == r.route_id)
        if cnt >= r.min_required_buses:
            compliant_routes += 1
    compliance_pct = round((compliant_routes / len(routes)) * 100.0, 1) if routes else 100.0

    return {
        "avg_waiting_time_min": avg_wait,
        "avg_bus_occupancy_pct": avg_occ,
        "empty_trip_pct": empty_pct,
        "fleet_utilization_pct": util_pct,
        "queue_clearance_time_min": avg_clearance,
        "bus_turnaround_time_min": avg_turnaround,
        "reallocation_response_min": avg_resp,
        "hourly_passenger_throughput": sum(o.current_passengers for o in active_occs),
        "source_route_service_level_pct": compliance_pct,
        "open_shortage_alerts": sum(1 for a in alerts if a.status in ("PENDING", "UNDER_ANALYSIS", "RECOMMENDATION_GENERATED")),
        "dispatched_reallocations": sum(1 for a in alerts if a.status in ("DISPATCHED", "COMPLETED")),
    }


# ---------------------------------------------------------------------------
# Conductor Portal: Live Field Data, Shortage Alerts & Dispatch Updates
# ---------------------------------------------------------------------------
@router.get("/conductor/trip/current", tags=["Conductor Portal"])
def conductor_current_trip(
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[TokenPayload, Depends(require_roles("CONDUCTOR", "ADMIN", "RTO"))],
):
    bus_id = current_user.assigned_bus_id or 1
    bus = db.get(Bus, bus_id)
    if not bus:
        raise HTTPException(status_code=404, detail="Assigned bus not found")
    route = db.get(Route, bus.current_route_id) if bus.current_route_id else None
    occ = db.query(OccupancySnapshot).filter(OccupancySnapshot.bus_id == bus.bus_id).first()
    pax = occ.current_passengers if occ else 0
    occ_pct = occ.occupancy_pct if occ else 0.0
    occ_status = occ.occupancy_status if occ else "EMPTY"
    alert_st = occ.alert_state if occ else "NORMAL"

    notifications = (
        db.query(ConductorNotification)
        .filter(ConductorNotification.bus_id == bus.bus_id)
        .order_by(ConductorNotification.dispatched_at.desc())
        .limit(10)
        .all()
    )
    alerts_by_bus = (
        db.query(ShortageAlert)
        .filter(ShortageAlert.bus_id == bus.bus_id)
        .order_by(ShortageAlert.created_at.desc())
        .limit(5)
        .all()
    )

    return {
        "conductor_code": current_user.sub,
        "bus_id": bus.bus_id,
        "fleet_code": bus.fleet_code,
        "registration_no": bus.registration_no,
        "operational_status": bus.operational_status,
        "seating_capacity": bus.seating_capacity,
        "current_passengers": pax,
        "remaining_capacity": max(0, bus.seating_capacity - pax),
        "occupancy_pct": occ_pct,
        "occupancy_status": occ_status,
        "alert_state": alert_st,
        "current_location_name": bus.current_location_name or "On Route",
        "route": {
            "route_id": route.route_id,
            "route_code": route.route_code,
            "route_name_en": route.route_name_en,
            "origin_location_id": route.origin_location_id,
            "destination_location_id": route.destination_location_id,
        }
        if route
        else None,
        "dispatch_notifications": [
            {
                "notification_id": n.notification_id,
                "alert_id": n.alert_id,
                "bus_id": n.bus_id,
                "fleet_code": bus.fleet_code,
                "destination_name": n.destination_name,
                "reason": n.reason,
                "eta_minutes": n.eta_minutes,
                "approval_status": n.approval_status,
                "status": n.status,
                "dispatched_at": n.dispatched_at.isoformat(),
                "acknowledged_at": n.acknowledged_at.isoformat() if n.acknowledged_at else None,
                "arrived_at": n.arrived_at.isoformat() if n.arrived_at else None,
            }
            for n in notifications
        ],
        "submitted_alerts": [
            {
                "alert_id": al.alert_id,
                "waiting_passengers": al.waiting_passengers,
                "crowd_level": al.crowd_level,
                "severity_level": al.severity_level,
                "status": al.status,
                "created_at": al.created_at.isoformat(),
            }
            for al in alerts_by_bus
        ],
    }


@router.post("/conductor/occupancy", tags=["Conductor Portal"])
async def conductor_update_occupancy(
    payload: OccupancyUpdateRequest,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[TokenPayload, Depends(require_roles("CONDUCTOR", "ADMIN"))],
):
    bus_id = current_user.assigned_bus_id or 1
    bus = db.get(Bus, bus_id)
    if not bus:
        raise HTTPException(status_code=404, detail="Bus not found")
    occ = db.query(OccupancySnapshot).filter(OccupancySnapshot.bus_id == bus.bus_id).first()
    if not occ:
        occ = OccupancySnapshot(
            bus_id=bus.bus_id,
            current_passengers=0,
            occupancy_pct=0.0,
            occupancy_status="EMPTY",
            alert_state="NORMAL",
        )
        db.add(occ)

    if payload.occupancy_status:
        status_to_pct = {"EMPTY": 0.0, "PARTIALLY_EMPTY": 0.25, "PARTIALLY_FULL": 0.75, "FULL": 1.0}
        new_pax = int(round(bus.seating_capacity * status_to_pct[payload.occupancy_status]))
        occ_status = payload.occupancy_status
    else:
        new_pax = max(0, min(bus.crush_capacity, occ.current_passengers + payload.boarded_delta - payload.alighted_delta))
        pct_tmp = (new_pax / bus.seating_capacity) * 100.0
        occ_status = "EMPTY" if new_pax == 0 else ("PARTIALLY_EMPTY" if pct_tmp < 50 else ("PARTIALLY_FULL" if pct_tmp < 95 else "FULL"))

    occ_pct = round((new_pax / bus.seating_capacity) * 100.0, 1)
    alert_st = "FULL" if occ_status == "FULL" or occ_pct >= 100 else ("NEARLY_FULL" if occ_status == "PARTIALLY_FULL" or occ_pct >= 85 else "NORMAL")
    occ.current_passengers = new_pax
    occ.occupancy_pct = occ_pct
    occ.occupancy_status = occ_status
    occ.alert_state = alert_st
    if bus.operational_status in ("ACTIVE", "OCCUPIED", "AVAILABLE"):
        bus.operational_status = "OCCUPIED" if occ_status in ("FULL", "PARTIALLY_FULL") else "ACTIVE"

    if payload.waiting_passengers is not None:
        loc_id = payload.location_id or bus.home_terminal_id or 1
        q_crowd = payload.crowd_level or ("HIGH" if payload.waiting_passengers >= 100 else ("MEDIUM" if payload.waiting_passengers >= 40 else "LOW"))
        crowd = {"LOW": "GREEN", "MEDIUM": "YELLOW", "HIGH": "RED"}[q_crowd]
        db.add(
            QueueRecord(
                location_id=loc_id,
                route_id=bus.current_route_id,
                waiting_pax=payload.waiting_passengers,
                crowd_level=crowd,
                queue_crowd_level=q_crowd,
                is_estimate=True,
                source="CONDUCTOR",
            )
        )

    db.commit()
    await ws_manager.broadcast(
        "control-room",
        {
            "event": "occupancy_updated",
            "bus_id": bus.bus_id,
            "fleet_code": bus.fleet_code,
            "current_passengers": new_pax,
            "occupancy_pct": occ_pct,
            "occupancy_status": occ_status,
            "alert_state": alert_st,
        },
    )
    return {
        "bus_id": bus.bus_id,
        "current_passengers": new_pax,
        "remaining_capacity": max(0, bus.seating_capacity - new_pax),
        "occupancy_pct": occ_pct,
        "occupancy_status": occ_status,
        "alert_state": alert_st,
    }


@router.post("/conductor/notifications/{notification_id}/acknowledge", tags=["Conductor Portal"])
async def acknowledge_notification(
    notification_id: int,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[TokenPayload, Depends(require_roles("CONDUCTOR", "ADMIN"))],
):
    notif = db.get(ConductorNotification, notification_id)
    if not notif:
        raise HTTPException(status_code=404, detail="Notification not found")
    notif.status = "ACKNOWLEDGED"
    notif.acknowledged_at = datetime.now(timezone.utc)
    alert = db.get(ShortageAlert, notif.alert_id)
    if alert and alert.status == "DISPATCHED":
        alert.status = "EN_ROUTE"
    db.commit()
    await ws_manager.broadcast("control-room", {"event": "dispatch_acknowledged", "notification_id": notification_id, "alert_id": notif.alert_id})
    return {"notification_id": notif.notification_id, "status": notif.status}


@router.post("/conductor/notifications/{notification_id}/arrive", tags=["Conductor Portal"])
async def arrive_at_destination(
    notification_id: int,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[TokenPayload, Depends(require_roles("CONDUCTOR", "ADMIN"))],
):
    notif = db.get(ConductorNotification, notification_id)
    if not notif:
        raise HTTPException(status_code=404, detail="Notification not found")
    now = datetime.now(timezone.utc)
    notif.status = "ARRIVED"
    notif.arrived_at = now
    bus = db.get(Bus, notif.bus_id)
    dest = db.get(Location, notif.destination_location_id)
    if bus and dest:
        bus.operational_status = "ACTIVE"
        bus.current_lat = dest.lat
        bus.current_lng = dest.lng
        bus.current_location_name = f"Arrived at {dest.name_en}"
        bus.reassigned_eta_min = 0.0

    alert = db.get(ShortageAlert, notif.alert_id)
    if alert and bus:
        covered_ratio = bus.seating_capacity / max(1, alert.waiting_passengers)
        alert.status = "RESOLVED" if covered_ratio >= 0.45 else "PARTIALLY_RESOLVED"
        q_after = max(0, alert.waiting_passengers - bus.seating_capacity)
        approval = (
            db.query(OfficerApproval)
            .filter(OfficerApproval.alert_id == alert.alert_id)
            .order_by(OfficerApproval.decided_at.desc())
            .first()
        )
        if approval:
            approval.queue_after = q_after
            approval.effectiveness_pct = round(((alert.waiting_passengers - q_after) / max(1, alert.waiting_passengers)) * 100.0, 1)
            approval.verified_at = now

    db.commit()
    await ws_manager.broadcast("control-room", {"event": "reallocation_verified", "alert_id": notif.alert_id, "status": alert.status if alert else "RESOLVED"})
    return {"notification_id": notif.notification_id, "status": notif.status, "alert_status": alert.status if alert else None}


@router.post("/alerts/shortage", response_model=ShortageAlertOut, status_code=status.HTTP_201_CREATED, tags=["Shortage & Reallocation"])
async def submit_shortage_alert(
    payload: ShortageAlertCreate,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[TokenPayload, Depends(require_roles("CONDUCTOR", "RTO", "ADMIN"))],
):
    bus_id = current_user.assigned_bus_id or 1
    bus = db.get(Bus, bus_id)
    if not bus:
        raise HTTPException(status_code=404, detail="Bus not found")
    route = db.get(Route, bus.current_route_id) if bus.current_route_id else db.query(Route).first()
    if not route:
        raise HTTPException(status_code=404, detail="Route not found")

    loc_id = payload.location_id or route.origin_location_id
    loc = db.get(Location, loc_id)
    if not loc:
        raise HTTPException(status_code=404, detail="Location not found")

    occ = db.query(OccupancySnapshot).filter(OccupancySnapshot.bus_id == bus.bus_id).first()
    curr_occ = occ.current_passengers if occ else 0
    occ_status = payload.occupancy_status or (occ.occupancy_status if occ else "PARTIALLY_FULL")
    rem_cap = max(0, bus.seating_capacity - curr_occ)
    sev_score, sev_level = compute_shortage_severity(
        payload.waiting_passengers,
        bus.seating_capacity,
        rem_cap,
        crowd_level=payload.crowd_level,
        occupancy_status=occ_status,
    )

    conductor = db.query(Conductor).filter(Conductor.employee_code == current_user.sub).first()
    alert = ShortageAlert(
        bus_id=bus.bus_id,
        conductor_id=conductor.conductor_id if conductor else None,
        conductor_code=current_user.sub,
        location_id=loc.location_id,
        location_name=loc.name_en,
        route_id=route.route_id,
        current_occupancy=curr_occ,
        occupancy_status=occ_status,
        remaining_capacity=rem_cap,
        waiting_passengers=payload.waiting_passengers,
        crowd_level=payload.crowd_level,
        notes=payload.notes,
        severity_score=sev_score,
        severity_level=sev_level,
        status="PENDING",
    )
    db.add(alert)
    db.flush()

    crowd = {"LOW": "GREEN", "MEDIUM": "YELLOW", "HIGH": "RED"}[payload.crowd_level]
    db.add(
        QueueRecord(
            location_id=loc.location_id,
            route_id=route.route_id,
            waiting_pax=payload.waiting_passengers,
            crowd_level=crowd,
            queue_crowd_level=payload.crowd_level,
            is_estimate=True,
            source="CONDUCTOR",
        )
    )

    recs = generate_reallocation_recommendations(db, alert)
    db.commit()
    db.refresh(alert)

    out = ShortageAlertOut(
        alert_id=alert.alert_id,
        bus_id=alert.bus_id,
        bus_fleet_code=bus.fleet_code,
        conductor_code=alert.conductor_code,
        location_id=alert.location_id,
        location_name=alert.location_name,
        route_id=alert.route_id,
        route_code=route.route_code,
        current_occupancy=alert.current_occupancy,
        occupancy_status=alert.occupancy_status,
        remaining_capacity=alert.remaining_capacity,
        waiting_passengers=alert.waiting_passengers,
        crowd_level=alert.crowd_level,
        notes=alert.notes,
        severity_score=alert.severity_score,
        severity_level=alert.severity_level,
        status=alert.status,
        created_at=alert.created_at.isoformat(),
        recommendations=[
            ReallocationRecOut(
                rec_id=r.rec_id,
                recommended_bus_id=r.recommended_bus_id,
                bus_fleet_code=r.bus_fleet_code,
                bus_registration_no=r.bus_registration_no,
                occupancy_status=r.occupancy_status,
                current_bus_location=r.current_bus_location,
                destination_location_id=r.destination_location_id,
                proposed_destination=r.proposed_destination,
                distance_km=r.distance_km,
                source_route_impact=r.source_route_impact,
                source_min_lock_passed=r.source_min_lock_passed,
                eta_minutes=r.eta_minutes,
                utility_score=r.utility_score,
                reason=r.reason,
                rank_order=r.rank_order,
                is_selected=r.is_selected,
            )
            for r in recs
        ],
    )
    await ws_manager.broadcast("control-room", {"event": "shortage_alert_created", "alert": out.model_dump()})
    return out


# ---------------------------------------------------------------------------
# Admin/RTO Reallocation Approval & History
# ---------------------------------------------------------------------------
@router.get("/reallocations/alerts", response_model=list[ShortageAlertOut], tags=["Shortage & Reallocation"])
def list_shortage_alerts(
    db: Annotated[Session, Depends(get_db)],
    _user: Annotated[TokenPayload, Depends(require_roles("ADMIN", "RTO", "CONDUCTOR"))],
):
    alerts = db.query(ShortageAlert).order_by(ShortageAlert.created_at.desc()).all()
    buses_by_id = {b.bus_id: b for b in db.query(Bus).all()}
    routes_by_id = {r.route_id: r for r in db.query(Route).all()}

    results: list[ShortageAlertOut] = []
    for al in alerts:
        recs = (
            db.query(ReallocationRecommendation)
            .filter(ReallocationRecommendation.alert_id == al.alert_id)
            .order_by(ReallocationRecommendation.rank_order)
            .all()
        )
        bus = buses_by_id.get(al.bus_id)
        route = routes_by_id.get(al.route_id)
        results.append(
            ShortageAlertOut(
                alert_id=al.alert_id,
                bus_id=al.bus_id,
                bus_fleet_code=bus.fleet_code if bus else f"BUS-{al.bus_id}",
                conductor_code=al.conductor_code,
                location_id=al.location_id,
                location_name=al.location_name,
                route_id=al.route_id,
                route_code=route.route_code if route else "",
                current_occupancy=al.current_occupancy,
                occupancy_status=al.occupancy_status,
                remaining_capacity=al.remaining_capacity,
                waiting_passengers=al.waiting_passengers,
                crowd_level=al.crowd_level,
                notes=al.notes,
                severity_score=al.severity_score,
                severity_level=al.severity_level,
                status=al.status,
                created_at=al.created_at.isoformat(),
                recommendations=[
                    ReallocationRecOut(
                        rec_id=r.rec_id,
                        recommended_bus_id=r.recommended_bus_id,
                        bus_fleet_code=r.bus_fleet_code,
                        bus_registration_no=r.bus_registration_no,
                        occupancy_status=r.occupancy_status,
                        current_bus_location=r.current_bus_location,
                        destination_location_id=r.destination_location_id,
                        proposed_destination=r.proposed_destination,
                        distance_km=r.distance_km,
                        source_route_impact=r.source_route_impact,
                        source_min_lock_passed=r.source_min_lock_passed,
                        eta_minutes=r.eta_minutes,
                        utility_score=r.utility_score,
                        reason=r.reason,
                        rank_order=r.rank_order,
                        is_selected=r.is_selected,
                    )
                    for r in recs
                ],
            )
        )
    return results


@router.post("/reallocations/{alert_id}/decision", tags=["Shortage & Reallocation"])
async def decide_reallocation(
    alert_id: int,
    payload: OfficerDecisionRequest,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[TokenPayload, Depends(require_roles("ADMIN", "RTO"))],
):
    alert = db.get(ShortageAlert, alert_id)
    if not alert:
        raise HTTPException(status_code=404, detail="Shortage alert not found")

    recs = db.query(ReallocationRecommendation).filter(ReallocationRecommendation.alert_id == alert_id).all()
    chosen_rec = next((r for r in recs if r.rec_id == payload.selected_rec_id), None) or (recs[0] if recs else None)
    dispatched_bus_id = payload.modified_bus_id or (chosen_rec.recommended_bus_id if chosen_rec else None)

    if payload.decision == "REJECTED":
        alert.status = "REJECTED"
        approval = OfficerApproval(
            alert_id=alert.alert_id,
            rec_id=chosen_rec.rec_id if chosen_rec else None,
            officer_code=current_user.sub,
            decision="REJECTED",
            notes=payload.notes or "Rejected by Control Room",
        )
        db.add(approval)
        db.commit()
        return {"alert_id": alert.alert_id, "status": alert.status, "decision": "REJECTED"}

    if not dispatched_bus_id:
        raise HTTPException(status_code=400, detail="No eligible bus available to dispatch")

    bus = db.get(Bus, dispatched_bus_id)
    if not bus:
        raise HTTPException(status_code=404, detail="Selected bus not found")
    if bus.operational_status in ("REASSIGNED", "OUT_OF_SERVICE", "UNDER_MAINTENANCE", "CHARGING"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Bus {bus.fleet_code} is no longer available ({bus.operational_status}). Please select another bus.",
        )

    dest_loc_id = payload.modified_location_id or alert.location_id
    dest_loc = db.get(Location, dest_loc_id)
    dest_name = dest_loc.name_en if dest_loc else alert.location_name
    eta_min = chosen_rec.eta_minutes if chosen_rec else 8.0

    bus.current_route_id = alert.route_id
    bus.operational_status = "REASSIGNED"
    bus.reassigned_dest_id = dest_loc_id
    bus.reassigned_eta_min = eta_min
    bus.current_location_name = f"En route to {dest_name}"
    alert.status = "DISPATCHED"

    alert_created = alert.created_at
    if alert_created.tzinfo is None:
        alert_created = alert_created.replace(tzinfo=timezone.utc)
    resp_min = round(max(0.1, (datetime.now(timezone.utc) - alert_created).total_seconds() / 60.0), 2)

    db.add(Trip(route_id=alert.route_id, bus_id=bus.bus_id, trip_status="REROUTED", is_reallocated=True))
    approval = OfficerApproval(
        alert_id=alert.alert_id,
        rec_id=chosen_rec.rec_id if chosen_rec else None,
        officer_code=current_user.sub,
        decision=payload.decision,
        selected_bus_id=bus.bus_id,
        notes=payload.notes or f"Dispatched {bus.fleet_code} to {dest_name}",
        response_min=resp_min,
        queue_before=alert.waiting_passengers,
    )
    db.add(approval)

    assigned_staff = (
        db.query(StaffUser)
        .filter(StaffUser.assigned_bus_id == bus.bus_id, StaffUser.role == "CONDUCTOR")
        .first()
    )
    target_conductor_code = assigned_staff.employee_code if assigned_staff else f"CON-{bus.bus_id:03d}"
    reason_text = payload.notes or (
        chosen_rec.reason
        if chosen_rec
        else f"Shortage support at {dest_name} ({alert.waiting_passengers} waiting, {alert.crowd_level} crowd)"
    )
    notif = ConductorNotification(
        alert_id=alert.alert_id,
        bus_id=bus.bus_id,
        conductor_code=target_conductor_code,
        destination_location_id=dest_loc_id,
        destination_name=dest_name,
        reason=reason_text,
        eta_minutes=eta_min,
        approval_status=payload.decision,
        status="SENT",
    )
    db.add(notif)
    db.commit()
    db.refresh(notif)

    dispatch_msg = {
        "event": "dispatch_instruction",
        "notification_id": notif.notification_id,
        "alert_id": alert.alert_id,
        "bus_id": bus.bus_id,
        "fleet_code": bus.fleet_code,
        "conductor_code": target_conductor_code,
        "target_location": dest_name,
        "eta_minutes": eta_min,
        "reason": reason_text,
        "route_id": alert.route_id,
        "decision": payload.decision,
        "notes": approval.notes,
        "dispatched_at": notif.dispatched_at.isoformat(),
    }
    await ws_manager.broadcast(f"bus:{bus.bus_id}", dispatch_msg)
    await ws_manager.broadcast(f"bus:{alert.bus_id}", dispatch_msg)
    await ws_manager.broadcast("control-room", dispatch_msg)
    return {
        "alert_id": alert.alert_id,
        "status": alert.status,
        "dispatched_bus": bus.fleet_code,
        "notified_conductor": target_conductor_code,
        "notification_id": notif.notification_id,
        "decision": payload.decision,
    }


@router.post("/reallocations/{alert_id}/complete", tags=["Shortage & Reallocation"])
def complete_reallocation(
    alert_id: int,
    db: Annotated[Session, Depends(get_db)],
    _user: Annotated[TokenPayload, Depends(require_roles("ADMIN", "RTO"))],
):
    alert = db.get(ShortageAlert, alert_id)
    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found")
    alert.status = "COMPLETED"
    db.commit()
    return {"alert_id": alert.alert_id, "status": "COMPLETED"}


# ---------------------------------------------------------------------------
# Incidents & Breakdowns
# ---------------------------------------------------------------------------
@router.get("/incidents", tags=["Incidents"])
def list_incidents(db: Annotated[Session, Depends(get_db)]):
    buses = {b.bus_id: b.fleet_code for b in db.query(Bus).all()}
    rows = db.query(Incident).order_by(Incident.reported_at.desc()).all()
    return [
        {
            "incident_id": i.incident_id,
            "incident_type": i.incident_type,
            "bus_id": i.bus_id,
            "fleet_code": buses.get(i.bus_id) if i.bus_id else None,
            "route_id": i.route_id,
            "reported_by": i.reported_by,
            "description": i.description,
            "severity": i.severity,
            "status": i.status,
            "reported_at": i.reported_at.isoformat(),
        }
        for i in rows
    ]


@router.post("/incidents", status_code=status.HTTP_201_CREATED, tags=["Incidents"])
async def create_incident(
    payload: IncidentCreate,
    db: Annotated[Session, Depends(get_db)],
    current_user: Annotated[TokenPayload, Depends(require_roles("CONDUCTOR", "DRIVER", "ADMIN", "RTO"))],
):
    bus_id = payload.bus_id or current_user.assigned_bus_id
    if payload.incident_type == "BREAKDOWN" and bus_id:
        bus = db.get(Bus, bus_id)
        if bus:
            bus.operational_status = "OUT_OF_SERVICE"
    inc = Incident(
        incident_type=payload.incident_type,
        bus_id=bus_id,
        route_id=payload.route_id,
        reported_by=current_user.sub,
        description=payload.description,
        severity=payload.severity,
        status="OPEN",
    )
    db.add(inc)
    db.commit()
    db.refresh(inc)
    await ws_manager.broadcast(
        "control-room",
        {"event": "incident_reported", "incident_id": inc.incident_id, "incident_type": inc.incident_type, "severity": inc.severity},
    )
    return {"incident_id": inc.incident_id, "status": inc.status}


@router.post("/incidents/{incident_id}/resolve", tags=["Incidents"])
def resolve_incident(
    incident_id: int,
    db: Annotated[Session, Depends(get_db)],
    _user: Annotated[TokenPayload, Depends(require_roles("ADMIN", "RTO"))],
):
    inc = db.get(Incident, incident_id)
    if not inc:
        raise HTTPException(status_code=404, detail="Incident not found")
    inc.status = "RESOLVED"
    db.commit()
    return {"incident_id": inc.incident_id, "status": "RESOLVED"}


# ---------------------------------------------------------------------------
# Pilgrim Portal: Journey Planning, Bus Discovery & Live Bus Details
# ---------------------------------------------------------------------------
@router.get("/pilgrim/summary", tags=["Pilgrim Portal (Public)"])
def pilgrim_summary(
    db: Annotated[Session, Depends(get_db)],
    lat: float = Query(default=17.0005),
    lng: float = Query(default=81.7725),
    lang: str = Query(default="en", pattern="^(en|te)$"),
):
    """Public zero-PII bilingual summary of ghat crowd status and nearest boarding bays."""
    ghats = db.query(Location).join(Ghat, Ghat.ghat_id == Location.location_id).all()
    terminals = db.query(Location).join(TemporaryTerminal, TemporaryTerminal.terminal_id == Location.location_id).all()

    nearest_terms = sorted(
        [
            {
                "location_id": t.location_id,
                "name": t.name_te if lang == "te" else t.name_en,
                "distance_km": haversine_km(lat, lng, t.lat, t.lng),
                "total_bays": t.temporary_terminal.total_bays if t.temporary_terminal else 0,
                "bays": [
                    {"bay_number": b.bay_number, "status": b.status}
                    for b in (t.temporary_terminal.bays if t.temporary_terminal else [])
                ],
            }
            for t in terminals
        ],
        key=lambda x: x["distance_km"],
    )[:3]

    ghat_crowd = [
        {
            "location_id": g.location_id,
            "name": g.name_te if lang == "te" else g.name_en,
            "crowd_status": g.ghat.crowd_status if g.ghat else "GREEN",
            "distance_km": haversine_km(lat, lng, g.lat, g.lng),
        }
        for g in ghats
    ]

    return {
        "is_simulated": get_settings().demo_simulation_mode,
        "lang": lang,
        "nearest_terminals": nearest_terms,
        "ghat_crowd": ghat_crowd,
    }


@router.get("/pilgrim/discover", tags=["Pilgrim Portal (Public)"])
def pilgrim_discover_buses(
    db: Annotated[Session, Depends(get_db)],
    origin_id: int | None = Query(default=None),
    dest_id: int = Query(...),
    lat: float = Query(default=17.0005),
    lng: float = Query(default=81.7725),
    lang: str = Query(default="en", pattern="^(en|te)$"),
):
    """Discover suitable buses connecting BOTH selected source and destination in directional stop order."""
    dest_loc = db.get(Location, dest_id)
    if not dest_loc:
        raise HTTPException(status_code=404, detail="Destination not found")

    if origin_id:
        orig_loc = db.get(Location, origin_id)
        if not orig_loc:
            raise HTTPException(status_code=404, detail="Origin not found")
    else:
        all_locs = db.query(Location).filter(Location.is_active.is_(True)).all()
        orig_loc = min(all_locs, key=lambda l: haversine_km(lat, lng, l.lat, l.lng))

    if orig_loc.location_id == dest_loc.location_id:
        return {
            "origin": _serialize_location(orig_loc),
            "destination": _serialize_location(dest_loc),
            "connection_status": "SAME_LOCATION",
            "status_message": "Source and destination cannot be the same location.",
            "available_buses": [],
        }

    routes = {r.route_id: r for r in db.query(Route).all()}
    locs_by_id = {l.location_id: l for l in db.query(Location).all()}
    occ_by_bus = {o.bus_id: o for o in db.query(OccupancySnapshot).all()}

    stops_by_route: dict[int, list[RouteStop]] = {}
    for st in db.query(RouteStop).order_by(RouteStop.route_id, RouteStop.stop_order).all():
        stops_by_route.setdefault(st.route_id, []).append(st)

    for rid, r in routes.items():
        if rid not in stops_by_route:
            stops_by_route[rid] = [
                RouteStop(route_id=rid, location_id=r.origin_location_id, stop_order=1, travel_min_from_origin=0),
                RouteStop(route_id=rid, location_id=r.destination_location_id, stop_order=2, travel_min_from_origin=r.base_travel_min),
            ]

    active_buses = (
        db.query(Bus)
        .filter(Bus.operational_status.in_(["ACTIVE", "OCCUPIED", "AVAILABLE", "REASSIGNED"]))
        .all()
    )
    eligible_buses_by_route: dict[int, list[Bus]] = {}
    for b in active_buses:
        if not b.current_route_id:
            continue
        occ = occ_by_bus.get(b.bus_id)
        if occ and (occ.occupancy_status == "FULL" or occ.current_passengers >= b.seating_capacity):
            continue
        eligible_buses_by_route.setdefault(b.current_route_id, []).append(b)

    def _build_service_item(
        b: Bus,
        r: Route,
        board_stop: RouteStop,
        drop_stop: RouteStop,
        conn_type: str,
        transfer_note: str | None = None,
    ) -> dict:
        board_loc = locs_by_id[board_stop.location_id]
        drop_loc = locs_by_id[drop_stop.location_id]
        has_gps = b.current_lat is not None and b.current_lng is not None
        if has_gps:
            dist_to_board = haversine_km(b.current_lat, b.current_lng, board_loc.lat, board_loc.lng)
            speed = b.speed_kmph if b.speed_kmph and b.speed_kmph > 5 else 26.0
            eta_min = max(1, round((dist_to_board / speed) * 60.0))
        else:
            dist_to_board = None
            eta_min = None

        occ = occ_by_bus.get(b.bus_id)
        curr_pax = occ.current_passengers if occ else 0
        rem_seats = max(0, b.seating_capacity - curr_pax)
        occ_pct = occ.occupancy_pct if occ else 0.0
        occ_status = occ.occupancy_status if occ else "PARTIALLY_EMPTY"

        seg_stops = [
            {
                "location_id": st.location_id,
                "name": locs_by_id[st.location_id].name_te if lang == "te" else locs_by_id[st.location_id].name_en,
                "lat": locs_by_id[st.location_id].lat,
                "lng": locs_by_id[st.location_id].lng,
                "stop_order": st.stop_order,
            }
            for st in stops_by_route[r.route_id]
            if board_stop.stop_order <= st.stop_order <= drop_stop.stop_order
        ]

        return {
            "bus_id": b.bus_id,
            "fleet_code": b.fleet_code,
            "registration_no": b.registration_no,
            "bus_type": b.bus_type,
            "route_id": r.route_id,
            "route_code": r.route_code,
            "route_name": r.route_name_te if lang == "te" else r.route_name_en,
            "boarding_station": board_loc.name_te if lang == "te" else board_loc.name_en,
            "boarding_lat": board_loc.lat,
            "boarding_lng": board_loc.lng,
            "destination": drop_loc.name_te if lang == "te" else drop_loc.name_en,
            "destination_lat": drop_loc.lat,
            "destination_lng": drop_loc.lng,
            "current_location": b.current_location_name or (board_loc.name_te if lang == "te" else board_loc.name_en),
            "current_lat": b.current_lat,
            "current_lng": b.current_lng,
            "has_gps": has_gps,
            "distance_to_boarding_km": dist_to_board,
            "distance_from_pilgrim_km": haversine_km(orig_loc.lat, orig_loc.lng, board_loc.lat, board_loc.lng),
            "eta_minutes": eta_min,
            "expected_journey_min": max(3, drop_stop.travel_min_from_origin - board_stop.travel_min_from_origin),
            "available_seats": rem_seats,
            "seating_capacity": b.seating_capacity,
            "occupancy_pct": occ_pct,
            "occupancy_status": occ_status,
            "intermediate_stops": seg_stops,
            "route_geojson": [[s["lat"], s["lng"]] for s in seg_stops],
            "connection_type": conn_type,
            "transfer_note": transfer_note,
            "is_direct": conn_type == "DIRECT",
        }

    services = []
    for rid, stops in stops_by_route.items():
        stop_map = {st.location_id: st for st in stops}
        if orig_loc.location_id in stop_map and dest_loc.location_id in stop_map:
            o_st = stop_map[orig_loc.location_id]
            d_st = stop_map[dest_loc.location_id]
            if o_st.stop_order < d_st.stop_order:
                for b in eligible_buses_by_route.get(rid, []):
                    services.append(_build_service_item(b, routes[rid], o_st, d_st, "DIRECT"))

    if not services:
        leg1_candidates = []
        leg2_candidates = []
        for rid, stops in stops_by_route.items():
            if not eligible_buses_by_route.get(rid):
                continue
            stop_map = {st.location_id: st for st in stops}
            if orig_loc.location_id in stop_map:
                o_st = stop_map[orig_loc.location_id]
                for st in stops:
                    if st.stop_order > o_st.stop_order:
                        leg1_candidates.append((rid, o_st, st))
            if dest_loc.location_id in stop_map:
                d_st = stop_map[dest_loc.location_id]
                for st in stops:
                    if st.stop_order < d_st.stop_order:
                        leg2_candidates.append((rid, st, d_st))

        seen_pairs = set()
        for r1, o1, hub1 in leg1_candidates:
            for r2, hub2, d2 in leg2_candidates:
                if hub1.location_id == hub2.location_id and r1 != r2 and (r1, r2, hub1.location_id) not in seen_pairs:
                    seen_pairs.add((r1, r2, hub1.location_id))
                    hub_loc = locs_by_id[hub1.location_id]
                    hub_name = hub_loc.name_te if lang == "te" else hub_loc.name_en
                    note = f"Transfer at {hub_name} → {routes[r2].route_code}"
                    for b in eligible_buses_by_route[r1][:2]:
                        services.append(_build_service_item(b, routes[r1], o1, hub1, "TRANSFER", transfer_note=note))

    services.sort(key=lambda s: (0 if s["is_direct"] else 1, s["eta_minutes"] if s["eta_minutes"] is not None else 999))

    if not services:
        conn_status = "NO_SERVICE"
        status_msg = "No direct bus service is currently available for this journey."
    elif any(s["is_direct"] for s in services):
        conn_status = "DIRECT"
        status_msg = f"{len(services)} direct bus service(s) found."
    else:
        conn_status = "TRANSFER"
        status_msg = "No direct bus available. Showing valid connecting transfer services."

    return {
        "origin": _serialize_location(orig_loc),
        "destination": _serialize_location(dest_loc),
        "connection_status": conn_status,
        "status_message": status_msg,
        "available_buses": services,
    }


@router.post("/pilgrim/voice-transcribe", tags=["Pilgrim Portal (Public)"])
async def pilgrim_voice_transcribe(
    audio: UploadFile = File(...),
    lang: str = Form(default="en"),
):
    """Transcribe recorded WAV audio (fallback when browser SpeechRecognition hits network error)."""
    locale_map = {"en": "en-IN", "te": "te-IN", "hi": "hi-IN"}
    locale = locale_map.get(lang, "en-IN")
    raw_bytes = await audio.read()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Empty audio recording")

    recognizer = sr.Recognizer()
    try:
        with sr.AudioFile(io.BytesIO(raw_bytes)) as source:
            audio_data = recognizer.record(source)
        text = recognizer.recognize_google(audio_data, language=locale)
        return {"transcript": text, "lang": lang}
    except sr.UnknownValueError:
        return {"transcript": "", "lang": lang, "error": "Could not hear clearly. Please speak again."}
    except sr.RequestError as exc:
        raise HTTPException(status_code=503, detail=f"Speech transcription service unavailable: {exc}") from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid audio format: {exc}") from exc


@router.post("/pilgrim/voice-search", tags=["Pilgrim Portal (Public)"])
def pilgrim_voice_search(
    payload: VoiceSearchRequest,
    db: Annotated[Session, Depends(get_db)],
):
    """Parse natural-language voice/text request and reuse pilgrim_discover_buses on live DB data."""
    detected_lang = detect_query_language(payload.query, payload.lang)
    parsed = parse_voice_intent(
        db,
        query=payload.query,
        explicit_origin_id=payload.origin_id,
        explicit_dest_id=payload.dest_id,
    )
    origin_loc = parsed["origin_loc"]
    dest_loc = parsed["dest_loc"]
    needs_gps = parsed["needs_gps"]
    wants_nearest_ghat = parsed["wants_nearest_ghat"]
    locations = parsed["locations"]

    if wants_nearest_ghat and not dest_loc:
        if payload.gps_granted and payload.lat is not None and payload.lng is not None:
            dest_loc = resolve_nearest_ghat(locations, payload.lat, payload.lng)
        elif origin_loc:
            dest_loc = resolve_nearest_ghat(locations, origin_loc.lat, origin_loc.lng)
        else:
            return {
                "status": "NEED_GPS",
                "needs_gps": True,
                "detected_lang": detected_lang,
                "origin": None,
                "destination": None,
                "spoken_summary": build_voice_prompt("need_gps", detected_lang),
                "discovery": None,
            }

    if needs_gps and not origin_loc and (not payload.gps_granted or payload.lat is None or payload.lng is None):
        return {
            "status": "NEED_GPS",
            "needs_gps": True,
            "detected_lang": detected_lang,
            "origin": None,
            "destination": _serialize_location(dest_loc) if dest_loc else None,
            "spoken_summary": build_voice_prompt("need_gps", detected_lang),
            "discovery": None,
        }

    if not origin_loc and not needs_gps and dest_loc:
        dest_name = dest_loc.name_te if detected_lang == "te" else dest_loc.name_en
        return {
            "status": "NEED_ORIGIN",
            "needs_gps": False,
            "detected_lang": detected_lang,
            "origin": None,
            "destination": _serialize_location(dest_loc),
            "spoken_summary": build_voice_prompt("need_origin", detected_lang, dest_name=dest_name),
            "discovery": None,
        }

    if origin_loc and not dest_loc:
        loc_name = origin_loc.name_te if detected_lang == "te" else origin_loc.name_en
        return {
            "status": "NEED_DESTINATION",
            "needs_gps": False,
            "detected_lang": detected_lang,
            "origin": _serialize_location(origin_loc),
            "destination": None,
            "spoken_summary": build_voice_prompt("need_destination", detected_lang, loc_name=loc_name),
            "discovery": None,
        }

    if not dest_loc:
        return {
            "status": "CLARIFY",
            "needs_gps": False,
            "detected_lang": detected_lang,
            "origin": None,
            "destination": None,
            "spoken_summary": build_voice_prompt("clarify", detected_lang),
            "discovery": None,
        }

    api_lang = "te" if detected_lang == "te" else "en"
    discovery = pilgrim_discover_buses(
        db=db,
        origin_id=origin_loc.location_id if origin_loc else None,
        dest_id=dest_loc.location_id,
        lat=payload.lat if payload.lat is not None else 17.0005,
        lng=payload.lng if payload.lng is not None else 81.7725,
        lang=api_lang,
    )
    spoken = build_spoken_summary(discovery, detected_lang)
    return {
        "status": "OK",
        "needs_gps": False,
        "detected_lang": detected_lang,
        "origin": discovery["origin"],
        "destination": discovery["destination"],
        "spoken_summary": spoken,
        "discovery": discovery,
    }


@router.get("/pilgrim/buses/{bus_id}", tags=["Pilgrim Portal (Public)"])
def pilgrim_bus_detail(
    bus_id: int,
    db: Annotated[Session, Depends(get_db)],
    lang: str = Query(default="en", pattern="^(en|te)$"),
):
    bus = db.get(Bus, bus_id)
    if not bus or not bus.current_route_id:
        raise HTTPException(status_code=404, detail="Active bus not found")
    route = db.get(Route, bus.current_route_id)
    orig = db.get(Location, route.origin_location_id)
    dest = db.get(Location, route.destination_location_id)
    occ = db.query(OccupancySnapshot).filter(OccupancySnapshot.bus_id == bus.bus_id).first()
    b_lat = bus.current_lat if bus.current_lat is not None else orig.lat
    b_lng = bus.current_lng if bus.current_lng is not None else orig.lng
    dist_board = haversine_km(b_lat, b_lng, orig.lat, orig.lng)
    eta_min = max(2, round((dist_board / 26.0) * 60.0))

    return {
        "bus_id": bus.bus_id,
        "fleet_code": bus.fleet_code,
        "registration_no": bus.registration_no,
        "route_code": route.route_code,
        "route_name": route.route_name_te if lang == "te" else route.route_name_en,
        "boarding_station": orig.name_te if lang == "te" else orig.name_en,
        "destination": dest.name_te if lang == "te" else dest.name_en,
        "intermediate_stops": [orig.name_en, "Godavari Corridor Checkpoint", dest.name_en],
        "current_lat": b_lat,
        "current_lng": b_lng,
        "distance_to_boarding_km": dist_board,
        "eta_minutes": eta_min,
        "available_seats": max(0, bus.seating_capacity - (occ.current_passengers if occ else 0)),
        "seating_capacity": bus.seating_capacity,
        "occupancy_pct": occ.occupancy_pct if occ else 0.0,
        "route_geojson": route.route_geojson,
        "is_simulated": bus.is_simulated,
    }


# ---------------------------------------------------------------------------
# WebSockets
# ---------------------------------------------------------------------------
@router.post("/telemetry/gps", tags=["GPS Telemetry"])
async def ingest_gps_telemetry(
    payload: GpsTelemetryIn,
    db: Annotated[Session, Depends(get_db)],
    _user: Annotated[TokenPayload, Depends(require_roles("DRIVER", "CONDUCTOR", "ADMIN", "RTO"))],
):
    """Ingest live GPS coordinates for a bus and broadcast updates to Control Room & Pilgrim portals."""
    bus = db.get(Bus, payload.bus_id)
    if not bus:
        raise HTTPException(status_code=404, detail="Bus not found")
    now = datetime.now(timezone.utc)
    bus.current_lat = payload.lat
    bus.current_lng = payload.lng
    bus.speed_kmph = payload.speed_kmph
    bus.last_gps_at = now
    db.add(
        GpsTelemetry(
            bus_id=bus.bus_id,
            lat=payload.lat,
            lng=payload.lng,
            geom=f"SRID=4326;POINT({payload.lng} {payload.lat})",
            speed_kmph=payload.speed_kmph,
            recorded_at=now,
            is_simulated=False,
        )
    )
    db.commit()
    batch_msg = {
        "event": "gps_batch",
        "timestamp": now.isoformat(),
        "buses": [
            {
                "bus_id": bus.bus_id,
                "fleet_code": bus.fleet_code,
                "lat": payload.lat,
                "lng": payload.lng,
                "speed_kmph": payload.speed_kmph,
                "last_gps_at": now.isoformat(),
            }
        ],
    }
    await ws_manager.broadcast("control-room", batch_msg)
    await ws_manager.broadcast("pilgrim", batch_msg)
    return {"bus_id": bus.bus_id, "lat": payload.lat, "lng": payload.lng, "recorded_at": now.isoformat()}


@router.post("/pilgrim/post-bath/requests", status_code=status.HTTP_201_CREATED, tags=["Post-Bath Shuttles"])
async def create_post_bath_request(payload: PostBathRequestIn, db: Annotated[Session, Depends(get_db)]):
    """Submit anonymous (zero-PII) post-bath onward shuttle request."""
    try:
        res = submit_post_bath_request(
            db,
            origin_ghat_id=payload.origin_ghat_id,
            destination_location_id=payload.destination_location_id,
            group_size=payload.group_size,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    await ws_manager.broadcast("control-room", {"event": "post_bath_updated", "cluster": res})
    await ws_manager.broadcast("pilgrim", {"event": "post_bath_updated", "cluster": res})
    return res


@router.get("/pilgrim/post-bath/shuttles", tags=["Post-Bath Shuttles"])
def get_pilgrim_post_bath_shuttles(
    db: Annotated[Session, Depends(get_db)],
    lang: str = Query(default="en", pattern="^(en|te)$"),
):
    """Public list of aggregating and dispatched post-bath return shuttles."""
    return list_post_bath_clusters(db, lang=lang)


@router.get("/post-bath/clusters", tags=["Post-Bath Shuttles"])
def get_admin_post_bath_clusters(
    db: Annotated[Session, Depends(get_db)],
    _user: Annotated[TokenPayload, Depends(require_roles("ADMIN", "RTO"))],
):
    """Admin/RTO view of grouped post-bath demand clusters and suggested buses."""
    return list_post_bath_clusters(db, lang="en")


@router.post("/post-bath/shuttles/dispatch", tags=["Post-Bath Shuttles"])
async def admin_dispatch_post_bath_shuttle(
    payload: PostBathShuttleDispatchIn,
    db: Annotated[Session, Depends(get_db)],
    _user: Annotated[TokenPayload, Depends(require_roles("ADMIN", "RTO"))],
):
    """Dispatch an eligible bus for a post-bath shuttle cluster and notify its conductor."""
    try:
        res = dispatch_post_bath_shuttle(db, shuttle_id=payload.shuttle_id, bus_id=payload.bus_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    dispatch_msg = {
        "event": "dispatch_instruction",
        "notification_id": res["notification_id"],
        "bus_id": res["bus_id"],
        "fleet_code": res["fleet_code"],
        "conductor_code": res["notified_conductor"],
        "target_location": f"{res['origin_name']} → {res['destination_name']}",
        "eta_minutes": res["eta_minutes"],
        "approval_status": "APPROVED",
    }
    await ws_manager.broadcast(f"bus:{res['bus_id']}", dispatch_msg)
    await ws_manager.broadcast("control-room", {"event": "post_bath_shuttle_dispatched", **res})
    await ws_manager.broadcast("pilgrim", {"event": "post_bath_shuttle_dispatched", **res})
    return res


@router.get("/pilgrim/nearby-places", tags=["Pilgrim Portal (Public)"])
def pilgrim_nearby_places(
    db: Annotated[Session, Depends(get_db)],
    lat: float = Query(default=17.0005),
    lng: float = Query(default=81.7725),
    origin_id: int | None = Query(default=None),
    lang: str = Query(default="en", pattern="^(en|te)$"),
):
    """Discover nearby verified tourist/spiritual places and real bus connections (direct or transfer)."""
    locs_by_id = {l.location_id: l for l in db.query(Location).filter(Location.is_active.is_(True)).all()}
    if origin_id and origin_id in locs_by_id:
        ref_loc = locs_by_id[origin_id]
        ref_lat, ref_lng = ref_loc.lat, ref_loc.lng
        ref_name = ref_loc.name_te if lang == "te" else ref_loc.name_en
    else:
        ref_lat, ref_lng = lat, lng
        nearest = min(locs_by_id.values(), key=lambda l: haversine_km(lat, lng, l.lat, l.lng))
        ref_name = nearest.name_te if lang == "te" else nearest.name_en

    nearby_stop_ids = {
        lid
        for lid, l in locs_by_id.items()
        if haversine_km(ref_lat, ref_lng, l.lat, l.lng) <= 4.0
    }
    if origin_id:
        nearby_stop_ids.add(origin_id)

    routes = db.query(Route).all()
    occ_by_bus = {o.bus_id: o for o in db.query(OccupancySnapshot).all()}
    active_buses = (
        db.query(Bus)
        .filter(Bus.operational_status.in_(["ACTIVE", "OCCUPIED", "AVAILABLE", "REASSIGNED"]))
        .all()
    )
    buses_by_route: dict[int, list[Bus]] = {}
    for b in active_buses:
        if b.current_route_id:
            buses_by_route.setdefault(b.current_route_id, []).append(b)

    places = db.query(TouristPlace).all()
    results = []
    for p in places:
        dist_km = haversine_km(ref_lat, ref_lng, p.lat, p.lng)
        drop_loc = locs_by_id.get(p.nearest_location_id)
        serving_routes = [
            r for r in routes if r.origin_location_id == p.nearest_location_id or r.destination_location_id == p.nearest_location_id
        ]

        direct_buses = []
        transfer_buses = []
        for r in serving_routes:
            r_buses = buses_by_route.get(r.route_id, [])
            if not r_buses:
                continue
            other_stop_id = r.origin_location_id if r.destination_location_id == p.nearest_location_id else r.destination_location_id
            is_direct = (other_stop_id in nearby_stop_ids) or (p.nearest_location_id in nearby_stop_ids)
            board_loc = locs_by_id.get(other_stop_id) or drop_loc

            for b in r_buses:
                b_lat = b.current_lat if b.current_lat is not None else board_loc.lat
                b_lng = b.current_lng if b.current_lng is not None else board_loc.lng
                dist_board = haversine_km(b_lat, b_lng, board_loc.lat, board_loc.lng)
                speed = b.speed_kmph if b.speed_kmph and b.speed_kmph > 5 else 26.0
                eta_min = max(2, round((dist_board / speed) * 60.0))
                occ = occ_by_bus.get(b.bus_id)
                curr_pax = occ.current_passengers if occ else 0
                entry = {
                    "bus_id": b.bus_id,
                    "fleet_code": b.fleet_code,
                    "registration_no": b.registration_no,
                    "route_id": r.route_id,
                    "route_code": r.route_code,
                    "route_name": r.route_name_te if lang == "te" else r.route_name_en,
                    "connection_type": "DIRECT" if is_direct else "TRANSFER",
                    "boarding_point": board_loc.name_te if lang == "te" else board_loc.name_en,
                    "boarding_lat": board_loc.lat,
                    "boarding_lng": board_loc.lng,
                    "distance_from_pilgrim_to_boarding_km": haversine_km(ref_lat, ref_lng, board_loc.lat, board_loc.lng),
                    "distance_to_boarding_km": dist_board,
                    "eta_minutes": eta_min,
                    "expected_journey_min": r.base_travel_min,
                    "occupancy_status": occ.occupancy_status if occ else "PARTIALLY_EMPTY",
                    "available_seats": max(0, b.seating_capacity - curr_pax),
                    "seating_capacity": b.seating_capacity,
                    "dropoff_point": drop_loc.name_te if (drop_loc and lang == "te") else (drop_loc.name_en if drop_loc else ""),
                    "current_lat": b_lat,
                    "current_lng": b_lng,
                    "route_geojson": r.route_geojson,
                }
                if is_direct:
                    direct_buses.append(entry)
                else:
                    transfer_buses.append(entry)

        matched_buses = sorted(direct_buses, key=lambda x: x["eta_minutes"]) if direct_buses else sorted(
            transfer_buses, key=lambda x: (x["distance_from_pilgrim_to_boarding_km"], x["eta_minutes"])
        )
        conn_summary = "DIRECT" if direct_buses else ("TRANSFER" if transfer_buses else "NO_SERVICE")

        results.append(
            {
                "place_id": p.place_id,
                "code": p.code,
                "name": p.name_te if lang == "te" else p.name_en,
                "category": p.category,
                "description": p.description_te if lang == "te" else p.description_en,
                "image_url": p.image_url,
                "lat": p.lat,
                "lng": p.lng,
                "distance_km": dist_km,
                "dropoff_point": drop_loc.name_te if (drop_loc and lang == "te") else (drop_loc.name_en if drop_loc else ""),
                "connection_summary": conn_summary,
                "available_buses": matched_buses[:5],
            }
        )

    results.sort(key=lambda x: x["distance_km"])
    return {
        "pilgrim_location": {"lat": ref_lat, "lng": ref_lng, "label": ref_name},
        "places": results,
    }


@router.websocket("/ws/control-room")
async def control_room_ws(websocket: WebSocket):
    await ws_manager.connect("control-room", websocket)
    await websocket.send_json({"event": "connected", "channel": "control-room", "is_simulated": True})
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect("control-room", websocket)


@router.websocket("/ws/bus/{bus_id}")
async def bus_ws(websocket: WebSocket, bus_id: int):
    channel = f"bus:{bus_id}"
    await ws_manager.connect(channel, websocket)
    await websocket.send_json({"event": "connected", "channel": channel})
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect(channel, websocket)


@router.websocket("/ws/pilgrim")
async def pilgrim_ws(websocket: WebSocket):
    await ws_manager.connect("pilgrim", websocket)
    await websocket.send_json({"event": "connected", "channel": "pilgrim", "is_simulated": True})
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect("pilgrim", websocket)
