import { useEffect, useState } from "react";
import { AlertTriangle, Bell, Bus, CheckCircle2, MapPin, Navigation, Wrench } from "lucide-react";
import { api, WS_BASE } from "../api/client";
import { useLanguage } from "../i18n/LanguageContext";

export default function ConductorPortal() {
  const { t } = useLanguage();
  const OCCUPANCY_OPTIONS = [
    { id: "EMPTY", label: t("empty"), desc: t("emptyDesc"), color: "border-emerald-300 bg-emerald-50 text-emerald-800" },
    { id: "PARTIALLY_EMPTY", label: t("partiallyEmpty"), desc: t("partiallyEmptyDesc"), color: "border-sky-300 bg-sky-50 text-sky-800" },
    { id: "PARTIALLY_FULL", label: t("partiallyFull"), desc: t("partiallyFullDesc"), color: "border-amber-300 bg-amber-50 text-amber-800" },
    { id: "FULL", label: t("full"), desc: t("fullDesc"), color: "border-rose-300 bg-rose-50 text-rose-800" },
  ];
  const CROWD_OPTIONS = [
    { id: "LOW", label: t("lowCrowd"), color: "border-emerald-300 bg-emerald-50 text-emerald-800" },
    { id: "MEDIUM", label: t("mediumCrowd"), color: "border-amber-300 bg-amber-50 text-amber-800" },
    { id: "HIGH", label: t("highCrowd"), color: "border-rose-300 bg-rose-50 text-rose-800" },
  ];
  const [empCode, setEmpCode] = useState("CON-001");
  const [password, setPassword] = useState("pravaah@con");
  const [user, setUser] = useState(() => {
    try {
      const saved = localStorage.getItem("pravaah_conductor_user");
      return saved && localStorage.getItem("pravaah_conductor_token") ? JSON.parse(saved) : null;
    } catch {
      return null;
    }
  });
  const [authError, setAuthError] = useState("");
  const [signingIn, setSigningIn] = useState(false);
  const [trip, setTrip] = useState(null);
  const [locations, setLocations] = useState([]);
  const [waitingPax, setWaitingPax] = useState(80);
  const [crowdLevel, setCrowdLevel] = useState("MEDIUM");
  const [demandNotes, setDemandNotes] = useState("");
  const [selectedLocId, setSelectedLocId] = useState("");
  const [feedback, setFeedback] = useState("");
  const [incidentDesc, setIncidentDesc] = useState("");
  const [incidentType, setIncidentType] = useState("DELAY");
  const [liveBanner, setLiveBanner] = useState(null);

  async function loadTripAndLocations() {
    try {
      const [t, locs] = await Promise.all([api.conductorTrip(), api.locations()]);
      setTrip(t);
      setLocations(locs);
      if (!selectedLocId && t.route?.origin_location_id) {
        setSelectedLocId(String(t.route.origin_location_id));
      }
    } catch (err) {
      setFeedback(err.message);
    }
  }

  useEffect(() => {
    if (user) {
      const tok = localStorage.getItem("pravaah_conductor_token");
      if (tok) localStorage.setItem("pravaah_token", tok);
      loadTripAndLocations();
    }
  }, [user]);

  useEffect(() => {
    if (!user || !trip?.bus_id) return;
    const ws = new WebSocket(`${WS_BASE}/ws/bus/${trip.bus_id}`);
    ws.onmessage = (evt) => {
      try {
        const data = JSON.parse(evt.data);
        if (data.event === "dispatch_instruction") {
          setLiveBanner(data);
          loadTripAndLocations();
        }
      } catch {
        // ignore
      }
    };
    return () => ws.close();
  }, [user, trip?.bus_id]);

  async function handleLogin(e) {
    e.preventDefault();
    setAuthError("");
    setSigningIn(true);
    try {
      const res = await api.login(empCode, password);
      localStorage.setItem("pravaah_token", res.access_token);
      localStorage.setItem("pravaah_conductor_token", res.access_token);
      localStorage.setItem("pravaah_conductor_user", JSON.stringify(res.user));
      setUser(res.user);
      await loadTripAndLocations();
    } catch (err) {
      setAuthError(err.message);
    } finally {
      setSigningIn(false);
    }
  }

  function handleLogout() {
    localStorage.removeItem("pravaah_conductor_token");
    localStorage.removeItem("pravaah_conductor_user");
    localStorage.removeItem("pravaah_token");
    setUser(null);
    setTrip(null);
  }

  async function setOccupancyStatus(occStatus) {
    try {
      await api.conductorOccupancy({
        occupancy_status: occStatus,
        waiting_passengers: Number(waitingPax),
        crowd_level: crowdLevel,
        location_id: selectedLocId ? Number(selectedLocId) : null,
      });
      await loadTripAndLocations();
      setFeedback(`Bus occupancy updated to ${occStatus.replace("_", " ")}`);
    } catch (err) {
      setFeedback(err.message);
    }
  }

  async function triggerShortage() {
    try {
      const res = await api.submitShortageAlert({
        waiting_passengers: Number(waitingPax),
        crowd_level: crowdLevel,
        occupancy_status: trip?.occupancy_status || "PARTIALLY_FULL",
        location_id: selectedLocId ? Number(selectedLocId) : null,
        notes: demandNotes || null,
      });
      setDemandNotes("");
      setFeedback(
        `Demand Report #${res.alert_id} sent (${res.crowd_level} Crowd, ~${res.waiting_passengers} waiting) — ${res.recommendations.length} bus recommendation(s) generated`
      );
      await loadTripAndLocations();
    } catch (err) {
      setFeedback(err.message);
    }
  }

  async function handleAck(notificationId) {
    await api.acknowledgeNotification(notificationId);
    setLiveBanner(null);
    await loadTripAndLocations();
  }

  async function handleArrive(notificationId) {
    const res = await api.arriveNotification(notificationId);
    setFeedback(`Arrival confirmed — Request status updated to ${res.alert_status}`);
    await loadTripAndLocations();
  }

  async function submitIncident(e) {
    e.preventDefault();
    if (!incidentDesc.trim()) return;
    try {
      await api.createIncident({
        incident_type: incidentType,
        bus_id: trip?.bus_id,
        route_id: trip?.route?.route_id,
        description: incidentDesc,
        severity: incidentType === "BREAKDOWN" ? "CRITICAL" : "HIGH",
      });
      setIncidentDesc("");
      setFeedback(`${incidentType} reported to Control Room`);
    } catch (err) {
      setFeedback(err.message);
    }
  }

  if (!user) {
    return (
      <main className="flex-1 max-w-md w-full mx-auto p-6 flex items-center">
        <form onSubmit={handleLogin} className="w-full bg-white rounded-2xl border border-slate-200 p-6 shadow-sm space-y-4">
          <h2 className="text-xl font-bold text-slate-900">{t("conductorLoginTitle")}</h2>
          <p className="text-xs text-slate-500">Demo: CON-001 (active bus) or CON-047 (reserve bus) / pravaah@con</p>
          <input
            className="w-full border border-slate-200 rounded-xl px-3 py-2.5 text-sm"
            value={empCode}
            onChange={(e) => setEmpCode(e.target.value)}
            placeholder="Conductor ID (e.g. CON-001)"
          />
          <input
            type="password"
            className="w-full border border-slate-200 rounded-xl px-3 py-2.5 text-sm"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="Password"
          />
          {authError && <p className="text-xs text-rose-600">{authError}</p>}
          <button
            disabled={signingIn}
            className="w-full bg-emerald-600 hover:bg-emerald-700 disabled:opacity-60 text-white font-semibold py-2.5 rounded-xl transition"
          >
            {signingIn ? "Signing in..." : t("signInBus")}
          </button>
        </form>
      </main>
    );
  }

  const notifications = trip?.dispatch_notifications || [];

  return (
    <main className="flex-1 max-w-2xl w-full mx-auto p-4 sm:p-6 space-y-5">
      <div className="flex items-center justify-between bg-white rounded-2xl border border-slate-200 px-4 py-3 shadow-sm">
        <div>
          <p className="text-sm font-bold text-slate-900">{user.full_name}</p>
          <p className="text-xs text-emerald-700 font-medium">{user.role} • {user.employee_code}</p>
        </div>
        <button
          onClick={handleLogout}
          className="text-xs font-medium text-slate-500 hover:text-rose-600 px-2.5 py-1.5 rounded-lg hover:bg-rose-50 transition"
        >
          Sign Out
        </button>
      </div>
      {/* Real-time WebSocket Dispatch Alert */}
      {liveBanner && (
        <div className="bg-sky-50 text-sky-950 rounded-2xl p-4 shadow-sm border-2 border-sky-400 flex items-start gap-3">
          <Bell className="w-6 h-6 text-sky-600 shrink-0 mt-0.5" />
          <div className="space-y-1">
            <p className="font-bold text-sm">NEW BUS ASSIGNMENT ({liveBanner.approval_status || liveBanner.decision})</p>
            <p className="text-xs text-sky-900">
              Please proceed to <strong>{liveBanner.target_location}</strong> to provide additional passenger transportation support.
              Estimated arrival time is <strong>{liveBanner.eta_minutes} minutes</strong>.
            </p>
          </div>
        </div>
      )}

      {/* Persistent Dispatch Notifications with Acknowledge & Arrival */}
      {notifications.length > 0 && (
        <section className="bg-white rounded-2xl border-2 border-sky-200 p-4 shadow-sm space-y-3">
          <h3 className="font-bold text-sm text-sky-900 flex items-center gap-2">
            <Bell className="w-4 h-4 text-sky-600" /> {t("notificationsTitle")}
          </h3>
          {notifications.map((n) => (
            <div key={n.notification_id} className="border border-slate-200 rounded-xl p-3 text-xs space-y-2 bg-sky-50/40">
              <div className="flex justify-between font-bold text-slate-900">
                <span>Bus {n.fleet_code} → {n.destination_name}</span>
                <span className="px-2 py-0.5 rounded bg-sky-100 text-sky-800">{n.status}</span>
              </div>
              <p className="text-slate-700">
                New Bus Assignment: Please proceed to <strong>{n.destination_name}</strong>. Estimated arrival time is{" "}
                <strong>{n.eta_minutes} minutes</strong>.
              </p>
              <p className="text-slate-500">
                Reason: {n.reason} • Approval: {n.approval_status} • Dispatched: {new Date(n.dispatched_at).toLocaleTimeString()}
              </p>
              <div className="flex gap-2 pt-1">
                {n.status === "SENT" && (
                  <button
                    onClick={() => handleAck(n.notification_id)}
                    className="px-3 py-1.5 rounded-lg bg-sky-600 hover:bg-sky-700 text-white font-semibold"
                  >
                    {t("ackBtn")}
                  </button>
                )}
                {n.status !== "ARRIVED" && (
                  <button
                    onClick={() => handleArrive(n.notification_id)}
                    className="px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white font-semibold flex items-center gap-1"
                  >
                    <Navigation className="w-3.5 h-3.5" /> {t("arriveBtn")}
                  </button>
                )}
              </div>
            </div>
          ))}
        </section>
      )}

      {/* Assigned Bus Header */}
      <section className="bg-white rounded-2xl border border-slate-200 p-4 shadow-sm space-y-2">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Bus className="w-5 h-5 text-emerald-600" />
            <span className="font-bold text-lg text-slate-900">{trip?.fleet_code}</span>
            <span className="text-xs text-slate-500">({trip?.registration_no})</span>
          </div>
          <span className="text-xs font-semibold px-2.5 py-1 rounded-full bg-sky-50 text-sky-700 border border-sky-200">
            {trip?.operational_status}
          </span>
        </div>
        <p className="text-sm font-medium text-slate-700">
          Route: {trip?.route ? `${trip.route.route_code} — ${trip.route.route_name_en}` : "Holding Yard Reserve"}
        </p>
        <p className="text-xs text-slate-500 flex items-center gap-1">
          <MapPin className="w-3.5 h-3.5 text-sky-600" /> Current Location: {trip?.current_location_name}
        </p>
      </section>

      {/* Change 2: Simplified 4-Option Seat Occupancy Status */}
      <section className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm space-y-3">
        <div className="flex justify-between items-center">
          <h3 className="font-bold text-slate-900">{t("seatOccupancy")}</h3>
          <span className="text-xs font-bold px-2.5 py-1 rounded-full bg-slate-100 text-slate-800">
            Current: {(trip?.occupancy_status || "PARTIALLY_EMPTY").replace("_", " ")}
          </span>
        </div>
        <div className="grid grid-cols-2 gap-3">
          {OCCUPANCY_OPTIONS.map((opt) => {
            const active = trip?.occupancy_status === opt.id;
            return (
              <button
                key={opt.id}
                onClick={() => setOccupancyStatus(opt.id)}
                className={`p-3.5 rounded-xl border-2 text-left transition ${
                  active ? `${opt.color} ring-2 ring-offset-1 ring-sky-400 font-bold` : "border-slate-200 hover:border-slate-300 bg-white"
                }`}
              >
                <p className="text-sm font-bold">{opt.label}</p>
                <p className="text-xs opacity-80 mt-0.5">{opt.desc}</p>
              </button>
            );
          })}
        </div>
      </section>

      {/* Change 3: Estimated Passenger Queue Count & Independent Crowd Level */}
      <section className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm space-y-4">
        <h3 className="font-bold text-slate-900 flex items-center gap-2">
          <AlertTriangle className="w-5 h-5 text-rose-600" />
          {t("estQueueTitle")}
        </h3>
        <div className="grid sm:grid-cols-2 gap-3">
          <div>
            <label className="text-xs font-medium text-slate-600">{t("locationLabel")}</label>
            <select
              className="w-full border border-slate-200 rounded-xl px-3 py-2 text-sm mt-1"
              value={selectedLocId}
              onChange={(e) => setSelectedLocId(e.target.value)}
            >
              {locations.map((l) => (
                <option key={l.location_id} value={l.location_id}>
                  {l.name_en}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="text-xs font-medium text-slate-600">{t("estWaitingLabel")}</label>
            <input
              type="number"
              min="1"
              className="w-full border border-slate-200 rounded-xl px-3 py-2 text-sm mt-1"
              value={waitingPax}
              onChange={(e) => setWaitingPax(e.target.value)}
            />
          </div>
        </div>

        <div className="space-y-1.5">
          <label className="text-xs font-medium text-slate-600 block">{t("crowdLevelLabel")}</label>
          <div className="grid grid-cols-3 gap-2">
            {CROWD_OPTIONS.map((c) => (
              <button
                key={c.id}
                type="button"
                onClick={() => setCrowdLevel(c.id)}
                className={`py-2.5 px-2 rounded-xl border-2 text-xs font-bold transition ${
                  crowdLevel === c.id ? `${c.color} ring-2 ring-sky-400` : "border-slate-200 bg-white text-slate-700"
                }`}
              >
                {c.label}
              </button>
            ))}
          </div>
        </div>

        <input
          className="w-full border border-slate-200 rounded-xl px-3 py-2 text-sm"
          value={demandNotes}
          onChange={(e) => setDemandNotes(e.target.value)}
          placeholder="Optional remarks (e.g. Post-bath rush at Ghat A)"
        />

        <button
          onClick={triggerShortage}
          className="w-full py-3.5 rounded-xl bg-rose-600 hover:bg-rose-700 text-white font-bold text-sm shadow-sm"
        >
          {t("submitDemandBtn")}
        </button>
        {feedback && (
          <p className="text-xs font-medium text-emerald-700 bg-emerald-50 border border-emerald-200 rounded-lg p-2.5 flex items-center gap-1.5">
            <CheckCircle2 className="w-4 h-4 shrink-0" />
            {feedback}
          </p>
        )}
      </section>

      <section className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm space-y-3">
        <h3 className="font-bold text-slate-800 flex items-center gap-2 text-sm">
          <Wrench className="w-4 h-4 text-sky-600" /> {t("reportIncidentTitle")}
        </h3>
        <form onSubmit={submitIncident} className="flex flex-col sm:flex-row gap-2">
          <select
            className="border border-slate-200 rounded-xl px-3 py-2 text-sm"
            value={incidentType}
            onChange={(e) => setIncidentType(e.target.value)}
          >
            <option value="DELAY">Traffic Delay</option>
            <option value="BREAKDOWN">Bus Breakdown</option>
            <option value="MEDICAL">Medical Emergency</option>
          </select>
          <input
            className="flex-1 border border-slate-200 rounded-xl px-3 py-2 text-sm"
            value={incidentDesc}
            onChange={(e) => setIncidentDesc(e.target.value)}
            placeholder="Brief description..."
          />
          <button className="px-4 py-2 rounded-xl bg-sky-600 hover:bg-sky-700 text-white text-sm font-semibold">{t("reportBtn")}</button>
        </form>
      </section>

      {trip?.submitted_alerts?.length > 0 && (
        <section className="bg-white rounded-2xl border border-slate-200 p-4 shadow-sm space-y-2">
          <h3 className="font-bold text-sm text-slate-800">Submitted Demand Reports</h3>
          <div className="space-y-2">
            {trip.submitted_alerts.map((a) => (
              <div key={a.alert_id} className="flex justify-between items-center text-xs border border-slate-200 rounded-lg p-2.5">
                <span>
                  Report #{a.alert_id} • ~{a.waiting_passengers} waiting ({a.crowd_level} Crowd)
                </span>
                <span className="font-bold px-2 py-0.5 rounded bg-sky-50 text-sky-700 border border-sky-200">{a.status}</span>
              </div>
            ))}
          </div>
        </section>
      )}
    </main>
  );
}
