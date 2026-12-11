"""Post-Bath Destination Aggregator & On-Demand Return Shuttle Service (Zero PII)."""

from datetime import datetime, timedelta, timezone
from sqlalchemy.orm import Session

from app.db.models import (
    Bus,
    ConductorNotification,
    DestinationRequest,
    Location,
    ShuttleSchedule,
    StaffUser,
)
from app.services.spatial import haversine_km

SHUTTLE_BATCH_THRESHOLD = 25


def submit_post_bath_request(
    db: Session,
    *,
    origin_ghat_id: int,
    destination_location_id: int,
    group_size: int = 1,
) -> dict:
    """Record an anonymous post-bath destination request and update the aggregating shuttle bucket."""
    orig = db.get(Location, origin_ghat_id)
    dest = db.get(Location, destination_location_id)
    if not orig or not dest:
        raise ValueError("Invalid origin ghat or destination location")

    shuttle = (
        db.query(ShuttleSchedule)
        .filter(
            ShuttleSchedule.origin_ghat_id == origin_ghat_id,
            ShuttleSchedule.destination_location_id == destination_location_id,
            ShuttleSchedule.status == "AGGREGATING",
        )
        .first()
    )
    if not shuttle:
        shuttle = ShuttleSchedule(
            origin_ghat_id=origin_ghat_id,
            destination_location_id=destination_location_id,
            bay_number="B1",
            aggregated_pax=0,
            scheduled_departure=datetime.now(timezone.utc) + timedelta(minutes=10),
            status="AGGREGATING",
        )
        db.add(shuttle)
        db.flush()

    req = DestinationRequest(
        origin_ghat_id=origin_ghat_id,
        destination_location_id=destination_location_id,
        destination_type=dest.location_type,
        passenger_group_size=group_size,
        shuttle_id=shuttle.shuttle_id,
    )
    db.add(req)
    shuttle.aggregated_pax += group_size
    db.commit()
    db.refresh(req)
    db.refresh(shuttle)

    return {
        "request_id": req.request_id,
        "shuttle_id": shuttle.shuttle_id,
        "origin_name": orig.name_en,
        "destination_name": dest.name_en,
        "aggregated_pax": shuttle.aggregated_pax,
        "threshold_pax": SHUTTLE_BATCH_THRESHOLD,
        "threshold_reached": shuttle.aggregated_pax >= SHUTTLE_BATCH_THRESHOLD,
        "shuttle_status": shuttle.status,
        "scheduled_departure": shuttle.scheduled_departure.isoformat(),
    }


def list_post_bath_clusters(db: Session, lang: str = "en") -> list[dict]:
    """Return all active/aggregating post-bath shuttle clusters with nearest eligible bus suggestion."""
    locs = {l.location_id: l for l in db.query(Location).all()}
    buses = {b.bus_id: b for b in db.query(Bus).all()}
    eligible_buses = [
        b
        for b in buses.values()
        if b.operational_status in ("AVAILABLE", "IDLE", "RESERVE") and (not b.is_electric or b.battery_soc_pct >= 20.0)
    ]

    shuttles = db.query(ShuttleSchedule).order_by(ShuttleSchedule.created_at.desc()).limit(25).all()
    out = []
    for s in shuttles:
        orig = locs.get(s.origin_ghat_id)
        dest = locs.get(s.destination_location_id)
        if not orig or not dest:
            continue
        assigned_bus = buses.get(s.bus_id) if s.bus_id else None
        suggested_bus = None
        if not assigned_bus and eligible_buses:
            suggested_bus = min(
                eligible_buses,
                key=lambda b: haversine_km(
                    b.current_lat if b.current_lat is not None else orig.lat,
                    b.current_lng if b.current_lng is not None else orig.lng,
                    orig.lat,
                    orig.lng,
                ),
            )

        out.append(
            {
                "shuttle_id": s.shuttle_id,
                "origin_ghat_id": s.origin_ghat_id,
                "origin_name": orig.name_te if lang == "te" else orig.name_en,
                "destination_location_id": s.destination_location_id,
                "destination_name": dest.name_te if lang == "te" else dest.name_en,
                "destination_type": dest.location_type,
                "aggregated_pax": s.aggregated_pax,
                "threshold_pax": SHUTTLE_BATCH_THRESHOLD,
                "threshold_reached": s.aggregated_pax >= SHUTTLE_BATCH_THRESHOLD,
                "bay_number": s.bay_number,
                "status": s.status,
                "scheduled_departure": s.scheduled_departure.isoformat(),
                "bus_id": assigned_bus.bus_id if assigned_bus else None,
                "fleet_code": assigned_bus.fleet_code if assigned_bus else None,
                "suggested_bus_id": suggested_bus.bus_id if suggested_bus else None,
                "suggested_fleet_code": suggested_bus.fleet_code if suggested_bus else None,
            }
        )
    return out


def dispatch_post_bath_shuttle(db: Session, *, shuttle_id: int, bus_id: int | None = None) -> dict:
    """Assign an eligible bus to a post-bath shuttle cluster and notify its conductor."""
    shuttle = db.get(ShuttleSchedule, shuttle_id)
    if not shuttle:
        raise ValueError("Shuttle cluster not found")
    orig = db.get(Location, shuttle.origin_ghat_id)
    dest = db.get(Location, shuttle.destination_location_id)
    if not orig or not dest:
        raise ValueError("Origin or destination not found")

    if bus_id:
        bus = db.get(Bus, bus_id)
    else:
        candidates = (
            db.query(Bus)
            .filter(Bus.operational_status.in_(["AVAILABLE", "IDLE", "RESERVE"]))
            .all()
        )
        candidates = [b for b in candidates if not b.is_electric or b.battery_soc_pct >= 20.0]
        if not candidates:
            raise RuntimeError("No eligible reserve/idle/available bus to dispatch")
        bus = min(
            candidates,
            key=lambda b: haversine_km(
                b.current_lat if b.current_lat is not None else orig.lat,
                b.current_lng if b.current_lng is not None else orig.lng,
                orig.lat,
                orig.lng,
            ),
        )

    if not bus or bus.operational_status in ("REASSIGNED", "OUT_OF_SERVICE", "UNDER_MAINTENANCE", "CHARGING"):
        raise RuntimeError("Selected bus is unavailable for shuttle dispatch")

    dist_km = haversine_km(
        bus.current_lat if bus.current_lat is not None else orig.lat,
        bus.current_lng if bus.current_lng is not None else orig.lng,
        orig.lat,
        orig.lng,
    )
    eta_min = max(2.0, round((dist_km / 26.0) * 60.0, 1))

    bus.operational_status = "REASSIGNED"
    bus.reassigned_dest_id = orig.location_id
    bus.reassigned_eta_min = eta_min
    bus.current_location_name = f"Post-Bath Shuttle -> {orig.name_en} to {dest.name_en}"

    shuttle.bus_id = bus.bus_id
    shuttle.status = "DISPATCHED"
    shuttle.scheduled_departure = datetime.now(timezone.utc) + timedelta(minutes=int(eta_min))

    staff = (
        db.query(StaffUser)
        .filter(StaffUser.assigned_bus_id == bus.bus_id, StaffUser.role == "CONDUCTOR")
        .first()
    )
    cond_code = staff.employee_code if staff else f"CON-{bus.bus_id:03d}"
    notif = ConductorNotification(
        alert_id=None,
        bus_id=bus.bus_id,
        conductor_code=cond_code,
        destination_location_id=dest.location_id,
        destination_name=f"{orig.name_en} → {dest.name_en} (Post-Bath Shuttle)",
        reason=f"Aggregated {shuttle.aggregated_pax} post-bath pilgrims waiting at {orig.name_en} Bay {shuttle.bay_number}",
        eta_minutes=eta_min,
        approval_status="APPROVED",
        status="SENT",
    )
    db.add(notif)
    db.commit()
    db.refresh(notif)

    return {
        "shuttle_id": shuttle.shuttle_id,
        "status": shuttle.status,
        "bus_id": bus.bus_id,
        "fleet_code": bus.fleet_code,
        "notified_conductor": cond_code,
        "notification_id": notif.notification_id,
        "eta_minutes": eta_min,
        "origin_name": orig.name_en,
        "destination_name": dest.name_en,
        "bay_number": shuttle.bay_number,
    }
