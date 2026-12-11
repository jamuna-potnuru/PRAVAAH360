import { useEffect, useState } from "react";
import { Bus, Globe, Home } from "lucide-react";
import { api } from "./api/client";
import { useLanguage } from "./i18n/LanguageContext";
import { LANGUAGES } from "./i18n/translations";
import LandingPortal from "./components/LandingPortal";
import AdminPortal from "./components/AdminPortal";
import ConductorPortal from "./components/ConductorPortal";
import PilgrimPortal from "./components/PilgrimPortal";

export default function App() {
  const [portal, setPortal] = useState("landing");
  const [backendStatus, setBackendStatus] = useState("waking");
  const { lang, setLang, t } = useLanguage();

  useEffect(() => {
    let active = true;
    async function wakeBackend() {
      try {
        await api.health();
        if (active) setBackendStatus("online");
      } catch {
        // Retry once in case Render free tier is cold-starting
        setTimeout(async () => {
          try {
            await api.health();
            if (active) setBackendStatus("online");
          } catch {
            if (active) setBackendStatus("offline");
          }
        }, 4000);
      }
    }
    wakeBackend();
    return () => {
      active = false;
    };
  }, []);

  function switchPortal(nextPortal) {
    if (nextPortal === "admin") {
      const adminToken = localStorage.getItem("pravaah_admin_token");
      if (adminToken) localStorage.setItem("pravaah_token", adminToken);
    } else if (nextPortal === "conductor") {
      const conToken = localStorage.getItem("pravaah_conductor_token");
      if (conToken) localStorage.setItem("pravaah_token", conToken);
    }
    setPortal(nextPortal);
  }

  return (
    <div className="min-h-screen flex flex-col bg-slate-50 text-slate-800">
      <header className="bg-white border-b border-slate-200 px-4 sm:px-6 py-3 flex flex-wrap items-center justify-between gap-3 sticky top-0 z-30">
        <button onClick={() => switchPortal("landing")} className="flex items-center gap-3 text-left">
          <div className="w-9 h-9 rounded-xl bg-emerald-600 text-white flex items-center justify-center shadow-sm">
            <Bus className="w-5 h-5" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h1 className="font-bold text-base sm:text-lg text-slate-900 leading-tight">{t("appTitle")}</h1>
              <span
                title={
                  backendStatus === "online"
                    ? "Backend API Online"
                    : backendStatus === "waking"
                      ? "Waking cloud backend..."
                      : "Backend offline"
                }
                className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold border ${
                  backendStatus === "online"
                    ? "bg-emerald-50 text-emerald-700 border-emerald-200"
                    : backendStatus === "waking"
                      ? "bg-amber-50 text-amber-700 border-amber-200"
                      : "bg-rose-50 text-rose-700 border-rose-200"
                }`}
              >
                <span
                  className={`w-1.5 h-1.5 rounded-full ${
                    backendStatus === "online"
                      ? "bg-emerald-500"
                      : backendStatus === "waking"
                        ? "bg-amber-500 animate-pulse"
                        : "bg-rose-500"
                  }`}
                />
                {backendStatus === "online" ? "API Live" : backendStatus === "waking" ? "Waking API" : "API Offline"}
              </span>
            </div>
            <p className="text-xs text-slate-500">{t("appSubtitle")}</p>
          </div>
        </button>

        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center gap-1.5 bg-slate-50 border border-slate-200 rounded-lg px-2.5 py-1">
            <Globe className="w-3.5 h-3.5 text-sky-600 shrink-0" />
            <label htmlFor="global-lang-select" className="text-xs font-medium text-slate-600 hidden sm:inline">
              {t("chooseLanguage")}:
            </label>
            <select
              id="global-lang-select"
              value={lang}
              onChange={(e) => setLang(e.target.value)}
              className="bg-transparent text-xs font-semibold text-slate-800 focus:outline-none cursor-pointer"
            >
              {LANGUAGES.map((l) => (
                <option key={l.code} value={l.code}>
                  {l.label}
                </option>
              ))}
            </select>
          </div>

          <button
            onClick={() => switchPortal("landing")}
            className={`px-3 py-1.5 rounded-lg text-xs sm:text-sm font-medium flex items-center gap-1 transition ${
              portal === "landing" ? "bg-sky-600 text-white" : "text-slate-600 hover:bg-slate-100"
            }`}
          >
            <Home className="w-3.5 h-3.5" /> {t("portals")}
          </button>
          <button
            onClick={() => switchPortal("admin")}
            className={`px-3 py-1.5 rounded-lg text-xs sm:text-sm font-medium transition ${
              portal === "admin" ? "bg-sky-600 text-white" : "text-slate-600 hover:bg-slate-100"
            }`}
          >
            {t("adminPortal")}
          </button>
          <button
            onClick={() => switchPortal("conductor")}
            className={`px-3 py-1.5 rounded-lg text-xs sm:text-sm font-medium transition ${
              portal === "conductor" ? "bg-emerald-600 text-white" : "text-slate-600 hover:bg-slate-100"
            }`}
          >
            {t("conductorPortal")}
          </button>
          <button
            onClick={() => switchPortal("pilgrim")}
            className={`px-3 py-1.5 rounded-lg text-xs sm:text-sm font-medium transition ${
              portal === "pilgrim" ? "bg-emerald-600 text-white" : "text-slate-600 hover:bg-slate-100"
            }`}
          >
            {t("pilgrimPortal")}
          </button>
        </div>
      </header>

      {portal === "landing" && <LandingPortal onSelectPortal={switchPortal} backendStatus={backendStatus} />}
      {portal === "admin" && <AdminPortal />}
      {portal === "conductor" && <ConductorPortal />}
      {portal === "pilgrim" && <PilgrimPortal />}
    </div>
  );
}
