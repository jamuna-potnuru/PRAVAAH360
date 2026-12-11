"""Engine 2: Google OR-Tools CP-SAT Initial Fleet Allocation, Bay & Timetable Generator."""

import math
from ortools.sat.python import cp_model
from sqlalchemy.orm import Session

from app.db.models import (
    BoardingBay,
    Bus,
    DemandForecast,
    FleetAllocationBatch,
    Location,
    Route,
    RouteAllocation,
    TimetableSlot,
)
from app.services.forecasting import run_hourly_forecast


def run_initial_allocation(
    db: Session,
    *,
    total_available_buses: int = 54,
    reserve_pct: float = 15.0,
    planning_hour: int = 6,
    bus_seating_capacity: int = 50,
    crush_factor: float = 1.2,
    apply_to_live_fleet: bool = True,
) -> dict:
    """Allocate buses across routes using OR-Tools CP-SAT from Engine 1 demand forecasts."""
    forecasts = db.query(DemandForecast).filter(DemandForecast.slot_hour == planning_hour).all()
    if not forecasts:
        run_hourly_forecast(db)
        forecasts = db.query(DemandForecast).filter(DemandForecast.slot_hour == planning_hour).all()

    forecast_by_route = {f.route_id: f for f in forecasts if f.route_id is not None}
    routes = db.query(Route).order_by(Route.tier, Route.route_id).all()
    locs_by_id = {l.location_id: l for l in db.query(Location).all()}

    reserve_buses = math.ceil(total_available_buses * (reserve_pct / 100.0))
    deployable_buses = max(len(routes), total_available_buses - reserve_buses)
    effective_cap = bus_seating_capacity * crush_factor

    # Compute algorithmic required buses per route using Engine 1 demand & turnaround time
    route_reqs: list[dict] = []
    for r in routes:
        f = forecast_by_route.get(r.route_id)
        pax_hr = f.calibrated_pax if f else 250
        turnaround_min = r.base_travel_min * 2 + 10  # round-trip + boarding/layover buffer
        req_float = (pax_hr / effective_cap) * (turnaround_min / 60.0)
        req_buses = max(r.min_required_buses, math.ceil(req_float))
        route_reqs.append(
            {
                "route": r,
                "pax_hr": pax_hr,
                "turnaround_min": turnaround_min,
                "req_buses": req_buses,
            }
        )

    # Solve with Google OR-Tools CP-SAT
    model = cp_model.CpModel()
    x_vars = {}
    shortfall_vars = {}
    max_cap_per_route = deployable_buses

    for item in route_reqs:
        r = item["route"]
        min_b = min(r.min_required_buses, deployable_buses)
        x = model.NewIntVar(min_b, max_cap_per_route, f"x_{r.route_id}")
        s = model.NewIntVar(0, max(0, item["req_buses"]), f"shortfall_{r.route_id}")
        # shortfall >= req_buses - x
        model.Add(s >= item["req_buses"] - x)
        x_vars[r.route_id] = x
        shortfall_vars[r.route_id] = s

    # Total allocated buses <= deployable fleet
    model.Add(sum(x_vars.values()) <= deployable_buses)

    # Objective: minimize weighted unmet demand shortfall, then prefer allocating closer to req_buses
    objective_terms = []
    for item in route_reqs:
        r = item["route"]
        weight = max(1, item["pax_hr"] // 50) * (2 if r.tier == 1 else 1)
        objective_terms.append(weight * 100 * shortfall_vars[r.route_id])
        # Small bonus for utilization up to required buses, slight penalty for over-allocating low-demand routes
        over = model.NewIntVar(0, max_cap_per_route, f"over_{r.route_id}")
        model.Add(over >= x_vars[r.route_id] - item["req_buses"])
        objective_terms.append(10 * over)

    model.Minimize(sum(objective_terms))
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = 3.0
    status_code = solver.Solve(model)
    status_name = solver.StatusName(status_code)

    allocated_total = sum(int(solver.Value(x_vars[item["route"].route_id])) for item in route_reqs)
    unallocated = max(0, total_available_buses - allocated_total - reserve_buses)

    batch = FleetAllocationBatch(
        total_available_buses=total_available_buses,
        allocated_buses=allocated_total,
        reserve_buses=reserve_buses,
        unallocated_buses=unallocated,
        reserve_pct=reserve_pct,
        planning_hour=planning_hour,
        solver_status=status_name,
    )
    db.add(batch)
    db.flush()

    bays = db.query(BoardingBay).all()
    bays_by_route = {b.assigned_route_id: b.bay_number for b in bays if b.assigned_route_id}

    route_alloc_out = []
    ghat_summary: dict[str, int] = {}
    terminal_summary: dict[str, int] = {}
    timetable_preview = []

    live_buses = (
        db.query(Bus)
        .filter(Bus.operational_status.notin_(["UNDER_MAINTENANCE", "OUT_OF_SERVICE"]))
        .order_by(Bus.bus_id)
        .all()
    )
    bus_cursor = 0

    for item in route_reqs:
        r: Route = item["route"]
        alloc_cnt = int(solver.Value(x_vars[r.route_id]))
        headway = round(item["turnaround_min"] / max(1, alloc_cnt), 1)
        db.add(
            RouteAllocation(
                batch_id=batch.batch_id,
                route_id=r.route_id,
                predicted_hourly_pax=item["pax_hr"],
                required_buses=item["req_buses"],
                allocated_buses=alloc_cnt,
                headway_min=headway,
                turnaround_min=item["turnaround_min"],
            )
        )

        orig = locs_by_id.get(r.origin_location_id)
        dest = locs_by_id.get(r.destination_location_id)
        if dest and dest.location_type == "GHAT":
            ghat_summary[dest.name_en] = ghat_summary.get(dest.name_en, 0) + alloc_cnt
        if orig and orig.location_type == "TEMP_TERMINAL":
            terminal_summary[orig.name_en] = terminal_summary.get(orig.name_en, 0) + alloc_cnt

        bay_num = bays_by_route.get(r.route_id, "B1")
        # Generate non-overlapping trip slots for this route in the planning hour
        slots_to_gen = min(alloc_cnt, 6)
        for s_idx in range(slots_to_gen):
            dep_min = int((s_idx * headway) % 60)
            arr_total_min = planning_hour * 60 + dep_min + r.base_travel_min
            dep_str = f"{planning_hour:02d}:{dep_min:02d}"
            arr_str = f"{(arr_total_min // 60) % 24:02d}:{arr_total_min % 60:02d}"
            bus_lbl = f"PRV-{((bus_cursor + s_idx) % max(1, len(live_buses))) + 1:03d}" if total_available_buses <= 60 else f"SPL-{r.route_id:02d}-{s_idx + 1:02d}"
            slot = TimetableSlot(
                batch_id=batch.batch_id,
                route_id=r.route_id,
                bus_label=bus_lbl,
                bay_number=bay_num,
                departure_time=dep_str,
                arrival_time=arr_str,
                slot_type="FILL_AND_GO" if r.fill_and_go_enabled else "SCHEDULED",
            )
            db.add(slot)
            if len(timetable_preview) < 30:
                timetable_preview.append(
                    {
                        "route_code": r.route_code,
                        "bus_label": bus_lbl,
                        "bay_number": bay_num,
                        "departure_time": dep_str,
                        "arrival_time": arr_str,
                        "slot_type": slot.slot_type,
                    }
                )

        # Optionally apply proportional OR-Tools allocation to the 54 live simulated buses
        if apply_to_live_fleet and total_available_buses <= len(live_buses) + 5:
            for _ in range(alloc_cnt):
                if bus_cursor < len(live_buses):
                    b = live_buses[bus_cursor]
                    b.current_route_id = r.route_id
                    if b.operational_status in ("RESERVE", "IDLE"):
                        b.operational_status = "ACTIVE"
                    bus_cursor += 1

        route_alloc_out.append(
            {
                "route_id": r.route_id,
                "route_code": r.route_code,
                "route_name_en": r.route_name_en,
                "tier": r.tier,
                "predicted_hourly_pax": item["pax_hr"],
                "required_buses": item["req_buses"],
                "allocated_buses": alloc_cnt,
                "headway_min": headway,
                "turnaround_min": item["turnaround_min"],
            }
        )

    if apply_to_live_fleet and total_available_buses <= len(live_buses) + 5:
        while bus_cursor < len(live_buses):
            b = live_buses[bus_cursor]
            b.operational_status = "RESERVE"
            b.current_route_id = None
            bus_cursor += 1

    db.commit()
    return {
        "batch_id": batch.batch_id,
        "solver_status": status_name,
        "planning_hour": f"{planning_hour:02d}:00 - {planning_hour + 1:02d}:00",
        "total_available_buses": total_available_buses,
        "allocated_buses": allocated_total,
        "reserve_buses": reserve_buses,
        "unallocated_buses": unallocated,
        "route_allocations": route_alloc_out,
        "ghat_allocations": ghat_summary,
        "terminal_allocations": terminal_summary,
        "timetable_slots": timetable_preview,
    }
