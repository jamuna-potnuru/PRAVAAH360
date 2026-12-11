import { useEffect, useRef, useState } from "react";
import { Bus, MapPin, Mic, MicOff, Navigation, Search, Volume2, VolumeX, X } from "lucide-react";
import { api } from "../api/client";
import { useLanguage } from "../i18n/LanguageContext";
import { LANGUAGES } from "../i18n/translations";

const SPEECH_LOCALE = {
  en: "en-IN",
  te: "te-IN",
  hi: "hi-IN",
};

function encodeWavFromFloat32(chunks, sampleRate) {
  const totalLen = chunks.reduce((acc, c) => acc + c.length, 0);
  const buffer = new ArrayBuffer(44 + totalLen * 2);
  const view = new DataView(buffer);
  const writeStr = (offset, str) => {
    for (let i = 0; i < str.length; i += 1) view.setUint8(offset + i, str.charCodeAt(i));
  };
  writeStr(0, "RIFF");
  view.setUint32(4, 36 + totalLen * 2, true);
  writeStr(8, "WAVE");
  writeStr(12, "fmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, sampleRate, true);
  view.setUint32(28, sampleRate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  writeStr(36, "data");
  view.setUint32(40, totalLen * 2, true);

  let offset = 44;
  for (const chunk of chunks) {
    for (let i = 0; i < chunk.length; i += 1) {
      const s = Math.max(-1, Math.min(1, chunk[i]));
      view.setInt16(offset, s < 0 ? s * 0x8000 : s * 0x7fff, true);
      offset += 2;
    }
  }
  return new Blob([buffer], { type: "audio/wav" });
}

export default function VoiceAssistantModal({ open, onClose, locations, onApplyDiscovery, onGpsResolved }) {
  const { lang, setLang, t } = useLanguage();
  const [listening, setListening] = useState(false);
  const [loading, setLoading] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const [transcript, setTranscript] = useState("");
  const [responseText, setResponseText] = useState("");
  const [discovery, setDiscovery] = useState(null);
  const [pendingOriginId, setPendingOriginId] = useState(null);
  const [pendingDestId, setPendingDestId] = useState(null);
  const [needOriginSelect, setNeedOriginSelect] = useState(false);
  const [needDestSelect, setNeedDestSelect] = useState(false);
  const [gpsDenied, setGpsDenied] = useState(false);
  const [errorMsg, setErrorMsg] = useState("");
  const recognitionRef = useRef(null);
  const latestTranscriptRef = useRef("");
  const submittedForUtteranceRef = useRef(false);
  const forceRecorderFallbackRef = useRef(false);
  const recorderStateRef = useRef(null);

  const SpeechRecognition =
    typeof window !== "undefined" ? window.SpeechRecognition || window.webkitSpeechRecognition : null;
  const micSupported = Boolean(
    SpeechRecognition || (typeof navigator !== "undefined" && navigator.mediaDevices?.getUserMedia)
  );

  useEffect(() => {
    if (!open) {
      stopListening();
      stopSpeaking();
    }
  }, [open]);

  function stopSpeaking() {
    if (typeof window !== "undefined" && window.speechSynthesis) {
      window.speechSynthesis.cancel();
    }
    setSpeaking(false);
  }

  function speakText(text, targetLang = lang) {
    if (!text || typeof window === "undefined" || !window.speechSynthesis) return;
    window.speechSynthesis.cancel();
    const utter = new SpeechSynthesisUtterance(text);
    const targetLocale = SPEECH_LOCALE[targetLang] || "en-IN";
    utter.lang = targetLocale;
    const voices = window.speechSynthesis.getVoices();
    const matched =
      voices.find((v) => v.lang.toLowerCase() === targetLocale.toLowerCase()) ||
      voices.find((v) => v.lang.toLowerCase().startsWith(targetLang.toLowerCase()));
    if (matched) utter.voice = matched;
    utter.rate = 0.95;
    utter.onstart = () => setSpeaking(true);
    utter.onend = () => setSpeaking(false);
    utter.onerror = () => setSpeaking(false);
    window.speechSynthesis.speak(utter);
  }

  async function startFallbackRecording() {
    if (!navigator.mediaDevices?.getUserMedia) {
      setErrorMsg("Microphone access unavailable in this browser. Please type your request below.");
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      const ctx = new AudioCtx();
      const source = ctx.createMediaStreamSource(stream);
      const processor = ctx.createScriptProcessor(4096, 1, 1);
      const chunks = [];

      processor.onaudioprocess = (e) => {
        chunks.push(new Float32Array(e.inputBuffer.getChannelData(0)));
      };
      source.connect(processor);
      processor.connect(ctx.destination);

      recorderStateRef.current = { stream, ctx, source, processor, chunks };
      setListening(true);
      setErrorMsg("");
    } catch {
      setListening(false);
      setErrorMsg("Microphone permission denied. You can type your request below.");
    }
  }

  async function stopFallbackRecording() {
    const rec = recorderStateRef.current;
    if (!rec) return;
    recorderStateRef.current = null;
    setListening(false);

    try {
      rec.processor.disconnect();
      rec.source.disconnect();
      rec.stream.getTracks().forEach((tr) => tr.stop());
      const sampleRate = rec.ctx.sampleRate || 16000;
      await rec.ctx.close();

      if (rec.chunks.length === 0) return;
      const wavBlob = encodeWavFromFloat32(rec.chunks, sampleRate);
      setLoading(true);
      const res = await api.pilgrimVoiceTranscribe(wavBlob, lang);
      if (res.transcript) {
        setTranscript(res.transcript);
        setPendingOriginId(null);
        setPendingDestId(null);
        await executeVoiceSearch(res.transcript);
      } else {
        setLoading(false);
        setErrorMsg(res.error || "Could not hear clearly. Please speak again.");
      }
    } catch (err) {
      setLoading(false);
      setErrorMsg(err.message || "Voice transcription failed. You can type your request below.");
    }
  }

  function stopListening() {
    if (recorderStateRef.current) {
      stopFallbackRecording();
      return;
    }
    if (recognitionRef.current) {
      try {
        recognitionRef.current.stop();
      } catch {
        // ignore
      }
      recognitionRef.current = null;
    }
    setListening(false);
  }

  function startListening() {
    if (forceRecorderFallbackRef.current || !SpeechRecognition) {
      stopSpeaking();
      setErrorMsg("");
      startFallbackRecording();
      return;
    }
    stopSpeaking();
    setErrorMsg("");
    latestTranscriptRef.current = "";
    submittedForUtteranceRef.current = false;
    setTranscript("");

    const rec = new SpeechRecognition();
    rec.lang = SPEECH_LOCALE[lang] || "en-IN";
    rec.interimResults = true;
    rec.continuous = false;
    rec.maxAlternatives = 1;

    rec.onstart = () => setListening(true);
    rec.onresult = (event) => {
      let combined = "";
      let hasFinal = false;
      for (let i = 0; i < event.results.length; i += 1) {
        combined += event.results[i][0].transcript;
        if (event.results[i].isFinal) hasFinal = true;
      }
      const clean = combined.trim();
      latestTranscriptRef.current = clean;
      setTranscript(clean);
      if (hasFinal && clean && !submittedForUtteranceRef.current) {
        submittedForUtteranceRef.current = true;
        setPendingOriginId(null);
        setPendingDestId(null);
        executeVoiceSearch(clean);
      }
    };
    rec.onerror = (event) => {
      setListening(false);
      recognitionRef.current = null;
      if (event.error === "network" || event.error === "service-not-allowed") {
        // Automatically fall back to local WAV recording + backend transcription
        forceRecorderFallbackRef.current = true;
        startFallbackRecording();
        return;
      }
      if (event.error !== "aborted") {
        setErrorMsg(`Microphone error (${event.error}). You can type your request below.`);
      }
    };
    rec.onend = () => {
      setListening(false);
      recognitionRef.current = null;
      const toRun = latestTranscriptRef.current.trim();
      if (toRun && !submittedForUtteranceRef.current) {
        submittedForUtteranceRef.current = true;
        setPendingOriginId(null);
        setPendingDestId(null);
        executeVoiceSearch(toRun);
      }
    };
    recognitionRef.current = rec;
    rec.start();
  }

  async function executeVoiceSearch(queryText, overrides = {}) {
    const q = (queryText || "").trim();
    if (!q) return;
    setLoading(true);
    setErrorMsg("");
    setGpsDenied(false);
    setNeedOriginSelect(false);
    setNeedDestSelect(false);

    try {
      const res = await api.pilgrimVoiceSearch({
        query: q,
        lang,
        origin_id: overrides.origin_id ?? pendingOriginId ?? null,
        dest_id: overrides.dest_id ?? pendingDestId ?? null,
        lat: overrides.lat ?? null,
        lng: overrides.lng ?? null,
        gps_granted: Boolean(overrides.gps_granted),
      });

      const activeLang = res.detected_lang || lang;
      if (res.detected_lang && res.detected_lang !== lang) {
        setLang(res.detected_lang);
      }

      if (res.status === "NEED_GPS") {
        if (res.destination) setPendingDestId(res.destination.location_id);
        setResponseText(res.spoken_summary);
        speakText(res.spoken_summary, activeLang);

        if (!navigator.geolocation) {
          setGpsDenied(true);
          setNeedOriginSelect(true);
          const deniedMsg = t("voiceGpsDenied");
          setResponseText(deniedMsg);
          speakText(deniedMsg, activeLang);
          return;
        }

        navigator.geolocation.getCurrentPosition(
          (pos) => {
            const coords = { lat: pos.coords.latitude, lng: pos.coords.longitude };
            onGpsResolved?.(coords);
            executeVoiceSearch(q, {
              ...overrides,
              dest_id: res.destination?.location_id ?? pendingDestId,
              lat: coords.lat,
              lng: coords.lng,
              gps_granted: true,
            });
          },
          () => {
            setGpsDenied(true);
            setNeedOriginSelect(true);
            const deniedMsg = t("voiceGpsDenied");
            setResponseText(deniedMsg);
            speakText(deniedMsg, activeLang);
          },
          { timeout: 8000 }
        );
        return;
      }

      if (res.status === "NEED_ORIGIN") {
        setPendingDestId(res.destination?.location_id ?? null);
        setNeedOriginSelect(true);
        setResponseText(res.spoken_summary);
        speakText(res.spoken_summary, activeLang);
        return;
      }

      if (res.status === "NEED_DESTINATION") {
        setPendingOriginId(res.origin?.location_id ?? null);
        setNeedDestSelect(true);
        setResponseText(res.spoken_summary);
        speakText(res.spoken_summary, activeLang);
        return;
      }

      if (res.status === "CLARIFY") {
        setResponseText(res.spoken_summary);
        speakText(res.spoken_summary, activeLang);
        return;
      }

      if (res.status === "OK" && res.discovery) {
        setPendingOriginId(null);
        setPendingDestId(null);
        setDiscovery(res.discovery);
        setResponseText(res.spoken_summary);
        speakText(res.spoken_summary, activeLang);
        onApplyDiscovery?.(res.discovery);
      }
    } catch (err) {
      setErrorMsg(err.message || "Search failed");
    } finally {
      setLoading(false);
    }
  }

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-[9999] bg-slate-900/60 backdrop-blur-sm flex items-center justify-center p-3 sm:p-5"
      style={{ zIndex: 9999 }}
    >
      <div className="bg-white w-full max-w-2xl rounded-3xl shadow-2xl border border-slate-200 overflow-hidden flex flex-col max-h-[92vh]">
        {/* Header */}
        <div className="bg-gradient-to-r from-emerald-600 to-sky-600 text-white px-5 py-4 flex items-center justify-between gap-3">
          <div>
            <h3 className="font-bold text-lg leading-tight">{t("voiceTitle")}</h3>
            <p className="text-xs text-white/90 mt-0.5">{t("voiceSub")}</p>
          </div>
          <div className="flex items-center gap-2">
            <select
              value={lang}
              onChange={(e) => setLang(e.target.value)}
              aria-label={t("chooseLanguage")}
              className="bg-white/15 border border-white/30 text-white text-xs font-semibold rounded-lg px-2 py-1 focus:outline-none"
            >
              {LANGUAGES.map((l) => (
                <option key={l.code} value={l.code} className="text-slate-900">
                  {l.label}
                </option>
              ))}
            </select>
            <button
              onClick={onClose}
              aria-label="Close"
              className="p-1.5 rounded-full bg-white/15 hover:bg-white/25 transition"
            >
              <X className="w-5 h-5" />
            </button>
          </div>
        </div>

        {/* Body */}
        <div className="p-5 overflow-y-auto space-y-4">
          {/* 1-Tap Spoken Language Pills */}
          <div className="flex items-center justify-center gap-2 flex-wrap">
            {LANGUAGES.map((l) => (
              <button
                key={l.code}
                type="button"
                onClick={() => setLang(l.code)}
                className={`px-3.5 py-1.5 rounded-full text-xs font-bold border transition ${
                  lang === l.code
                    ? "bg-emerald-600 text-white border-emerald-600 shadow-sm"
                    : "bg-slate-100 text-slate-700 border-slate-200 hover:bg-slate-200"
                }`}
              >
                {l.label}
              </button>
            ))}
          </div>

          {/* Microphone Control */}
          <div className="flex flex-col items-center text-center gap-3 py-2">
            {micSupported ? (
              <button
                type="button"
                onClick={listening ? stopListening : startListening}
                className={`w-24 h-24 rounded-full flex flex-col items-center justify-center shadow-lg transition transform active:scale-95 ${
                  listening
                    ? "bg-rose-600 hover:bg-rose-700 text-white ring-4 ring-rose-200 animate-pulse"
                    : "bg-emerald-600 hover:bg-emerald-700 text-white ring-4 ring-emerald-100"
                }`}
              >
                {listening ? <MicOff className="w-9 h-9" /> : <Mic className="w-9 h-9" />}
              </button>
            ) : (
              <div className="text-xs text-amber-800 bg-amber-50 border border-amber-200 rounded-xl px-3 py-2">
                {t("voiceUnsupported")}
              </div>
            )}

            <p className="text-sm font-bold text-slate-800">
              {loading ? t("voiceSearching") : listening ? t("voiceListening") : t("voiceStart")}
            </p>

            {/* Sample Phrases */}
            <div className="w-full text-left space-y-1.5">
              <p className="text-[11px] font-semibold text-slate-500 uppercase">{t("voiceExamplesLabel")}</p>
              <div className="flex flex-wrap gap-1.5">
                {[t("voiceEx1"), t("voiceEx2")].map((ex) => (
                  <button
                    key={ex}
                    type="button"
                    onClick={() => {
                      setTranscript(ex);
                      setPendingOriginId(null);
                      setPendingDestId(null);
                      executeVoiceSearch(ex);
                    }}
                    className="text-xs bg-slate-100 hover:bg-sky-50 hover:text-sky-700 text-slate-700 px-3 py-1.5 rounded-full border border-slate-200 text-left transition"
                  >
                    “{ex}”
                  </button>
                ))}
              </div>
            </div>
          </div>

          {/* Text Fallback Search */}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              setPendingOriginId(null);
              setPendingDestId(null);
              executeVoiceSearch(transcript);
            }}
            className="flex gap-2"
          >
            <input
              type="text"
              value={transcript}
              onChange={(e) => setTranscript(e.target.value)}
              placeholder={t("voicePlaceholder")}
              className="flex-1 border border-slate-300 rounded-xl px-3.5 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-emerald-500"
            />
            <button
              type="submit"
              disabled={loading || !transcript.trim()}
              className="px-4 py-2.5 rounded-xl bg-sky-600 hover:bg-sky-700 disabled:opacity-50 text-white font-semibold text-sm flex items-center gap-1.5 shrink-0"
            >
              <Search className="w-4 h-4" />
              {t("voiceSearchBtn")}
            </button>
          </form>

          {errorMsg && (
            <div className="text-xs text-rose-700 bg-rose-50 border border-rose-200 rounded-xl p-3">{errorMsg}</div>
          )}

          {/* Assistant Spoken + Text Response */}
          {responseText && (
            <div className="bg-emerald-50 border border-emerald-200 rounded-2xl p-4 space-y-2.5">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-bold uppercase tracking-wide text-emerald-800">PRAVAAH 360</span>
                <button
                  type="button"
                  onClick={() => (speaking ? stopSpeaking() : speakText(responseText))}
                  className="text-xs font-semibold px-2.5 py-1 rounded-lg bg-white border border-emerald-300 text-emerald-800 flex items-center gap-1 hover:bg-emerald-100"
                >
                  {speaking ? <VolumeX className="w-3.5 h-3.5" /> : <Volume2 className="w-3.5 h-3.5" />}
                  {speaking ? t("voiceStopSpeech") : t("voiceSpeakReply")}
                </button>
              </div>
              <p className="text-sm text-slate-900 font-medium leading-relaxed">{responseText}</p>
            </div>
          )}

          {/* Manual Origin Clarification / GPS Denied Fallback */}
          {(needOriginSelect || gpsDenied) && (
            <div className="bg-amber-50 border border-amber-200 rounded-2xl p-4 space-y-2">
              <label className="text-xs font-bold text-amber-900 block">{t("voiceManualOrigin")}</label>
              <div className="flex flex-wrap gap-2">
                <select
                  defaultValue=""
                  onChange={(e) => {
                    if (!e.target.value) return;
                    const oid = Number(e.target.value);
                    executeVoiceSearch(transcript || "manual", { origin_id: oid, dest_id: pendingDestId });
                  }}
                  className="flex-1 border border-amber-300 bg-white rounded-xl px-3 py-2 text-sm"
                >
                  <option value="">-- {t("sourceLabel")} --</option>
                  {locations.map((l) => (
                    <option key={l.location_id} value={l.location_id}>
                      {lang === "te" ? l.name_te : l.name_en}
                    </option>
                  ))}
                </select>
                {!gpsDenied && (
                  <button
                    type="button"
                    onClick={() => {
                      if (!navigator.geolocation) return;
                      navigator.geolocation.getCurrentPosition(
                        (pos) => {
                          const coords = { lat: pos.coords.latitude, lng: pos.coords.longitude };
                          onGpsResolved?.(coords);
                          executeVoiceSearch(transcript || "current location", {
                            dest_id: pendingDestId,
                            lat: coords.lat,
                            lng: coords.lng,
                            gps_granted: true,
                          });
                        },
                        () => setGpsDenied(true)
                      );
                    }}
                    className="px-3 py-2 rounded-xl bg-sky-600 text-white text-xs font-semibold flex items-center gap-1"
                  >
                    <Navigation className="w-3.5 h-3.5" /> {t("gpsBtn")}
                  </button>
                )}
              </div>
            </div>
          )}

          {/* Manual Destination Clarification */}
          {needDestSelect && (
            <div className="bg-sky-50 border border-sky-200 rounded-2xl p-4 space-y-2">
              <label className="text-xs font-bold text-sky-900 block">{t("voiceManualDest")}</label>
              <select
                defaultValue=""
                onChange={(e) => {
                  if (!e.target.value) return;
                  const did = Number(e.target.value);
                  executeVoiceSearch(transcript || "manual", { origin_id: pendingOriginId, dest_id: did });
                }}
                className="w-full border border-sky-300 bg-white rounded-xl px-3 py-2 text-sm"
              >
                <option value="">-- {t("destLabel")} --</option>
                {locations.map((l) => (
                  <option key={l.location_id} value={l.location_id}>
                    {lang === "te" ? l.name_te : l.name_en}
                  </option>
                ))}
              </select>
            </div>
          )}

          {/* Live Bus Results inside Voice Assistant */}
          {discovery?.available_buses?.length > 0 && (
            <div className="space-y-2.5">
              <h4 className="text-xs font-bold uppercase text-slate-500">
                {t("busesHeading")} ({discovery.available_buses.length})
              </h4>
              {discovery.available_buses.map((b) => (
                <div
                  key={`${b.bus_id}-${b.route_id}`}
                  className="border border-slate-200 rounded-2xl p-3.5 space-y-2 bg-slate-50/70"
                >
                  <div className="flex justify-between items-center gap-2">
                    <span className="font-bold text-sm text-slate-900 flex items-center gap-1.5">
                      <Bus className="w-4 h-4 text-emerald-600" />
                      {b.fleet_code} ({b.registration_no})
                    </span>
                    <span className="px-2.5 py-0.5 rounded-full text-xs font-bold bg-emerald-100 text-emerald-800">
                      {b.eta_minutes != null ? `${t("eta")} ${b.eta_minutes} ${t("minUnit")}` : "GPS Pending"}
                    </span>
                  </div>
                  <p className="text-xs font-semibold text-slate-700">
                    {b.route_code} • {b.route_name} ({b.connection_type})
                  </p>
                  <div className="grid grid-cols-2 gap-1.5 text-xs text-slate-600">
                    <span>
                      <strong>{t("boarding")}:</strong> {b.boarding_station}
                    </span>
                    <span>
                      <strong>{t("destLbl")}:</strong> {b.destination}
                    </span>
                    <span>
                      <strong>{t("distance")}:</strong>{" "}
                      {b.distance_to_boarding_km != null ? `${b.distance_to_boarding_km} ${t("kmUnit")}` : "N/A"}
                    </span>
                    <span>
                      <strong>{t("duration")}:</strong> ~{b.expected_journey_min} {t("minUnit")}
                    </span>
                    <span>
                      <strong>{t("seats")}:</strong> {b.available_seats}/{b.seating_capacity}
                    </span>
                    <span>{(b.occupancy_status || "PARTIALLY_EMPTY").replace("_", " ")}</span>
                  </div>
                  {b.intermediate_stops?.length > 0 && (
                    <p className="text-[11px] text-slate-500 flex items-start gap-1">
                      <MapPin className="w-3.5 h-3.5 text-amber-600 shrink-0 mt-0.5" />
                      <span>
                        <strong>{t("voiceStopsLabel")}:</strong>{" "}
                        {b.intermediate_stops.map((s) => s.name).join(" → ")}
                      </span>
                    </p>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
