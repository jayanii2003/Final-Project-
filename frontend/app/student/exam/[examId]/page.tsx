"use client";

/**
 * Adaptive exam runner.
 *
 * Rewritten from a static form that shipped every question at once and marked
 * its own answers. This drives the server-authoritative loop:
 *
 *   start  →  answer  →  (feedback + next question)  →  …  →  finish
 *
 * Per answer it sends the raw keystroke timings, receives the grade, the updated
 * ability estimate, and the engine's reasoning for the next item. The student
 * cannot see the correct answer before committing, and cannot revisit an
 * answered question — both are properties of the adaptive design, not
 * restrictions bolted on: the ability estimate is only valid if each item is
 * answered once, without hindsight.
 */

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import {
  AlertCircle,
  ArrowRight,
  Award,
  Brain,
  CheckCircle2,
  Clock,
  Gauge,
  Keyboard,
  Loader2,
  ShieldCheck,
  TrendingDown,
  TrendingUp,
  XCircle,
} from "lucide-react";

import { Badge, DIFFICULTY_TONE } from "@/components/Badge";
import { Button } from "@/components/Button";
import { Card } from "@/components/Card";
import { Meter, toneForScore } from "@/components/Meter";
import {
  ApiError,
  type AdaptiveProgress,
  type AdaptiveQuestion,
  type AnswerResponse,
  finishAdaptiveExam,
  startAdaptiveExam,
  submitAdaptiveAnswer,
} from "@/lib/api";
import { previewConfidence, useKeystrokeCapture } from "@/lib/keystroke";
import { getTypingPattern, loadTypingDna, resetPattern } from "@/lib/typingdna";

type Phase = "loading" | "answering" | "feedback" | "submitting" | "finished" | "error";

interface ExamMeta {
  id: string;
  name: string;
  moduleCode: string;
  moduleName: string;
  duration: string;
  passingMarks: number;
  isAdaptive: boolean;
}

const ACTION_COPY: Record<string, { label: string; icon: React.ReactNode }> = {
  harder: {
    label: "Increasing difficulty",
    icon: <TrendingUp className="w-3.5 h-3.5" />,
  },
  easier: {
    label: "Consolidating fundamentals",
    icon: <TrendingDown className="w-3.5 h-3.5" />,
  },
  same: { label: "Holding this level", icon: <Gauge className="w-3.5 h-3.5" /> },
};

function parseDurationSeconds(duration: string): number {
  const match = /(\d+)/.exec(duration || "");
  return match ? Math.max(60, parseInt(match[1], 10) * 60) : 1800;
}

function formatClock(totalSeconds: number): string {
  const safe = Math.max(0, totalSeconds);
  const minutes = Math.floor(safe / 60);
  const seconds = safe % 60;
  return `${String(minutes).padStart(2, "0")}:${String(seconds).padStart(2, "0")}`;
}

export default function AdaptiveExamPage({
  params,
}: {
  params: Promise<{ examId: string }>;
}) {
  const router = useRouter();
  const { examId } = React.use(params);

  const [phase, setPhase] = useState<Phase>("loading");
  const [error, setError] = useState<string | null>(null);
  const [exam, setExam] = useState<ExamMeta | null>(null);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [question, setQuestion] = useState<AdaptiveQuestion | null>(null);
  const [progress, setProgress] = useState<AdaptiveProgress | null>(null);
  const [answer, setAnswer] = useState("");
  const [revisions, setRevisions] = useState(0);
  const [result, setResult] = useState<AnswerResponse | null>(null);
  const [theta, setTheta] = useState(0);
  const [liveConfidence, setLiveConfidence] = useState<number | null>(null);
  const [timeLeft, setTimeLeft] = useState<number | null>(null);
  const [sdkActive, setSdkActive] = useState(false);

  const keystrokes = useKeystrokeCapture({ enabled: phase === "answering" });
  const questionStartedAt = useRef<number>(Date.now());
  const examStartedAt = useRef<number>(Date.now());
  const submitting = useRef(false);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);

  // ── Optional TypingDNA SDK ─────────────────────────────────────────────────
  useEffect(() => {
    let active = true;
    loadTypingDna().then((instance) => {
      if (active) setSdkActive(Boolean(instance));
    });
    return () => {
      active = false;
    };
  }, []);

  // ── Start (or resume) the session ──────────────────────────────────────────
  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const session = await startAdaptiveExam(examId, true);
        if (!active) return;
        setExam({
          id: session.exam.id,
          name: session.exam.name,
          moduleCode: session.exam.moduleCode,
          moduleName: session.exam.moduleName,
          duration: session.exam.duration,
          passingMarks: session.exam.passingMarks,
          isAdaptive: session.exam.isAdaptive,
        });
        setSessionId(session.sessionId);
        setQuestion(session.question);
        setProgress(session.progress);
        setTheta(session.theta);
        setTimeLeft(parseDurationSeconds(session.exam.duration));
        questionStartedAt.current = Date.now();
        examStartedAt.current = Date.now();
        keystrokes.reset();
        setPhase("answering");
      } catch (caught) {
        if (!active) return;
        setError(
          caught instanceof ApiError
            ? caught.detail
            : "Could not start this exam.",
        );
        setPhase("error");
      }
    })();
    return () => {
      active = false;
    };
    // `keystrokes` callbacks are stable; excluding it keeps this to one run.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [examId]);

  // ── Finish ─────────────────────────────────────────────────────────────────
  const finish = useCallback(async () => {
    if (!sessionId || submitting.current) return;
    submitting.current = true;
    setPhase("submitting");
    try {
      const report = await finishAdaptiveExam(sessionId);
      // Hand the report to the result page so it renders instantly; it also
      // refetches by attemptId, so a reload still works.
      sessionStorage.setItem(
        `aeg_exam_report_${examId}`,
        JSON.stringify(report),
      );
      setPhase("finished");
      router.push(
        `/student/exam/${examId}/result?attempt=${encodeURIComponent(report.attemptId)}`,
      );
    } catch (caught) {
      submitting.current = false;
      setError(
        caught instanceof ApiError ? caught.detail : "Could not submit this exam.",
      );
      setPhase("error");
    }
  }, [sessionId, examId, router]);

  // ── Countdown ──────────────────────────────────────────────────────────────
  useEffect(() => {
    if (timeLeft === null) return;
    if (phase !== "answering" && phase !== "feedback") return;

    const timer = window.setInterval(() => {
      setTimeLeft((previous) => {
        if (previous === null) return previous;
        if (previous <= 1) {
          window.clearInterval(timer);
          // Auto-submit whatever has been graded so far.
          void finish();
          return 0;
        }
        return previous - 1;
      });
    }, 1000);
    return () => window.clearInterval(timer);
    // `finish` is stable per session; the interval is recreated only on phase
    // changes, not on every tick (the original recreated it constantly).
  }, [phase, timeLeft === null, finish]);

  // ── Live confidence preview ────────────────────────────────────────────────
  useEffect(() => {
    if (phase !== "answering") return;
    const timer = window.setInterval(() => {
      setLiveConfidence(previewConfidence(keystrokes.snapshot()));
    }, 1200);
    return () => window.clearInterval(timer);
  }, [phase, keystrokes]);

  // ── Answering ──────────────────────────────────────────────────────────────
  const chooseOption = (option: string) => {
    if (phase !== "answering") return;
    setAnswer((previous) => {
      if (previous && previous !== option) setRevisions((count) => count + 1);
      return option;
    });
  };

  const submitAnswer = useCallback(async () => {
    if (!sessionId || !question || phase !== "answering") return;
    if (!answer.trim()) return;

    const captured = keystrokes.take();
    const elapsed = Math.max(
      1,
      Math.round((Date.now() - questionStartedAt.current) / 1000),
    );
    const pattern = sdkActive ? getTypingPattern({ type: 2 }) : null;

    setPhase("submitting");
    try {
      const response = await submitAdaptiveAnswer(sessionId, {
        question_id: question.id,
        student_answer: answer,
        time_taken_seconds: elapsed,
        first_keystroke_delay_ms: captured.firstKeystrokeDelayMs,
        revision_count: revisions,
        keystrokes: captured.events,
        typing_pattern: pattern,
      });
      resetPattern();
      setResult(response);
      setProgress(response.progress);
      setTheta(response.ability.theta);
      setLiveConfidence(response.behaviour.confidence);
      setPhase("feedback");
    } catch (caught) {
      setError(
        caught instanceof ApiError
          ? caught.detail
          : "Could not submit that answer.",
      );
      setPhase("error");
    }
  }, [sessionId, question, phase, answer, revisions, keystrokes, sdkActive]);

  const advance = useCallback(() => {
    if (!result) return;
    if (result.isComplete || !result.nextQuestion) {
      void finish();
      return;
    }
    setQuestion(result.nextQuestion);
    setResult(null);
    setAnswer("");
    setRevisions(0);
    setLiveConfidence(null);
    questionStartedAt.current = Date.now();
    keystrokes.reset();
    setPhase("answering");
  }, [result, finish, keystrokes]);

  // Enter advances from the feedback panel — keeps a long exam keyboard-driven.
  useEffect(() => {
    if (phase !== "feedback") return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Enter") {
        event.preventDefault();
        advance();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [phase, advance]);

  const isFreeText = useMemo(() => {
    if (!question) return false;
    return !question.options || question.options.length === 0;
  }, [question]);

  // ── Render ─────────────────────────────────────────────────────────────────

  if (phase === "loading") {
    return (
      <div className="min-h-screen bg-background flex items-center justify-center">
        <div className="flex flex-col items-center gap-4 text-gray-400">
          <Loader2 className="w-10 h-10 animate-spin text-primary-500" />
          <p>Preparing your adaptive exam…</p>
        </div>
      </div>
    );
  }

  if (phase === "error") {
    return (
      <div className="min-h-screen bg-background flex items-center justify-center p-6">
        <Card className="max-w-md text-center">
          <AlertCircle className="w-10 h-10 text-red-400 mx-auto mb-4" />
          <h1 className="text-lg font-semibold text-white mb-2">
            This exam could not continue
          </h1>
          <p className="text-sm text-gray-400 mb-6">{error}</p>
          <div className="flex gap-3 justify-center">
            <Button variant="secondary" onClick={() => router.push("/student/dashboard")}>
              Back to dashboard
            </Button>
            <Button onClick={() => window.location.reload()}>Try again</Button>
          </div>
        </Card>
      </div>
    );
  }

  if (phase === "submitting" && !result) {
    return (
      <div className="min-h-screen bg-background flex items-center justify-center">
        <div className="flex flex-col items-center gap-4 text-gray-400">
          <Loader2 className="w-10 h-10 animate-spin text-primary-500" />
          <p>Marking your exam and analysing your results…</p>
        </div>
      </div>
    );
  }

  const percent = progress?.percent ?? 0;
  const timerCritical = timeLeft !== null && timeLeft < 300;

  return (
    <div className="min-h-screen bg-background flex flex-col">
      {/* Header */}
      <header className="h-16 border-b border-border bg-surface/80 backdrop-blur-md flex items-center justify-between px-4 sm:px-6 sticky top-0 z-20">
        <div className="flex items-center gap-3 min-w-0">
          <div className="font-bold text-white tracking-tight truncate max-w-[10rem] sm:max-w-xs">
            {exam?.name}
          </div>
          {exam?.isAdaptive && (
            <Badge tone="success" icon={<Brain className="w-3.5 h-3.5" />}>
              Adaptive
            </Badge>
          )}
          <Badge
            tone={sdkActive ? "info" : "neutral"}
            icon={<Keyboard className="w-3 h-3" />}
            className="hidden md:inline-flex"
            title={
              sdkActive
                ? "TypingDNA SDK is recording your typing rhythm."
                : "Keystroke timing is captured locally and analysed on the server."
            }
          >
            {sdkActive ? "TypingDNA active" : "Keystroke analysis on"}
          </Badge>
        </div>

        <div className="flex items-center gap-3">
          {timeLeft !== null && (
            <div
              className={`flex items-center gap-2 font-mono text-base sm:text-lg font-bold px-3 py-1 rounded border ${
                timerCritical
                  ? "text-red-400 border-red-500/30 animate-pulse"
                  : "text-white border-border"
              }`}
            >
              <Clock className="w-4 h-4" />
              {formatClock(timeLeft)}
            </div>
          )}
          <Button
            variant="secondary"
            size="sm"
            onClick={() => void finish()}
            disabled={phase === "submitting"}
          >
            Finish
          </Button>
        </div>
      </header>

      {/* Progress */}
      <div className="w-full bg-surface-hover h-1.5">
        <div
          className="bg-primary-500 h-full transition-all duration-500"
          style={{ width: `${percent}%` }}
        />
      </div>

      <main className="flex-1 w-full max-w-6xl mx-auto p-4 sm:p-6 lg:py-10 grid lg:grid-cols-[minmax(0,1fr)_18rem] gap-6">
        {/* ── Question / feedback column ───────────────────────────────────── */}
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2 mb-5">
            <span className="text-sm text-gray-400 font-medium">
              Question {question?.sequenceIndex ?? 1}
              {progress ? ` of up to ${progress.maxQuestions}` : ""}
            </span>
            {question?.difficulty && (
              <Badge tone={DIFFICULTY_TONE[question.difficulty] ?? "warning"}>
                {question.difficulty}
              </Badge>
            )}
            {question?.topic && <Badge>{question.topic}</Badge>}
            <span className="text-xs text-gray-500 ml-auto">
              {question?.marks} mark{question?.marks === 1 ? "" : "s"}
            </span>
          </div>

          <Card className="mb-6">
            <h2 className="text-lg sm:text-xl text-white font-medium leading-relaxed mb-6">
              {question?.text}
            </h2>

            {/* Options */}
            {!isFreeText && (
              <div className="space-y-3">
                {question?.options.map((option, index) => {
                  const selected = answer === option;
                  const revealed = phase === "feedback" && result;
                  const isCorrectOption =
                    revealed && result.feedback.correctAnswer === option;
                  const isWrongChoice =
                    revealed && selected && !result.feedback.isCorrect;

                  let tone =
                    "border-border bg-surface hover:border-gray-500 hover:bg-surface-hover";
                  if (revealed && isCorrectOption) {
                    tone = "border-emerald-500 bg-emerald-500/10";
                  } else if (isWrongChoice) {
                    tone = "border-red-500 bg-red-500/10";
                  } else if (selected) {
                    tone = "border-primary-500 bg-primary-500/10";
                  }

                  return (
                    <button
                      key={index}
                      type="button"
                      onClick={() => chooseOption(option)}
                      disabled={phase !== "answering"}
                      className={`w-full flex items-center gap-4 p-4 rounded-xl border text-left transition-all disabled:cursor-default ${tone}`}
                    >
                      <span
                        className={`w-6 h-6 rounded-full border flex items-center justify-center shrink-0 text-xs font-semibold ${
                          selected
                            ? "border-primary-500 bg-primary-500 text-white"
                            : "border-gray-500 text-gray-500"
                        }`}
                      >
                        {String.fromCharCode(65 + index)}
                      </span>
                      <span
                        className={`text-sm sm:text-base ${
                          selected ? "text-white" : "text-gray-300"
                        }`}
                      >
                        {option}
                      </span>
                      {revealed && isCorrectOption && (
                        <CheckCircle2 className="w-5 h-5 text-emerald-400 ml-auto shrink-0" />
                      )}
                      {isWrongChoice && (
                        <XCircle className="w-5 h-5 text-red-400 ml-auto shrink-0" />
                      )}
                    </button>
                  );
                })}
              </div>
            )}

            {/* Free text */}
            {isFreeText && (
              <textarea
                ref={textareaRef}
                rows={question?.type === "Descriptive" ? 8 : 4}
                placeholder="Type your answer here…"
                value={answer}
                disabled={phase !== "answering"}
                onChange={(event) => setAnswer(event.target.value)}
                className="w-full bg-surface border border-border rounded-xl p-4 text-gray-200 placeholder-gray-600 focus:outline-none focus:ring-2 focus:ring-primary-500/50 focus:border-primary-500 resize-none transition-all disabled:opacity-70"
              />
            )}
          </Card>

          {/* Feedback */}
          {phase === "feedback" && result && (
            <Card
              className={`mb-6 border ${
                result.feedback.isCorrect
                  ? "border-emerald-500/30"
                  : "border-red-500/30"
              }`}
            >
              <div className="flex items-start gap-3 mb-4">
                {result.feedback.isCorrect ? (
                  <CheckCircle2 className="w-6 h-6 text-emerald-400 shrink-0" />
                ) : (
                  <XCircle className="w-6 h-6 text-red-400 shrink-0" />
                )}
                <div className="min-w-0">
                  <p
                    className={`font-semibold ${
                      result.feedback.isCorrect ? "text-emerald-400" : "text-red-400"
                    }`}
                  >
                    {result.feedback.isCorrect ? "Correct" : "Incorrect"}
                    <span className="text-gray-500 font-normal ml-2 text-sm">
                      {result.feedback.marksAwarded} / {result.feedback.maxMarks} marks
                    </span>
                  </p>
                  {!result.feedback.isCorrect && result.feedback.correctAnswer && (
                    <p className="text-sm text-gray-300 mt-1">
                      Correct answer:{" "}
                      <span className="text-white font-medium">
                        {result.feedback.correctAnswer}
                      </span>
                    </p>
                  )}
                  {result.feedback.needsReview && (
                    <p className="text-xs text-amber-400 mt-2">
                      This answer has been flagged for your lecturer to review
                      manually.
                    </p>
                  )}
                </div>
              </div>

              {result.feedback.explanation && (
                <div className="p-3 rounded-lg bg-surface border border-border/60 mb-4">
                  <p className="text-sm text-gray-300 leading-relaxed">
                    {result.feedback.explanation}
                  </p>
                </div>
              )}

              {/* Why this question comes next */}
              {result.adaptive && (
                <div className="p-3 rounded-lg bg-primary-900/20 border border-primary-500/20 flex items-start gap-3">
                  <Brain className="w-4 h-4 text-primary-400 shrink-0 mt-0.5" />
                  <div className="text-xs text-gray-400 leading-relaxed">
                    <span className="font-semibold text-primary-300">
                      {ACTION_COPY[result.adaptive.action]?.label ??
                        "Adjusting difficulty"}
                      :{" "}
                    </span>
                    {result.adaptive.explanation}
                  </div>
                </div>
              )}

              {result.isComplete && (
                <div className="mt-4 p-3 rounded-lg bg-emerald-500/10 border border-emerald-500/20 flex items-start gap-3">
                  <Award className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5" />
                  <p className="text-xs text-gray-300">
                    <span className="font-semibold text-emerald-300">
                      Exam complete.{" "}
                    </span>
                    {result.stopReason}
                  </p>
                </div>
              )}
            </Card>
          )}

          {/* Actions */}
          <div className="flex items-center justify-between gap-3">
            <p className="text-xs text-gray-500 hidden sm:block">
              {phase === "answering"
                ? "Answers are final once submitted — the ability estimate depends on it."
                : "Press Enter to continue."}
            </p>
            {phase === "answering" ? (
              <Button
                onClick={() => void submitAnswer()}
                disabled={!answer.trim()}
                className="flex items-center gap-2 ml-auto"
              >
                Submit answer <ArrowRight className="w-4 h-4" />
              </Button>
            ) : (
              <Button onClick={advance} className="flex items-center gap-2 ml-auto">
                {result?.isComplete ? "See my results" : "Next question"}
                <ArrowRight className="w-4 h-4" />
              </Button>
            )}
          </div>
        </div>

        {/* ── Live telemetry sidebar ───────────────────────────────────────── */}
        <aside className="space-y-4 lg:sticky lg:top-24 lg:self-start">
          <Card className="p-4">
            <h3 className="text-xs font-semibold text-gray-400 uppercase tracking-wide mb-4">
              Live analysis
            </h3>

            <Meter
              label="Ability estimate"
              value={theta + 3}
              max={6}
              hint={theta >= 0 ? `+${theta.toFixed(2)}` : theta.toFixed(2)}
              tone="primary"
              className="mb-4"
            />

            <Meter
              label="Typing confidence"
              value={liveConfidence ?? 50}
              hint={
                liveConfidence === null
                  ? "gathering…"
                  : `${Math.round(liveConfidence)}`
              }
              tone={
                liveConfidence === null
                  ? "info"
                  : toneForScore(liveConfidence)
              }
              className="mb-4"
            />

            {result && (
              <>
                <Meter
                  label="Hesitation"
                  value={result.behaviour.hesitation}
                  invert
                  className="mb-4"
                />
                <Meter
                  label="Stress"
                  value={result.behaviour.stress}
                  invert
                  className="mb-4"
                />
              </>
            )}

            <div className="pt-3 border-t border-border/60 space-y-2 text-xs">
              <div className="flex justify-between text-gray-500">
                <span>Answered</span>
                <span className="text-gray-300 font-mono">
                  {progress?.answered ?? 0}
                </span>
              </div>
              {result && (
                <>
                  <div className="flex justify-between text-gray-500">
                    <span>Confidence band</span>
                    <span className="text-gray-300">
                      {result.behaviour.confidenceBand}
                    </span>
                  </div>
                  <div className="flex justify-between text-gray-500">
                    <span>Typing speed</span>
                    <span className="text-gray-300 font-mono">
                      {Math.round(result.behaviour.wpm)} wpm
                    </span>
                  </div>
                  <div className="flex justify-between text-gray-500">
                    <span>Engine response</span>
                    <span
                      className={`font-mono ${
                        result.withinBudget ? "text-emerald-400" : "text-amber-400"
                      }`}
                    >
                      {Math.round(result.latencyMs)} ms
                    </span>
                  </div>
                </>
              )}
            </div>
          </Card>

          <Card className="p-4">
            <div className="flex items-start gap-2.5">
              <ShieldCheck className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5" />
              <p className="text-xs text-gray-500 leading-relaxed">
                Only the <span className="text-gray-300">timing</span> of your
                keystrokes is recorded — never the characters you type. It is
                encrypted before storage and used to gauge confidence, not to
                mark your answers.
              </p>
            </div>
          </Card>
        </aside>
      </main>
    </div>
  );
}
