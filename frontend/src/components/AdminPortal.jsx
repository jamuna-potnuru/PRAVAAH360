import { useEffect, useState } from "react";
import { CircleMarker, MapContainer, Polyline, Popup, TileLayer } from "react-leaflet";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import {
  AlertTriangle,
  BarChart3,
  Bus,
  CheckCircle2,
  Cpu,
  LayoutGrid,
  Map,
  ShieldCheck,
  TrendingUp,
  Wrench,
  XCircle,
} from "lucide-react";
import { api, WS_BASE } from "../api/client";
import { useLanguage } from "../i18n/LanguageContext";

const TIER_COLORS = { 1: "#0284c7", 2: "#059669", 3: "#0369a1" };
const STATUS_BADGE = {
  ACTIVE: "bg-emerald-50 text-emerald-700 border-emerald-200",
  OCCUPIED: "bg-amber-50 text-amber-700 border-amber-200",
  AVAILABLE: "bg-sky-50 text-sky-700 border-sky-200",
  IDLE: "bg-slate-100 text-slate-600 border-slate-200",
  RESERVE: "bg-sky-50 text-sky-800 border-sky-200",
  REASSIGNED: "bg-emerald-100 text-emerald-900 border-emerald-400",
  UNDER_MAINTENANCE: "bg-amber-50 text-amber-800 border-amber-200",
  OUT_OF_SERVICE: "bg-rose-50 text-rose-700 border-rose-200",
  CHARGING: "bg-emerald-50 text-emerald-800 border-emerald-200",
};

export default function AdminPortal() {
  const { t } = useLanguage();
  const [user, setUser] = useState(() => {
    try {
      const saved = localStorage.getItem("pravaah_admin_user");
      return saved && localStorage.getItem("pravaah_admin_token") ? JSON.parse(saved) : null;
    } catch {
      return null;
    }
  });
  const [empCode, setEmpCode] = useState("ADMIN-01");
  const [password, setPassword] = useState("pravaah@admin");
  const [authError, setAuthError] = useState("");
  const [signingIn, setSigningIn] = useState(false);
  const [tab, setTab] = useState("map");

  const [locations, setLocations] = useState([]);
  const [routes, setRoutes] = useState([]);
  const [buses, setBuses] = useState([]);
  const [demand, setDemand] = useState({ location_demand: [], route_flow: [], forecast_series: [] });
  const [forecastData, setForecastData] = useState(null);
  const [allocationData, setAllocationData] = useState(null);
  const [kpis, setKpis] = useState(null);
  const [alerts, setAlerts] = useState([]);
  const [postBathClusters, setPostBathClusters] = useState([]);
  const [incidents, setIncidents] = useState([]);

  // Engine 1 & Engine 2 Controls
  const [dayOfFest, setDayOfFest] = useState(6);
  const [auspiciousWeight, setAuspiciousWeight] = useState(1.8);
  const [rainFlag, setRainFlag] = useState(0);
  const [fleetTotalInput, setFleetTotalInput] = useState(1000);
  const [reservePctInput, setReservePctInput] = useState(15);
  const [planningHour, setPlanningHour] = useState(6);
  const [engineMsg, setEngineMsg] = useState("");

  // Fleet Filters
  const [filterStatus, setFilterStatus] = useState("");
  const [filterRoute, setFilterRoute] = useState("");
  const [filterLocation, setFilterLocation] = useState("");

  // Selected Shortage Alert & Decision State
  const [selectedAlert, setSelectedAlert] = useState(null);
  const [modifyBusId, setModifyBusId] = useState("");
  const [modifyLocId, setModifyLocId] = useState("");
  const [decisionNotes, setDecisionNotes] = useState("");
  const [actionMsg, setActionMsg] = useState("");

  async function refreshAll(isAuthed = Boolean(user)) {
    try {
      const [locs, rts, flt, dem, fc, alloc, kpiData, incs] = await Promise.all([
        api.locations(),
        api.routes(),
        api.buses({ operational_status: filterStatus, route_id: filterRoute, location_id: filterLocation }),
        api.demandAnalytics(),
        api.latestForecasts(),
        api.latestAllocation(),
        api.kpis(),
        api.incidents(),
      ]);
      setLocations(locs);
      setRoutes(rts);
      setBuses(flt);
      setDemand(dem);
      setForecastData(fc);
      setAllocationData(alloc);
      setKpis(kpiData);
      setIncidents(incs);

      if (isAuthed) {
        const [al, pb] = await Promise.all([api.shortageAlerts(), api.adminPostBathClusters()]);
        setAlerts(al);
        setPostBathClusters(pb);
        if (selectedAlert) {
          const updated = al.find((a) => a.alert_id === selectedAlert.alert_id);
          if (updated) setSelectedAlert(updated);
        } else if (al.length > 0) {
          setSelectedAlert(al[0]);
        }
      }
    } catch {
      // ignore transient refresh error
    }
  }

  useEffect(() => {
    refreshAll(Boolean(user));
  }, [user, filterStatus, filterRoute, filterLocation]);

  useEffect(() => {
    let ws;
    let closedByUser = false;
    function connectWs() {
      ws = new WebSocket(`${WS_BASE}/ws/control-room`);
      ws.onmessage = (evt) => {
        try {
          const msg = JSON.parse(evt.data);
          if (msg.event === "gps_batch" && msg.buses) {
            const byId = new Map(msg.buses.map((b) => [b.bus_id, b]));
            setBuses((prev) =>
              prev.map((b) => {
                const u = byId.get(b.bus_id);
                return u
                  ? {
                      ...b,
                      current_lat: u.lat,
                      current_lng: u.lng,
                      speed_kmph: u.speed_kmph ?? b.speed_kmph,
                      route_progress: u.route_progress ?? b.route_progress,
                      current_location_name: u.current_location_name ?? b.current_location_name,
                      reassigned_eta_min: u.reassigned_eta_min ?? b.reassigned_eta_min,
                      last_gps_at: u.last_gps_at ?? b.last_gps_at,
                    }
                  : b;
              })
            );
          } else if (
            [
              "shortage_alert_created",
              "occupancy_updated",
              "dispatch_instruction",
              "incident_reported",
              "reallocation_verified",
              "post_bath_updated",
              "post_bath_shuttle_dispatched",
            ].includes(msg.event)
          ) {
            refreshAll(Boolean(user));
          }
        } catch {
          // ignore
        }
      };
      ws.onclose = () => {
        if (!closedByUser) setTimeout(connectWs, 2500);
      };
    }
    connectWs();
    return () => {
      closedByUser = true;
      if (ws) ws.close();
    };
  }, [user]);

  async function handleLogin(e) {
    e.preventDefault();
    setAuthError("");
    setSigningIn(true);
    try {
      const res = await api.login(empCode, password);
      localStorage.setItem("pravaah_token", res.access_token);
      localStorage.setItem("pravaah_admin_token", res.access_token);
      localStorage.setItem("pravaah_admin_user", JSON.stringify(res.user));
      setUser(res.user);
      await refreshAll(true);
    } catch (err) {
      setAuthError(err.message);
    } finally {
      setSigningIn(false);
    }
  }

  function handleLogout() {
    localStorage.removeItem("pravaah_admin_token");
    localStorage.removeItem("pravaah_admin_user");
    localStorage.removeItem("pravaah_token");
    setUser(null);
  }

  async function handleRunForecast() {
    setEngineMsg("");
    try {
      const res = await api.runForecasts({
        day_of_festival: Number(dayOfFest),
        auspicious_weight: Number(auspiciousWeight),
        rain_flag: Number(rainFlag),
        train_surge_bonus: 1,
      });
      setEngineMsg(`Engine 1 LightGBM complete: ${res.generated_rows} hourly predictions (MAPE ${res.metrics.mape_pct}%)`);
      await refreshAll(true);
    } catch (err) {
      setEngineMsg(err.message);
    }
  }

  async function handleRunAllocation() {
    setEngineMsg("");
    try {
      const res = await api.generateAllocation({
        total_available_buses: Number(fleetTotalInput),
        reserve_pct: Number(reservePctInput),
        planning_hour: Number(planningHour),
        apply_to_live_fleet: Number(fleetTotalInput) <= 60,
      });
      setEngineMsg(
        `Engine 2 OR-Tools (${res.solver_status}): Allocated ${res.allocated_buses} buses + ${res.reserve_buses} reserve out of ${res.total_available_buses}`
      );
      await refreshAll(true);
    } catch (err) {
      setEngineMsg(err.message);
    }
  }

  async function handleRunSweep() {
    setActionMsg("");
    try {
      const res = await api.runSweep();
      setActionMsg(`15-Min Sweep: Verified ${res.verified_dispatches} dispatch(es), created ${res.proactive_alerts_created} proactive alert(s).`);
      await refreshAll(true);
    } catch (err) {
      setActionMsg(err.message);
    }
  }

  async function handleDecision(decision) {
    if (!selectedAlert) return;
    setActionMsg("");
    try {
      const topRec = selectedAlert.recommendations?.[0];
      const res = await api.decideReallocation(selectedAlert.alert_id, {
        decision,
        selected_rec_id: topRec?.rec_id || null,
        modified_bus_id: decision === "MODIFIED" && modifyBusId ? Number(modifyBusId) : null,
        modified_location_id: decision === "MODIFIED" && modifyLocId ? Number(modifyLocId) : null,
        notes: decisionNotes || `${decision} by ${user?.employee_code}`,
      });
      setActionMsg(
        `Report #${selectedAlert.alert_id}: ${res.status}${
          res.dispatched_bus ? ` — ${res.dispatched_bus} dispatched & Conductor ${res.notified_conductor} notified` : ""
        }`
      );
      setDecisionNotes("");
      await refreshAll(true);
    } catch (err) {
      setActionMsg(err.message);
    }
  }

  if (!user) {
    return (
      <main className="flex-1 max-w-md w-full mx-auto p-6 flex items-center">
        <form onSubmit={handleLogin} className="w-full bg-white rounded-2xl border border-slate-200 p-6 shadow-sm space-y-4">
          <div className="flex items-center gap-2.5">
            <div className="w-10 h-10 rounded-xl bg-sky-50 text-sky-700 flex items-center justify-center">
              <ShieldCheck className="w-6 h-6" />
            </div>
            <div>
              <h2 className="text-lg font-bold text-slate-900">{t("adminLoginTitle")}</h2>
              <p className="text-xs text-slate-500">Demo: ADMIN-01 / pravaah@admin</p>
            </div>
          </div>
          <input
            className="w-full border border-slate-200 rounded-xl px-3 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-sky-500"
            value={empCode}
            onChange={(e) => setEmpCode(e.target.value)}
            placeholder="Employee Code"
          />
          <input
            type="password"
            className="w-full border border-slate-200 rounded-xl px-3 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-sky-500"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="Password"
          />
          {authError && <p className="text-xs text-rose-600">{authError}</p>}
          <button
            disabled={signingIn}
            className="w-full bg-sky-600 hover:bg-sky-700 disabled:opacity-60 text-white font-semibold py-2.5 rounded-xl transition"
          >
            {signingIn ? "Signing in..." : t("enterControlRoom")}
          </button>
        </form>
      </main>
    );
  }

  const openAlertsCount = alerts.filter((a) => ["PENDING", "UNDER_ANALYSIS", "RECOMMENDATION_GENERATED"].includes(a.status)).length;
  const reserveBuses = buses.filter((b) => ["RESERVE", "IDLE", "AVAILABLE"].includes(b.operational_status));

  const navItems = [
    { id: "map", label: t("navMap"), icon: Map },
    { id: "forecast", label: t("navForecast"), icon: TrendingUp },
    { id: "allocation", label: t("navAllocation"), icon: Cpu },
    { id: "alerts", label: `${t("navApprovals")} (${openAlertsCount})`, icon: AlertTriangle },
    { id: "fleet", label: `${t("navFleet")} (${buses.length})`, icon: Bus },
    { id: "postbath", label: `${t("navPostBath")} (${postBathClusters.length})`, icon: Bus },
    { id: "incidents", label: t("navIncidents"), icon: BarChart3 },
  ];

  return (
    <div className="flex-1 flex flex-col lg:flex-row max-w-[1440px] w-full mx-auto">
      {/* Left Navigation Sidebar */}
      <aside className="lg:w-64 bg-white border-b lg:border-b-0 lg:border-r border-slate-200 p-4 space-y-4 shrink-0">
        <div className="px-2 flex items-start justify-between gap-2">
          <div>
            <p className="text-xs font-semibold uppercase tracking-wider text-slate-400">{t("controlRoom")}</p>
            <p className="text-sm font-bold text-slate-900 mt-0.5">{user.full_name}</p>
            <p className="text-xs text-emerald-700 font-medium">{user.role} • {user.employee_code}</p>
          </div>
          <button
            onClick={handleLogout}
            className="text-xs font-medium text-slate-500 hover:text-rose-600 px-2 py-1 rounded-lg hover:bg-rose-50 transition"
          >
            Sign Out
          </button>
        </div>

        <nav className="flex flex-wrap lg:flex-col gap-1.5 pb-1">
          {navItems.map((item) => {
            const Icon = item.icon;
            const active = tab === item.id;
            return (
              <button
                key={item.id}
                onClick={() => setTab(item.id)}
                className={`flex items-center gap-2.5 px-3 py-2.5 rounded-xl text-xs sm:text-sm font-medium whitespace-nowrap transition ${
                  active
                    ? "bg-sky-50 text-sky-700 border border-sky-200 font-semibold"
                    : "text-slate-600 hover:bg-slate-50"
                }`}
              >
                <Icon className={`w-4 h-4 shrink-0 ${active ? "text-sky-600" : "text-slate-400"}`} />
                {item.label}
              </button>
            );
          })}
        </nav>

        {kpis && (
          <div className="hidden lg:block bg-slate-50 rounded-xl border border-slate-200 p-3 space-y-2 text-xs">
            <p className="font-semibold text-slate-700 flex items-center gap-1.5">
              <LayoutGrid className="w-3.5 h-3.5 text-emerald-600" /> Live Pulse
            </p>
            <div className="flex justify-between">
              <span className="text-slate-500">Fleet Utilization</span>
              <span className="font-bold text-emerald-700">{kpis.fleet_utilization_pct}%</span>
            </div>
            <div className="flex justify-between">
              <span className="text-slate-500">Avg Occupancy</span>
              <span className="font-bold text-sky-700">{kpis.avg_bus_occupancy_pct}%</span>
            </div>
            <div className="flex justify-between">
              <span className="text-slate-500">Source Lock</span>
              <span className="font-bold text-emerald-700">{kpis.source_route_service_level_pct}%</span>
            </div>
          </div>
        )}
      </aside>

      {/* Main Content Area */}
      <main className="flex-1 p-4 sm:p-6 space-y-5 overflow-x-hidden">
        {/* Top Summary Strip (4 concise cards) */}
        {kpis && (
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
            <div className="bg-white rounded-xl border border-slate-200 p-3.5 shadow-sm">
              <p className="text-xs text-slate-500">{t("fleetUtil")}</p>
              <p className="text-xl font-bold text-emerald-700 mt-0.5">{kpis.fleet_utilization_pct}%</p>
            </div>
            <div className="bg-white rounded-xl border border-slate-200 p-3.5 shadow-sm">
              <p className="text-xs text-slate-500">{t("avgWait")}</p>
              <p className="text-xl font-bold text-sky-700 mt-0.5">{kpis.avg_waiting_time_min} min</p>
            </div>
            <div className="bg-white rounded-xl border border-slate-200 p-3.5 shadow-sm">
              <p className="text-xs text-slate-500">{t("sourceLock")}</p>
              <p className="text-xl font-bold text-emerald-700 mt-0.5">{kpis.source_route_service_level_pct}%</p>
            </div>
            <div className="bg-white rounded-xl border border-slate-200 p-3.5 shadow-sm">
              <p className="text-xs text-slate-500">{t("openAlerts")}</p>
              <p className="text-xl font-bold text-rose-600 mt-0.5">{kpis.open_shortage_alerts}</p>
            </div>
          </div>
        )}

        {/* TAB 1: LIVE GIS MAP */}
        {tab === "map" && (
          <div className="grid grid-cols-1 xl:grid-cols-4 gap-5">
            <div className="bg-white rounded-2xl border border-slate-200 p-4 shadow-sm space-y-3">
              <h3 className="font-bold text-sm text-slate-900">Map & Fleet Filters</h3>
              <select className="w-full border border-slate-200 rounded-xl px-3 py-2 text-xs" value={filterStatus} onChange={(e) => setFilterStatus(e.target.value)}>
                <option value="">All Statuses</option>
                {Object.keys(STATUS_BADGE).map((s) => (
                  <option key={s} value={s}>{s}</option>
                ))}
              </select>
              <select className="w-full border border-slate-200 rounded-xl px-3 py-2 text-xs" value={filterRoute} onChange={(e) => setFilterRoute(e.target.value)}>
                <option value="">All 3-Tier Routes</option>
                {routes.map((r) => (
                  <option key={r.route_id} value={r.route_id}>{r.route_code}</option>
                ))}
              </select>
              <select className="w-full border border-slate-200 rounded-xl px-3 py-2 text-xs" value={filterLocation} onChange={(e) => setFilterLocation(e.target.value)}>
                <option value="">All Ghats & Terminals</option>
                {locations.map((l) => (
                  <option key={l.location_id} value={l.location_id}>{l.name_en}</option>
                ))}
              </select>

              <div className="pt-3 border-t border-slate-100 space-y-1.5 text-xs">
                <p className="font-semibold text-slate-700">10 Temporary Bus Complexes</p>
                <div className="max-h-60 overflow-y-auto space-y-1">
                  {locations
                    .filter((l) => l.location_type === "TEMP_TERMINAL")
                    .map((t) => (
                      <div key={t.location_id} className="flex justify-between py-1 border-b border-slate-100">
                        <span className="truncate pr-2 text-slate-700">{t.name_en.replace(" Temporary Bus Complex", "")}</span>
                        <span className="text-sky-700 font-medium shrink-0">{t.total_bays} bays</span>
                      </div>
                    ))}
                </div>
              </div>
            </div>

            <div className="xl:col-span-3 bg-white rounded-2xl border border-slate-200 overflow-hidden shadow-sm min-h-[520px]">
              <MapContainer center={[17.005, 81.775]} zoom={12} className="h-full w-full min-h-[520px]">
                <TileLayer attribution="&copy; OpenStreetMap" url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png" />
                {routes.map((r) => (
                  <Polyline key={r.route_id} positions={r.route_geojson} pathOptions={{ color: TIER_COLORS[r.tier] || "#0284c7", weight: 3, opacity: 0.6 }} />
                ))}
                {locations.map((loc) => (
                  <CircleMarker
                    key={`loc-${loc.location_id}`}
                    center={[loc.lat, loc.lng]}
                    radius={loc.location_type === "TEMP_TERMINAL" ? 7 : 5}
                    pathOptions={{ color: loc.location_type === "GHAT" ? "#059669" : "#0284c7", fillOpacity: 0.7 }}
                  >
                    <Popup>
                      <strong>{loc.name_en}</strong><br />
                      {loc.location_type} (Tier {loc.tier})
                    </Popup>
                  </CircleMarker>
                ))}
                {buses
                  .filter((b) => b.current_lat && b.current_lng)
                  .map((b) => (
                    <CircleMarker
                      key={`bus-${b.bus_id}`}
                      center={[b.current_lat, b.current_lng]}
                      radius={5}
                      pathOptions={{
                        color: b.operational_status === "OCCUPIED" ? "#d97706" : b.operational_status === "RESERVE" ? "#0284c7" : "#059669",
                        fillColor: "#ffffff",
                        fillOpacity: 1,
                        weight: 2.5,
                      }}
                    >
                      <Popup>
                        <strong>{b.fleet_code}</strong> ({b.registration_no})<br />
                        Status: {b.operational_status}<br />
                        Route: {b.route_code || "Reserve Pool"}<br />
                        Occupancy: {(b.occupancy_status || "EMPTY").replace("_", " ")}<br />
                        {b.reassigned_eta_min ? `Reassigned ETA: ${b.reassigned_eta_min} min` : null}
                      </Popup>
                    </CircleMarker>
                  ))}
              </MapContainer>
            </div>
          </div>
        )}

        {/* TAB 2: COMPLETE FLEET MONITORING */}
        {tab === "fleet" && (
          <div className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm space-y-4">
            <div className="flex flex-wrap gap-3 justify-between items-center">
              <h3 className="font-bold text-base text-slate-900">Routes & Locations — Fleet Registry ({buses.length} Buses)</h3>
              <div className="flex flex-wrap gap-2">
                <select className="border border-slate-200 rounded-lg px-2.5 py-1.5 text-xs" value={filterStatus} onChange={(e) => setFilterStatus(e.target.value)}>
                  <option value="">All Statuses</option>
                  {Object.keys(STATUS_BADGE).map((s) => (
                    <option key={s} value={s}>{s}</option>
                  ))}
                </select>
                <select className="border border-slate-200 rounded-lg px-2.5 py-1.5 text-xs" value={filterRoute} onChange={(e) => setFilterRoute(e.target.value)}>
                  <option value="">All Routes</option>
                  {routes.map((r) => (
                    <option key={r.route_id} value={r.route_id}>{r.route_code}</option>
                  ))}
                </select>
              </div>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-xs text-left">
                <thead className="bg-slate-50 text-slate-600 uppercase border-b border-slate-200">
                  <tr>
                    <th className="p-2.5">Bus ID / Reg</th>
                    <th className="p-2.5">Operator / Type</th>
                    <th className="p-2.5">Assigned Route</th>
                    <th className="p-2.5">Current Location</th>
                    <th className="p-2.5">Occupancy</th>
                    <th className="p-2.5">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {buses.map((b) => (
                    <tr key={b.bus_id} className="hover:bg-slate-50">
                      <td className="p-2.5 font-semibold text-slate-900">{b.fleet_code} <span className="text-slate-400 font-normal">({b.registration_no})</span></td>
                      <td className="p-2.5">{b.operator_type} • {b.bus_type}{b.is_electric ? ` (${b.battery_soc_pct}% SoC)` : ""}</td>
                      <td className="p-2.5 text-sky-700 font-medium">{b.route_code || "Reserve Yard"}</td>
                      <td className="p-2.5">{b.current_location_name || "Depot"}</td>
                      <td className="p-2.5">{b.current_passengers}/{b.seating_capacity} ({b.occupancy_pct}%)</td>
                      <td className="p-2.5">
                        <span className={`px-2 py-0.5 rounded-full border font-semibold ${STATUS_BADGE[b.operational_status] || "bg-slate-100"}`}>
                          {b.operational_status}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {/* TAB 3: ENGINE 1 - LIGHTGBM DEMAND FORECASTING */}
        {tab === "forecast" && (
          <div className="space-y-5">
            <div className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm space-y-4">
              <div className="flex flex-wrap justify-between items-center gap-3">
                <div>
                  <h3 className="font-bold text-base text-slate-900">Demand Intelligence (LightGBM)</h3>
                  <p className="text-xs text-slate-500">
                    Trained on 2015 Pushkaralu (1.7x scaled) + AP Festival panel ({forecastData?.dataset_rows || 0} rows) • Model Accuracy:{" "}
                    <strong className="text-emerald-700">{forecastData?.metrics?.accuracy_pct ?? "--"}%</strong> (MAPE {forecastData?.metrics?.mape_pct ?? "--"}%)
                  </p>
                </div>
                <button
                  onClick={handleRunForecast}
                  className="px-4 py-2 rounded-xl bg-sky-600 hover:bg-sky-700 text-white text-xs font-semibold transition"
                >
                  Run LightGBM Forecast & Calibrate
                </button>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
                <div>
                  <label className="text-slate-500 font-medium">Festival Day (1–12)</label>
                  <input type="number" min="1" max="12" className="w-full border border-slate-200 rounded-lg px-3 py-1.5 mt-1" value={dayOfFest} onChange={(e) => setDayOfFest(e.target.value)} />
                </div>
                <div>
                  <label className="text-slate-500 font-medium">Auspicious Bathing Weight (1.0–2.4)</label>
                  <input type="number" step="0.1" min="1" max="2.5" className="w-full border border-slate-200 rounded-lg px-3 py-1.5 mt-1" value={auspiciousWeight} onChange={(e) => setAuspiciousWeight(e.target.value)} />
                </div>
                <div>
                  <label className="text-slate-500 font-medium">Weather Condition</label>
                  <select className="w-full border border-slate-200 rounded-lg px-3 py-1.5 mt-1" value={rainFlag} onChange={(e) => setRainFlag(e.target.value)}>
                    <option value={0}>Clear / Normal</option>
                    <option value={1}>Heavy Rain (Surge Shift)</option>
                  </select>
                </div>
              </div>
              {engineMsg && <p className="text-xs font-semibold text-emerald-700">{engineMsg}</p>}
            </div>

            <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
              <div className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm space-y-3">
                <h4 className="font-bold text-sm text-slate-900">Predicted vs. Actual Demand by Hour</h4>
                <div className="h-72">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={demand.forecast_series}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                      <XAxis dataKey="slot" tick={{ fontSize: 11 }} />
                      <YAxis tick={{ fontSize: 11 }} />
                      <Tooltip />
                      <Legend />
                      <Bar dataKey="predicted_pax" name="LightGBM Predicted" fill="#0284c7" radius={[4, 4, 0, 0]} />
                      <Bar dataKey="actual_pax" name="Observed / Actual" fill="#059669" radius={[4, 4, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>

              <div className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm space-y-3">
                <h4 className="font-bold text-sm text-slate-900">Ghat & Terminal Queue Pressure</h4>
                <div className="space-y-2 max-h-72 overflow-y-auto">
                  {demand.location_demand.map((loc) => (
                    <div key={loc.location_id} className="flex items-center justify-between border border-slate-100 rounded-xl p-3 text-xs">
                      <div>
                        <p className="font-semibold text-slate-800">{loc.name_en}</p>
                        <p className="text-slate-500">{loc.location_type} • Waiting: {loc.waiting_pax} pax</p>
                      </div>
                      <span
                        className={`px-2.5 py-0.5 rounded-full font-bold ${
                          loc.utilization_status === "OVERCROWDED"
                            ? "bg-rose-50 text-rose-700"
                            : loc.utilization_status === "UNDERUTILIZED"
                            ? "bg-sky-50 text-sky-700"
                            : "bg-emerald-50 text-emerald-700"
                        }`}
                      >
                        {loc.utilization_status}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            </div>

            <div className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm space-y-3">
              <h4 className="font-bold text-sm text-slate-900">Hourly Route & Ghat Predictions (Sample Output)</h4>
              <div className="overflow-x-auto max-h-64">
                <table className="w-full text-xs text-left">
                  <thead className="bg-slate-50 text-slate-600 uppercase border-b">
                    <tr>
                      <th className="p-2">Route</th>
                      <th className="p-2">Target Location</th>
                      <th className="p-2">Time Slot</th>
                      <th className="p-2">ML Predicted</th>
                      <th className="p-2">Calibrated</th>
                      <th className="p-2">Surge</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {(forecastData?.predictions || []).slice(0, 26).map((f) => (
                      <tr key={f.forecast_id}>
                        <td className="p-2 font-semibold text-sky-700">{f.route_code}</td>
                        <td className="p-2">{f.location_name}</td>
                        <td className="p-2">{f.slot_label}</td>
                        <td className="p-2 font-medium">{f.predicted_pax}</td>
                        <td className="p-2 font-bold text-emerald-700">{f.calibrated_pax}</td>
                        <td className="p-2">{f.surge_flag ? <span className="text-rose-600 font-bold">PEAK</span> : "Normal"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        )}

        {/* TAB 4: ENGINE 2 - OR-TOOLS FLEET & TIMETABLE ALLOCATION */}
        {tab === "allocation" && (
          <div className="space-y-5">
            <div className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm space-y-4">
              <div className="flex flex-wrap justify-between items-center gap-3">
                <div>
                  <h3 className="font-bold text-base text-slate-900">Fleet Optimization (Google OR-Tools)</h3>
                  <p className="text-xs text-slate-500">
                    Algorithmically distributes fleet from Engine 1 demand, turnaround time, min-route locks & reserve %
                  </p>
                </div>
                <button
                  onClick={handleRunAllocation}
                  className="px-4 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold transition"
                >
                  Run OR-Tools Allocation
                </button>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
                <div>
                  <label className="text-slate-500 font-medium">Available Fleet Size (e.g. 54 or 1000)</label>
                  <input type="number" min="15" max="5000" className="w-full border border-slate-200 rounded-lg px-3 py-1.5 mt-1" value={fleetTotalInput} onChange={(e) => setFleetTotalInput(e.target.value)} />
                </div>
                <div>
                  <label className="text-slate-500 font-medium">Reserve Pool % (10–25%)</label>
                  <input type="number" min="5" max="30" className="w-full border border-slate-200 rounded-lg px-3 py-1.5 mt-1" value={reservePctInput} onChange={(e) => setReservePctInput(e.target.value)} />
                </div>
                <div>
                  <label className="text-slate-500 font-medium">Planning Hour</label>
                  <select className="w-full border border-slate-200 rounded-lg px-3 py-1.5 mt-1" value={planningHour} onChange={(e) => setPlanningHour(e.target.value)}>
                    {[4, 5, 6, 7, 8, 9, 10, 12, 16, 18].map((h) => (
                      <option key={h} value={h}>{`${String(h).padStart(2, "0")}:00 - ${String(h + 1).padStart(2, "0")}:00`}</option>
                    ))}
                  </select>
                </div>
              </div>
              {engineMsg && <p className="text-xs font-semibold text-emerald-700">{engineMsg}</p>}
            </div>

            {allocationData && (
              <>
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                  <div className="bg-white rounded-xl border border-slate-200 p-3.5 text-xs">
                    <p className="text-slate-500">Total Available Fleet</p>
                    <p className="text-xl font-bold text-slate-900">{allocationData.total_available_buses}</p>
                  </div>
                  <div className="bg-white rounded-xl border border-slate-200 p-3.5 text-xs">
                    <p className="text-slate-500">Allocated to Routes</p>
                    <p className="text-xl font-bold text-emerald-700">{allocationData.allocated_buses}</p>
                  </div>
                  <div className="bg-white rounded-xl border border-slate-200 p-3.5 text-xs">
                    <p className="text-slate-500">Holding-Yard Reserve</p>
                    <p className="text-xl font-bold text-sky-700">{allocationData.reserve_buses}</p>
                  </div>
                  <div className="bg-white rounded-xl border border-slate-200 p-3.5 text-xs">
                    <p className="text-slate-500">OR-Tools Solver</p>
                    <p className="text-xl font-bold text-emerald-700">{allocationData.solver_status}</p>
                  </div>
                </div>

                <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
                  <div className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm space-y-3">
                    <h4 className="font-bold text-sm text-slate-900">Route-Wise Optimal Allocation ({allocationData.planning_hour})</h4>
                    <div className="overflow-x-auto max-h-80">
                      <table className="w-full text-xs text-left">
                        <thead className="bg-slate-50 text-slate-600 uppercase border-b">
                          <tr>
                            <th className="p-2">Route</th>
                            <th className="p-2">Demand/hr</th>
                            <th className="p-2">Required</th>
                            <th className="p-2">Allocated</th>
                            <th className="p-2">Headway</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-100">
                          {allocationData.route_allocations.map((ra) => (
                            <tr key={ra.route_id}>
                              <td className="p-2 font-semibold text-sky-700">{ra.route_code}</td>
                              <td className="p-2">{ra.predicted_hourly_pax}</td>
                              <td className="p-2">{ra.required_buses}</td>
                              <td className="p-2 font-bold text-emerald-700">{ra.allocated_buses}</td>
                              <td className="p-2">{ra.headway_min} min</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>

                  <div className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm space-y-3">
                    <h4 className="font-bold text-sm text-slate-900">Generated Non-Overlapping Timetable Slots</h4>
                    <div className="overflow-x-auto max-h-80">
                      <table className="w-full text-xs text-left">
                        <thead className="bg-slate-50 text-slate-600 uppercase border-b">
                          <tr>
                            <th className="p-2">Route</th>
                            <th className="p-2">Bus</th>
                            <th className="p-2">Bay</th>
                            <th className="p-2">Dep – Arr</th>
                            <th className="p-2">Mode</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-100">
                          {allocationData.timetable_slots.map((s, idx) => (
                            <tr key={idx}>
                              <td className="p-2 font-semibold text-sky-700">{s.route_code}</td>
                              <td className="p-2 font-medium">{s.bus_label}</td>
                              <td className="p-2">{s.bay_number}</td>
                              <td className="p-2">{s.departure_time} – {s.arrival_time}</td>
                              <td className="p-2 text-emerald-700 font-medium">{s.slot_type}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                </div>
              </>
            )}
          </div>
        )}

        {/* TAB 5: ENGINE 3 - SHORTAGE ALERTS & ADMIN APPROVAL WORKFLOW */}
        {tab === "alerts" && (
          <div className="space-y-4">
            <div className="flex flex-wrap justify-between items-center gap-3 bg-white rounded-2xl border border-slate-200 p-4 shadow-sm">
              <div>
                <h3 className="font-bold text-sm text-slate-900">Dispatch Planning & Officer Approvals</h3>
                <p className="text-xs text-slate-500">Checks bus occupancy, driver shifts, road restrictions, ETA & source-route minimum lock</p>
              </div>
              <button
                onClick={handleRunSweep}
                className="px-3.5 py-2 rounded-xl bg-sky-600 hover:bg-sky-700 text-white text-xs font-semibold"
              >
                Run 15-Min Sweep & Verify Dispatches
              </button>
            </div>

            <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
              <div className="bg-white rounded-2xl border border-slate-200 p-4 shadow-sm space-y-3">
                <h4 className="font-bold text-sm text-slate-800">{t("busDemandRequests")}</h4>
                {alerts.length === 0 ? (
                  <p className="text-xs text-slate-500">No conductor reports yet. Submit one from the Conductor Portal or run the 15-Min Sweep.</p>
                ) : (
                  <div className="space-y-2 max-h-[460px] overflow-y-auto">
                    {alerts.map((al) => (
                      <button
                        key={al.alert_id}
                        onClick={() => setSelectedAlert(al)}
                        className={`w-full text-left border rounded-xl p-3 text-xs space-y-1 transition ${
                          selectedAlert?.alert_id === al.alert_id ? "border-sky-600 bg-sky-50/70" : "border-slate-200 hover:bg-slate-50"
                        }`}
                      >
                        <div className="flex justify-between font-bold">
                          <span>#{al.alert_id} • {al.bus_fleet_code} ({al.conductor_code})</span>
                          <span className="text-rose-600">{al.crowd_level} CROWD</span>
                        </div>
                        <p className="text-slate-700 font-medium">{al.location_name}</p>
                        <div className="flex justify-between text-slate-500">
                          <span>~{al.waiting_passengers} waiting • {al.occupancy_status.replace("_", " ")}</span>
                          <span className="font-semibold text-sky-700">{al.status}</span>
                        </div>
                      </button>
                    ))}
                  </div>
                )}
              </div>

              <div className="lg:col-span-2 bg-white rounded-2xl border border-slate-200 p-5 shadow-sm space-y-4">
                {!selectedAlert ? (
                  <p className="text-sm text-slate-500">Select a demand request to inspect AI-based bus reallocation recommendations.</p>
                ) : (
                  <>
                    <div className="flex flex-wrap justify-between items-start gap-2 border-b border-slate-100 pb-3">
                      <div>
                        <h4 className="font-bold text-base text-slate-900">
                          Demand Request #{selectedAlert.alert_id} — {selectedAlert.location_name}
                        </h4>
                        <p className="text-xs text-slate-500">
                          Bus: {selectedAlert.bus_fleet_code} • Conductor: {selectedAlert.conductor_code} • Reported: {new Date(selectedAlert.created_at).toLocaleTimeString()}
                        </p>
                        {selectedAlert.notes && <p className="text-xs text-slate-700 mt-1">Remarks: {selectedAlert.notes}</p>}
                      </div>
                      <span className="px-3 py-1 rounded-full text-xs font-bold bg-sky-50 text-sky-800 border border-sky-200">
                        {selectedAlert.status}
                      </span>
                    </div>

                    <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
                      <div className="bg-slate-50 p-2.5 rounded-lg">
                        <p className="text-slate-500">Bus Occupancy</p>
                        <p className="font-bold">{selectedAlert.occupancy_status.replace("_", " ")}</p>
                      </div>
                      <div className="bg-slate-50 p-2.5 rounded-lg">
                        <p className="text-slate-500">Crowd Level</p>
                        <p className="font-bold text-rose-600">{selectedAlert.crowd_level} CROWD</p>
                      </div>
                      <div className="bg-slate-50 p-2.5 rounded-lg">
                        <p className="text-slate-500">Est. Waiting</p>
                        <p className="font-bold text-rose-600">~{selectedAlert.waiting_passengers} pax</p>
                      </div>
                      <div className="bg-slate-50 p-2.5 rounded-lg">
                        <p className="text-slate-500">Severity Score</p>
                        <p className="font-bold">{selectedAlert.severity_score}/100 ({selectedAlert.severity_level})</p>
                      </div>
                    </div>

                    <div className="space-y-2">
                      <h5 className="font-bold text-sm text-slate-800">{t("aiReallocRecs")}</h5>
                      {selectedAlert.recommendations.length === 0 ? (
                        <p className="text-xs text-amber-800 bg-amber-50 border border-amber-200 rounded-xl p-3">
                          No nearby idle/available/reserve buses passed active-trip exclusion and minimum service constraints. Use Modify below to assign manually.
                        </p>
                      ) : (
                        selectedAlert.recommendations.map((rec) => (
                          <div key={rec.rec_id} className="border border-slate-200 rounded-xl p-3 text-xs space-y-1 bg-slate-50/50">
                            <div className="flex justify-between font-bold">
                              <span className="text-sky-800">
                                Option #{rec.rank_order}: {rec.bus_fleet_code} ({rec.bus_registration_no}) • {rec.occupancy_status.replace("_", " ")}
                              </span>
                              <span className="text-emerald-700">{rec.distance_km} km • ETA {rec.eta_minutes} min</span>
                            </div>
                            <p className="text-slate-600">From: {rec.current_bus_location} → To: {rec.proposed_destination}</p>
                            <p className="text-slate-700">{rec.reason}</p>
                            <p className="text-emerald-700 font-medium">{rec.source_route_impact}</p>
                          </div>
                        ))
                      )}
                    </div>

                    {["PENDING", "UNDER_ANALYSIS", "RECOMMENDATION_GENERATED"].includes(selectedAlert.status) && (
                      <div className="border-t border-slate-100 pt-4 space-y-3">
                        <div className="grid sm:grid-cols-3 gap-2">
                          <select className="border border-slate-200 rounded-xl px-3 py-2 text-xs" value={modifyBusId} onChange={(e) => setModifyBusId(e.target.value)}>
                            <option value="">Modify Bus (Optional)</option>
                            {reserveBuses.map((b) => (
                              <option key={b.bus_id} value={b.bus_id}>{b.fleet_code} ({b.operational_status})</option>
                            ))}
                          </select>
                          <select className="border border-slate-200 rounded-xl px-3 py-2 text-xs" value={modifyLocId} onChange={(e) => setModifyLocId(e.target.value)}>
                            <option value="">Modify Destination (Optional)</option>
                            {locations.map((l) => (
                              <option key={l.location_id} value={l.location_id}>{l.name_en}</option>
                            ))}
                          </select>
                          <input className="border border-slate-200 rounded-xl px-3 py-2 text-xs" value={decisionNotes} onChange={(e) => setDecisionNotes(e.target.value)} placeholder="Officer notes / reason..." />
                        </div>
                        <div className="flex flex-wrap gap-2">
                          <button onClick={() => handleDecision("APPROVED")} className="flex items-center gap-1.5 px-4 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-bold">
                            <CheckCircle2 className="w-4 h-4" /> {t("approveDispatch")}
                          </button>
                          <button onClick={() => handleDecision("MODIFIED")} className="px-4 py-2 rounded-xl bg-sky-600 hover:bg-sky-700 text-white text-xs font-bold">
                            {t("modifyDispatch")}
                          </button>
                          <button onClick={() => handleDecision("REJECTED")} className="flex items-center gap-1.5 px-4 py-2 rounded-xl bg-rose-600 hover:bg-rose-700 text-white text-xs font-bold">
                            <XCircle className="w-4 h-4" /> {t("reject")}
                          </button>
                        </div>
                      </div>
                    )}
                    {actionMsg && <p className="text-xs font-semibold text-emerald-700">{actionMsg}</p>}
                  </>
                )}
              </div>
            </div>
          </div>
        )}

        {/* TAB 6: POST-BATH RETURN SHUTTLES */}
        {tab === "postbath" && (
          <div className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm space-y-4">
            <div>
              <h3 className="font-bold text-base text-slate-900">{t("navPostBath")}</h3>
              <p className="text-xs text-slate-500">
                Aggregates anonymous pilgrim onward destination requests (Temples, Railway Stations, Terminals) and dispatches return shuttles.
              </p>
            </div>
            {actionMsg && <p className="text-xs font-semibold text-emerald-700">{actionMsg}</p>}
            <div className="space-y-3">
              {postBathClusters.map((c) => (
                <div key={c.shuttle_id} className="border border-slate-200 rounded-xl p-4 text-xs flex flex-wrap justify-between items-center gap-3">
                  <div className="space-y-1">
                    <p className="font-bold text-sm text-slate-900">
                      Shuttle #{c.shuttle_id}: {c.origin_name} → {c.destination_name}
                    </p>
                    <p className="text-slate-600">
                      Aggregated Pilgrims: <strong>{c.aggregated_pax}</strong> / {c.threshold_pax} • Bay {c.bay_number} •{" "}
                      {c.fleet_code ? `Assigned: ${c.fleet_code}` : `Suggested: ${c.suggested_fleet_code || "None"}`}
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    <span
                      className={`px-2.5 py-1 rounded-full font-bold ${
                        c.status === "DISPATCHED" ? "bg-emerald-50 text-emerald-700" : "bg-amber-50 text-amber-700"
                      }`}
                    >
                      {c.status}
                    </span>
                    {c.status === "AGGREGATING" && (
                      <button
                        onClick={async () => {
                          try {
                            const res = await api.dispatchPostBathShuttle(c.shuttle_id, c.suggested_bus_id);
                            setActionMsg(`Shuttle #${res.shuttle_id} dispatched (${res.fleet_code} -> Conductor ${res.notified_conductor} notified)`);
                            refreshAll(true);
                          } catch (err) {
                            setActionMsg(err.message);
                          }
                        }}
                        className="px-3.5 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white font-semibold"
                      >
                        {t("postBathDispatchBtn")}
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* TAB 7: INCIDENTS & 9 REAL KPIs */}
        {tab === "incidents" && (
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            <div className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm space-y-3">
              <h3 className="font-bold text-sm text-slate-900">Reports & Analytics — 9 Live KPIs</h3>
              {kpis && (
                <div className="grid grid-cols-2 gap-3 text-xs">
                  {[
                    ["1. Avg Waiting Time", `${kpis.avg_waiting_time_min} min`],
                    ["2. Avg Bus Occupancy", `${kpis.avg_bus_occupancy_pct}%`],
                    ["3. Empty-Trip Rate", `${kpis.empty_trip_pct}%`],
                    ["4. Fleet Utilization", `${kpis.fleet_utilization_pct}%`],
                    ["5. Queue Clearance Time", `${kpis.queue_clearance_time_min} min`],
                    ["6. Bus Turnaround Time", `${kpis.bus_turnaround_time_min} min`],
                    ["7. Reallocation Response", `${kpis.reallocation_response_min} min`],
                    ["8. Active Throughput", `${kpis.hourly_passenger_throughput} pax`],
                    ["9. Source-Route Lock", `${kpis.source_route_service_level_pct}%`],
                  ].map(([label, val]) => (
                    <div key={label} className="border border-slate-200 rounded-xl p-3">
                      <p className="text-slate-500">{label}</p>
                      <p className="text-base font-bold text-slate-900 mt-0.5">{val}</p>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm space-y-3">
              <h3 className="font-bold text-sm text-slate-900 flex items-center gap-2">
                <Wrench className="w-4 h-4 text-sky-600" /> Incidents & Bus Breakdown Alerts
              </h3>
              <div className="space-y-2 max-h-96 overflow-y-auto">
                {incidents.map((inc) => (
                  <div key={inc.incident_id} className="border border-slate-200 rounded-xl p-3 text-xs flex justify-between items-center gap-3">
                    <div>
                      <p className="font-bold text-slate-900">
                        {inc.incident_type} {inc.fleet_code ? `• ${inc.fleet_code}` : ""} ({inc.severity})
                      </p>
                      <p className="text-slate-600">{inc.description}</p>
                    </div>
                    {inc.status === "OPEN" ? (
                      <button
                        onClick={async () => {
                          await api.resolveIncident(inc.incident_id);
                          refreshAll(true);
                        }}
                        className="px-3 py-1 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white font-semibold shrink-0"
                      >
                        Resolve
                      </button>
                    ) : (
                      <span className="px-2 py-0.5 rounded bg-emerald-50 text-emerald-700 font-semibold">RESOLVED</span>
                    )}
                  </div>
                ))}
              </div>
            </div>
          </div>
        )}
      </main>
    </div>
  );
}
