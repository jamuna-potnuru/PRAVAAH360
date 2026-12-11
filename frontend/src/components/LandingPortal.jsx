import { useEffect, useState } from "react";
import {
  ArrowRight,
  Bus,
  ChevronLeft,
  ChevronRight,
  Compass,
  Cpu,
  MapPin,
  Mic,
  Radio,
  ShieldCheck,
  Sparkles,
  TrendingUp,
} from "lucide-react";
import { useLanguage } from "../i18n/LanguageContext";
import { DEVOTIONAL_SLIDES } from "../i18n/translations";

export default function LandingPortal({ onSelectPortal, backendStatus }) {
  const { t } = useLanguage();
  const [slideIdx, setSlideIdx] = useState(0);

  useEffect(() => {
    const timer = setInterval(() => {
      setSlideIdx((prev) => (prev + 1) % DEVOTIONAL_SLIDES.length);
    }, 10000);
    return () => clearInterval(timer);
  }, []);

  const currentSlide = DEVOTIONAL_SLIDES[slideIdx];

  const portalCards = [
    {
      id: "pilgrim",
      title: t("pilgrimPortal"),
      badge: "Public • No Login Required",
      desc: "Find live buses, GPS-based nearest terminals, ghat crowd levels, voice assistant (EN/TE/HI), nearby temples, and post-bath return shuttles.",
      cta: "Open Pilgrim Portal",
      icon: Compass,
      accent: "border-emerald-200 hover:border-emerald-400",
      iconBg: "bg-emerald-50 text-emerald-700",
      btnBg: "bg-emerald-600 hover:bg-emerald-700 text-white",
    },
    {
      id: "conductor",
      title: t("conductorPortal"),
      badge: "Demo: CON-001 / pravaah@con",
      desc: "Field PWA for bus conductors to update live seat occupancy, report crowd surges, receive AI reallocation dispatches, and log breakdowns.",
      cta: "Sign In to Conductor PWA",
      icon: Bus,
      accent: "border-amber-200 hover:border-amber-400",
      iconBg: "bg-amber-50 text-amber-700",
      btnBg: "bg-amber-600 hover:bg-amber-700 text-white",
    },
    {
      id: "admin",
      title: t("adminPortal"),
      badge: "Demo: ADMIN-01 / pravaah@admin",
      desc: "Command center with live fleet map, LightGBM demand forecasting, Google OR-Tools bus allocation, 15-min dispatch sweeps, and post-bath shuttles.",
      cta: "Enter Control Room",
      icon: ShieldCheck,
      accent: "border-sky-200 hover:border-sky-400",
      iconBg: "bg-sky-50 text-sky-700",
      btnBg: "bg-sky-600 hover:bg-sky-700 text-white",
    },
  ];

  const features = [
    {
      title: "LightGBM Demand Forecasting",
      desc: "Hourly terminal & ghat surge predictions factoring festival day, auspicious weight, and rainfall.",
      icon: TrendingUp,
    },
    {
      title: "Google OR-Tools Fleet Optimizer",
      desc: "Optimal bus allocation and non-overlapping timetables across 10 temporary bus complexes.",
      icon: Cpu,
    },
    {
      title: "15-Min Reallocation Sweep",
      desc: "Proactive shortage detection with AI-ranked reserve bus dispatch recommendations.",
      icon: Radio,
    },
    {
      title: "Multilingual Voice & GPS Search",
      desc: "English, Telugu & Hindi voice/text bus discovery with live Leaflet route maps.",
      icon: Mic,
    },
    {
      title: "Post-Bath Return Shuttles",
      desc: "Group request aggregation at ghats with automated shuttle bay assignment.",
      icon: MapPin,
    },
    {
      title: "Live WebSocket Telemetry",
      desc: "Real-time bus GPS updates, occupancy sync, and instant conductor dispatch alerts.",
      icon: Sparkles,
    },
  ];

  return (
    <main className="flex-1 flex flex-col">
      <section className="relative min-h-[68vh] w-full overflow-hidden bg-slate-950 flex items-end">
        <img
          key={currentSlide.image}
          src={currentSlide.image}
          alt={t(currentSlide.captionKey)}
          className="absolute inset-0 w-full h-full object-cover transition-opacity duration-700"
        />

        <div className="absolute inset-0 bg-gradient-to-t from-slate-950/90 via-slate-900/40 to-slate-950/40" />
        <div className="pointer-events-none absolute inset-3 sm:inset-5 rounded-2xl border border-amber-200/35" />

        <div className="absolute top-6 sm:top-8 left-6 sm:left-10 right-6 sm:right-10 flex flex-wrap items-center justify-between gap-2 z-10">
          <span className="inline-flex items-center gap-1.5 text-xs sm:text-sm font-semibold px-3.5 py-1.5 rounded-full bg-amber-50/90 text-amber-950 border border-amber-300 shadow-sm">
            <Sparkles className="w-4 h-4 text-amber-600" />
            {t("landingEyebrow")}
          </span>
          <span className="text-xs sm:text-sm font-medium px-3 py-1 rounded-full bg-slate-950/55 text-amber-100 border border-amber-200/25 backdrop-blur-sm">
            {t(currentSlide.captionKey)}
          </span>
        </div>

        <div className="relative z-10 w-full max-w-6xl mx-auto px-6 sm:px-10 pb-10 sm:pb-14 flex flex-col md:flex-row md:items-end justify-between gap-6">
          <div className="max-w-3xl space-y-4">
            <p className="text-2xl sm:text-4xl lg:text-5xl font-bold text-white leading-tight drop-shadow-md">
              “{t(currentSlide.quoteKey)}”
            </p>
            <p className="text-sm sm:text-base text-emerald-100/95 font-medium">
              {t("landingTitle")} — {t("landingDesc")}
            </p>
            <div className="flex flex-wrap gap-2.5 pt-1">
              <button
                onClick={() => onSelectPortal?.("pilgrim")}
                className="px-4 py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white text-xs sm:text-sm font-semibold flex items-center gap-1.5 shadow-sm transition"
              >
                {t("pilgrimPortal")} <ArrowRight className="w-4 h-4" />
              </button>
              <button
                onClick={() => onSelectPortal?.("conductor")}
                className="px-4 py-2.5 rounded-xl bg-white/15 hover:bg-white/25 text-white border border-white/25 backdrop-blur-sm text-xs sm:text-sm font-semibold transition"
              >
                {t("conductorPortal")}
              </button>
              <button
                onClick={() => onSelectPortal?.("admin")}
                className="px-4 py-2.5 rounded-xl bg-sky-600 hover:bg-sky-500 text-white text-xs sm:text-sm font-semibold transition"
              >
                {t("adminPortal")}
              </button>
            </div>
          </div>

          <div className="flex items-center gap-2.5 shrink-0">
            <button
              aria-label="Previous quote"
              onClick={() => setSlideIdx((prev) => (prev - 1 + DEVOTIONAL_SLIDES.length) % DEVOTIONAL_SLIDES.length)}
              className="p-2 rounded-full bg-white/20 hover:bg-white/35 text-white backdrop-blur-sm transition"
            >
              <ChevronLeft className="w-5 h-5" />
            </button>
            <div className="flex gap-2">
              {DEVOTIONAL_SLIDES.map((_, idx) => (
                <button
                  key={idx}
                  aria-label={`Slide ${idx + 1}`}
                  onClick={() => setSlideIdx(idx)}
                  className={`h-2.5 rounded-full transition-all ${
                    idx === slideIdx ? "w-8 bg-amber-300" : "w-2.5 bg-white/55 hover:bg-white/85"
                  }`}
                />
              ))}
            </div>
            <button
              aria-label="Next quote"
              onClick={() => setSlideIdx((prev) => (prev + 1) % DEVOTIONAL_SLIDES.length)}
              className="p-2 rounded-full bg-white/20 hover:bg-white/35 text-white backdrop-blur-sm transition"
            >
              <ChevronRight className="w-5 h-5" />
            </button>
          </div>
        </div>
      </section>

      {/* Portal Entry Cards */}
      <section className="max-w-6xl w-full mx-auto px-4 sm:px-6 py-10 space-y-8">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-xl sm:text-2xl font-bold text-slate-900">Choose Your Transit Portal</h2>
            <p className="text-sm text-slate-600">
              Direct access to Pilgrim services, Conductor field operations, and RTO Control Room analytics.
            </p>
          </div>
          {backendStatus === "waking" && (
            <span className="text-xs font-medium px-3 py-1.5 rounded-full bg-amber-50 text-amber-800 border border-amber-200">
              Waking cloud backend (~30s on first load)...
            </span>
          )}
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
          {portalCards.map((card) => {
            const Icon = card.icon;
            return (
              <div
                key={card.id}
                className={`bg-white rounded-2xl border p-6 shadow-sm flex flex-col justify-between gap-5 transition ${card.accent}`}
              >
                <div className="space-y-3">
                  <div className="flex items-center justify-between gap-2">
                    <div className={`w-11 h-11 rounded-xl flex items-center justify-center ${card.iconBg}`}>
                      <Icon className="w-6 h-6" />
                    </div>
                    <span className="text-[11px] font-semibold px-2.5 py-1 rounded-full bg-slate-100 text-slate-700">
                      {card.badge}
                    </span>
                  </div>
                  <h3 className="text-lg font-bold text-slate-900">{card.title}</h3>
                  <p className="text-xs sm:text-sm text-slate-600 leading-relaxed">{card.desc}</p>
                </div>
                <button
                  onClick={() => onSelectPortal?.(card.id)}
                  className={`w-full py-2.5 px-4 rounded-xl text-sm font-semibold flex items-center justify-center gap-2 transition ${card.btnBg}`}
                >
                  {card.cta} <ArrowRight className="w-4 h-4" />
                </button>
              </div>
            );
          })}
        </div>

        {/* Core Platform Capabilities */}
        <div className="pt-4 space-y-4">
          <h3 className="text-lg font-bold text-slate-900">End-to-End Intelligent Transit Capabilities</h3>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
            {features.map((feat) => {
              const Icon = feat.icon;
              return (
                <div key={feat.title} className="bg-white rounded-xl border border-slate-200 p-4 flex items-start gap-3">
                  <div className="w-9 h-9 rounded-lg bg-slate-100 text-sky-700 flex items-center justify-center shrink-0">
                    <Icon className="w-4 h-4" />
                  </div>
                  <div>
                    <h4 className="text-sm font-bold text-slate-900">{feat.title}</h4>
                    <p className="text-xs text-slate-600 mt-0.5 leading-relaxed">{feat.desc}</p>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      </section>
    </main>
  );
}
