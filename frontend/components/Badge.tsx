import React from "react";

export type BadgeTone =
  | "neutral"
  | "primary"
  | "success"
  | "warning"
  | "danger"
  | "info";

const TONES: Record<BadgeTone, string> = {
  neutral: "text-gray-400 bg-surface border-border",
  primary: "text-primary-300 bg-primary-500/10 border-primary-500/30",
  success: "text-emerald-400 bg-emerald-500/10 border-emerald-500/25",
  warning: "text-amber-400 bg-amber-500/10 border-amber-500/25",
  danger: "text-red-400 bg-red-500/10 border-red-500/25",
  info: "text-sky-400 bg-sky-500/10 border-sky-500/25",
};

/** Difficulty and severity share a tone scale across the app. */
export const DIFFICULTY_TONE: Record<string, BadgeTone> = {
  Beginner: "success",
  Intermediate: "warning",
  Advanced: "danger",
};

export const SEVERITY_TONE: Record<string, BadgeTone> = {
  critical: "danger",
  moderate: "warning",
  minor: "info",
};

export const GAP_TYPE_TONE: Record<string, BadgeTone> = {
  knowledge: "danger",
  fluency: "warning",
  confidence: "info",
};

interface BadgeProps extends React.HTMLAttributes<HTMLSpanElement> {
  tone?: BadgeTone;
  icon?: React.ReactNode;
}

export const Badge: React.FC<BadgeProps> = ({
  children,
  tone = "neutral",
  icon,
  className = "",
  ...props
}) => (
  <span
    className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-medium border whitespace-nowrap ${TONES[tone]} ${className}`}
    {...props}
  >
    {icon}
    {children}
  </span>
);
