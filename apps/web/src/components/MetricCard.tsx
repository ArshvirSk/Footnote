"use client";

import { useState } from "react";
import { Info, TrendingDown, TrendingUp } from "lucide-react";
import type { Metric } from "../lib/api";
import { pct } from "../lib/ui";

interface MetricCardProps {
  label: string;
  metric: Metric;
  /** Optional formatter override (e.g. counts instead of rates). */
  format?: (metric: Metric) => string;
  /** Extra caption shown under the value (e.g. "3 of 5 runs"). */
  sample?: string;
}

/** A KPI card that always shows the sample size, progress ratio, and calculation formula. */
export default function MetricCard({ label, metric, format, sample }: MetricCardProps) {
  const [showFormula, setShowFormula] = useState(false);
  const value = format ? format(metric) : pct(metric.value);
  const delta =
    metric.value !== null && metric.prior_value !== null ? metric.value - metric.prior_value : null;
  const barWidth =
    metric.value !== null ? Math.max(0, Math.min(100, Math.round(metric.value * 100))) : 0;

  return (
    <div className="bg-white p-5 rounded-xl border border-slate-200 shadow-xs hover:border-slate-300 hover:shadow-sm transition flex flex-col">
      <div className="flex items-start justify-between gap-2">
        <div className="text-xs font-semibold uppercase tracking-wider text-slate-500">{label}</div>
        <button
          type="button"
          onClick={() => setShowFormula((v) => !v)}
          aria-label={`How ${label} is calculated`}
          aria-expanded={showFormula}
          className="text-slate-300 hover:text-sky-600 transition shrink-0"
        >
          <Info className="w-4 h-4" />
        </button>
      </div>

      <div className="flex items-baseline justify-between gap-2 mt-2.5">
        <div className="text-2xl sm:text-3xl font-bold tracking-tight text-slate-900">{value}</div>
        {delta !== null && (
          <span
            className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold ${
              delta > 0
                ? "bg-emerald-50 text-emerald-700 border border-emerald-200"
                : delta < 0
                  ? "bg-rose-50 text-rose-700 border border-rose-200"
                  : "bg-slate-100 text-slate-500 border border-slate-200"
            }`}
          >
            {delta > 0 ? (
              <TrendingUp className="w-3 h-3" />
            ) : delta < 0 ? (
              <TrendingDown className="w-3 h-3" />
            ) : null}
            {delta > 0 ? "+" : ""}
            {(delta * 100).toFixed(1)} pts
          </span>
        )}
      </div>

      <div className="w-full h-1.5 bg-slate-100 rounded-full overflow-hidden mt-3">
        <div
          className="h-full rounded-full bg-sky-500 transition-all duration-500"
          style={{ width: `${barWidth}%` }}
        />
      </div>

      {sample && <div className="text-xs text-slate-500 mt-2">{sample}</div>}

      {showFormula && (
        <div className="mt-3 pt-3 border-t border-slate-100 text-xs text-slate-500 leading-relaxed">
          {metric.formula}
          <div className="mt-1 font-mono text-[11px] text-slate-400">
            Sample: {metric.current} / {metric.base}
            {metric.prior_base ? ` · prior ${metric.prior_current} / ${metric.prior_base}` : ""}
          </div>
        </div>
      )}
    </div>
  );
}
