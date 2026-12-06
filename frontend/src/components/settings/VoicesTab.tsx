"use client";

import React, { useState, useEffect, useCallback, useRef } from "react";
import {
  Globe2,
  Volume2,
  CheckCircle2,
  AlertCircle,
  Loader2,
  RefreshCw,
  Sparkles,
} from "lucide-react";
import { VoicePersona, VoiceTestStatus } from "./types";
import { authFetch } from "@/lib/apiClient";

interface VoicesTabProps {
  formSettings: Record<string, string>;
  originalSettings: Record<string, string>;
  onFieldChange: (key: string, value: string) => void;
}

type LanguageCode = "en" | "hi" | "ar";

interface LanguageConfig {
  code: LanguageCode;
  badgeLabel: string;
  badgeClass: string;
  iconColor: string;
  title: string;
  selectLabel: string;
  description: string;
  footerNote?: string;
}

interface ReconciledVoiceInfo {
  previous: string;
  reconciledTo: string;
}

const LANGUAGE_CONFIGS: LanguageConfig[] = [
  {
    code: "en",
    badgeLabel: "EN",
    badgeClass: "bg-indigo-500/20 text-indigo-300 border-indigo-500/30",
    iconColor: "text-indigo-400",
    title: "English Persona",
    selectLabel: "Select English Persona",
    description: "Primary vocal persona for English dialogue, briefings, and general interactions.",
  },
  {
    code: "hi",
    badgeLabel: "HI",
    badgeClass: "bg-emerald-500/20 text-emerald-300 border-emerald-500/30",
    iconColor: "text-emerald-400",
    title: "Hindi & Hinglish Persona",
    selectLabel: "Select Hindi & Hinglish Persona",
    description: "Specialized vocal persona tuned for Hindi phonetics and conversational Hinglish transitions.",
  },
  {
    code: "ar",
    badgeLabel: "AR",
    badgeClass: "bg-amber-500/20 text-amber-300 border-amber-500/30",
    iconColor: "text-amber-400",
    title: "Arabic Persona",
    selectLabel: "Select Arabic Persona",
    description: "Authentic vocal persona maintaining Modern Standard Arabic prosody and regional cadence.",
    footerNote: "When Arabic script is detected, synthesis routes dynamically to this persona.",
  },
];

export const VoicesTab: React.FC<VoicesTabProps> = ({
  formSettings,
  originalSettings,
  onFieldChange,
}) => {
  const currentProvider = (formSettings["TTS_PROVIDER"] || "gemini").toLowerCase();

  const [voices, setVoices] = useState<VoicePersona[]>([]);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [fetchError, setFetchError] = useState<string | null>(null);

  const [testStatus, setTestStatus] = useState<Record<LanguageCode, VoiceTestStatus>>({
    en: { status: "idle" },
    hi: { status: "idle" },
    ar: { status: "idle" },
  });

  const [reconciledVoices, setReconciledVoices] = useState<
    Record<LanguageCode, ReconciledVoiceInfo | null>
  >({
    en: null,
    hi: null,
    ar: null,
  });

  const [playingLang, setPlayingLang] = useState<LanguageCode | null>(null);
  const activeAudioRef = useRef<HTMLAudioElement | null>(null);

  // Clean up audio on unmount
  useEffect(() => {
    return () => {
      if (activeAudioRef.current) {
        activeAudioRef.current.pause();
        activeAudioRef.current = null;
      }
    };
  }, []);

  const getLanguageKey = useCallback(
    (lang: LanguageCode, _provider?: string): string => {
      switch (lang) {
        case "en":
          return "TTS_VOICE";
        case "hi":
          return "TTS_VOICE_HI";
        case "ar":
          return "TTS_VOICE_AR";
      }
    },
    []
  );

  const getActiveTtsModel = useCallback(
    (provider: string): string => {
      const p = provider.toLowerCase();
      if (p === "gemini") {
        return formSettings["GEMINI_TTS_MODEL"] || "gemini-3.8-flash-lite-tts";
      }
      if (p === "openrouter") {
        if (formSettings["OPENROUTER_TTS_MODEL"]) {
          return formSettings["OPENROUTER_TTS_MODEL"];
        }
        const fallback = formSettings["TTS_MODEL"];
        if (fallback && !fallback.toLowerCase().includes("gemini")) {
          return fallback;
        }
        return "elevenlabs/eleven-v4-turbo";
      }
      if (p === "openai") {
        if (formSettings["OPENAI_TTS_MODEL"]) {
          return formSettings["OPENAI_TTS_MODEL"];
        }
        const fallback = formSettings["TTS_MODEL"];
        if (
          fallback &&
          !fallback.toLowerCase().includes("gemini") &&
          !fallback.toLowerCase().includes("eleven")
        ) {
          return fallback;
        }
        return "tts-1";
      }
      return formSettings["TTS_MODEL"] || "tts-1";
    },
    [formSettings]
  );

  const activeTtsModel = getActiveTtsModel(currentProvider);

  const fetchVoices = useCallback(
    async (provider: string, model: string) => {
      setIsLoading(true);
      setFetchError(null);
      // Reset live test status upon provider or model switch
      setTestStatus({
        en: { status: "idle" },
        hi: { status: "idle" },
        ar: { status: "idle" },
      });

      // Stop any ongoing audio preview
      if (activeAudioRef.current) {
        activeAudioRef.current.pause();
        activeAudioRef.current = null;
        setPlayingLang(null);
      }

      try {
        const query = model ? `?model=${encodeURIComponent(model)}` : "";
        const res = await fetch(`/api/providers/${provider}/voices${query}`);
        if (!res.ok) {
          throw new Error(`Failed to fetch voices (${res.status} ${res.statusText})`);
        }
        const data = await res.json();
        const voiceList: VoicePersona[] = Array.isArray(data)
          ? data
          : Array.isArray(data.voices)
          ? data.voices
          : [];

        setVoices(voiceList);

        // Reconcile and validate persisted voice IDs against discovered voices for this model
        if (voiceList.length > 0) {
          const languages: LanguageCode[] = ["en", "hi", "ar"];
          const newReconciled: Record<LanguageCode, ReconciledVoiceInfo | null> = {
            en: null,
            hi: null,
            ar: null,
          };

          languages.forEach((lang) => {
            const key = getLanguageKey(lang, provider);
            const currentVal =
              formSettings[key] ||
              (lang === "en"
                ? formSettings["GEMINI_TTS_VOICE_EN"] || formSettings["TTS_VOICE_EN"]
                : lang === "hi"
                ? formSettings["GEMINI_TTS_VOICE_HI"] || formSettings["TTS_HINGLISH_VOICE"]
                : formSettings["GEMINI_TTS_VOICE_AR"]);
            const isValid =
              currentVal &&
              voiceList.some((v) => v.id.toLowerCase() === currentVal.toLowerCase());

            if (!isValid) {
              let fallbackId = voiceList[0].id;
              if (provider === "gemini") {
                if (lang === "en" && voiceList.some((v) => v.id.toLowerCase() === "kore")) {
                  fallbackId = "Kore";
                } else if (lang === "hi" && voiceList.some((v) => v.id.toLowerCase() === "puck")) {
                  fallbackId = "Puck";
                } else if (lang === "ar" && voiceList.some((v) => v.id.toLowerCase() === "leda")) {
                  fallbackId = "Leda";
                }
              } else if (provider === "openai") {
                if (lang === "en" && voiceList.some((v) => v.id.toLowerCase() === "alloy")) {
                  fallbackId = "alloy";
                } else if (lang === "hi" && voiceList.some((v) => v.id.toLowerCase() === "nova")) {
                  fallbackId = "nova";
                } else if (lang === "ar" && voiceList.some((v) => v.id.toLowerCase() === "echo")) {
                  fallbackId = "echo";
                }
              }

              // Flag as incompatible and visually notify if an explicit previous value existed
              if (currentVal && currentVal.toLowerCase() !== fallbackId.toLowerCase()) {
                newReconciled[lang] = {
                  previous: currentVal,
                  reconciledTo: fallbackId,
                };
              }

              onFieldChange(key, fallbackId);
            }
          });

          setReconciledVoices(newReconciled);
        }
      } catch (err: any) {
        console.error("Voices fetch error:", err);
        setFetchError(err.message || "Failed to load voices from server.");
        setVoices([]);
      } finally {
        setIsLoading(false);
      }
    },
    [formSettings, getLanguageKey, onFieldChange]
  );

  useEffect(() => {
    fetchVoices(currentProvider, activeTtsModel);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [currentProvider, activeTtsModel]);

  const handleVoiceChange = (lang: LanguageCode, key: string, newVoiceId: string) => {
    // Clear reconciliation banner when user explicitly selects a voice
    setReconciledVoices((prev) => ({
      ...prev,
      [lang]: null,
    }));
    onFieldChange(key, newVoiceId);
    if (currentProvider === "gemini") {
      if (lang === "en") {
        onFieldChange("GEMINI_TTS_VOICE_EN", newVoiceId);
        onFieldChange("GEMINI_TTS_DEFAULT_VOICE", newVoiceId);
      } else if (lang === "hi") {
        onFieldChange("GEMINI_TTS_VOICE_HI", newVoiceId);
      } else if (lang === "ar") {
        onFieldChange("GEMINI_TTS_VOICE_AR", newVoiceId);
      }
    }
  };

  const handleTestVoice = async (lang: LanguageCode) => {
    const key = getLanguageKey(lang, currentProvider);
    const selectedVoiceId = formSettings[key] || voices[0]?.id;

    if (!selectedVoiceId) return;

    // Pause any prior audio playback
    if (activeAudioRef.current) {
      activeAudioRef.current.pause();
      activeAudioRef.current = null;
      setPlayingLang(null);
    }

    setTestStatus((prev) => ({
      ...prev,
      [lang]: { status: "testing" },
    }));

    try {
      const res = await authFetch("/api/providers/test", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          provider: currentProvider,
          capability: "tts",
          voice_id: selectedVoiceId,
          model: activeTtsModel,
        }),
      });

      const data = await res.json();
      if (res.ok && data.success) {
        const previewUrl = data.audio_preview || data.audioPreviewUrl;

        setTestStatus((prev) => ({
          ...prev,
          [lang]: {
            status: "success",
            latencyMs: data.latency_ms,
            message: data.message || "Voice connection verified",
            audio_preview: previewUrl,
          },
        }));

        // Audible Voice Testing Preview: Play audio if preview URL is present
        if (previewUrl && typeof window !== "undefined") {
          try {
            const audio = new Audio(previewUrl);
            activeAudioRef.current = audio;
            setPlayingLang(lang);

            audio.onended = () => {
              setPlayingLang((curr) => (curr === lang ? null : curr));
              if (activeAudioRef.current === audio) {
                activeAudioRef.current = null;
              }
            };
            audio.onerror = (e) => {
              console.warn("Audio preview playback failed:", e);
              setPlayingLang((curr) => (curr === lang ? null : curr));
              if (activeAudioRef.current === audio) {
                activeAudioRef.current = null;
              }
            };

            await audio.play();
          } catch (playbackErr) {
            console.warn("Autoplay audio preview blocked or failed:", playbackErr);
            setPlayingLang(null);
          }
        }
      } else {
        setTestStatus((prev) => ({
          ...prev,
          [lang]: {
            status: "error",
            latencyMs: data.latency_ms,
            message: data.message || "Voice test failed",
          },
        }));
      }
    } catch (err: any) {
      setTestStatus((prev) => ({
        ...prev,
        [lang]: {
          status: "error",
          message: err.message || "Network error while testing voice persona",
        },
      }));
    }
  };

  const getProviderDisplayName = (id: string): string => {
    switch (id.toLowerCase()) {
      case "gemini":
        return "Google Gemini";
      case "openai":
        return "OpenAI";
      case "openrouter":
        return "OpenRouter / ElevenLabs";
      case "cheaperinference":
        return "CheaperInference";
      default:
        return id.toUpperCase();
    }
  };

  return (
    <div className="space-y-6">
      {/* Tab Banner */}
      <div className="bg-[#111625]/90 border border-slate-800/80 rounded-xl p-5 shadow-lg">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="p-2.5 rounded-lg bg-indigo-500/10 border border-indigo-500/20 text-indigo-400">
              <Globe2 className="w-5 h-5" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h2 className="text-base font-semibold text-white">
                  Multilingual Voice & Persona Mapping
                </h2>
                <span className="text-[11px] font-medium px-2 py-0.5 rounded-full bg-indigo-500/20 text-indigo-300 border border-indigo-500/30">
                  {getProviderDisplayName(currentProvider)}
                </span>
                <span className="text-[10px] font-mono px-2 py-0.5 rounded-full bg-slate-800 text-slate-300 border border-slate-700/60">
                  {activeTtsModel}
                </span>
              </div>
              <p className="text-xs text-slate-400 mt-0.5">
                Configure auto-discovered voice personas for English, Hindi/Hinglish, and Arabic speech synthesis.
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={() => fetchVoices(currentProvider, activeTtsModel)}
            disabled={isLoading}
            className="self-start sm:self-auto flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium text-slate-300 bg-slate-900 border border-slate-700/80 hover:bg-slate-800 hover:text-white transition-colors disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? "animate-spin text-indigo-400" : ""}`} />
            <span>Refresh Personas</span>
          </button>
        </div>

        {fetchError && (
          <div className="mt-3 flex items-center gap-2 text-xs text-amber-300 bg-amber-500/10 border border-amber-500/20 px-3 py-2 rounded-lg">
            <AlertCircle className="w-4 h-4 flex-shrink-0" />
            <span>{fetchError}</span>
          </div>
        )}
      </div>

      {/* Language Mapping Grid */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
        {isLoading ? (
          // Loading Skeleton
          <>
            {[1, 2, 3].map((i) => (
              <div
                key={i}
                className="bg-[#111625]/90 border border-slate-800/80 rounded-xl p-5 shadow-lg space-y-4 animate-pulse"
              >
                <div className="flex items-center justify-between pb-3 border-b border-slate-800/60">
                  <div className="flex items-center gap-2">
                    <div className="w-7 h-5 bg-slate-800 rounded" />
                    <div className="w-28 h-4 bg-slate-800 rounded" />
                  </div>
                  <div className="w-4 h-4 bg-slate-800 rounded" />
                </div>
                <div className="space-y-3">
                  <div className="w-36 h-3 bg-slate-800 rounded" />
                  <div className="w-full h-9 bg-slate-800/80 rounded-lg" />
                  <div className="w-full h-12 bg-slate-800/40 rounded-lg" />
                </div>
              </div>
            ))}
          </>
        ) : (
          LANGUAGE_CONFIGS.map((config) => {
            const key = getLanguageKey(config.code, currentProvider);
            const selectedVal =
              formSettings[key] ||
              (config.code === "en"
                ? formSettings["GEMINI_TTS_VOICE_EN"] || formSettings["TTS_VOICE_EN"]
                : config.code === "hi"
                ? formSettings["GEMINI_TTS_VOICE_HI"] || formSettings["TTS_HINGLISH_VOICE"]
                : formSettings["GEMINI_TTS_VOICE_AR"]) ||
              voices[0]?.id ||
              "";
            const currentTest = testStatus[config.code];
            const reconciliation = reconciledVoices[config.code];
            const isPlayingThis = playingLang === config.code;

            return (
              <div
                key={config.code}
                className="bg-[#111625]/90 border border-slate-800/80 rounded-xl p-5 shadow-lg flex flex-col justify-between space-y-4 hover:border-slate-700/80 transition-colors"
              >
                <div className="space-y-4">
                  {/* Card Header */}
                  <div className="flex items-center justify-between pb-3 border-b border-slate-800/60">
                    <div className="flex items-center gap-2">
                      <span
                        className={`text-xs font-bold px-2 py-0.5 rounded border font-mono ${config.badgeClass}`}
                      >
                        {config.badgeLabel}
                      </span>
                      <h3 className="text-sm font-semibold text-white">{config.title}</h3>
                    </div>
                    <Volume2 className={`w-4 h-4 ${config.iconColor}`} />
                  </div>

                  {/* Dropdown Field & Test Button */}
                  <div className="space-y-2">
                    <label className="block text-xs font-medium text-slate-300">
                      {config.selectLabel}
                    </label>

                    <div className="flex items-center gap-2">
                      <div className="relative flex-1">
                        <select
                          value={selectedVal}
                          onChange={(e) => handleVoiceChange(config.code, key, e.target.value)}
                          disabled={voices.length === 0}
                          className="w-full bg-slate-900 border border-slate-700/80 rounded-lg px-3 py-2 text-xs text-white focus:outline-none focus:ring-1 focus:ring-indigo-500 disabled:opacity-50"
                        >
                          {voices.length === 0 ? (
                            <option value="">No personas available</option>
                          ) : (
                            voices.map((voice) => (
                              <option key={voice.id} value={voice.id}>
                                {voice.name || voice.id}
                              </option>
                            ))
                          )}
                        </select>
                      </div>

                      <button
                        type="button"
                        onClick={() => handleTestVoice(config.code)}
                        disabled={
                          currentTest.status === "testing" ||
                          voices.length === 0 ||
                          !selectedVal
                        }
                        title={isPlayingThis ? "Playing preview..." : "Test Voice"}
                        aria-label="Test Voice"
                        className={`p-2 rounded-lg border transition-all flex items-center justify-center disabled:opacity-40 disabled:cursor-not-allowed flex-shrink-0 ${
                          isPlayingThis
                            ? "bg-indigo-500/20 text-indigo-300 border-indigo-500/50 ring-2 ring-indigo-500/30"
                            : "bg-indigo-500/10 hover:bg-indigo-500/20 text-indigo-400 border-indigo-500/20 hover:border-indigo-500/40"
                        }`}
                      >
                        {currentTest.status === "testing" ? (
                          <Loader2 className="w-4 h-4 animate-spin text-indigo-400" />
                        ) : isPlayingThis ? (
                          <Volume2 className="w-4 h-4 text-indigo-400 animate-pulse" />
                        ) : (
                          <Sparkles className="w-4 h-4" />
                        )}
                      </button>
                    </div>

                    {/* Auto-reconcile Notification Badge */}
                    {reconciliation && (
                      <div className="flex items-start gap-2 p-2.5 rounded-lg bg-amber-500/10 border border-amber-500/30 text-amber-300 text-[11px] animate-fadeIn">
                        <AlertCircle className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
                        <div className="flex-1 leading-snug">
                          <span className="font-semibold text-amber-200">
                            Incompatible with {activeTtsModel} —{" "}
                          </span>
                          <span>
                            Persisted voice &ldquo;{reconciliation.previous}&rdquo; is not supported. Auto-reconciled to{" "}
                            <span className="font-semibold text-amber-100 underline decoration-amber-400/50">
                              {reconciliation.reconciledTo}
                            </span>.
                          </span>
                        </div>
                      </div>
                    )}

                    {/* Test Feedback Status */}
                    {currentTest.status === "success" && (
                      <div className="flex items-center justify-between gap-1.5 text-[11px] text-emerald-400 bg-emerald-500/10 border border-emerald-500/20 px-2.5 py-1.5 rounded-lg transition-all animate-fadeIn">
                        <div className="flex items-center gap-1.5 min-w-0">
                          <CheckCircle2 className="w-3.5 h-3.5 flex-shrink-0 text-emerald-400" />
                          <span className="truncate">
                            Voice verified successfully
                            {currentTest.latencyMs ? ` (${currentTest.latencyMs}ms)` : ""}
                          </span>
                        </div>
                        {isPlayingThis && (
                          <div className="flex items-center gap-1 text-[10px] text-indigo-300 font-medium bg-indigo-500/20 px-1.5 py-0.5 rounded border border-indigo-500/30 shrink-0">
                            <Volume2 className="w-3 h-3 text-indigo-400 animate-pulse" />
                            <span>Playing</span>
                          </div>
                        )}
                      </div>
                    )}

                    {currentTest.status === "error" && (
                      <div
                        className="flex items-center gap-1.5 text-[11px] text-rose-400 bg-rose-500/10 border border-rose-500/20 px-2.5 py-1.5 rounded-lg transition-all animate-fadeIn"
                        title={currentTest.message}
                      >
                        <AlertCircle className="w-3.5 h-3.5 flex-shrink-0 text-rose-400" />
                        <span className="truncate">
                          {currentTest.message || "Voice validation failed"}
                        </span>
                      </div>
                    )}
                  </div>

                  <p className="text-xs text-slate-400 leading-relaxed">
                    {config.description}
                  </p>
                </div>

                {config.footerNote && (
                  <p className="text-[11px] text-slate-400 leading-relaxed bg-slate-900/60 p-2.5 rounded-lg border border-slate-800">
                    {config.footerNote}
                  </p>
                )}
              </div>
            );
          })
        )}
      </div>
    </div>
  );
};
