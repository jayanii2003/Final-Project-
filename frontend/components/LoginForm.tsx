"use client";

/**
 * Shared sign-in form for all three portals.
 *
 * Handles the full two-factor flow:
 *
 *   password  →  (if enrolled) typing-biometric challenge  →  session
 *
 * Keystrokes are captured while the credentials are typed. On an unenrolled
 * account they are submitted as an *enrolment* sample, so the biometric factor
 * builds up passively over the first few logins rather than demanding a setup
 * ritual up front. Once enrolled, the backend withholds the session token and
 * returns an `mfaToken`; the user then types a fixed verification phrase, and
 * only a matching rhythm yields a usable session.
 */

import React, { Suspense, useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import {
  AlertCircle,
  CheckCircle2,
  Fingerprint,
  Loader2,
  ShieldCheck,
} from "lucide-react";

import { Button } from "@/components/Button";
import { Card } from "@/components/Card";
import { Input } from "@/components/Input";
import { Meter } from "@/components/Meter";
import {
  ApiError,
  type LoginResult,
  type Role,
  completeTypingMfa,
  enrolTypingSample,
  login,
} from "@/lib/api";
import { useKeystrokeCapture } from "@/lib/keystroke";
import {
  VERIFICATION_PHRASE,
  addTarget,
  getTypingPattern,
  loadTypingDna,
  resetPattern,
} from "@/lib/typingdna";

type Stage = "credentials" | "biometric" | "enrolling";

export interface LoginFormProps {
  role: Role;
  title: string;
  subtitle: string;
  icon: React.ReactNode;
  /** Where to land after a successful sign-in. */
  destination: string;
  registerHref?: string;
  registerLabel?: string;
  /** Demo credentials shown as a hint on the seeded database. */
  demoHint?: { email: string; password: string };
}

/**
 * `useSearchParams` opts a component out of static prerendering, so Next.js
 * requires it to sit under a Suspense boundary. The exported `LoginForm`
 * provides that boundary (see the bottom of this file) and this inner component
 * does the work — otherwise every login page fails the production build.
 */
function LoginFormInner({
  role,
  title,
  subtitle,
  icon,
  destination,
  registerHref,
  registerLabel = "Sign up",
  demoHint,
}: LoginFormProps) {
  const router = useRouter();
  const searchParams = useSearchParams();
  const nextParam = searchParams.get("next");

  const [stage, setStage] = useState<Stage>("credentials");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [phrase, setPhrase] = useState("");
  const [mfaToken, setMfaToken] = useState<string | null>(null);
  const [pendingResult, setPendingResult] = useState<LoginResult | null>(null);
  const [provider, setProvider] = useState<string>("local");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [sdkActive, setSdkActive] = useState(false);

  const credentialCapture = useKeystrokeCapture({
    enabled: stage === "credentials",
  });
  const phraseCapture = useKeystrokeCapture({
    enabled: stage === "biometric" || stage === "enrolling",
  });
  const phraseRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    let active = true;
    loadTypingDna().then((instance) => {
      if (active) setSdkActive(Boolean(instance));
    });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (stage === "biometric" || stage === "enrolling") {
      addTarget(phraseRef.current);
      phraseRef.current?.focus();
    }
  }, [stage]);

  const finish = useCallback(
    (result: LoginResult) => {
      const target = nextParam && nextParam.startsWith("/") ? nextParam : destination;
      if (result.enrolment && !result.enrolment.enrolled) {
        // Surface progress, but do not block the user from getting on with it.
        setNotice(result.enrolment.message);
      }
      router.replace(target);
    },
    [router, destination, nextParam],
  );

  const submitCredentials = async (event: React.FormEvent) => {
    event.preventDefault();
    if (busy) return;
    setError(null);
    setNotice(null);
    setBusy(true);

    const captured = credentialCapture.take();
    const pattern = sdkActive ? getTypingPattern({ type: 2 }) : null;

    try {
      const result = await login({
        email: email.trim(),
        password,
        role,
        keystrokes: captured.events,
        typing_pattern: pattern,
      });
      resetPattern();

      if (result.mfaRequired && result.mfaToken) {
        setMfaToken(result.mfaToken);
        setProvider(result.provider || "local");
        setStage("biometric");
        setNotice(
          result.message ||
            "Type the verification phrase below to confirm your identity.",
        );
        phraseCapture.reset();
        setBusy(false);
        return;
      }

      // The session is valid, but the typing profile still needs samples. Take
      // them on the verification phrase so enrolment and verification measure
      // the same text.
      if (result.enrolment && !result.enrolment.enrolled) {
        setPendingResult(result);
        setStage("enrolling");
        setNotice(
          "Type the phrase below at your natural pace so the system can learn " +
            "your rhythm. " + (result.enrolment.message || ""),
        );
        setPhrase("");
        phraseCapture.reset();
        setBusy(false);
        return;
      }

      finish(result);
    } catch (caught) {
      setError(
        caught instanceof ApiError
          ? caught.detail
          : "Could not sign you in. Please try again.",
      );
      setBusy(false);
    }
  };

  const submitEnrolment = async (event: React.FormEvent) => {
    event.preventDefault();
    if (busy) return;
    setError(null);
    setBusy(true);

    const captured = phraseCapture.take();
    const pattern = sdkActive
      ? getTypingPattern({ type: 1, text: VERIFICATION_PHRASE })
      : null;

    try {
      await enrolTypingSample({
        keystrokes: captured.events,
        typing_pattern: pattern,
      });
    } catch {
      // A sample that will not store is not a reason to block sign-in; the
      // account simply stays unenrolled and the next visit tries again.
    }
    resetPattern();
    if (pendingResult) finish(pendingResult);
    else setBusy(false);
  };

  const submitBiometric = async (event: React.FormEvent) => {
    event.preventDefault();
    if (busy || !mfaToken) return;
    setError(null);
    setBusy(true);

    const captured = phraseCapture.take();
    const pattern = sdkActive
      ? getTypingPattern({ type: 1, text: VERIFICATION_PHRASE })
      : null;

    try {
      const result = await completeTypingMfa({
        mfa_token: mfaToken,
        keystrokes: captured.events,
        typing_pattern: pattern,
      });
      resetPattern();
      finish(result);
    } catch (caught) {
      setError(
        caught instanceof ApiError
          ? caught.detail
          : "Verification failed. Please try again.",
      );
      // Let them retype rather than restarting the whole sign-in.
      setPhrase("");
      phraseCapture.reset();
      setBusy(false);
    }
  };

  const phraseProgress = Math.min(
    100,
    (phrase.length / VERIFICATION_PHRASE.length) * 100,
  );
  const phraseReady = phrase.trim().length >= VERIFICATION_PHRASE.length * 0.85;

  return (
    <div className="w-full max-w-md">
      <Card className="flex flex-col items-center">
        <div className="flex flex-col items-center gap-2 mb-7 text-center">
          {icon}
          <h1 className="text-2xl sm:text-3xl font-bold text-white tracking-tight">
            {stage === "credentials" ? title : "Verify your identity"}
          </h1>
          <p className="text-sm text-gray-400">
            {stage === "credentials"
              ? subtitle
              : "Your typing rhythm is the second factor."}
          </p>
        </div>

        {error && (
          <div className="flex items-start gap-2.5 p-3 mb-4 text-sm text-red-400 bg-red-500/10 border border-red-500/20 rounded-lg w-full">
            <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
            <span>{error}</span>
          </div>
        )}

        {notice && !error && (
          <div className="flex items-start gap-2.5 p-3 mb-4 text-sm text-sky-300 bg-sky-500/10 border border-sky-500/20 rounded-lg w-full">
            <ShieldCheck className="w-4 h-4 shrink-0 mt-0.5" />
            <span>{notice}</span>
          </div>
        )}

        {/* ── Stage 1: credentials ──────────────────────────────────────── */}
        {stage === "credentials" && (
          <form className="w-full space-y-4" onSubmit={submitCredentials}>
            <Input
              type="email"
              label="Email address"
              placeholder="you@university.edu"
              autoComplete="username"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              required
            />

            <Input
              type="password"
              label="Password"
              placeholder="••••••••"
              autoComplete="current-password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              required
            />

            <div className="pt-2">
              <Button type="submit" size="lg" fullWidth disabled={busy}>
                {busy ? (
                  <span className="flex items-center gap-2">
                    <Loader2 className="w-4 h-4 animate-spin" /> Signing in…
                  </span>
                ) : (
                  "Sign in"
                )}
              </Button>
            </div>

            <p className="flex items-start gap-2 text-xs text-gray-600 leading-relaxed pt-1">
              <Fingerprint className="w-3.5 h-3.5 shrink-0 mt-0.5" />
              Your typing rhythm is measured while you sign in and becomes a
              second authentication factor. Only key <em>timings</em> are
              recorded — never the characters.
            </p>
          </form>
        )}

        {/* ── Stage 2: typing biometric ─────────────────────────────────── */}
        {(stage === "biometric" || stage === "enrolling") && (
          <form
            className="w-full space-y-4"
            onSubmit={stage === "enrolling" ? submitEnrolment : submitBiometric}
          >
            <div className="p-3 rounded-lg bg-surface border border-border">
              <p className="text-xs text-gray-500 mb-1.5">
                Type this phrase exactly, at your natural pace:
              </p>
              <p className="font-mono text-sm text-primary-300 select-none">
                {VERIFICATION_PHRASE}
              </p>
            </div>

            <Input
              ref={phraseRef}
              type="text"
              label="Verification phrase"
              placeholder="Start typing…"
              autoComplete="off"
              autoCorrect="off"
              spellCheck={false}
              value={phrase}
              onChange={(event) => setPhrase(event.target.value)}
              required
            />

            <Meter
              label="Sample length"
              value={phraseProgress}
              hint={phraseReady ? "ready" : "keep typing"}
              tone={phraseReady ? "success" : "info"}
            />

            <Button type="submit" size="lg" fullWidth disabled={busy || !phraseReady}>
              {busy ? (
                <span className="flex items-center gap-2">
                  <Loader2 className="w-4 h-4 animate-spin" /> Verifying…
                </span>
              ) : (
                <span className="flex items-center gap-2">
                  <CheckCircle2 className="w-4 h-4" />{" "}
                  {stage === "enrolling" ? "Save and continue" : "Verify and continue"}
                </span>
              )}
            </Button>

            <button
              type="button"
              onClick={() => {
                setStage("credentials");
                setMfaToken(null);
                setPhrase("");
                setError(null);
                setNotice(null);
              }}
              className="w-full text-xs text-gray-500 hover:text-gray-300 transition-colors"
            >
              Use a different account
            </button>

            <p className="text-xs text-gray-600 text-center pt-1">
              Verified by{" "}
              <span className="text-gray-400">
                {provider === "typingdna"
                  ? "TypingDNA"
                  : "the built-in keystroke-dynamics matcher"}
              </span>
            </p>
          </form>
        )}

        {registerHref && stage === "credentials" && (
          <p className="mt-6 text-sm text-gray-400">
            Don&apos;t have an account?{" "}
            <Link
              href={registerHref}
              className="text-primary-400 hover:text-primary-300 font-medium"
            >
              {registerLabel}
            </Link>
          </p>
        )}

        {demoHint && stage === "credentials" && (
          <button
            type="button"
            onClick={() => {
              setEmail(demoHint.email);
              setPassword(demoHint.password);
            }}
            className="mt-4 w-full text-left p-2.5 rounded-lg bg-surface border border-border/60 hover:border-primary-500/30 transition-colors group"
          >
            <span className="text-[0.7rem] uppercase tracking-wide text-gray-600 group-hover:text-primary-400 transition-colors">
              Demo account — click to fill
            </span>
            <span className="block text-xs font-mono text-gray-400 mt-0.5 truncate">
              {demoHint.email} / {demoHint.password}
            </span>
          </button>
        )}
      </Card>
    </div>
  );
}

/** Skeleton shown while the search params resolve — matches the card's height
 *  so the form does not visibly jump into place. */
function LoginFormFallback() {
  return (
    <div className="w-full max-w-md">
      <Card className="flex flex-col items-center py-20">
        <Loader2 className="w-8 h-8 animate-spin text-primary-500" />
      </Card>
    </div>
  );
}

export function LoginForm(props: LoginFormProps) {
  return (
    <Suspense fallback={<LoginFormFallback />}>
      <LoginFormInner {...props} />
    </Suspense>
  );
}
