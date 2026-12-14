"use client";

import { useEffect, useRef } from "react";

interface PointerState {
  x: number;
  y: number;
  active: boolean;
}

/**
 * Interactive React-Bits-style dot-matrix & subtle banner wave background
 * scoped strictly to the public landing page hero.
 */
export default function LandingHeroBg() {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const parent = canvas.parentElement;
    if (!parent) return;

    const reducedMotion = window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches ?? false;
    const pointer: PointerState = { x: -9999, y: -9999, active: false };
    let rafId = 0;
    let width = 0;
    let height = 0;
    let dpr = 1;

    const SPACING = 36;
    const PROXIMITY = 175;

    const resize = () => {
      const rect = parent.getBoundingClientRect();
      width = Math.max(1, Math.floor(rect.width));
      height = Math.max(1, Math.floor(rect.height));
      dpr = Math.min(window.devicePixelRatio || 1, 2);
      canvas.width = Math.floor(width * dpr);
      canvas.height = Math.floor(height * dpr);
      canvas.style.width = `${width}px`;
      canvas.style.height = `${height}px`;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };

    const onPointerMove = (e: PointerEvent) => {
      const rect = parent.getBoundingClientRect();
      pointer.x = e.clientX - rect.left;
      pointer.y = e.clientY - rect.top;
      pointer.active =
        pointer.x >= 0 && pointer.x <= rect.width && pointer.y >= 0 && pointer.y <= rect.height;
    };

    const onPointerLeave = () => {
      pointer.active = false;
    };

    const draw = (now: number) => {
      ctx.clearRect(0, 0, width, height);
      const t = now * 0.0012;

      const cols = Math.ceil(width / SPACING) + 1;
      const rows = Math.ceil(height / SPACING) + 1;
      const offsetX = (width % SPACING) / 2;
      const offsetY = 18;

      for (let r = 0; r < rows; r++) {
        const y = offsetY + r * SPACING;
        // Fade cleanly near top/bottom edges
        const edgeY = Math.min(1, y / 80, Math.max(0, (height - y) / 140));
        if (edgeY <= 0.02) continue;

        for (let c = 0; c < cols; c++) {
          const x = offsetX + c * SPACING;
          const edgeX = Math.min(1, x / 80, Math.max(0, (width - x) / 80));
          const edgeFade = edgeX * edgeY;

          // Subtle traveling diagonal shimmer matching banner cyan -> indigo sweep
          const wave = reducedMotion ? 0 : Math.sin(x * 0.0085 + y * 0.006 - t) * 0.5 + 0.5;
          let radius = 1.25 + wave * 0.45;
          let alpha = (0.18 + wave * 0.16) * edgeFade;
          let cr = 100;
          let cg = 116;
          let cb = 139;

          // Accent wave tint toward right side matching Footnote F* gradient
          const diag = Math.max(0, Math.min(1, (x / Math.max(1, width)) * 0.8 + 0.1));
          if (wave > 0.65) {
            const blend = (wave - 0.65) / 0.35;
            cr = Math.round(100 + (14 - 100) * blend * (1 - diag * 0.4) + (79 - 100) * blend * diag * 0.4);
            cg = Math.round(116 + (165 - 116) * blend);
            cb = Math.round(139 + (233 - 139) * blend);
          }

          if (pointer.active) {
            const dx = x - pointer.x;
            const dy = y - pointer.y;
            const dist = Math.hypot(dx, dy);
            if (dist < PROXIMITY) {
              const strength = 1 - dist / PROXIMITY;
              const eased = strength * strength;
              radius += eased * 2.1;
              alpha = Math.min(0.95, alpha + eased * 0.72);
              cr = Math.round(14 + (79 - 14) * diag);
              cg = Math.round(165 + (70 - 165) * diag);
              cb = Math.round(233 + (229 - 233) * diag);
            }
          }

          ctx.beginPath();
          ctx.arc(x, y, radius, 0, Math.PI * 2);
          ctx.fillStyle = `rgba(${cr}, ${cg}, ${cb}, ${alpha.toFixed(3)})`;
          ctx.fill();
        }
      }

      if (!reducedMotion) {
        rafId = window.requestAnimationFrame(draw);
      }
    };

    resize();
    const ro = new ResizeObserver(resize);
    ro.observe(parent);
    window.addEventListener("pointermove", onPointerMove, { passive: true });
    parent.addEventListener("pointerleave", onPointerLeave);

    if (reducedMotion) {
      draw(0);
    } else {
      rafId = window.requestAnimationFrame(draw);
    }

    return () => {
      if (rafId) window.cancelAnimationFrame(rafId);
      ro.disconnect();
      window.removeEventListener("pointermove", onPointerMove);
      parent.removeEventListener("pointerleave", onPointerLeave);
    };
  }, []);

  return (
    <div aria-hidden="true" className="pointer-events-none absolute inset-0 overflow-hidden">
      {/* Frosted sky/cobalt atmospheric washes mirroring docs/banner.png */}
      <div
        className="absolute inset-0"
        style={{
          background:
            "radial-gradient(62% 54% at 86% 12%, rgba(56, 189, 248, 0.16) 0%, rgba(56, 189, 248, 0.04) 48%, transparent 78%), radial-gradient(48% 46% at 14% 18%, rgba(79, 70, 229, 0.09) 0%, transparent 72%), linear-gradient(180deg, #f8fbff 0%, #ffffff 68%)",
        }}
      />

      {/* Crisp hairline graph grid masked softly toward outer edges */}
      <div
        className="absolute inset-0"
        style={{
          backgroundImage:
            "linear-gradient(to right, rgba(148, 163, 184, 0.16) 1px, transparent 1px), linear-gradient(to bottom, rgba(148, 163, 184, 0.16) 1px, transparent 1px)",
          backgroundSize: "36px 36px",
          maskImage: "radial-gradient(ellipse 88% 76% at 50% 24%, black 42%, transparent 100%)",
          WebkitMaskImage: "radial-gradient(ellipse 88% 76% at 50% 24%, black 42%, transparent 100%)",
        }}
      />

      {/* Delicate sweeping SVG arcs inspired by the Footnote banner curves */}
      <svg
        className="absolute inset-x-0 top-0 w-full h-[540px] opacity-70"
        viewBox="0 0 1440 540"
        fill="none"
        preserveAspectRatio="none"
      >
        <defs>
          <linearGradient id="fn-hero-arc-1" x1="0%" y1="0%" x2="100%" y2="0%">
            <stop offset="0%" stopColor="#4f46e5" stopOpacity="0" />
            <stop offset="45%" stopColor="#0ea5e9" stopOpacity="0.24" />
            <stop offset="85%" stopColor="#38bdf8" stopOpacity="0.32" />
            <stop offset="100%" stopColor="#38bdf8" stopOpacity="0" />
          </linearGradient>
          <linearGradient id="fn-hero-arc-2" x1="0%" y1="0%" x2="100%" y2="0%">
            <stop offset="0%" stopColor="#38bdf8" stopOpacity="0" />
            <stop offset="35%" stopColor="#6366f1" stopOpacity="0.16" />
            <stop offset="78%" stopColor="#0ea5e9" stopOpacity="0.2" />
            <stop offset="100%" stopColor="#0ea5e9" stopOpacity="0" />
          </linearGradient>
        </defs>
        <path
          d="M-40 360 C 310 210, 620 430, 990 190 C 1180 70, 1340 120, 1490 40"
          stroke="url(#fn-hero-arc-1)"
          strokeWidth="1.5"
        />
        <path
          d="M-60 440 C 260 320, 640 510, 1040 280 C 1220 175, 1360 220, 1500 135"
          stroke="url(#fn-hero-arc-2)"
          strokeWidth="1.25"
        />
      </svg>

      {/* Interactive animated DotGrid canvas (reacts to pointer proximity + gentle wave) */}
      <canvas ref={canvasRef} className="absolute inset-0 block" />
    </div>
  );
}
