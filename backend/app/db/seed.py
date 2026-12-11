"""Idempotent Milestone 1 spatial, terminal, route, fleet, crew, and auth seeder."""

from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.db.models import (
    AccommodationArea,
    AlternativeRoute,
    BoardingBay,
    Bus,
    BusStation,
    Conductor,
    DemandForecast,
    Driver,
    DriverShift,
    Ghat,
    Incident,
    Location,
    OccupancySnapshot,
    ParkingArea,
    QueueRecord,
    RailwayStation,
    RoadRestriction,
    Route,
    RouteStop,
    ShuttleSchedule,
    StaffUser,
    Temple,
    TemporaryTerminal,
    TouristPlace,
    Trip,
    wkt_linestring,
    wkt_point,
)


def seed_milestone1(db: Session) -> dict[str, int]:
    """Populate initial Rajamahendravaram & Kovvur GIS network, 10 temp complexes, and 54-bus fleet."""
    if db.query(Location).count() > 0:
        return {
            "locations": db.query(Location).count(),
            "routes": db.query(Route).count(),
            "buses": db.query(Bus).count(),
        }

    # 1. Core Locations across Tiers 1, 2, 3
    loc_specs = [
        # Emergency Access & Ghats (Tier 1)
        ("EMG-PUSHKAR", "Pushkar Ghat Emergency Gate", "పుష్కర్ ఘాట్ అత్యవసర ద్వారం", "EMERGENCY_ACCESS", 1, 17.0012, 81.7734),
        ("GHAT-PUSHKAR", "Pushkar Ghat (Rajamahendravaram)", "పుష్కర్ ఘాట్ (రాజమహేంద్రవరం)", "GHAT", 1, 17.0005, 81.7725),
        ("GHAT-KOTILINGALA", "Kotilingala Ghat", "కోటిలింగాల ఘాట్", "GHAT", 1, 17.0085, 81.7712),
        ("GHAT-MARKANDEYA", "Markandeya Ghat", "మార్కండేయ ఘాట్", "GHAT", 1, 16.9962, 81.7740),
        ("GHAT-SARASWATI", "Saraswati Ghat", "సరస్వతి ఘాట్", "GHAT", 1, 16.9918, 81.7755),
        ("GHAT-GOWTHAMI", "Gowthami Ghat", "గౌతమి ఘాట్", "GHAT", 1, 17.0155, 81.7705),
        ("GHAT-KOVVUR", "Kovvur Goshpada Ghat", "కొవ్వూరు గోష్పాద ఘాట్", "GHAT", 1, 17.0128, 81.7275),
        # Railway Stations (Tier 3)
        ("RAIL-RJY", "Rajahmundry Railway Station (RJY)", "రాజమండ్రి రైల్వే స్టేషన్", "RAILWAY_STATION", 3, 16.9852, 81.7845),
        ("RAIL-GVN", "Godavari Railway Station (GVN)", "గోదావరి రైల్వే స్టేషన్", "RAILWAY_STATION", 1, 17.0038, 81.7785),
        ("RAIL-SLO", "Samalkot Junction (SLO)", "సామర్లకోట జంక్షన్", "RAILWAY_STATION", 3, 17.0532, 82.1695),
        ("RAIL-NDD", "Nidadavole Junction (NDD)", "నిడదవోలు జంక్షన్", "RAILWAY_STATION", 3, 16.9052, 81.6725),
        ("RAIL-EE", "Eluru Railway Station (EE)", "ఏలూరు రైల్వే స్టేషన్", "RAILWAY_STATION", 3, 16.7107, 81.1035),
        # Permanent Bus Stations
        ("BUS-GOKAVARAM", "Gokavaram Bus Stand", "గోకవరం బస్ స్టాండ్", "BUS_STATION", 1, 17.0020, 81.7810),
        # Parking Areas (linked to Temp Complexes)
        ("PARK-LAL", "Lalacheruvu RTO Outer Parking", "లాలాచెరువు ఆర్టీఓ పార్కింగ్", "PARKING", 1, 17.0355, 81.8002),
        ("PARK-DIW", "Diwancheruvu NH-16 Parking", "దివాన్‌చెరువు హైవే పార్కింగ్", "PARKING", 1, 17.0500, 81.8290),
        ("PARK-KOV", "Kovvur West Approach Parking", "కొవ్వూరు పశ్చిమ పార్కింగ్", "PARKING", 1, 17.0102, 81.7095),
        # 10 Temporary Bus Complexes (5 PRD-named + 5 CA-05 peripheral sites)
        ("TERM-LAL", "Lalacheruvu Temporary Bus Complex", "లాలాచెరువు తాత్కాలిక బస్ కాంప్లెక్స్", "TEMP_TERMINAL", 1, 17.0332, 81.7975),
        ("TERM-DIW", "Diwancheruvu Temporary Bus Complex", "దివాన్‌చెరువు తాత్కాలిక బస్ కాంప్లెక్స్", "TEMP_TERMINAL", 1, 17.0475, 81.8255),
        ("TERM-KON", "Konthamuru Temporary Bus Complex", "కొంతమూరు తాత్కాలిక బస్ కాంప్లెక్స్", "TEMP_TERMINAL", 1, 17.0510, 81.7795),
        ("TERM-KAT", "Kateru Temporary Bus Complex", "కాతేరు తాత్కాలిక బస్ కాంప్లెక్స్", "TEMP_TERMINAL", 1, 17.0245, 81.7660),
        ("TERM-KOV", "Kovvur Temporary Bus Complex", "కొవ్వూరు తాత్కాలిక బస్ కాంప్లెక్స్", "TEMP_TERMINAL", 1, 17.0110, 81.7145),
        ("TERM-VEM", "Vemagiri Temporary Bus Complex", "వేమగిరి తాత్కాలిక బస్ కాంప్లెక్స్", "TEMP_TERMINAL", 1, 16.9245, 81.7945),
        ("TERM-MOR", "Morampudi Temporary Bus Complex", "మోరంపూడి తాత్కాలిక బస్ కాంప్లెక్స్", "TEMP_TERMINAL", 1, 16.9825, 81.8155),
        ("TERM-BOM", "Bommuru Temporary Bus Complex", "బొమ్మూరు తాత్కాలిక బస్ కాంప్లెక్స్", "TEMP_TERMINAL", 1, 16.9615, 81.8105),
        ("TERM-DOW", "Dowleswaram Temporary Bus Complex", "ధవళేశ్వరం తాత్కాలిక బస్ కాంప్లెక్స్", "TEMP_TERMINAL", 1, 16.9410, 81.7765),
        ("TERM-RAJ", "Rajanagaram Temporary Bus Complex", "రాజనగరం తాత్కాలిక బస్ కాంప్లెక్స్", "TEMP_TERMINAL", 1, 17.0815, 81.8945),
        # Tier 2 Village & Town Feeder Hubs
        ("HUB-AMALAPURAM", "Amalapuram Feeder Bus Stand", "అమలాపురం ఫీడర్ బస్ స్టాండ్", "BUS_STATION", 2, 16.5787, 82.0061),
        ("HUB-ANTARVEDI", "Antarvedi Pilgrim Bus Hub", "అంతర్వేది బస్ హబ్", "BUS_STATION", 2, 16.3335, 81.7345),
        ("HUB-POLAVARAM", "Polavaram Feeder Point", "పోలవరం ఫీడర్ పాయింట్", "BUS_STATION", 2, 17.2475, 81.6435),
        ("HUB-ELURU", "Eluru Feeder Bus Terminal", "ఏలూరు బస్ టెర్మినల్", "BUS_STATION", 2, 16.7105, 81.0952),
        # Temples & Accommodation
        ("TMP-KOTILINGESWARA", "Kotilingeswara Swamy Temple", "కోటిలింగేశ్వర స్వామి ఆలయం", "TEMPLE", 1, 17.0092, 81.7720),
        ("TMP-DRAKSHARAMAM", "Draksharamam Bhimeswara Temple", "ద్రాక్షారామం భీమేశ్వర ఆలయం", "TEMPLE", 2, 16.7932, 82.0635),
        ("ACC-PUSHKARNAGAR", "Pushkar Nagar Tent City", "పుష్కర్ నగర్ టెంట్ సిటీ", "ACCOMMODATION", 1, 17.0275, 81.7920),
    ]

    loc_map: dict[str, Location] = {}
    for code, name_en, name_te, ltype, tier, lat, lng in loc_specs:
        loc = Location(
            code=code,
            name_en=name_en,
            name_te=name_te,
            location_type=ltype,
            tier=tier,
            lat=lat,
            lng=lng,
            geom=wkt_point(lat, lng),
            address="Godavari Pushkaralu Zone, AP",
        )
        db.add(loc)
        loc_map[code] = loc
    db.flush()

    # Subtype records
    emg_id = loc_map["EMG-PUSHKAR"].location_id
    ghat_crowds = {
        "GHAT-PUSHKAR": (18000, "YELLOW"),
        "GHAT-KOTILINGALA": (15000, "GREEN"),
        "GHAT-MARKANDEYA": (12000, "GREEN"),
        "GHAT-SARASWATI": (10000, "GREEN"),
        "GHAT-GOWTHAMI": (14000, "GREEN"),
        "GHAT-KOVVUR": (16000, "YELLOW"),
    }
    for gcode, (cap, crowd) in ghat_crowds.items():
        db.add(Ghat(ghat_id=loc_map[gcode].location_id, capacity_pax=cap, crowd_status=crowd, emergency_access_point_id=emg_id))

    for scode, short_code, plats in [("RAIL-RJY", "RJY", 5), ("RAIL-GVN", "GVN", 2), ("RAIL-SLO", "SLO", 4), ("RAIL-NDD", "NDD", 3), ("RAIL-EE", "EE", 4)]:
        db.add(RailwayStation(station_id=loc_map[scode].location_id, station_code=short_code, platform_count=plats))

    for bcode in ["BUS-GOKAVARAM", "HUB-AMALAPURAM", "HUB-ANTARVEDI", "HUB-POLAVARAM", "HUB-ELURU"]:
        db.add(BusStation(bus_station_id=loc_map[bcode].location_id, is_permanent=True, total_bays=10))

    park_map = {
        "PARK-LAL": 1200,
        "PARK-DIW": 1500,
        "PARK-KOV": 1000,
    }
    for pcode, pcap in park_map.items():
        db.add(ParkingArea(parking_id=loc_map[pcode].location_id, vehicle_capacity=pcap, occupied_slots=int(pcap * 0.35)))
    db.flush()

    temp_specs = [
        ("TERM-LAL", 12, 30, "PARK-LAL"),
        ("TERM-DIW", 14, 35, "PARK-DIW"),
        ("TERM-KON", 10, 25, None),
        ("TERM-KAT", 8, 20, None),
        ("TERM-KOV", 12, 30, "PARK-KOV"),
        ("TERM-VEM", 10, 25, None),
        ("TERM-MOR", 10, 25, None),
        ("TERM-BOM", 8, 20, None),
        ("TERM-DOW", 8, 20, None),
        ("TERM-RAJ", 8, 20, None),
    ]
    for tcode, bays, hold_cap, park_code in temp_specs:
        loc = loc_map[tcode]
        db.add(
            TemporaryTerminal(
                terminal_id=loc.location_id,
                total_bays=bays,
                holding_yard_capacity=hold_cap,
                current_holding_count=max(2, hold_cap // 6),
                entry_gate_geom=wkt_point(loc.lat + 0.0008, loc.lng),
                exit_gate_geom=wkt_point(loc.lat - 0.0008, loc.lng),
                linked_parking_id=loc_map[park_code].location_id if park_code else None,
            )
        )

    db.add(Temple(temple_id=loc_map["TMP-KOTILINGESWARA"].location_id))
    db.add(Temple(temple_id=loc_map["TMP-DRAKSHARAMAM"].location_id))
    db.add(AccommodationArea(accommodation_id=loc_map["ACC-PUSHKARNAGAR"].location_id, area_type="TENT_CITY", estimated_capacity=25000))
    db.flush()

    # 2. 3-Tier Routes
    route_specs = [
        ("T1-LAL-PUSHKAR", "Lalacheruvu Complex - Pushkar Ghat Loop", "లాలాచెరువు - పుష్కర్ ఘాట్ షటిల్", 1, "TERM-LAL", "GHAT-PUSHKAR", 4.6, 15, 3, 5, True),
        ("T1-DIW-KOTI", "Diwancheruvu Complex - Kotilingala Ghat", "దివాన్‌చెరువు - కోటిలింగాల ఘాట్", 1, "TERM-DIW", "GHAT-KOTILINGALA", 7.2, 22, 2, 8, True),
        ("T1-KOV-GOSHPADA", "Kovvur Complex - Goshpada Ghat Loop", "కొవ్వూరు కాంప్లెక్స్ - గోష్పాద ఘాట్", 1, "TERM-KOV", "GHAT-KOVVUR", 2.4, 10, 2, 5, True),
        ("T1-MOR-SARASWATI", "Morampudi Complex - Saraswati Ghat", "మోరంపూడి - సరస్వతి ఘాట్", 1, "TERM-MOR", "GHAT-SARASWATI", 4.9, 16, 2, 8, True),
        ("T1-VEM-DOW-MARK", "Vemagiri - Dowleswaram - Markandeya Ghat", "వేమగిరి - ధవళేశ్వరం - మార్కండేయ ఘాట్", 1, "TERM-VEM", "GHAT-MARKANDEYA", 9.1, 25, 2, 10, True),
        ("T1-KAT-GOWTHAMI", "Kateru Complex - Gowthami Ghat Loop", "కాతేరు - గౌతమి ఘాట్", 1, "TERM-KAT", "GHAT-GOWTHAMI", 2.2, 10, 1, 10, True),
        ("T2-AMALAPURAM", "Amalapuram - Morampudi Feeder", "అమలాపురం - మోరంపూడి ఫీడర్", 2, "HUB-AMALAPURAM", "TERM-MOR", 58.0, 95, 2, 20, False),
        ("T2-ANTARVEDI", "Antarvedi - Dowleswaram Feeder", "అంతర్వేది - ధవళేశ్వరం ఫీడర్", 2, "HUB-ANTARVEDI", "TERM-DOW", 72.0, 115, 1, 30, False),
        ("T2-POLAVARAM", "Polavaram - Kovvur Feeder", "పోలవరం - కొవ్వూరు ఫీడర్", 2, "HUB-POLAVARAM", "TERM-KOV", 32.0, 55, 2, 20, False),
        ("T2-ELURU-KOV", "Eluru - Kovvur Feeder", "ఏలూరు - కొవ్వూరు ఫీడర్", 2, "HUB-ELURU", "TERM-KOV", 82.0, 120, 2, 25, False),
        ("T3-RJY-RAIL-GHAT", "RJY Railway Station - Pushkar Ghat Express", "రాజమండ్రి రైల్వే స్టేషన్ - పుష్కర్ ఘాట్", 3, "RAIL-RJY", "GHAT-PUSHKAR", 3.1, 12, 3, 6, True),
        ("T3-SLO-DIW", "Samalkot Junction - Diwancheruvu Trunk", "సామర్లకోట జంక్షన్ - దివాన్‌చెరువు", 3, "RAIL-SLO", "TERM-DIW", 41.0, 60, 2, 15, False),
        ("T3-NDD-KOV", "Nidadavole Junction - Kovvur Trunk", "నిడదవోలు జంక్షన్ - కొవ్వూరు", 3, "RAIL-NDD", "TERM-KOV", 18.5, 32, 2, 15, False),
        ("T1-PUSHKAR-LAL-RET", "Pushkar Ghat - Gokavaram - Lalacheruvu Return", "పుష్కర్ ఘాట్ - గోకవరం - లాలాచెరువు", 1, "GHAT-PUSHKAR", "TERM-LAL", 4.8, 17, 2, 6, True),
        ("T1-GHAT-RING-CW", "Godavari Ghat & Temple Ring (Clockwise)", "గోదావరి ఘాట్ & ఆలయ రింగ్ షటిల్", 1, "RAIL-RJY", "TERM-MOR", 11.5, 42, 2, 8, True),
        ("T1-GHAT-RING-CCW", "Godavari Ghat & Temple Ring (Return)", "గోదావరి ఘాట్ & ఆలయ రింగ్ (రిటర్న్)", 1, "TERM-MOR", "RAIL-RJY", 11.5, 42, 2, 8, True),
        ("T1-GOWTHAMI-KAT-RET", "Gowthami Ghat - Kateru Return", "గౌతమి ఘాట్ - కాతేరు రిటర్న్", 1, "GHAT-GOWTHAMI", "TERM-KAT", 2.2, 10, 1, 10, True),
    ]

    stop_sequences = {
        "T1-LAL-PUSHKAR": [("TERM-LAL", 0), ("ACC-PUSHKARNAGAR", 5), ("BUS-GOKAVARAM", 10), ("GHAT-PUSHKAR", 15)],
        "T1-DIW-KOTI": [("TERM-DIW", 0), ("TERM-LAL", 8), ("GHAT-KOTILINGALA", 22)],
        "T1-KOV-GOSHPADA": [("TERM-KOV", 0), ("GHAT-KOVVUR", 10)],
        "T1-MOR-SARASWATI": [("TERM-MOR", 0), ("RAIL-RJY", 8), ("GHAT-SARASWATI", 16)],
        "T1-VEM-DOW-MARK": [("TERM-VEM", 0), ("TERM-DOW", 8), ("GHAT-SARASWATI", 18), ("GHAT-MARKANDEYA", 25)],
        "T1-KAT-GOWTHAMI": [("TERM-KAT", 0), ("GHAT-GOWTHAMI", 10)],
        "T2-AMALAPURAM": [("HUB-AMALAPURAM", 0), ("TMP-DRAKSHARAMAM", 35), ("TERM-VEM", 75), ("TERM-MOR", 95)],
        "T2-ANTARVEDI": [("HUB-ANTARVEDI", 0), ("HUB-AMALAPURAM", 50), ("TERM-DOW", 115)],
        "T2-POLAVARAM": [("HUB-POLAVARAM", 0), ("TERM-KOV", 55)],
        "T2-ELURU-KOV": [("HUB-ELURU", 0), ("RAIL-NDD", 85), ("TERM-KOV", 120)],
        "T3-RJY-RAIL-GHAT": [("RAIL-RJY", 0), ("BUS-GOKAVARAM", 6), ("GHAT-PUSHKAR", 12)],
        "T3-SLO-DIW": [("RAIL-SLO", 0), ("TERM-RAJ", 35), ("TERM-DIW", 60)],
        "T3-NDD-KOV": [("RAIL-NDD", 0), ("TERM-KOV", 32)],
        "T1-PUSHKAR-LAL-RET": [("GHAT-PUSHKAR", 0), ("BUS-GOKAVARAM", 5), ("RAIL-RJY", 9), ("ACC-PUSHKARNAGAR", 13), ("TERM-LAL", 17)],
        "T1-GHAT-RING-CW": [("RAIL-RJY", 0), ("BUS-GOKAVARAM", 5), ("GHAT-PUSHKAR", 10), ("GHAT-KOTILINGALA", 15), ("TMP-KOTILINGESWARA", 18), ("GHAT-SARASWATI", 24), ("GHAT-MARKANDEYA", 30), ("TERM-DOW", 36), ("TERM-MOR", 42)],
        "T1-GHAT-RING-CCW": [("TERM-MOR", 0), ("TERM-DOW", 6), ("GHAT-MARKANDEYA", 12), ("GHAT-SARASWATI", 18), ("TMP-KOTILINGESWARA", 23), ("GHAT-KOTILINGALA", 26), ("GHAT-PUSHKAR", 31), ("BUS-GOKAVARAM", 36), ("RAIL-RJY", 42)],
        "T1-GOWTHAMI-KAT-RET": [("GHAT-GOWTHAMI", 0), ("TERM-KAT", 10)],
    }

    route_map: dict[str, Route] = {}
    for rcode, rname_en, rname_te, tier, ocode, dcode, dist, btime, min_b, headw, fng in route_specs:
        orig = loc_map[ocode]
        dest = loc_map[dcode]
        seq = stop_sequences.get(rcode, [(ocode, 0), (dcode, btime)])
        coords = [[loc_map[sc].lat, loc_map[sc].lng] for sc, _ in seq]
        r = Route(
            route_code=rcode,
            route_name_en=rname_en,
            route_name_te=rname_te,
            tier=tier,
            origin_location_id=orig.location_id,
            destination_location_id=dest.location_id,
            distance_km=dist,
            base_travel_min=btime,
            min_required_buses=min_b,
            max_headway_min=headw,
            fill_and_go_enabled=fng,
            route_geojson=coords,
            route_geom=wkt_linestring(coords),
        )
        db.add(r)
        db.flush()
        for order_idx, (sc, tmin) in enumerate(seq, start=1):
            db.add(
                RouteStop(
                    route_id=r.route_id,
                    location_id=loc_map[sc].location_id,
                    stop_order=order_idx,
                    travel_min_from_origin=tmin,
                )
            )
        route_map[rcode] = r
    db.flush()

    # Boarding bays inside the 10 temporary terminals (4 bays seeded per complex for crisp UI)
    terminal_route_links = {
        "TERM-LAL": "T1-LAL-PUSHKAR",
        "TERM-DIW": "T1-DIW-KOTI",
        "TERM-KOV": "T1-KOV-GOSHPADA",
        "TERM-MOR": "T1-MOR-SARASWATI",
        "TERM-VEM": "T1-VEM-DOW-MARK",
        "TERM-KAT": "T1-KAT-GOWTHAMI",
    }
    for tcode, _bays, _hcap, _p in temp_specs:
        tid = loc_map[tcode].location_id
        linked_rid = route_map[terminal_route_links[tcode]].route_id if tcode in terminal_route_links else None
        for idx in range(1, 5):
            db.add(
                BoardingBay(
                    terminal_id=tid,
                    bay_number=f"B{idx}",
                    assigned_route_id=linked_rid if idx <= 2 else None,
                    status="BOARDING" if idx == 1 else "FREE",
                )
            )

    # Pre-mapped alternative route & sample restriction on Godavari Bridge corridor
    r_rj = route_map["T1-KOV-GOSHPADA"]
    alt_coords = [[17.0110, 81.7145], [17.0185, 81.7210], [17.0128, 81.7275]]
    db.add(
        AlternativeRoute(
            primary_route_id=r_rj.route_id,
            alt_name="Kovvur Northern Canal Bypass",
            extra_distance_km=1.3,
            extra_time_min=4,
            alt_geojson=alt_coords,
            alt_geom=wkt_linestring(alt_coords),
            priority_rank=1,
        )
    )
    db.add(
        RoadRestriction(
            route_id=route_map["T1-LAL-PUSHKAR"].route_id,
            restriction_type="ONE_WAY",
            segment_geojson=[[17.012, 81.778], [17.001, 81.773]],
            segment_geom=wkt_linestring([[17.012, 81.778], [17.001, 81.773]]),
            is_active=True,
        )
    )

    # 3. 54-Bus Unified Fleet (APSRTC + RTO Requisitioned + E-Buses) + Drivers & Conductors
    route_cycle = list(route_map.values())
    terminal_ids = [loc_map[t[0]].location_id for t in temp_specs]
    buses: list[Bus] = []

    for i in range(1, 55):
        assigned_route = route_cycle[(i - 1) % len(route_cycle)]
        home_tid = terminal_ids[(i - 1) % len(terminal_ids)]
        is_reserve = i > 46  # ~15% (8 of 54) in holding-yard reserve
        is_ebus = (i % 5 == 0)
        if is_ebus:
            op_type, b_type, cap, crush = "APSRTC", "E_BUS", 45, 58
        elif i % 4 == 0:
            op_type, b_type, cap, crush = "RTO_PRIVATE", "EXPRESS", 52, 65
        elif i % 7 == 0:
            op_type, b_type, cap, crush = "RTO_SCHOOL", "CITY_SHUTTLE", 40, 50
        else:
            op_type, b_type, cap, crush = "APSRTC", "PALLEVELUGU" if assigned_route.tier == 2 else "CITY_SHUTTLE", 50, 65

        if i == 53:
            op_status = "UNDER_MAINTENANCE"
        elif i == 54:
            op_status = "OUT_OF_SERVICE"
        elif is_reserve:
            op_status = "RESERVE"
        elif i % 9 == 0:
            op_status = "IDLE"
        elif i % 6 == 0:
            op_status = "AVAILABLE"
        elif i % 3 == 0:
            op_status = "OCCUPIED"
        else:
            op_status = "ACTIVE"

        orig_loc = db.get(Location, assigned_route.origin_location_id)
        dest_loc = db.get(Location, assigned_route.destination_location_id)
        home_loc = db.get(Location, home_tid)
        progress = round(((i * 17) % 80 + 10) / 100.0, 2) if not is_reserve else 0.0
        if orig_loc and dest_loc and op_status in ("ACTIVE", "OCCUPIED", "AVAILABLE"):
            lat = round(orig_loc.lat + (dest_loc.lat - orig_loc.lat) * progress, 5)
            lng = round(orig_loc.lng + (dest_loc.lng - orig_loc.lng) * progress, 5)
            loc_name = f"En route: {orig_loc.name_en.split('(')[0].strip()}"
        else:
            lat = home_loc.lat if home_loc else 17.0005
            lng = home_loc.lng if home_loc else 81.7725
            loc_name = home_loc.name_en if home_loc else "Holding Yard"

        bus = Bus(
            registration_no=f"AP39Z{1000 + i}",
            fleet_code=f"PRV-{i:03d}",
            operator_type=op_type,
            bus_type=b_type,
            seating_capacity=cap,
            crush_capacity=crush,
            is_electric=is_ebus,
            battery_soc_pct=float(85 - (i % 6) * 10) if is_ebus else 100.0,
            operational_status=op_status,
            home_terminal_id=home_tid,
            current_route_id=None if op_status in ("RESERVE", "UNDER_MAINTENANCE", "OUT_OF_SERVICE") else assigned_route.route_id,
            current_location_name=loc_name,
            route_progress=progress,
            current_lat=lat,
            current_lng=lng,
            is_simulated=True,
        )
        db.add(bus)
        buses.append(bus)
    db.flush()

    now = datetime.now(timezone.utc)
    drivers_list: list[Driver] = []
    conductors_list: list[Conductor] = []
    for i in range(1, 55):
        drv = Driver(employee_code=f"DRV-{i:03d}", name=f"Driver {i:03d}", phone=f"984801{i:04d}", status="ON_TRIP" if i <= 46 else "AVAILABLE")
        con = Conductor(employee_code=f"CON-{i:03d}", name=f"Conductor {i:03d}", phone=f"984802{i:04d}", status="ON_TRIP" if i <= 46 else "AVAILABLE")
        db.add(drv)
        db.add(con)
        drivers_list.append(drv)
        conductors_list.append(con)
    db.flush()

    for i, bus in enumerate(buses):
        db.add(
            DriverShift(
                driver_id=drivers_list[i].driver_id,
                bus_id=bus.bus_id,
                shift_start=now - timedelta(hours=2),
                shift_end=now + timedelta(hours=6),
                hours_worked=2.0,
                relief_terminal_id=bus.home_terminal_id,
            )
        )
        trip_id = None
        if bus.current_route_id:
            t = Trip(
                route_id=bus.current_route_id,
                bus_id=bus.bus_id,
                driver_id=drivers_list[i].driver_id,
                conductor_id=conductors_list[i].conductor_id,
                trip_status="IN_TRANSIT" if bus.operational_status in ("ACTIVE", "OCCUPIED") else "BOARDING",
            )
            db.add(t)
            db.flush()
            trip_id = t.trip_id

        if bus.operational_status == "OCCUPIED":
            pax = int(bus.seating_capacity * 0.92)
        elif bus.operational_status == "ACTIVE":
            pax = int(bus.seating_capacity * ((i % 4 + 2) * 0.15))
        elif bus.operational_status == "AVAILABLE":
            pax = int(bus.seating_capacity * 0.18)
        else:
            pax = 0
        occ_pct = round((pax / bus.seating_capacity) * 100.0, 1)
        alert_st = "FULL" if occ_pct >= 100 else ("NEARLY_FULL" if occ_pct >= 85 else "NORMAL")
        if pax == 0:
            occ_status = "EMPTY"
        elif occ_pct < 50:
            occ_status = "PARTIALLY_EMPTY"
        elif occ_pct < 95:
            occ_status = "PARTIALLY_FULL"
        else:
            occ_status = "FULL"
        db.add(
            OccupancySnapshot(
                bus_id=bus.bus_id,
                trip_id=trip_id,
                current_passengers=pax,
                occupancy_pct=occ_pct,
                occupancy_status=occ_status,
                alert_state=alert_st,
            )
        )

    # Seed Queue Records & Hourly Predicted vs Actual Demand Forecasts
    queue_seeds = [
        ("GHAT-PUSHKAR", 145, "YELLOW", "HIGH"),
        ("GHAT-KOTILINGALA", 55, "GREEN", "MEDIUM"),
        ("GHAT-KOVVUR", 120, "YELLOW", "HIGH"),
        ("TERM-LAL", 160, "RED", "HIGH"),
        ("TERM-DIW", 85, "YELLOW", "MEDIUM"),
        ("RAIL-RJY", 190, "RED", "HIGH"),
        ("TERM-KOV", 40, "GREEN", "LOW"),
    ]
    for lcode, wpax, clevel, qclevel in queue_seeds:
        db.add(
            QueueRecord(
                location_id=loc_map[lcode].location_id,
                waiting_pax=wpax,
                crowd_level=clevel,
                queue_crowd_level=qclevel,
                is_estimate=True,
                source="SIMULATOR",
            )
        )

    slots = [
        ("04:00", 1.1),
        ("06:00", 1.8),
        ("08:00", 2.2),
        ("10:00", 1.6),
        ("12:00", 1.0),
        ("14:00", 0.75),
    ]
    forecast_locs = [("GHAT-PUSHKAR", 420), ("TERM-LAL", 380), ("RAIL-RJY", 460), ("GHAT-KOVVUR", 310), ("TERM-DIW", 290)]
    for idx_l, (lcode, base_d) in enumerate(forecast_locs):
        for idx_s, (slot, mult) in enumerate(slots):
            pred = int(base_d * mult)
            act = int(pred * (1.14 if (idx_l + idx_s) % 3 == 0 else 0.91))
            db.add(
                DemandForecast(
                    location_id=loc_map[lcode].location_id,
                    slot_label=slot,
                    predicted_pax=pred,
                    actual_pax=act,
                    surge_flag=act > pred * 1.1,
                )
            )

    db.add(
        Incident(
            incident_type="DELAY",
            bus_id=buses[52].bus_id,
            route_id=route_cycle[0].route_id,
            reported_by="SYSTEM-SEED",
            description="PRV-053 scheduled brake inspection at Lalacheruvu depot",
            severity="LOW",
            status="OPEN",
        )
    )

    db.add(
        ShuttleSchedule(
            origin_ghat_id=loc_map["GHAT-PUSHKAR"].location_id,
            destination_location_id=loc_map["TMP-KOTILINGESWARA"].location_id,
            bay_number="B1",
            aggregated_pax=18,
            scheduled_departure=now + timedelta(minutes=10),
            status="AGGREGATING",
        )
    )

    # Verified Godavari & Rajamahendravaram Tourist, Temple, Spiritual & Historical Places
    tourist_specs = [
        (
            "PLC-KOTILINGESWARA",
            "Kotilingeswara Swamy Temple",
            "కోటిలింగేశ్వర స్వామి ఆలయం",
            "TEMPLE",
            "Ancient riverside Shiva temple beside Kotilingala Ghat, a major post-bath pilgrimage stop.",
            "కోటిలింగాల ఘాట్ పక్కన ఉన్న ప్రాచీన శివాలయం.",
            "/images/ghat_mamidi_aakulu.jpg",
            17.0092,
            81.7720,
            "GHAT-KOTILINGALA",
        ),
        (
            "PLC-ISKCON",
            "ISKCON Sri Sri Radha Gopinath Temple",
            "ఇస్కాన్ శ్రీ రాధా గోపీనాథ్ ఆలయం",
            "SPIRITUAL",
            "Serene riverside spiritual center near Gowthami Ghat along the Godavari banks.",
            "గౌతమి ఘాట్ సమీపంలో గోదావరి తీరంలోని ఆధ్యాత్మిక కేంద్రం.",
            "/images/floral_ghat_diyas.jpg",
            17.0185,
            81.7718,
            "GHAT-GOWTHAMI",
        ),
        (
            "PLC-GODAVARI-BRIDGE",
            "Godavari Arch Bridge & Rail-cum-Road View",
            "గోదావరి ఆర్చ్ వంతెన",
            "HISTORICAL",
            "Iconic bowstring-girder arch bridge spanning the Godavari between Rajamahendravaram and Kovvur.",
            "రాజమహేంద్రవరం మరియు కొవ్వూరు మధ్య గోదావరిపై ఉన్న ప్రసిద్ధ ఆర్చ్ వంతెన.",
            "/images/godavari_arch_bridge.jpg",
            17.0056,
            81.7618,
            "GHAT-PUSHKAR",
        ),
        (
            "PLC-DOWLESWARAM",
            "Sir Arthur Cotton Barrage & Museum",
            "ధవళేశ్వరం కాటన్ బ్యారేజ్ & మ్యూజియం",
            "HISTORICAL",
            "Historic 19th-century irrigation barrage across the Godavari with Cotton Memorial Museum.",
            "చారిత్రాత్మక ధవళేశ్వరం బ్యారేజ్ మరియు సర్ ఆర్థర్ కాటన్ మ్యూజియం.",
            "/images/cotton_barrage.jpg",
            16.9382,
            81.7715,
            "TERM-DOW",
        ),
        (
            "PLC-KADIYAM",
            "Kadiyapulanka Flower Nurseries",
            "కడియపులంక పూల నర్సరీలు",
            "TOURIST",
            "Famous botanical & floral nursery belt south of Rajamahendravaram along the East Godavari corridor.",
            "రాజమహేంద్రవరం దక్షిణాన ఉన్న ప్రసిద్ధ పూల మరియు మొక్కల నర్సరీ ప్రాంతం.",
            "/images/kadiyam_nurseries.jpg",
            16.9012,
            81.8325,
            "TERM-VEM",
        ),
        (
            "PLC-PATTISEEMA",
            "Pattiseema Veerabhadra Swamy Temple",
            "పట్టిసీమ వీరభద్ర స్వామి ఆలయం",
            "TEMPLE",
            "Sacred island shrine on the Godavari river near Polavaram.",
            "పోలవరం సమీపంలో గోదావరి నది మధ్యలో ఉన్న పవిత్ర శైవ క్షేత్రం.",
            "/images/pushkaralu_river_ghats.jpg",
            17.2095,
            81.6572,
            "HUB-POLAVARAM",
        ),
        (
            "PLC-DRAKSHARAMAM",
            "Draksharamam Bhimeswara Swamy Temple",
            "ద్రాక్షారామం భీమేశ్వర స్వామి ఆలయం",
            "TEMPLE",
            "One of the Pancharama Kshetras, renowned for its ancient Chalukyan architecture.",
            "పంచారామ క్షేత్రాలలో ఒకటైన ప్రసిద్ధ ద్రాక్షారామ ఆలయం.",
            "/images/godavari_sunrise.jpg",
            16.7932,
            82.0635,
            "HUB-AMALAPURAM",
        ),
        (
            "PLC-ANNAVARAM",
            "Annavaram Satyanarayana Swamy Temple",
            "అన్నవరం సత్యనారాయణ స్వామి ఆలయం",
            "TEMPLE",
            "Major hilltop shrine on Ratnagiri Hill accessible via NH-16 and Samalkot Junction.",
            "రత్నగిరి కొండపై ఉన్న ప్రసిద్ధ శ్రీ సత్యనారాయణ స్వామి ఆలయం.",
            "/images/annavaram_hill_temple.jpg",
            17.2835,
            82.4045,
            "RAIL-SLO",
        ),
    ]
    for pcode, p_en, p_te, pcat, d_en, d_te, img, plat, plng, near_code in tourist_specs:
        db.add(
            TouristPlace(
                code=pcode,
                name_en=p_en,
                name_te=p_te,
                category=pcat,
                description_en=d_en,
                description_te=d_te,
                image_url=img,
                lat=plat,
                lng=plng,
                geom=wkt_point(plat, plng),
                nearest_location_id=loc_map[near_code].location_id,
            )
        )

    # 4. Demo Staff Accounts (JWT RBAC) - all 54 conductors can log in with pravaah@con
    demo_users = [
        ("ADMIN-01", "APSRTC Control Officer", "ADMIN", "pravaah@admin", None),
        ("RTO-01", "RTO Terminal Supervisor", "RTO", "pravaah@rto", None),
        ("DRV-001", "Driver PRV-001", "DRIVER", "pravaah@drv", buses[0].bus_id),
    ]
    con_hash = hash_password("pravaah@con")
    for emp_code, fname, role, pwd, bid in demo_users:
        db.add(
            StaffUser(
                employee_code=emp_code,
                full_name=fname,
                role=role,
                password_hash=hash_password(pwd),
                assigned_bus_id=bid,
            )
        )
    for idx, b in enumerate(buses, start=1):
        db.add(
            StaffUser(
                employee_code=f"CON-{idx:03d}",
                full_name=f"Conductor {b.fleet_code}",
                role="CONDUCTOR",
                password_hash=con_hash,
                assigned_bus_id=b.bus_id,
            )
        )

    db.commit()
    return {
        "locations": db.query(Location).count(),
        "routes": db.query(Route).count(),
        "buses": db.query(Bus).count(),
    }
