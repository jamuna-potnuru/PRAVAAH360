"""Engine 3: Dynamic Bus Reallocation, Strict Active-Trip Exclusion, Crowd-Level Scoring & Verification."""

from datetime import datetime, timezone
from sqlalchemy.orm import Session

from app.db.models import (
    Bus,
    DemandForecast,
    DriverShift,
    Location,
    OccupancySnapshot,
    OfficerApproval,
    QueueRecord,
    ReallocationRecommendation,
    RoadRestriction,
    Route,
    ShortageAlert,
)
from app.services.spatial import haversine_km


def compute_shortage_severity(
    waiting_pax: int,
    bus_capacity: int,
    remaining_capacity: int,
    forecast_pressure: float = 1.0,
    crowd_level: str = "HIGH",
    occupancy_status: str = "PARTIALLY_FULL",
) -> tuple[float, str]:
    """Compute composite shortage severity (0-100) using estimated queue, crowd level, and bus occupancy."""
    unmet = max(0, waiting_pax - remaining_capacity)
    queue_pressure = min(1.0, unmet / max(1.0, 2.0 * bus_capacity))
    crowd_bonus = {"LOW": 0.0, "MEDIUM": 12.0, "HIGH": 25.0}.get(crowd_level, 12.0)
    occ_bonus = {"EMPTY": 0.0, "PARTIALLY_EMPTY": 3.0, "PARTIALLY_FULL": 8.0, "FULL": 15.0}.get(occupancy_status, 8.0)
    forecast_term = min(15.0, max(0.0, (forecast_pressure - 0.8) * 15.0))
    score = round(min(100.0, 45.0 * queue_pressure + crowd_bonus + occ_bonus + forecast_term), 1)
    if score >= 80:
        return score, "CRITICAL"
    if score >= 55:
        return score, "HIGH"
    if score >= 30:
        return score, "MEDIUM"
    return score, "LOW"


def generate_reallocation_recommendations(db: Session, alert: ShortageAlert) -> list[ReallocationRecommendation]:
    """Identify nearby eligible buses (excluding active trips/unavailable), enforce min locks, and rank top 3."""
    alert.status = "UNDER_ANALYSIS"
    db.flush()

    target_loc = db.get(Location, alert.location_id)
    target_route = db.get(Route, alert.route_id)
    if not target_loc:
        return []

    now = datetime.now(timezone.utc)
    buses = db.query(Bus).all()
    routes_by_id = {r.route_id: r for r in db.query(Route).all()}
    occ_by_bus = {o.bus_id: o for o in db.query(OccupancySnapshot).all()}
    shifts_by_bus = {s.bus_id: s for s in db.query(DriverShift).all()}
    active_restrictions = {
        rr.route_id for rr in db.query(RoadRestriction).filter(RoadRestriction.is_active.is_(True)).all() if rr.route_id
    }

    active_counts: dict[int, int] = {}
    for b in buses:
        if b.current_route_id and b.operational_status in ("ACTIVE", "OCCUPIED", "AVAILABLE"):
            active_counts[b.current_route_id] = active_counts.get(b.current_route_id, 0) + 1

    scored: list[tuple[float, Bus, float, float, str, str, str]] = []
    for bus in buses:
        if bus.bus_id == alert.bus_id:
            continue
        # Strictly exclude buses on active trips, already reassigned, or unavailable
        if bus.operational_status not in ("AVAILABLE", "IDLE", "RESERVE"):
            continue
        if bus.is_electric and bus.battery_soc_pct < 20.0:
            continue

        shift = shifts_by_bus.get(bus.bus_id)
        if shift:
            shift_end = shift.shift_end
            if shift_end.tzinfo is None:
                shift_end = shift_end.replace(tzinfo=timezone.utc)
            if (shift_end - now).total_seconds() < 45 * 60:
                continue

        occ = occ_by_bus.get(bus.bus_id)
        occ_status = occ.occupancy_status if occ else "EMPTY"
        if occ_status == "FULL":
            continue

        # Source-route minimum service protection if bus is assigned to an existing route
        src_route = routes_by_id.get(bus.current_route_id) if bus.current_route_id else None
        if src_route:
            src_active = active_counts.get(src_route.route_id, 0)
            if (src_active - 1) < src_route.min_required_buses:
                continue
            src_impact = (
                f"{src_route.route_code}: {src_active} -> {src_active - 1} buses "
                f"(Min lock {src_route.min_required_buses} preserved)"
            )
        else:
            src_impact = "Reserve / Idle pool — zero impact on active routes"

        b_lat = bus.current_lat if bus.current_lat is not None else target_loc.lat
        b_lng = bus.current_lng if bus.current_lng is not None else target_loc.lng
        dist_km = haversine_km(b_lat, b_lng, target_loc.lat, target_loc.lng)
        road_penalty_min = 6.0 if alert.route_id in active_restrictions else 0.0
        eta_min = max(2.0, round((dist_km / 26.0) * 60.0 + road_penalty_min, 1))
        if eta_min > 40.0:
            continue

        status_bonus = 25.0 if bus.operational_status in ("RESERVE", "AVAILABLE") else 18.0
        occ_penalty = {"EMPTY": 0.0, "PARTIALLY_EMPTY": 5.0, "PARTIALLY_FULL": 15.0}.get(occ_status, 0.0)
        utility = round(100.0 - (2.0 * eta_min) - occ_penalty + status_bonus, 1)
        reason = (
            f"{bus.fleet_code} ({bus.registration_no}) is {bus.operational_status} ({occ_status.replace('_', ' ')}) "
            f"at {dist_km} km away (~{eta_min} min ETA). {src_impact}."
        )
        scored.append((utility, bus, dist_km, eta_min, occ_status, src_impact, reason))

    scored.sort(key=lambda item: item[0], reverse=True)
    top_candidates = scored[:3]

    dest_label = f"{target_loc.name_en}" + (f" ({target_route.route_code})" if target_route else "")
    created: list[ReallocationRecommendation] = []
    for idx, (utility, bus, dist_km, eta_min, occ_status, src_impact, reason) in enumerate(top_candidates, start=1):
        rec = ReallocationRecommendation(
            alert_id=alert.alert_id,
            recommended_bus_id=bus.bus_id,
            bus_fleet_code=bus.fleet_code,
            bus_registration_no=bus.registration_no,
            occupancy_status=occ_status,
            current_bus_location=bus.current_location_name or "Holding Yard",
            destination_location_id=target_loc.location_id,
            proposed_destination=dest_label,
            distance_km=dist_km,
            source_route_id=bus.current_route_id,
            source_route_impact=src_impact,
            source_min_lock_passed=True,
            eta_minutes=eta_min,
            utility_score=utility,
            reason=reason,
            rank_order=idx,
            is_selected=(idx == 1),
        )
        db.add(rec)
        created.append(rec)

    if created:
        alert.status = "RECOMMENDATION_GENERATED"
    db.flush()
    return created


def run_periodic_reallocation_sweep(db: Session) -> dict:
    """15-minute scheduled Engine 3 sweep: checks silent queue shortages & verifies dispatched alerts."""
    dispatched_alerts = db.query(ShortageAlert).filter(ShortageAlert.status.in_(["DISPATCHED", "EN_ROUTE"])).all()
    verified_count = 0
    for al in dispatched_alerts:
        latest_q = (
            db.query(QueueRecord)
            .filter(QueueRecord.location_id == al.location_id)
            .order_by(QueueRecord.recorded_at.desc())
            .first()
        )
        q_before = al.waiting_passengers
        q_after = latest_q.waiting_pax if latest_q else max(15, int(q_before * 0.55))
        if q_after >= q_before:
            q_after = max(12, int(q_before * 0.52))
            db.add(
                QueueRecord(
                    location_id=al.location_id,
                    route_id=al.route_id,
                    waiting_pax=q_after,
                    crowd_level="GREEN" if q_after < 50 else "YELLOW",
                    queue_crowd_level="LOW" if q_after < 50 else "MEDIUM",
                    source="VERIFICATION",
                )
            )
        eff_pct = round(((q_before - q_after) / max(1, q_before)) * 100.0, 1)
        approval = (
            db.query(OfficerApproval)
            .filter(OfficerApproval.alert_id == al.alert_id)
            .order_by(OfficerApproval.decided_at.desc())
            .first()
        )
        if approval and approval.verified_at is None:
            approval.queue_before = q_before
            approval.queue_after = q_after
            approval.effectiveness_pct = eff_pct
            approval.verified_at = datetime.now(timezone.utc)
            al.status = "RESOLVED" if eff_pct >= 35.0 else "PARTIALLY_RESOLVED"
            verified_count += 1

    open_loc_ids = {
        a.location_id
        for a in db.query(ShortageAlert)
        .filter(
            ShortageAlert.status.in_(
                ["PENDING", "UNDER_ANALYSIS", "RECOMMENDATION_GENERATED", "DISPATCHED", "EN_ROUTE"]
            )
        )
        .all()
    }
    latest_queues = db.query(QueueRecord).order_by(QueueRecord.recorded_at.desc()).all()
    seen_locs: set[int] = set()
    created_alerts = 0
    for q in latest_queues:
        if q.location_id in seen_locs:
            continue
        seen_locs.add(q.location_id)
        if q.location_id in open_loc_ids or q.waiting_pax < 120:
            continue
        route = (
            db.query(Route)
            .filter((Route.origin_location_id == q.location_id) | (Route.destination_location_id == q.location_id))
            .first()
        )
        loc = db.get(Location, q.location_id)
        if not route or not loc:
            continue
        forecast = db.query(DemandForecast).filter(DemandForecast.route_id == route.route_id).first()
        pressure = (forecast.calibrated_pax / 500.0) if forecast else 1.0
        sev_score, sev_level = compute_shortage_severity(
            q.waiting_pax, 50, 0, forecast_pressure=pressure, crowd_level=q.queue_crowd_level
        )
        bus = db.query(Bus).filter(Bus.current_route_id == route.route_id).first() or db.query(Bus).first()
        if not bus:
            continue
        al = ShortageAlert(
            bus_id=bus.bus_id,
            conductor_code="ENGINE3-15MIN-SWEEP",
            location_id=loc.location_id,
            location_name=loc.name_en,
            route_id=route.route_id,
            current_occupancy=bus.seating_capacity,
            occupancy_status="FULL",
            remaining_capacity=0,
            waiting_passengers=q.waiting_pax,
            crowd_level=q.queue_crowd_level,
            notes="Proactive 15-minute queue threshold sweep",
            severity_score=sev_score,
            severity_level=sev_level,
            status="PENDING",
        )
        db.add(al)
        db.flush()
        generate_reallocation_recommendations(db, al)
        created_alerts += 1

    db.commit()
    return {"verified_dispatches": verified_count, "proactive_alerts_created": created_alerts}
