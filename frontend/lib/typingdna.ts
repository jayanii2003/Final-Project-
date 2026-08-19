"use client";

/**
 * TypingDNA SDK loader.
 *
 * The official SDK is a browser script that records keystroke timings and emits
 * an opaque *typing pattern* string, which the backend forwards to TypingDNA's
 * `/auto` or `/verify` endpoints.
 *
 * The script is loaded from `/public/typingdna/typingdna.js` — self-hosted
 * rather than pulled from a CDN, because a third-party script that observes
 * every keystroke on a login form is exactly the kind of dependency that should
 * be pinned and reviewed rather than fetched fresh at runtime.
 *
 * When the script is absent (the default — it is not redistributable, so the
 * repository cannot ship it), `getTypingPattern` returns `null` and the backend
 * falls back to its own keystroke-dynamics matcher. Everything keeps working;
 * only the assurance provider changes, and the backend reports which one acted.
 *
 * To enable the real SDK: download `typingdna.js` from the TypingDNA dashboard,
 * place it at `frontend/public/typingdna/typingdna.js`, set
 * `NEXT_PUBLIC_TYPINGDNA_SDK=1`, and set `TYPINGDNA_API_KEY` /
 * `TYPINGDNA_API_SECRET` on the backend.
 *
 * The flag exists so the default build makes no request for a script it knows
 * is absent. Requesting it anyway still worked, because `onerror` falls back to
 * the built-in matcher, but it logged a failed request on every sign-in page,
 * which reads as a fault when it is the documented default.
 */

const SCRIPT_PATH = "/typingdna/typingdna.js";
/** Opt in only when the self-hosted script has actually been installed. */
const SDK_ENABLED =
  String(process.env.NEXT_PUBLIC_TYPINGDNA_SDK ?? "").toLowerCase() === "1" ||
  String(process.env.NEXT_PUBLIC_TYPINGDNA_SDK ?? "").toLowerCase() === "true";
const SCRIPT_ID = "typingdna-sdk";

/** Minimal shape of the parts of the SDK we use. */
interface TypingDnaInstance {
  addTarget?: (target: HTMLElement | Document) => void;
  removeTarget?: (target: HTMLElement | Document) => void;
  getTypingPattern: (options: {
    type?: number;
    length?: number;
    text?: string;
    targetId?: string;
  }) => string | null;
  reset?: () => void;
}

declare global {
  interface Window {
    TypingDNA?: new () => TypingDnaInstance;
    tdna?: TypingDnaInstance;
  }
}

export type SdkState = "unloaded" | "loading" | "ready" | "unavailable";

let state: SdkState = "unloaded";
let instance: TypingDnaInstance | null = null;
let loadPromise: Promise<TypingDnaInstance | null> | null = null;

export function getSdkState(): SdkState {
  return state;
}

export function isSdkReady(): boolean {
  return state === "ready" && instance !== null;
}

/**
 * Load the SDK if it is present. Resolves to `null` when unavailable — never
 * rejects, because a missing optional enhancement must not break sign-in.
 */
export function loadTypingDna(): Promise<TypingDnaInstance | null> {
  if (typeof window === "undefined") return Promise.resolve(null);
  if (instance) return Promise.resolve(instance);
  if (state === "unavailable") return Promise.resolve(null);
  if (loadPromise) return loadPromise;

  // Not installed: use the built-in matcher without asking the network for a
  // file that is known not to be there.
  if (!SDK_ENABLED && !window.tdna && typeof window.TypingDNA !== "function") {
    state = "unavailable";
    return Promise.resolve(null);
  }

  state = "loading";
  loadPromise = new Promise((resolve) => {
    const finish = (value: TypingDnaInstance | null) => {
      if (value) {
        instance = value;
        state = "ready";
      } else {
        state = "unavailable";
      }
      resolve(value);
    };

    const construct = (): TypingDnaInstance | null => {
      try {
        if (window.tdna) return window.tdna;
        if (typeof window.TypingDNA === "function") {
          const created = new window.TypingDNA();
          window.tdna = created;
          return created;
        }
      } catch {
        return null;
      }
      return null;
    };

    // Already on the page (e.g. injected by a layout <Script> tag).
    const existing = construct();
    if (existing) {
      finish(existing);
      return;
    }

    const priorTag = document.getElementById(SCRIPT_ID);
    if (priorTag) {
      priorTag.addEventListener("load", () => finish(construct()));
      priorTag.addEventListener("error", () => finish(null));
      return;
    }

    const script = document.createElement("script");
    script.id = SCRIPT_ID;
    script.src = SCRIPT_PATH;
    script.async = true;
    script.onload = () => finish(construct());
    script.onerror = () => finish(null);
    document.head.appendChild(script);
  });

  return loadPromise;
}

/** Register an input so the SDK records keystrokes for it. */
export function addTarget(element: HTMLElement | null): void {
  if (!element || !instance?.addTarget) return;
  try {
    instance.addTarget(element);
  } catch {
    /* A target the SDK rejects is not worth failing a login over. */
  }
}

export function removeTarget(element: HTMLElement | null): void {
  if (!element || !instance?.removeTarget) return;
  try {
    instance.removeTarget(element);
  } catch {
    /* ignore */
  }
}

/**
 * Read the current typing pattern.
 *
 * `type` follows the SDK's convention: `1` for a same-text pattern (the user
 * typed a known phrase — the strongest signal) and `2` for any-text (free
 * typing). Returns `null` when the SDK is absent or has too little data, which
 * the backend treats as "use the local matcher".
 */
export function getTypingPattern(
  options: { type?: 1 | 2; text?: string; targetId?: string } = {},
): string | null {
  if (!instance) return null;
  try {
    const pattern = instance.getTypingPattern({
      type: options.type ?? 1,
      text: options.text,
      targetId: options.targetId,
    });
    return pattern && pattern.length > 0 ? pattern : null;
  } catch {
    return null;
  }
}

/** Clear the SDK's internal buffer between capture rounds. */
export function resetPattern(): void {
  try {
    instance?.reset?.();
  } catch {
    /* ignore */
  }
}

/**
 * The phrase users type to prove identity.
 *
 * A fixed phrase makes verification a *same-text* comparison, which is far more
 * discriminative than free typing: the same keystroke digraphs are compared
 * directly rather than aggregated into distribution statistics. It is long
 * enough to yield a stable rhythm and mundane enough that no one hesitates over
 * spelling — hesitation over unfamiliar words is noise, not identity.
 */
export const VERIFICATION_PHRASE =
  "the quick brown fox jumps over the lazy dog";
