import { useEffect, useState } from "react";
import { ChevronLeft, ChevronRight, Sparkles } from "lucide-react";
import { useLanguage } from "../i18n/LanguageContext";
import { DEVOTIONAL_SLIDES } from "../i18n/translations";

export default function LandingPortal() {
  const { t } = useLanguage();
  const [slideIdx, setSlideIdx] = useState(0);

  useEffect(() => {
    const timer = setInterval(() => {
      setSlideIdx((prev) => (prev + 1) % DEVOTIONAL_SLIDES.length);
    }, 10000);
    return () => clearInterval(timer);
  }, []);

  const currentSlide = DEVOTIONAL_SLIDES[slideIdx];

  return (
    <main className="flex-1 flex flex-col">
      <section className="relative flex-1 min-h-[calc(100vh-65px)] w-full overflow-hidden bg-slate-950 flex items-end">
        <img
          key={currentSlide.image}
          src={currentSlide.image}
          alt={t(currentSlide.captionKey)}
          className="absolute inset-0 w-full h-full object-cover transition-opacity duration-700"
        />

        {/* Subtle dark gradient overlay for clear quote readability */}
        <div className="absolute inset-0 bg-gradient-to-t from-slate-950/85 via-slate-900/30 to-slate-950/35" />

        {/* Subtle Traditional Gold/Emerald Inner Frame */}
        <div className="pointer-events-none absolute inset-3 sm:inset-5 rounded-2xl border border-amber-200/35" />

        {/* Top Devotional Eyebrow & Scene Caption */}
        <div className="absolute top-6 sm:top-8 left-6 sm:left-10 right-6 sm:right-10 flex flex-wrap items-center justify-between gap-2 z-10">
          <span className="inline-flex items-center gap-1.5 text-xs sm:text-sm font-semibold px-3.5 py-1.5 rounded-full bg-amber-50/90 text-amber-950 border border-amber-300 shadow-sm">
            <Sparkles className="w-4 h-4 text-amber-600" />
            {t("landingEyebrow")}
          </span>
          <span className="text-xs sm:text-sm font-medium px-3 py-1 rounded-full bg-slate-950/55 text-amber-100 border border-amber-200/25 backdrop-blur-sm">
            {t(currentSlide.captionKey)}
          </span>
        </div>

        {/* Bottom Immersive Quote & Carousel Controls */}
        <div className="relative z-10 w-full max-w-6xl mx-auto px-6 sm:px-10 pb-10 sm:pb-14 flex flex-col md:flex-row md:items-end justify-between gap-6">
          <div className="max-w-3xl space-y-3">
            <p className="text-2xl sm:text-4xl lg:text-5xl font-bold text-white leading-tight drop-shadow-md">
              “{t(currentSlide.quoteKey)}”
            </p>
            <p className="text-sm sm:text-base text-emerald-100/95 font-medium">
              {t("landingTitle")} — {t("landingDesc")}
            </p>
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
    </main>
  );
}
