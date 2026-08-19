import React from "react";

export type MeterTone = "primary" | "success" | "warning" | "danger" | "info";

const FILL: Record<MeterTone, string> = {
  primary: "bg-primary-500",
  success: "bg-emerald-500",
  warning: "bg-amber-500",
  danger: "bg-red-500",
  info: "bg-sky-500",
};

/**
 * Pick a tone from a 0-100 value.
 *
 * `invert` is for metrics where *high is bad* — hesitation and stress — so a
 * rising bar reads as a warning rather than as progress.
 */
export function toneForScore(value: number, invert = false): MeterTone {
  const score = invert ? 100 - value : value;
  if (score >= 70) return "success";
  if (score >= 45) return "warning";
  return "danger";
}

interface MeterProps {
  value: number;
  /** Upper bound of `value`. Defaults to 100. */
  max?: number;
  label?: string;
  /** Text shown on the right of the label row. Defaults to a rounded value. */
  hint?: React.ReactNode;
  tone?: MeterTone;
  /** Treat high values as negative when auto-selecting the tone. */
  invert?: boolean;
  className?: string;
}

export const Meter: React.FC<MeterProps> = ({
  value,
  max = 100,
  label,
  hint,
  tone,
  invert = false,
  className = "",
}) => {
  const safeMax = max > 0 ? max : 100;
  const clamped = Math.max(0, Math.min(safeMax, Number.isFinite(value) ? value : 0));
  const percent = (clamped / safeMax) * 100;
  const resolved = tone ?? toneForScore((clamped / safeMax) * 100, invert);

  return (
    <div className={className}>
      {(label || hint !== undefined) && (
        <div className="flex items-baseline justify-between mb-1.5">
          {label && (
            <span className="text-xs font-medium text-gray-400">{label}</span>
          )}
          <span className="text-xs font-mono text-gray-300">
            {hint ?? Math.round(clamped)}
          </span>
        </div>
      )}
      <div
        className="h-2 w-full rounded-full bg-surface-hover overflow-hidden border border-border/50"
        role="meter"
        aria-valuenow={Math.round(clamped)}
        aria-valuemin={0}
        aria-valuemax={safeMax}
        aria-label={label}
      >
        <div
          className={`h-full rounded-full transition-all duration-500 ${FILL[resolved]}`}
          style={{ width: `${percent}%` }}
        />
      </div>
    </div>
  );
};
