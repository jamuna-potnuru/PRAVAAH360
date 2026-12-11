import { useEffect, useState } from "react";
import { CircleMarker, MapContainer, Polyline, Popup, TileLayer, Tooltip, useMap } from "react-leaflet";
import { Bus, Clock, Landmark, MapPin, Mic, Navigation, Search, Sparkles, Trees } from "lucide-react";
import { api, WS_BASE } from "../api/client";
import { useLanguage } from "../i18n/LanguageContext";
import VoiceAssistantModal from "./VoiceAssistantModal";

function MapBoundsFitter({ points }) {
  const map = useMap();
  useEffect(() => {
    const valid = (points || []).filter((pt) => Array.isArray(pt) && pt.length === 2 && pt[0] != null && pt[1] != null);
    if (valid.length >= 2) {
      map.fitBounds(valid, { padding: [36, 36], maxZoom: 14 });
    } else if (valid.length === 1) {
      map.setView(valid[0], 13);
    }
  }, [JSON.stringify(points), map]);
  return null;
}

function PlaceImage({ place, onBroken, isBroken }) {
  if (place.image_url && !isBroken) {
    return (
      <img
        src={place.image_url}
        alt={place.name}
        onError={() => onBroken(place.place_id)}
        className="h-32 w-full object-cover"
      />
    );
  }
  const catStyle = {
    TEMPLE: { bg: "bg-amber-50 text-amber-700", Icon: Sparkles },
    SPIRITUAL: { bg: "bg-sky-50 text-sky-700", Icon: Sparkles },
    HISTORICAL: { bg: "bg-slate-100 text-slate-700", Icon: Landmark },
    TOURIST: { bg: "bg-emerald-50 text-emerald-700", Icon: Trees },
  }[place.category] || { bg: "bg-slate-100 text-slate-600", Icon: MapPin };
  const Icon = catStyle.Icon;
  return (
    <div className={`h-32 w-full flex flex-col items-center justify-center gap-1 ${catStyle.bg}`}>
      <Icon className="w-7 h-7" />
      <span className="text-[11px] font-semibold uppercase tracking-wide">{place.category}</span>
    </div>
  );
}

const CROWD_BADGE = {
  GREEN: "bg-emerald-50 text-emerald-700 border-emerald-200",
  YELLOW: "bg-amber-50 text-amber-700 border-amber-200",
  RED: "bg-rose-50 text-rose-700 border-rose-200",
};

export default function PilgrimPortal() {
  const { lang, t } = useLanguage();
  const apiLang = lang === "te" ? "te" : "en";
  const [locations, setLocations] = useState([]);
  const [originId, setOriginId] = useState("");
  const [destId, setDestId] = useState("");
  const [userCoords, setUserCoords] = useState({ lat: 17.0005, lng: 81.7725 });
  const [gpsStatus, setGpsStatus] = useState("");
  const [discovery, setDiscovery] = useState(null);
  const [selectedBus, setSelectedBus] = useState(null);
  const [ghatCrowd, setGhatCrowd] = useState([]);
  const [postBathGhatId, setPostBathGhatId] = useState("");
  const [postBathDestId, setPostBathDestId] = useState("");
  const [groupSize, setGroupSize] = useState(2);
  const [postBathShuttles, setPostBathShuttles] = useState([]);
  const [postBathMsg, setPostBathMsg] = useState("");
  const [nearbyData, setNearbyData] = useState(null);
  const [selectedPlace, setSelectedPlace] = useState(null);
  const [exploreLocId, setExploreLocId] = useState("");
  const [exploreGpsMsg, setExploreGpsMsg] = useState("");
  const [brokenImages, setBrokenImages] = useState({});
  const [voiceOpen, setVoiceOpen] = useState(false);

  useEffect(() => {
    api.locations().then((locs) => {
      setLocations(locs);
      const term = locs.find((l) => l.code === "TERM-LAL");
      const ghat = locs.find((l) => l.code === "GHAT-PUSHKAR");
      const temple = locs.find((l) => l.location_type === "TEMPLE") || locs.find((l) => l.code === "RAIL-RJY");
      if (term && !originId) setOriginId(String(term.location_id));
      if (ghat && !destId) setDestId(String(ghat.location_id));
      if (ghat && !postBathGhatId) setPostBathGhatId(String(ghat.location_id));
      if (temple && !postBathDestId) setPostBathDestId(String(temple.location_id));
    });
  }, []);

  useEffect(() => {
    api.pilgrimSummary(apiLang, userCoords.lat, userCoords.lng).then((res) => setGhatCrowd(res.ghat_crowd || []));
    api.pilgrimPostBathShuttles(apiLang).then(setPostBathShuttles).catch(() => {});
    api
      .pilgrimNearbyPlaces({
        origin_id: exploreLocId || undefined,
        lat: userCoords.lat,
        lng: userCoords.lng,
        lang: apiLang,
      })
      .then((res) => {
        setNearbyData(res);
        if (res.places?.length > 0) {
          const keep = selectedPlace && res.places.find((p) => p.place_id === selectedPlace.place_id);
          setSelectedPlace(keep || res.places[0]);
        }
      })
      .catch(() => {});
  }, [apiLang, userCoords, exploreLocId]);

  async function runDiscovery(oId = originId, dId = destId) {
    if (!dId) return;
    const res = await api.pilgrimDiscover({
      origin_id: oId || undefined,
      dest_id: dId,
      lat: userCoords.lat,
      lng: userCoords.lng,
      lang: apiLang,
    });
    setDiscovery(res);
    if (res.available_buses.length > 0) {
      const match = selectedBus && res.available_buses.find((b) => b.bus_id === selectedBus.bus_id);
      setSelectedBus(match || res.available_buses[0]);
    } else {
      setSelectedBus(null);
    }
  }

  useEffect(() => {
    if (destId) runDiscovery(originId, destId);
  }, [originId, destId, apiLang]);

  useEffect(() => {
    const ws = new WebSocket(`${WS_BASE}/ws/pilgrim`);
    ws.onmessage = (evt) => {
      try {
        const msg = JSON.parse(evt.data);
        if (msg.event === "gps_batch" && destId) {
          runDiscovery(originId, destId);
        } else if (["post_bath_updated", "post_bath_shuttle_dispatched"].includes(msg.event)) {
          api.pilgrimPostBathShuttles(apiLang).then(setPostBathShuttles).catch(() => {});
        }
      } catch {
        // ignore
      }
    };
    return () => ws.close();
  }, [originId, destId, apiLang]);

  function handleUseGps() {
    if (!navigator.geolocation) {
      setGpsStatus("Geolocation unavailable — select manually");
      return;
    }
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        setUserCoords({ lat: pos.coords.latitude, lng: pos.coords.longitude });
        setOriginId("");
        setGpsStatus("Using device GPS location");
      },
      () => setGpsStatus("GPS permission denied — select source manually")
    );
  }

  return (
    <main className="flex-1 max-w-6xl w-full mx-auto p-4 sm:p-6 space-y-6">
      <div className="bg-white rounded-2xl border border-slate-200 p-4 shadow-sm flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-xl font-bold text-slate-900">{t("pilgrimTitle")}</h2>
          <p className="text-xs text-slate-500">{t("pilgrimSubtitle")}</p>
        </div>
        <button
          type="button"
          onClick={() => setVoiceOpen(true)}
          className="px-4 py-2.5 rounded-xl bg-gradient-to-r from-emerald-600 to-sky-600 hover:from-emerald-700 hover:to-sky-700 text-white font-semibold text-sm flex items-center gap-2 shadow-sm transition"
        >
          <Mic className="w-4 h-4" />
          {t("voiceBtn")}
        </button>
      </div>

      <VoiceAssistantModal
        open={voiceOpen}
        onClose={() => setVoiceOpen(false)}
        locations={locations}
        onGpsResolved={(coords) => {
          setUserCoords(coords);
          setGpsStatus("Using device GPS location");
        }}
        onApplyDiscovery={(res) => {
          if (res?.origin?.location_id) setOriginId(String(res.origin.location_id));
          if (res?.destination?.location_id) setDestId(String(res.destination.location_id));
          setDiscovery(res);
          setSelectedBus(res?.available_buses?.[0] || null);
        }}
      />

      <section className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm space-y-4">
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4 items-end">
          <div>
            <div className="flex justify-between items-center mb-1">
              <label className="text-xs font-semibold text-slate-600">{t("sourceLabel")}</label>
              <button onClick={handleUseGps} className="text-xs text-sky-600 font-semibold flex items-center gap-1">
                <Navigation className="w-3 h-3" /> {t("gpsBtn")}
              </button>
            </div>
            <select
              className="w-full border border-slate-200 rounded-xl px-3 py-2.5 text-sm"
              value={originId}
              onChange={(e) => setOriginId(e.target.value)}
            >
              <option value="">GPS ({userCoords.lat.toFixed(3)}, {userCoords.lng.toFixed(3)})</option>
              {locations.map((l) => (
                <option key={l.location_id} value={l.location_id}>
                  {apiLang === "te" ? l.name_te : l.name_en}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="text-xs font-semibold text-slate-600 block mb-1">{t("destLabel")}</label>
            <select
              className="w-full border border-slate-200 rounded-xl px-3 py-2.5 text-sm"
              value={destId}
              onChange={(e) => setDestId(e.target.value)}
            >
              {locations.map((l) => (
                <option key={l.location_id} value={l.location_id}>
                  {apiLang === "te" ? l.name_te : l.name_en}
                </option>
              ))}
            </select>
          </div>

          <button
            onClick={() => runDiscovery(originId, destId)}
            className="w-full py-2.5 px-4 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white font-semibold text-sm flex items-center justify-center gap-2 transition"
          >
            <Search className="w-4 h-4" />
            {t("findBtn")}
          </button>
        </div>
        {gpsStatus && <p className="text-xs text-slate-500">{gpsStatus}</p>}
      </section>

      <div className="grid grid-cols-1 lg:grid-cols-5 gap-6">
        <div className="lg:col-span-2 space-y-3">
          <h3 className="font-bold text-slate-800">{t("busesHeading")} ({discovery?.available_buses?.length || 0})</h3>
          {discovery?.status_message && discovery?.available_buses?.length === 0 && (
            <div className="bg-amber-50 border border-amber-200 text-amber-900 rounded-2xl p-4 text-xs font-medium">
              {discovery.status_message}
            </div>
          )}
          <div className="space-y-3 max-h-[520px] overflow-y-auto pr-1">
            {(discovery?.available_buses || []).map((b) => (
              <button
                key={`${b.bus_id}-${b.route_id}`}
                onClick={() => setSelectedBus(b)}
                className={`w-full text-left bg-white rounded-2xl border p-4 shadow-sm space-y-2 transition ${
                  selectedBus?.bus_id === b.bus_id ? "border-emerald-600 ring-2 ring-emerald-100" : "border-slate-200 hover:border-sky-300"
                }`}
              >
                <div className="flex justify-between items-center gap-2">
                  <span className="font-bold text-base text-slate-900 flex items-center gap-1.5">
                    <Bus className="w-4 h-4 text-emerald-600" />
                    Bus {b.fleet_code} ({b.registration_no})
                  </span>
                  <span className="px-2.5 py-1 rounded-full text-xs font-bold bg-emerald-50 text-emerald-800 border border-emerald-200 shrink-0">
                    {b.eta_minutes != null ? `${t("eta")} ${b.eta_minutes} ${t("minUnit")}` : "GPS Pending"}
                  </span>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <p className="text-xs font-semibold text-slate-700">{b.route_name}</p>
                  <span
                    className={`text-[10px] font-bold px-2 py-0.5 rounded-full ${
                      b.is_direct ? "bg-emerald-50 text-emerald-700" : "bg-amber-50 text-amber-800"
                    }`}
                  >
                    {b.connection_type}
                  </span>
                </div>
                {b.transfer_note && <p className="text-xs text-amber-800 font-medium">{b.transfer_note}</p>}
                <div className="grid grid-cols-2 gap-2 text-xs text-slate-500">
                  <span>{t("boarding")}: {b.boarding_station}</span>
                  <span>{t("destLbl")}: {b.destination}</span>
                  <span>{t("distance")}: {b.distance_to_boarding_km != null ? `${b.distance_to_boarding_km} ${t("kmUnit")}` : "N/A"}</span>
                  <span>{t("duration")}: ~{b.expected_journey_min} {t("minUnit")}</span>
                  <span>{t("seats")}: {b.available_seats}/{b.seating_capacity}</span>
                  <span>{(b.occupancy_status || "PARTIALLY_EMPTY").replace("_", " ")}</span>
                </div>
              </button>
            ))}
          </div>
        </div>

        <div className="lg:col-span-3 space-y-4">
          {selectedBus && (
            <div className="bg-white rounded-2xl border border-slate-200 p-4 shadow-sm space-y-2">
              <div className="flex justify-between items-center">
                <h3 className="font-bold text-sm text-slate-900">
                  {t("detailTitle")}: {selectedBus.fleet_code} ({selectedBus.registration_no})
                </h3>
              </div>
              <div className="grid sm:grid-cols-3 gap-2 text-xs text-slate-600">
                <p><strong>{t("routeLbl")}:</strong> {selectedBus.route_code}</p>
                <p><strong>{t("boarding")}:</strong> {selectedBus.boarding_station}</p>
                <p>
                  <strong>{t("eta")}:</strong>{" "}
                  {selectedBus.eta_minutes != null
                    ? `${selectedBus.eta_minutes} ${t("minUnit")} (${selectedBus.distance_to_boarding_km} ${t("kmUnit")})`
                    : "GPS Pending"}
                </p>
                <p><strong>{t("destLbl")}:</strong> {selectedBus.destination}</p>
                <p><strong>{t("locLbl")}:</strong> {selectedBus.current_location}</p>
                <p><strong>{t("seats")}:</strong> {selectedBus.available_seats} ({selectedBus.occupancy_pct}% {t("fullUnit")})</p>
              </div>
            </div>
          )}

          <div className="bg-white rounded-2xl border border-slate-200 overflow-hidden shadow-sm h-[420px] relative z-0 isolate">
            <MapContainer center={[17.005, 81.775]} zoom={12} className="h-full w-full">
              <TileLayer attribution="&copy; OpenStreetMap" url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png" />
              <MapBoundsFitter
                points={[
                  discovery?.origin ? [discovery.origin.lat, discovery.origin.lng] : null,
                  discovery?.destination ? [discovery.destination.lat, discovery.destination.lng] : null,
                  ...(selectedBus?.intermediate_stops || []).map((s) => [s.lat, s.lng]),
                  selectedBus?.has_gps ? [selectedBus.current_lat, selectedBus.current_lng] : null,
                ]}
              />
              {discovery?.origin && (
                <CircleMarker center={[discovery.origin.lat, discovery.origin.lng]} radius={8} pathOptions={{ color: "#0284c7", fillOpacity: 0.9 }}>
                  <Tooltip direction="top" permanent>{apiLang === "te" ? discovery.origin.name_te : discovery.origin.name_en}</Tooltip>
                  <Popup>{t("sourceLabel")}: {apiLang === "te" ? discovery.origin.name_te : discovery.origin.name_en}</Popup>
                </CircleMarker>
              )}
              {discovery?.destination && (
                <CircleMarker center={[discovery.destination.lat, discovery.destination.lng]} radius={9} pathOptions={{ color: "#dc2626", fillOpacity: 0.9 }}>
                  <Tooltip direction="top" permanent>{apiLang === "te" ? discovery.destination.name_te : discovery.destination.name_en}</Tooltip>
                  <Popup>{t("destLbl")}: {apiLang === "te" ? discovery.destination.name_te : discovery.destination.name_en}</Popup>
                </CircleMarker>
              )}
              {(selectedBus?.intermediate_stops || []).slice(1, -1).map((stop) => (
                <CircleMarker
                  key={`stop-${stop.location_id}`}
                  center={[stop.lat, stop.lng]}
                  radius={5}
                  pathOptions={{ color: "#d97706", fillColor: "#fef3c7", fillOpacity: 0.95, weight: 2 }}
                >
                  <Tooltip direction="top">Stop #{stop.stop_order}: {stop.name}</Tooltip>
                  <Popup>Stop #{stop.stop_order}: {stop.name}</Popup>
                </CircleMarker>
              ))}
              {selectedBus?.route_geojson && (
                <Polyline positions={selectedBus.route_geojson} pathOptions={{ color: "#059669", weight: 4 }} />
              )}
              {(discovery?.available_buses || [])
                .filter((b) => b.has_gps && b.current_lat != null && b.current_lng != null)
                .map((b) => (
                  <CircleMarker
                    key={b.bus_id}
                    center={[b.current_lat, b.current_lng]}
                    radius={selectedBus?.bus_id === b.bus_id ? 8 : 5}
                    pathOptions={{
                      color: selectedBus?.bus_id === b.bus_id ? "#0284c7" : "#059669",
                      fillColor: "#ffffff",
                      fillOpacity: 1,
                      weight: 3,
                    }}
                  >
                    <Popup>
                      <strong>{b.fleet_code}</strong> ({b.registration_no})<br />
                      {b.eta_minutes != null ? `${t("eta")} ${b.eta_minutes} ${t("minUnit")}` : "GPS Pending"}<br />
                      {t("seats")}: {b.available_seats}
                    </Popup>
                  </CircleMarker>
                ))}
            </MapContainer>
          </div>
        </div>
      </div>

      <section className="space-y-3">
        <h3 className="font-bold text-slate-800 flex items-center gap-2">
          <Clock className="w-4 h-4 text-sky-600" /> {t("crowdTitle")}
        </h3>
        <div className="grid sm:grid-cols-3 gap-3">
          {ghatCrowd.map((g) => (
            <div key={g.location_id} className="bg-white p-3 rounded-xl border border-slate-200 shadow-sm flex justify-between items-center">
              <span className="text-xs font-semibold flex items-center gap-1.5 text-slate-800">
                <MapPin className="w-3.5 h-3.5 text-emerald-600" />
                {g.name}
              </span>
              <span className={`text-xs font-bold px-2.5 py-0.5 rounded-full border ${CROWD_BADGE[g.crowd_status]}`}>
                {t(`crowd${g.crowd_status}`)}
              </span>
            </div>
          ))}
        </div>
      </section>

      {/* Post-Bath Destination Aggregator & Return Shuttle Request */}
      <section className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm space-y-4">
        <div>
          <h3 className="font-bold text-slate-900">{t("postBathTitle")}</h3>
          <p className="text-xs text-slate-500 mt-0.5">{t("postBathSub")}</p>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-4 gap-3 items-end">
          <div>
            <label className="text-xs font-semibold text-slate-600 block mb-1">{t("postBathGhat")}</label>
            <select
              className="w-full border border-slate-200 rounded-xl px-3 py-2 text-sm"
              value={postBathGhatId}
              onChange={(e) => setPostBathGhatId(e.target.value)}
            >
              {locations
                .filter((l) => l.location_type === "GHAT")
                .map((l) => (
                  <option key={l.location_id} value={l.location_id}>
                    {apiLang === "te" ? l.name_te : l.name_en}
                  </option>
                ))}
            </select>
          </div>
          <div>
            <label className="text-xs font-semibold text-slate-600 block mb-1">{t("postBathDest")}</label>
            <select
              className="w-full border border-slate-200 rounded-xl px-3 py-2 text-sm"
              value={postBathDestId}
              onChange={(e) => setPostBathDestId(e.target.value)}
            >
              {locations
                .filter((l) => ["TEMPLE", "RAILWAY_STATION", "TEMP_TERMINAL", "BUS_STATION"].includes(l.location_type))
                .map((l) => (
                  <option key={l.location_id} value={l.location_id}>
                    {apiLang === "te" ? l.name_te : l.name_en}
                  </option>
                ))}
            </select>
          </div>
          <div>
            <label className="text-xs font-semibold text-slate-600 block mb-1">{t("postBathGroup")}</label>
            <input
              type="number"
              min="1"
              max="20"
              className="w-full border border-slate-200 rounded-xl px-3 py-2 text-sm"
              value={groupSize}
              onChange={(e) => setGroupSize(e.target.value)}
            />
          </div>
          <button
            onClick={async () => {
              if (!postBathGhatId || !postBathDestId) return;
              const res = await api.postBathRequest({
                origin_ghat_id: Number(postBathGhatId),
                destination_location_id: Number(postBathDestId),
                group_size: Number(groupSize),
              });
              setPostBathMsg(
                `Request #${res.request_id} added (${res.aggregated_pax}/${res.threshold_pax} pax in shuttle batch)`
              );
              const list = await api.pilgrimPostBathShuttles(apiLang);
              setPostBathShuttles(list);
            }}
            className="w-full py-2.5 px-4 rounded-xl bg-sky-600 hover:bg-sky-700 text-white font-semibold text-sm transition"
          >
            {t("postBathSubmit")}
          </button>
        </div>

        {postBathMsg && <p className="text-xs font-semibold text-emerald-700">{postBathMsg}</p>}

        {postBathShuttles.length > 0 && (
          <div className="space-y-2 pt-2 border-t border-slate-100">
            <h4 className="text-xs font-bold text-slate-700 uppercase">{t("postBathLiveTitle")}</h4>
            <div className="grid sm:grid-cols-2 gap-3">
              {postBathShuttles.map((s) => (
                <div key={s.shuttle_id} className="border border-slate-200 rounded-xl p-3 text-xs flex justify-between items-center gap-2">
                  <div>
                    <p className="font-bold text-slate-900">
                      {s.origin_name} → {s.destination_name}
                    </p>
                    <p className="text-slate-500 mt-0.5">
                      {s.aggregated_pax}/{s.threshold_pax} pax • Bay {s.bay_number}
                      {s.fleet_code ? ` • Bus ${s.fleet_code}` : ""}
                    </p>
                  </div>
                  <span
                    className={`px-2 py-0.5 rounded-full font-bold shrink-0 ${
                      s.status === "DISPATCHED" ? "bg-emerald-50 text-emerald-700" : "bg-amber-50 text-amber-700"
                    }`}
                  >
                    {s.status}
                  </span>
                </div>
              ))}
            </div>
          </div>
        )}
      </section>

      {/* Explore Nearby Tourist & Spiritual Places */}
      <section className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm space-y-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h3 className="text-lg font-bold text-slate-900">{t("exploreTitle")}</h3>
            <p className="text-xs text-slate-500 mt-0.5">{t("exploreSub")}</p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              onClick={() => {
                if (!navigator.geolocation) {
                  setExploreGpsMsg("GPS unavailable — select location manually");
                  return;
                }
                navigator.geolocation.getCurrentPosition(
                  (pos) => {
                    setUserCoords({ lat: pos.coords.latitude, lng: pos.coords.longitude });
                    setExploreLocId("");
                    setExploreGpsMsg(
                      `GPS: ${pos.coords.latitude.toFixed(4)}, ${pos.coords.longitude.toFixed(4)}`
                    );
                  },
                  () => setExploreGpsMsg("GPS permission denied — select location manually")
                );
              }}
              className="px-3 py-2 rounded-xl bg-sky-600 hover:bg-sky-700 text-white text-xs font-semibold flex items-center gap-1.5"
            >
              <Navigation className="w-3.5 h-3.5" /> {t("exploreUseGps")}
            </button>
            <select
              className="border border-slate-200 rounded-xl px-3 py-2 text-xs"
              value={exploreLocId}
              onChange={(e) => {
                setExploreLocId(e.target.value);
                setExploreGpsMsg("");
              }}
            >
              <option value="">{t("exploreManualLoc")}</option>
              {locations.map((l) => (
                <option key={l.location_id} value={l.location_id}>
                  {apiLang === "te" ? l.name_te : l.name_en}
                </option>
              ))}
            </select>
          </div>
        </div>

        <p className="text-xs text-slate-600">
          {t("exploreActiveLoc")}: <strong>{nearbyData?.pilgrim_location?.label || "Pushkar Ghat"}</strong>{" "}
          {exploreGpsMsg && <span className="text-sky-700 ml-1">({exploreGpsMsg})</span>}
        </p>

        {/* Place Cards Grid */}
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          {(nearbyData?.places || []).map((p) => {
            const active = selectedPlace?.place_id === p.place_id;
            return (
              <button
                key={p.place_id}
                onClick={() => setSelectedPlace(p)}
                className={`text-left rounded-2xl border overflow-hidden shadow-sm transition flex flex-col ${
                  active ? "border-emerald-600 ring-2 ring-emerald-100 bg-emerald-50/20" : "border-slate-200 hover:border-sky-300 bg-white"
                }`}
              >
                <PlaceImage
                  place={p}
                  isBroken={Boolean(brokenImages[p.place_id])}
                  onBroken={(pid) => setBrokenImages((prev) => ({ ...prev, [pid]: true }))}
                />
                <div className="p-3.5 space-y-1.5 flex-1 flex flex-col justify-between">
                  <div className="space-y-1">
                    <div className="flex items-center justify-between gap-1">
                      <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-sky-50 text-sky-700 border border-sky-200">
                        {p.category}
                      </span>
                      <span className="text-xs font-bold text-slate-700">{p.distance_km} {t("kmUnit")}</span>
                    </div>
                    <h4 className="font-bold text-sm text-slate-900 leading-snug">{p.name}</h4>
                    <p className="text-xs text-slate-500 line-clamp-2">{p.description}</p>
                  </div>
                  <div className="pt-2">
                    <span
                      className={`inline-block text-[11px] font-bold px-2 py-0.5 rounded-full ${
                        p.connection_summary === "DIRECT"
                          ? "bg-emerald-50 text-emerald-700"
                          : p.connection_summary === "TRANSFER"
                          ? "bg-amber-50 text-amber-700"
                          : "bg-slate-100 text-slate-600"
                      }`}
                    >
                      {p.connection_summary === "DIRECT"
                        ? t("exploreDirect")
                        : p.connection_summary === "TRANSFER"
                        ? t("exploreTransfer")
                        : t("exploreNoService")}
                    </span>
                  </div>
                </div>
              </button>
            );
          })}
        </div>

        {/* Selected Place Bus Availability + Interactive Map */}
        {selectedPlace && (
          <div className="grid grid-cols-1 lg:grid-cols-5 gap-5 pt-3 border-t border-slate-100">
            <div className="lg:col-span-2 space-y-3">
              <h4 className="font-bold text-sm text-slate-900">
                {t("exploreBusTitle")} {selectedPlace.name}
              </h4>
              {selectedPlace.available_buses.length === 0 ? (
                <p className="text-xs text-slate-600 bg-slate-50 border border-slate-200 rounded-xl p-3">
                  {t("exploreNoService")} ({t("exploreDropoff")}: {selectedPlace.dropoff_point}).
                </p>
              ) : (
                <div className="space-y-2.5 max-h-80 overflow-y-auto pr-1">
                  {selectedPlace.available_buses.map((b) => (
                    <div key={`${b.bus_id}-${b.route_id}`} className="border border-slate-200 rounded-xl p-3 text-xs space-y-1 bg-slate-50/50">
                      <div className="flex justify-between items-center font-bold">
                        <span className="text-slate-900">Bus {b.fleet_code} ({b.registration_no})</span>
                        <span className="px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-800 border border-emerald-200">
                          {t("eta")} {b.eta_minutes} {t("minUnit")}
                        </span>
                      </div>
                      <p className="font-medium text-sky-800">
                        {b.route_name} • {b.connection_type === "DIRECT" ? t("exploreDirect") : t("exploreTransfer")}
                      </p>
                      <div className="grid grid-cols-2 gap-1 text-slate-600">
                        <span>{t("boarding")}: {b.boarding_point} ({b.distance_from_pilgrim_to_boarding_km} {t("kmUnit")})</span>
                        <span>{t("exploreDropoff")}: {b.dropoff_point}</span>
                        <span>{t("duration")}: ~{b.expected_journey_min} {t("minUnit")}</span>
                        <span>{b.occupancy_status.replace("_", " ")} ({b.available_seats} {t("seats")})</span>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="lg:col-span-3 rounded-2xl border border-slate-200 overflow-hidden h-80">
              <MapContainer center={[selectedPlace.lat, selectedPlace.lng]} zoom={11} className="h-full w-full">
                <TileLayer attribution="&copy; OpenStreetMap" url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png" />
                {nearbyData?.pilgrim_location && (
                  <CircleMarker
                    center={[nearbyData.pilgrim_location.lat, nearbyData.pilgrim_location.lng]}
                    radius={7}
                    pathOptions={{ color: "#0284c7", fillOpacity: 0.9 }}
                  >
                    <Popup>{nearbyData.pilgrim_location.label}</Popup>
                  </CircleMarker>
                )}
                <CircleMarker
                  center={[selectedPlace.lat, selectedPlace.lng]}
                  radius={9}
                  pathOptions={{ color: "#dc2626", fillOpacity: 0.9 }}
                >
                  <Popup>
                    <strong>{selectedPlace.name}</strong> ({selectedPlace.distance_km} km)
                  </Popup>
                </CircleMarker>
                {selectedPlace.available_buses[0]?.route_geojson && (
                  <Polyline
                    positions={selectedPlace.available_buses[0].route_geojson}
                    pathOptions={{ color: "#059669", weight: 4 }}
                  />
                )}
                {selectedPlace.available_buses.map((b) => (
                  <CircleMarker
                    key={`np-bus-${b.bus_id}`}
                    center={[b.current_lat, b.current_lng]}
                    radius={5}
                    pathOptions={{ color: "#059669", fillColor: "#ffffff", fillOpacity: 1, weight: 2.5 }}
                  >
                    <Popup>
                      <strong>{b.fleet_code}</strong> • {t("eta")} {b.eta_minutes} {t("minUnit")}
                    </Popup>
                  </CircleMarker>
                ))}
              </MapContainer>
            </div>
          </div>
        )}
      </section>
    </main>
  );
}
