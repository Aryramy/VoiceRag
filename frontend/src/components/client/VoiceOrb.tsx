"use client";

import React, { useEffect, useRef, useState } from "react";
import type { VoiceOrbVisualState, VoiceUiPhase } from "@/lib/voiceOrbState";

interface VoiceOrbProps {
  orbState: VoiceOrbVisualState;
  uiPhase: VoiceUiPhase;
  micTrack?: MediaStreamTrack | null;
  agentAudioTrack?: MediaStreamTrack | null;
  sharedAudioContextRef?: React.MutableRefObject<AudioContext | null>;
  ariaLabel: string;
  hoverHint?: string;
  disabled?: boolean;
  onClick?: () => void;
}

interface OrbVisualTarget {
  r: number;
  g: number;
  b: number;
  r2: number;
  g2: number;
  b2: number;
  speed: number;
  amp: number;
  ringAlpha: number;
  orbitAlpha: number;
}

const STATE_TARGETS: Record<VoiceOrbVisualState, OrbVisualTarget> = {
  idle: {
    r: 37,
    g: 99,
    b: 235,
    r2: 99,
    g2: 102,
    b2: 241,
    speed: 0.9,
    amp: 0.14,
    ringAlpha: 0.08,
    orbitAlpha: 0.0,
  },
  listening: {
    r: 6,
    g: 182,
    b: 212,
    r2: 37,
    g2: 99,
    b2: 235,
    speed: 2.1,
    amp: 0.56,
    ringAlpha: 0.85,
    orbitAlpha: 0.12,
  },
  analyzing: {
    r: 124,
    g: 58,
    b: 237,
    r2: 245,
    g2: 158,
    b2: 11,
    speed: 2.5,
    amp: 0.3,
    ringAlpha: 0.25,
    orbitAlpha: 1.0,
  },
  speaking: {
    r: 29,
    g: 78,
    b: 216,
    r2: 56,
    g2: 189,
    b2: 248,
    speed: 1.9,
    amp: 0.68,
    ringAlpha: 0.72,
    orbitAlpha: 0.2,
  },
};

const PARTICLES = Array.from({ length: 18 }, (_, i) => ({
  angle: (i / 18) * Math.PI * 2,
  radiusOffset: (i % 3) * 11,
  speed: 0.4 + (i % 4) * 0.24,
  size: 1.7 + (i % 3) * 0.85,
}));

function lerp(a: number, b: number, t: number): number {
  return a + (b - a) * t;
}

/**
 * Interactive high-DPI HTML5 Canvas Voice Orb with real Web Audio API reactivity,
 * reduced-motion fallback, and strict RAF/AudioContext/ResizeObserver cleanup.
 */
export function VoiceOrb({
  orbState,
  uiPhase,
  micTrack = null,
  agentAudioTrack = null,
  sharedAudioContextRef,
  ariaLabel,
  hoverHint,
  disabled = false,
  onClick,
}: VoiceOrbProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const orbStateRef = useRef<VoiceOrbVisualState>(orbState);
  const uiPhaseRef = useRef<VoiceUiPhase>(uiPhase);
  orbStateRef.current = orbState;
  uiPhaseRef.current = uiPhase;

  const [reducedMotion, setReducedMotion] = useState<boolean>(false);
  const reducedMotionRef = useRef<boolean>(false);

  // Isolated Web Audio analyser refs (zero React re-renders per audio frame)
  const ownedAudioCtxRef = useRef<AudioContext | null>(null);
  const micAnalyserRef = useRef<{
    analyser: AnalyserNode;
    source: MediaStreamAudioSourceNode;
    bins: Uint8Array<ArrayBuffer>;
  } | null>(null);
  const agentAnalyserRef = useRef<{
    analyser: AnalyserNode;
    source: MediaStreamAudioSourceNode;
    bins: Uint8Array<ArrayBuffer>;
  } | null>(null);

  // Track reduced-motion media preference
  useEffect(() => {
    if (typeof window === "undefined" || !window.matchMedia) return;
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    const sync = () => {
      reducedMotionRef.current = mq.matches;
      setReducedMotion(mq.matches);
    };
    sync();
    mq.addEventListener("change", sync);
    return () => mq.removeEventListener("change", sync);
  }, []);

  // Helper to obtain/create an AudioContext without touching destination playback
  const getOrCreateAudioContext = (): AudioContext | null => {
    if (typeof window === "undefined") return null;
    const Ctor =
      window.AudioContext ||
      (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!Ctor) return null;

    const existing = sharedAudioContextRef?.current || ownedAudioCtxRef.current;
    if (existing && existing.state !== "closed") {
      if (existing.state === "suspended") {
        existing.resume().catch(() => {});
      }
      return existing;
    }

    const created = new Ctor();
    if (sharedAudioContextRef) {
      sharedAudioContextRef.current = created;
    } else {
      ownedAudioCtxRef.current = created;
    }
    return created;
  };

  // Bind mic MediaStreamTrack to AnalyserNode ONLY (never connect to destination)
  useEffect(() => {
    const cleanupMic = () => {
      if (micAnalyserRef.current) {
        try {
          micAnalyserRef.current.source.disconnect();
          micAnalyserRef.current.analyser.disconnect();
        } catch {
          // Ignore disconnect noise
        }
        micAnalyserRef.current = null;
      }
    };

    if (!micTrack) {
      cleanupMic();
      return;
    }

    const ctx = getOrCreateAudioContext();
    if (!ctx) return;

    try {
      const stream = new MediaStream([micTrack]);
      const source = ctx.createMediaStreamSource(stream);
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 128;
      analyser.smoothingTimeConstant = 0.72;
      source.connect(analyser);
      const bins = new Uint8Array(new ArrayBuffer(analyser.frequencyBinCount));
      micAnalyserRef.current = { analyser, source, bins };
    } catch {
      cleanupMic();
    }

    return cleanupMic;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [micTrack]);

  // Bind remote agent MediaStreamTrack to AnalyserNode ONLY (never connect to destination)
  useEffect(() => {
    const cleanupAgent = () => {
      if (agentAnalyserRef.current) {
        try {
          agentAnalyserRef.current.source.disconnect();
          agentAnalyserRef.current.analyser.disconnect();
        } catch {
          // Ignore disconnect noise
        }
        agentAnalyserRef.current = null;
      }
    };

    if (!agentAudioTrack) {
      cleanupAgent();
      return;
    }

    const ctx = getOrCreateAudioContext();
    if (!ctx) return;

    try {
      const stream = new MediaStream([agentAudioTrack]);
      const source = ctx.createMediaStreamSource(stream);
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 128;
      analyser.smoothingTimeConstant = 0.68;
      source.connect(analyser);
      const bins = new Uint8Array(new ArrayBuffer(analyser.frequencyBinCount));
      agentAnalyserRef.current = { analyser, source, bins };
    } catch {
      cleanupAgent();
    }

    return cleanupAgent;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [agentAudioTrack]);

  // Close owned AudioContext strictly on unmount
  useEffect(() => {
    return () => {
      if (ownedAudioCtxRef.current && ownedAudioCtxRef.current.state !== "closed") {
        ownedAudioCtxRef.current.close().catch(() => {});
        ownedAudioCtxRef.current = null;
      }
    };
  }, []);

  // Main high-DPI Canvas render loop + ResizeObserver + visibility throttling
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    let rafId = 0;
    let isDisposed = false;
    let width = 280;
    let height = 280;
    let timeAcc = 0;
    let smoothedEnergy = 0.12;
    let lastTimestamp = performance.now();

    const cur: OrbVisualTarget = { ...STATE_TARGETS[orbStateRef.current] };

    const syncCanvasSize = () => {
      const rect = canvas.getBoundingClientRect();
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      width = rect.width > 0 ? rect.width : 280;
      height = rect.height > 0 ? rect.height : 280;
      canvas.width = Math.round(width * dpr);
      canvas.height = Math.round(height * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };

    syncCanvasSize();

    const ro =
      typeof ResizeObserver !== "undefined"
        ? new ResizeObserver(() => {
            syncCanvasSize();
            if (reducedMotionRef.current) {
              drawFrame(performance.now(), true);
            }
          })
        : null;
    ro?.observe(canvas);

    const sampleAnalyserEnergy = (
      holder: { analyser: AnalyserNode; bins: Uint8Array<ArrayBuffer> } | null
    ): number | null => {
      if (!holder) return null;
      holder.analyser.getByteFrequencyData(holder.bins);
      let sum = 0;
      for (let i = 0; i < holder.bins.length; i++) {
        sum += holder.bins[i];
      }
      if (holder.bins.length === 0) return null;
      const avg = sum / holder.bins.length;
      return Math.min(1, avg / 72);
    };

    const computeTargetEnergy = (state: VoiceOrbVisualState, t: number): number => {
      if (state === "listening") {
        const real = sampleAnalyserEnergy(micAnalyserRef.current);
        if (real !== null && real > 0.015) {
          return Math.max(0.18, real);
        }
        return 0.22 + 0.14 * Math.sin(t * 3.8);
      }
      if (state === "speaking") {
        const real = sampleAnalyserEnergy(agentAnalyserRef.current);
        if (real !== null && real > 0.015) {
          return Math.max(0.24, real);
        }
        return 0.36 + 0.28 * Math.abs(Math.sin(t * 4.2)) * (0.65 + 0.35 * Math.sin(t * 8.4));
      }
      if (state === "analyzing") {
        return 0.28 + 0.14 * Math.sin(t * 5.2);
      }
      return 0.1 + 0.07 * Math.sin(t * 1.4);
    };

    const drawFrame = (now: number, singleStaticFrame = false) => {
      const dt = Math.min(0.05, Math.max(0.008, (now - lastTimestamp) / 1000));
      lastTimestamp = now;

      const state = orbStateRef.current;
      const phase = uiPhaseRef.current;
      const target = STATE_TARGETS[state] || STATE_TARGETS.idle;
      const ease = singleStaticFrame ? 1 : 1 - Math.exp(-dt * 4.5);

      cur.r = lerp(cur.r, target.r, ease);
      cur.g = lerp(cur.g, target.g, ease);
      cur.b = lerp(cur.b, target.b, ease);
      cur.r2 = lerp(cur.r2, target.r2, ease);
      cur.g2 = lerp(cur.g2, target.g2, ease);
      cur.b2 = lerp(cur.b2, target.b2, ease);
      cur.speed = lerp(cur.speed, target.speed, ease);
      cur.amp = lerp(cur.amp, target.amp, ease);
      cur.ringAlpha = lerp(cur.ringAlpha, target.ringAlpha, ease);
      cur.orbitAlpha = lerp(cur.orbitAlpha, target.orbitAlpha, ease);

      if (!reducedMotionRef.current) {
        timeAcc += dt * cur.speed;
      }

      const rawEnergy = reducedMotionRef.current ? 0.15 : computeTargetEnergy(state, timeAcc);
      smoothedEnergy = lerp(smoothedEnergy, rawEnergy, singleStaticFrame ? 1 : 0.22);

      const cx = width / 2;
      const cy = height / 2;
      const baseR = Math.min(width, height) * 0.29;
      const isDark = document.documentElement.classList.contains("dark");

      ctx.clearRect(0, 0, width, height);

      if (reducedMotionRef.current) {
        // Static accessible state ring when prefers-reduced-motion is enabled
        const ringColor =
          phase === "error"
            ? "rgba(220, 38, 38, 0.75)"
            : `rgba(${Math.round(cur.r)}, ${Math.round(cur.g)}, ${Math.round(cur.b)}, 0.85)`;
        ctx.beginPath();
        ctx.arc(cx, cy, baseR * 1.18, 0, Math.PI * 2);
        ctx.strokeStyle = ringColor;
        ctx.lineWidth = 2.5;
        ctx.stroke();

        const staticGrad = ctx.createRadialGradient(cx - baseR * 0.2, cy - baseR * 0.2, 4, cx, cy, baseR);
        staticGrad.addColorStop(0, "rgba(255, 255, 255, 0.7)");
        staticGrad.addColorStop(0.45, ringColor);
        staticGrad.addColorStop(
          1,
          `rgba(${Math.round(cur.r2)}, ${Math.round(cur.g2)}, ${Math.round(cur.b2)}, 0.9)`
        );
        ctx.beginPath();
        ctx.arc(cx, cy, baseR, 0, Math.PI * 2);
        ctx.fillStyle = staticGrad;
        ctx.fill();
        return;
      }

      // 1. Concentric acoustic ripples (listening / speaking / connecting)
      const rippleAlpha = phase === "connecting" ? 0.45 : cur.ringAlpha;
      if (rippleAlpha > 0.02) {
        for (let i = 0; i < 3; i++) {
          const p = (timeAcc * 0.44 + i / 3) % 1;
          const r = baseR * (1.05 + p * 0.62) + smoothedEnergy * 11;
          const alpha = (1 - p) * 0.34 * rippleAlpha;
          ctx.beginPath();
          ctx.arc(cx, cy, r, 0, Math.PI * 2);
          ctx.strokeStyle = `rgba(${Math.round(cur.r)}, ${Math.round(cur.g)}, ${Math.round(
            cur.b
          )}, ${alpha.toFixed(3)})`;
          ctx.lineWidth = 1.6;
          ctx.stroke();
        }
      }

      // 2. Analyzing orbital rings & converging knowledge particles
      if (cur.orbitAlpha > 0.02) {
        ctx.save();
        ctx.translate(cx, cy);
        ctx.rotate(timeAcc * 0.72);
        ctx.beginPath();
        ctx.setLineDash([14, 10]);
        ctx.arc(0, 0, baseR * 1.28, 0, Math.PI * 2);
        ctx.strokeStyle = `rgba(${Math.round(cur.r)}, ${Math.round(cur.g)}, ${Math.round(
          cur.b
        )}, ${(0.45 * cur.orbitAlpha).toFixed(3)})`;
        ctx.lineWidth = 1.5;
        ctx.stroke();

        ctx.rotate(-timeAcc * 1.32);
        ctx.beginPath();
        ctx.setLineDash([6, 12]);
        ctx.arc(0, 0, baseR * 1.44, 0, Math.PI * 2);
        ctx.strokeStyle = `rgba(${Math.round(cur.r2)}, ${Math.round(cur.g2)}, ${Math.round(
          cur.b2
        )}, ${(0.42 * cur.orbitAlpha).toFixed(3)})`;
        ctx.lineWidth = 1.2;
        ctx.stroke();
        ctx.setLineDash([]);
        ctx.restore();

        PARTICLES.forEach((p, idx) => {
          const a = p.angle + timeAcc * p.speed * (idx % 2 === 0 ? 1 : -1);
          const pr = baseR * 1.2 + p.radiusOffset + Math.sin(timeAcc * 2 + idx) * 6;
          const px = cx + Math.cos(a) * pr;
          const py = cy + Math.sin(a) * pr;
          ctx.beginPath();
          ctx.arc(px, py, p.size, 0, Math.PI * 2);
          ctx.fillStyle =
            idx % 3 === 0
              ? `rgba(${Math.round(cur.r2)}, ${Math.round(cur.g2)}, ${Math.round(cur.b2)}, ${(
                  0.85 * cur.orbitAlpha
                ).toFixed(3)})`
              : `rgba(${Math.round(cur.r)}, ${Math.round(cur.g)}, ${Math.round(cur.b)}, ${(
                  0.75 * cur.orbitAlpha
                ).toFixed(3)})`;
          ctx.fill();
        });
      }

      // 3. Soft outer halo
      const haloGrad = ctx.createRadialGradient(cx, cy, baseR * 0.45, cx, cy, baseR * 1.55);
      haloGrad.addColorStop(
        0,
        `rgba(${Math.round(cur.r)}, ${Math.round(cur.g)}, ${Math.round(cur.b)}, ${
          isDark ? 0.34 : 0.22
        })`
      );
      haloGrad.addColorStop(1, `rgba(${Math.round(cur.r)}, ${Math.round(cur.g)}, ${Math.round(cur.b)}, 0)`);
      ctx.fillStyle = haloGrad;
      ctx.beginPath();
      ctx.arc(cx, cy, baseR * 1.55, 0, Math.PI * 2);
      ctx.fill();

      // 4. Organic layered morphing plasma blobs
      const layers = [
        { scale: 1.04, speedMul: 1.0, phaseOffset: 0, alpha: 0.45, color: [cur.r2, cur.g2, cur.b2] },
        { scale: 0.98, speedMul: -1.2, phaseOffset: 2.1, alpha: 0.65, color: [cur.r, cur.g, cur.b] },
        { scale: 0.88, speedMul: 1.5, phaseOffset: 4.2, alpha: 0.88, color: [cur.r, cur.g, cur.b] },
      ];

      layers.forEach((layer) => {
        ctx.beginPath();
        const points = 64;
        for (let i = 0; i <= points; i++) {
          const theta = (i / points) * Math.PI * 2;
          const wave1 =
            Math.sin(theta * 3 + timeAcc * layer.speedMul + layer.phaseOffset) *
            (4.5 + smoothedEnergy * 15 * cur.amp);
          const wave2 =
            Math.cos(theta * 5 - timeAcc * 1.4 + layer.phaseOffset) *
            (2.8 + smoothedEnergy * 9 * cur.amp);
          const r = baseR * layer.scale + wave1 + wave2 + smoothedEnergy * 6;
          const x = cx + Math.cos(theta) * r;
          const y = cy + Math.sin(theta) * r;
          if (i === 0) ctx.moveTo(x, y);
          else ctx.lineTo(x, y);
        }
        ctx.closePath();

        const grad = ctx.createRadialGradient(
          cx - baseR * 0.25,
          cy - baseR * 0.28,
          baseR * 0.1,
          cx,
          cy,
          baseR * 1.2
        );
        grad.addColorStop(0, `rgba(255, 255, 255, ${isDark ? 0.55 : 0.72})`);
        grad.addColorStop(
          0.35,
          `rgba(${Math.round(layer.color[0])}, ${Math.round(layer.color[1])}, ${Math.round(
            layer.color[2]
          )}, ${layer.alpha})`
        );
        grad.addColorStop(
          1,
          `rgba(${Math.round(cur.r2)}, ${Math.round(cur.g2)}, ${Math.round(cur.b2)}, ${
            layer.alpha * 0.75
          })`
        );
        ctx.fillStyle = grad;
        ctx.fill();
      });

      // 5. Inner specular highlight
      const specGrad = ctx.createRadialGradient(
        cx - baseR * 0.28,
        cy - baseR * 0.3,
        2,
        cx - baseR * 0.2,
        cy - baseR * 0.2,
        baseR * 0.55
      );
      specGrad.addColorStop(0, "rgba(255, 255, 255, 0.65)");
      specGrad.addColorStop(1, "rgba(255, 255, 255, 0)");
      ctx.fillStyle = specGrad;
      ctx.beginPath();
      ctx.arc(cx - baseR * 0.18, cy - baseR * 0.2, baseR * 0.55, 0, Math.PI * 2);
      ctx.fill();

      // Error feedback ring overlay
      if (phase === "error") {
        ctx.beginPath();
        ctx.arc(cx, cy, baseR * 1.22, 0, Math.PI * 2);
        ctx.strokeStyle = "rgba(220, 38, 38, 0.65)";
        ctx.lineWidth = 2;
        ctx.stroke();
      }
    };

    const tick = (now: number) => {
      if (isDisposed) return;
      if (document.hidden) {
        rafId = 0;
        return;
      }
      drawFrame(now, false);
      if (!reducedMotionRef.current) {
        rafId = requestAnimationFrame(tick);
      } else {
        rafId = 0;
      }
    };

    const startOrRedraw = () => {
      if (isDisposed || document.hidden) return;
      if (reducedMotionRef.current) {
        drawFrame(performance.now(), true);
        return;
      }
      if (!rafId) {
        lastTimestamp = performance.now();
        rafId = requestAnimationFrame(tick);
      }
    };

    const handleVisibility = () => {
      if (document.hidden) {
        if (rafId) {
          cancelAnimationFrame(rafId);
          rafId = 0;
        }
      } else {
        startOrRedraw();
      }
    };

    document.addEventListener("visibilitychange", handleVisibility);
    startOrRedraw();

    return () => {
      isDisposed = true;
      if (rafId) cancelAnimationFrame(rafId);
      ro?.disconnect();
      document.removeEventListener("visibilitychange", handleVisibility);
    };
  }, [reducedMotion, orbState, uiPhase]);

  const glowColorClass =
    uiPhase === "error"
      ? "bg-danger"
      : orbState === "listening"
      ? "bg-cyan-500"
      : orbState === "analyzing"
      ? "bg-violet-500"
      : orbState === "speaking"
      ? "bg-blue-600"
      : "bg-blue-500";

  return (
    <div className="relative flex items-center justify-center my-1">
      {/* Ambient radial backdrop */}
      <div
        aria-hidden="true"
        className={`absolute w-64 h-64 sm:w-80 sm:h-80 rounded-full blur-3xl opacity-25 dark:opacity-40 pointer-events-none transition-colors duration-700 ${glowColorClass}`}
      />

      <button
        type="button"
        onClick={onClick}
        disabled={disabled}
        aria-label={ariaLabel}
        data-testid="voice-orb-button"
        className="relative w-[220px] h-[220px] sm:w-[270px] sm:h-[270px] rounded-full focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-accent group cursor-pointer flex items-center justify-center disabled:opacity-60 disabled:cursor-not-allowed"
      >
        <canvas ref={canvasRef} className="w-full h-full block" />
        {hoverHint && (
          <div className="absolute inset-0 flex items-center justify-center pointer-events-none opacity-0 group-hover:opacity-100 group-focus-visible:opacity-100 transition-opacity duration-200">
            <span className="px-3 py-1 rounded-full bg-surface/90 backdrop-blur-md text-[11px] font-semibold text-content-primary shadow-card border border-border">
              {hoverHint}
            </span>
          </div>
        )}
      </button>
    </div>
  );
}
