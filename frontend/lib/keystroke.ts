"use client";

/**
 * Keystroke-dynamics capture.
 *
 * Records raw `keydown`/`keyup` timestamps and ships them to the backend, which
 * derives dwell and flight times. Three defects in the previous implementation
 * are fixed here:
 *
 *  1. **Flight time was always zero.** It computed
 *     `downTime - (performance.now() - dwell_ms)`, and since
 *     `performance.now() - dwell_ms` *is* `downTime`, the expression reduced to
 *     `downTime - downTime`. A core biometric signal was dead. Timing is now
 *     derived server-side from raw `down_ms`/`up_ms` pairs — one place, testable.
 *
 *  2. **Listeners were re-registered on every keypress.** The handler closed
 *     over the `allKeystrokes` state array and was listed in its own
 *     `useEffect` dependencies, so every key detached and re-attached both
 *     window listeners and rebuilt the closure over an ever-growing array.
 *     Buffering now lives in a ref, so listeners are attached exactly once.
 *
 *  3. **Unbounded growth.** A long exam accumulated every keystroke in React
 *     state, re-rendering the whole exam view on each one. The buffer is capped
 *     and never triggers a render.
 *
 * Privacy: only *timing* is retained, plus whether a key was a correction
 * (`Backspace`/`Delete`) or a printable character. Printable keys are recorded
 * as the placeholder `"c"` rather than the actual character, so the buffer can
 * never reconstruct what the student typed — the biometric signal lives in the
 * rhythm, not the content.
 */

import { useCallback, useEffect, useRef } from "react";

import type { KeystrokeEvent } from "@/lib/api";

/** Hard cap on retained events per answer — well past the point of diminishing
 *  statistical return, and bounds memory on a long descriptive answer. */
const MAX_EVENTS = 600;

/** Keys recorded verbatim because they carry behavioural meaning. */
const MEANINGFUL_KEYS = new Set([
  "Backspace",
  "Delete",
  "Tab",
  "Enter",
  "ArrowLeft",
  "ArrowRight",
  "ArrowUp",
  "ArrowDown",
  "Home",
  "End",
]);

/** Anonymise a key: printable characters collapse to a placeholder. */
export function classifyKey(key: string): string {
  if (MEANINGFUL_KEYS.has(key)) return key;
  if (key.length === 1) return "c";
  // Modifiers and other non-printing keys keep their names; they are not content.
  return key;
}

export interface KeystrokeSnapshot {
  events: KeystrokeEvent[];
  totalKeys: number;
  contentKeys: number;
  corrections: number;
  /** Delay from when the question rendered to the first key pressed (ms). */
  firstKeystrokeDelayMs: number;
  /** Elapsed ms since the recorder was last reset. */
  elapsedMs: number;
  truncated: boolean;
}

class KeystrokeRecorder {
  private events: KeystrokeEvent[] = [];
  private pending = new Map<string, number>();
  private startedAt = 0;
  private firstKeyAt: number | null = null;
  private corrections = 0;
  private contentKeys = 0;
  private truncated = false;

  reset(): void {
    this.events = [];
    this.pending.clear();
    this.startedAt = performance.now();
    this.firstKeyAt = null;
    this.corrections = 0;
    this.contentKeys = 0;
    this.truncated = false;
  }

  handleKeyDown(key: string): void {
    if (this.startedAt === 0) this.startedAt = performance.now();
    const now = performance.now();
    if (this.firstKeyAt === null) this.firstKeyAt = now;
    // Auto-repeat fires keydown repeatedly without keyup; keep the first press
    // so a held key measures as one long dwell rather than many short ones.
    if (!this.pending.has(key)) {
      this.pending.set(key, now);
    }
  }

  handleKeyUp(key: string): void {
    const downAt = this.pending.get(key);
    this.pending.delete(key);
    // A keyup with no matching keydown means the press began before the
    // recorder was listening (e.g. focus arrived mid-press) — no usable timing.
    if (downAt === undefined) return;

    const upAt = performance.now();
    const label = classifyKey(key);

    if (this.events.length >= MAX_EVENTS) {
      this.truncated = true;
    } else {
      this.events.push({
        key: label,
        down_ms: Math.round(downAt - this.startedAt),
        up_ms: Math.round(upAt - this.startedAt),
      });
    }

    if (label === "Backspace" || label === "Delete") {
      this.corrections += 1;
    } else if (label === "c") {
      this.contentKeys += 1;
    }
  }

  snapshot(): KeystrokeSnapshot {
    const now = performance.now();
    return {
      events: [...this.events],
      totalKeys: this.events.length,
      contentKeys: this.contentKeys,
      corrections: this.corrections,
      firstKeystrokeDelayMs:
        this.firstKeyAt === null
          ? 0
          : Math.max(0, Math.round(this.firstKeyAt - this.startedAt)),
      elapsedMs: Math.max(0, Math.round(now - (this.startedAt || now))),
      truncated: this.truncated,
    };
  }
}

export interface UseKeystrokeCaptureOptions {
  /** Attach listeners. Set false to pause capture (e.g. while submitting). */
  enabled?: boolean;
  /**
   * Element to listen on. Defaults to `window`, which is what an exam wants:
   * hesitation shows up as time spent *not* typing anywhere, including while
   * reading the question or clicking between options.
   */
  target?: HTMLElement | null;
}

export interface KeystrokeCapture {
  /** Clear the buffer and restart timing — call when a new question appears. */
  reset: () => void;
  /** Read the buffer without clearing it. */
  snapshot: () => KeystrokeSnapshot;
  /** Read the buffer and immediately reset — the usual per-answer call. */
  take: () => KeystrokeSnapshot;
}

/**
 * Capture keystroke dynamics for the current question.
 *
 * Returns stable callbacks, so it is safe to reference them inside effects
 * without re-subscribing.
 */
export function useKeystrokeCapture(
  options: UseKeystrokeCaptureOptions = {},
): KeystrokeCapture {
  const { enabled = true, target } = options;
  const recorder = useRef<KeystrokeRecorder | null>(null);

  if (recorder.current === null) {
    recorder.current = new KeystrokeRecorder();
  }

  useEffect(() => {
    if (!enabled) return;
    const node: HTMLElement | Window = target ?? window;
    const instance = recorder.current;
    if (!instance) return;

    if (instance.snapshot().elapsedMs === 0) instance.reset();

    const onKeyDown = (event: Event) => {
      instance.handleKeyDown((event as KeyboardEvent).key);
    };
    const onKeyUp = (event: Event) => {
      instance.handleKeyUp((event as KeyboardEvent).key);
    };

    node.addEventListener("keydown", onKeyDown);
    node.addEventListener("keyup", onKeyUp);
    return () => {
      node.removeEventListener("keydown", onKeyDown);
      node.removeEventListener("keyup", onKeyUp);
    };
    // Depends only on primitives — never on captured keystrokes — so listeners
    // attach once per question rather than once per key.
  }, [enabled, target]);

  const reset = useCallback(() => {
    recorder.current?.reset();
  }, []);

  const snapshot = useCallback((): KeystrokeSnapshot => {
    return (
      recorder.current?.snapshot() ?? {
        events: [],
        totalKeys: 0,
        contentKeys: 0,
        corrections: 0,
        firstKeystrokeDelayMs: 0,
        elapsedMs: 0,
        truncated: false,
      }
    );
  }, []);

  const take = useCallback((): KeystrokeSnapshot => {
    const result = snapshot();
    recorder.current?.reset();
    return result;
  }, [snapshot]);

  return { reset, snapshot, take };
}

/**
 * Client-side preview of the confidence score, for live UI feedback only.
 *
 * The backend computes the authoritative figure (and is the only place that can,
 * since it also weighs sample quality). This mirrors the same weighting closely
 * enough to drive a meter without a round trip per keystroke.
 */
export function previewConfidence(snapshot: KeystrokeSnapshot): number | null {
  const { events } = snapshot;
  if (events.length < 8) return null;

  const dwells: number[] = [];
  const flights: number[] = [];
  let previousUp: number | null = null;

  for (const event of events) {
    if (event.key === "Backspace" || event.key === "Delete") {
      previousUp = event.up_ms;
      continue;
    }
    const dwell = event.up_ms - event.down_ms;
    if (dwell > 0) dwells.push(dwell);
    if (previousUp !== null) {
      const flight = event.down_ms - previousUp;
      if (flight > 0) flights.push(flight);
    }
    previousUp = event.up_ms;
  }

  if (dwells.length < 4) return null;

  const mean = (values: number[]) =>
    values.reduce((sum, value) => sum + value, 0) / values.length;

  const meanDwell = mean(dwells);
  const variance =
    mean(dwells.map((value) => (value - meanDwell) ** 2)) || 0;
  const cv = meanDwell > 0 ? Math.sqrt(variance) / meanDwell : 0;
  const consistency = Math.max(0, 100 * (1 - Math.min(cv, 1)));

  let hesitation = 0;
  if (flights.length >= 4) {
    const sorted = [...flights].sort((a, b) => a - b);
    const median = sorted[Math.floor(sorted.length / 2)];
    const p90 = sorted[Math.min(sorted.length - 1, Math.floor(sorted.length * 0.9))];
    const ratio = median > 0 ? p90 / median : 1;
    hesitation = Math.max(0, Math.min(100, ((ratio - 1) / 5) * 100));
  }

  const correctionRate = snapshot.corrections / Math.max(1, snapshot.totalKeys);
  const correctionScore = Math.max(0, 100 - correctionRate * 400);

  const elapsedMinutes = Math.max(snapshot.elapsedMs / 60000, 1 / 60);
  const wpm = snapshot.contentKeys / 5 / elapsedMinutes;
  const speedScore = Math.max(0, Math.min(100, (wpm / 60) * 100));

  const score =
    0.35 * consistency +
    0.3 * (100 - hesitation) +
    0.25 * correctionScore +
    0.1 * speedScore;

  return Math.round(Math.max(0, Math.min(100, score)) * 10) / 10;
}
