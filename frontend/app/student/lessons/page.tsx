"use client";

/**
 * Micro-lessons — the remediation half of the feedback loop.
 *
 * Lessons are generated on demand by the RAG engine and cached server-side, so
 * opening a gap for the first time synthesises a lesson grounded in the module's
 * own material and every later visit is instant. The citation list is shown
 * rather than hidden: a student should be able to see which lecture a claim came
 * from, and an instructor should be able to audit what the system taught.
 */

import React, {
  Suspense,
  useCallback,
  useEffect,
  useMemo,
  useState,
} from "react";
import { useSearchParams } from "next/navigation";
import {
  AlertCircle,
  BookOpen,
  Brain,
  CheckCircle2,
  ChevronRight,
  Clock,
  FileText,
  Lightbulb,
  Loader2,
  Quote,
  RefreshCw,
  Sparkles,
  Star,
  Target,
  XCircle,
} from "lucide-react";

import { Badge, GAP_TYPE_TONE, SEVERITY_TONE } from "@/components/Badge";
import { Button } from "@/components/Button";
import { Card } from "@/components/Card";
import { Markdown } from "@/components/Markdown";
import { Meter } from "@/components/Meter";
import {
  ApiError,
  type MicroLesson,
  answerPractice,
  getLessonForGap,
  getStudentLessons,
  markLessonViewed,
  rateLesson,
} from "@/lib/api";
import { useAuth } from "@/lib/auth-context";

interface PendingGap {
  id: string;
  topic: string;
  moduleCode: string | null;
  severity: string;
  gapType: string;
  mastery: number;
  accuracy: number;
  confidence: number;
  detectedAt: string;
  hasLesson: boolean;
}

interface PracticeState {
  answer: string;
  result?: {
    isCorrect: boolean;
    correctAnswer: string | null;
    explanation: string | null;
    feedback: string;
    gapClosed: boolean;
  };
  submitting?: boolean;
}

// `useSearchParams` bails out of prerendering, so the reading component must sit
// under a Suspense boundary — provided by the default export at the bottom.
function LessonsView() {
  const { user, loading: authLoading } = useAuth();
  const searchParams = useSearchParams();
  const requestedGap = searchParams.get("gap");

  const [gaps, setGaps] = useState<PendingGap[]>([]);
  const [lessons, setLessons] = useState<MicroLesson[]>([]);
  const [counts, setCounts] = useState({ total: 0, unread: 0, openGaps: 0 });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [activeGapId, setActiveGapId] = useState<string | null>(null);
  const [lesson, setLesson] = useState<MicroLesson | null>(null);
  const [lessonLoading, setLessonLoading] = useState(false);
  const [lessonError, setLessonError] = useState<string | null>(null);
  const [wasGenerated, setWasGenerated] = useState(false);
  const [practice, setPractice] = useState<Record<string, PracticeState>>({});
  const [rating, setRating] = useState<number | null>(null);

  // ── Library ────────────────────────────────────────────────────────────────
  const loadLibrary = useCallback(async () => {
    if (!user) return;
    try {
      const data = await getStudentLessons(user.id);
      setGaps(data.pendingGaps);
      setLessons(data.lessons);
      setCounts(data.counts);
      setError(null);
    } catch (caught) {
      setError(
        caught instanceof ApiError
          ? caught.detail
          : "Could not load your lessons.",
      );
    } finally {
      setLoading(false);
    }
  }, [user]);

  useEffect(() => {
    if (!authLoading && user) void loadLibrary();
    if (!authLoading && !user) setLoading(false);
  }, [authLoading, user, loadLibrary]);

  // ── Lesson loading ─────────────────────────────────────────────────────────
  const openGap = useCallback(async (gapId: string, regenerate = false) => {
    setActiveGapId(gapId);
    setLessonLoading(true);
    setLessonError(null);
    setLesson(null);
    setPractice({});
    setRating(null);
    try {
      const response = await getLessonForGap(gapId, regenerate);
      setLesson(response.lesson);
      setWasGenerated(!response.cached);
      setRating(response.lesson.helpfulRating ?? null);
      if (!response.lesson.viewed) {
        markLessonViewed(response.lesson.id)
          .then(() => loadLibrary())
          .catch(() => undefined);
      }
    } catch (caught) {
      setLessonError(
        caught instanceof ApiError
          ? caught.detail
          : "Could not generate this lesson.",
      );
    } finally {
      setLessonLoading(false);
    }
  }, [loadLibrary]);

  // Deep link from the result page, or default to the most severe open gap.
  useEffect(() => {
    if (activeGapId || loading) return;
    if (requestedGap) {
      void openGap(requestedGap);
      return;
    }
    if (gaps.length > 0) void openGap(gaps[0].id);
  }, [activeGapId, loading, requestedGap, gaps, openGap]);

  // ── Practice ───────────────────────────────────────────────────────────────
  const submitPractice = async (questionId: string) => {
    const state = practice[questionId];
    if (!state?.answer?.trim() || state.result) return;

    setPractice((previous) => ({
      ...previous,
      [questionId]: { ...state, submitting: true },
    }));
    try {
      const response = await answerPractice(questionId, state.answer);
      setPractice((previous) => ({
        ...previous,
        [questionId]: { answer: state.answer, result: response },
      }));
      if (response.gapClosed) void loadLibrary();
    } catch (caught) {
      setPractice((previous) => ({
        ...previous,
        [questionId]: {
          ...state,
          submitting: false,
          result: {
            isCorrect: false,
            correctAnswer: null,
            explanation: null,
            feedback:
              caught instanceof ApiError
                ? caught.detail
                : "Could not check that answer.",
            gapClosed: false,
          },
        },
      }));
    }
  };

  const rate = async (value: number) => {
    if (!lesson) return;
    setRating(value);
    await rateLesson(lesson.id, value).catch(() => undefined);
  };

  const activeGap = useMemo(
    () => gaps.find((gap) => gap.id === activeGapId) ?? null,
    [gaps, activeGapId],
  );

  // ── Render ─────────────────────────────────────────────────────────────────

  if (authLoading || loading) {
    return (
      <div className="flex items-center justify-center py-24">
        <Loader2 className="w-10 h-10 animate-spin text-primary-500" />
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white mb-1">Micro-lessons</h1>
        <p className="text-sm text-gray-400">
          Short, targeted lessons generated from your course material for the
          exact gaps your exams revealed.
        </p>
      </div>

      {error && (
        <Card className="border-red-500/30">
          <div className="flex items-start gap-3">
            <AlertCircle className="w-5 h-5 text-red-400 shrink-0 mt-0.5" />
            <p className="text-sm text-gray-300">{error}</p>
          </div>
        </Card>
      )}

      {/* Summary */}
      <div className="grid grid-cols-3 gap-4">
        {[
          { label: "Open gaps", value: counts.openGaps, icon: Target },
          { label: "Lessons", value: counts.total, icon: BookOpen },
          { label: "Unread", value: counts.unread, icon: Sparkles },
        ].map(({ label, value, icon: Icon }) => (
          <Card key={label} className="p-4">
            <Icon className="w-4 h-4 text-primary-400 mb-2" />
            <div className="text-2xl font-bold text-white">{value}</div>
            <div className="text-xs text-gray-500">{label}</div>
          </Card>
        ))}
      </div>

      {gaps.length === 0 && lessons.length === 0 ? (
        <Card className="text-center py-12">
          <CheckCircle2 className="w-10 h-10 text-emerald-400 mx-auto mb-4" />
          <h2 className="font-semibold text-white mb-1">Nothing to remediate</h2>
          <p className="text-sm text-gray-400 max-w-md mx-auto">
            No skill gaps have been detected yet. Complete an adaptive exam and
            any weak areas will appear here as targeted lessons.
          </p>
        </Card>
      ) : (
        <div className="grid lg:grid-cols-[17rem_minmax(0,1fr)] gap-6 items-start">
          {/* ── Gap list ─────────────────────────────────────────────────── */}
          <nav className="space-y-2 lg:sticky lg:top-6">
            <h2 className="text-xs font-semibold text-gray-500 uppercase tracking-wide px-1 mb-2">
              Your gaps
            </h2>
            {gaps.map((gap) => {
              const active = gap.id === activeGapId;
              return (
                <button
                  key={gap.id}
                  type="button"
                  onClick={() => void openGap(gap.id)}
                  className={`w-full text-left p-3 rounded-xl border transition-all ${
                    active
                      ? "border-primary-500/40 bg-primary-500/10"
                      : "border-border bg-surface hover:border-gray-600 hover:bg-surface-hover"
                  }`}
                >
                  <div className="flex items-center gap-2 mb-1.5">
                    <span
                      className={`text-sm font-medium truncate ${
                        active ? "text-white" : "text-gray-300"
                      }`}
                    >
                      {gap.topic}
                    </span>
                    <ChevronRight
                      className={`w-3.5 h-3.5 ml-auto shrink-0 ${
                        active ? "text-primary-400" : "text-gray-600"
                      }`}
                    />
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    <Badge tone={SEVERITY_TONE[gap.severity] ?? "info"}>
                      {gap.severity}
                    </Badge>
                    <Badge tone={GAP_TYPE_TONE[gap.gapType] ?? "neutral"}>
                      {gap.gapType}
                    </Badge>
                  </div>
                  <Meter
                    value={gap.mastery * 100}
                    label="Mastery"
                    className="mt-2.5"
                  />
                </button>
              );
            })}

            {gaps.length === 0 && (
              <p className="text-xs text-gray-500 px-1">
                All gaps closed — well done.
              </p>
            )}
          </nav>

          {/* ── Lesson ───────────────────────────────────────────────────── */}
          <div className="min-w-0 space-y-6">
            {lessonLoading && (
              <Card className="py-16 text-center">
                <Loader2 className="w-8 h-8 animate-spin text-primary-500 mx-auto mb-4" />
                <p className="text-sm text-gray-400">
                  Retrieving your course material and writing a lesson…
                </p>
              </Card>
            )}

            {lessonError && !lessonLoading && (
              <Card className="border-red-500/30">
                <div className="flex items-start gap-3">
                  <AlertCircle className="w-5 h-5 text-red-400 shrink-0 mt-0.5" />
                  <div>
                    <p className="text-sm text-gray-300 mb-3">{lessonError}</p>
                    {activeGapId && (
                      <Button
                        size="sm"
                        variant="secondary"
                        onClick={() => void openGap(activeGapId, true)}
                      >
                        Try again
                      </Button>
                    )}
                  </div>
                </div>
              </Card>
            )}

            {lesson && !lessonLoading && (
              <>
                <Card>
                  <div className="flex items-start justify-between gap-4 mb-4">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2 mb-2">
                        <Badge tone="primary" icon={<Brain className="w-3 h-3" />}>
                          {lesson.topic}
                        </Badge>
                        {lesson.grounded && (
                          <Badge
                            tone="success"
                            icon={<FileText className="w-3 h-3" />}
                            title="Every claim is drawn from your uploaded course material."
                          >
                            Grounded in course material
                          </Badge>
                        )}
                        <Badge icon={<Clock className="w-3 h-3" />}>
                          ~{lesson.estimatedMinutes} min
                        </Badge>
                      </div>
                      <h2 className="text-xl font-bold text-white">
                        {lesson.title}
                      </h2>
                      {lesson.summary && (
                        <p className="text-sm text-gray-400 mt-1.5 leading-relaxed">
                          {lesson.summary}
                        </p>
                      )}
                    </div>
                    {activeGapId && (
                      <button
                        type="button"
                        onClick={() => void openGap(activeGapId, true)}
                        title="Generate a fresh lesson"
                        className="p-2 rounded-lg text-gray-500 hover:text-primary-400 hover:bg-surface-hover transition-colors shrink-0"
                      >
                        <RefreshCw className="w-4 h-4" />
                      </button>
                    )}
                  </div>

                  {activeGap && (
                    <div className="grid sm:grid-cols-3 gap-3 p-3 rounded-lg bg-surface border border-border/60 mb-5">
                      <Meter label="Mastery" value={activeGap.mastery * 100} />
                      <Meter label="Accuracy" value={activeGap.accuracy} />
                      <Meter label="Confidence" value={activeGap.confidence} />
                    </div>
                  )}

                  <Markdown content={lesson.content} />

                  {lesson.keyPoints.length > 0 && (
                    <div className="mt-6 p-4 rounded-xl bg-primary-900/15 border border-primary-500/20">
                      <div className="flex items-center gap-2 mb-3">
                        <Lightbulb className="w-4 h-4 text-primary-400" />
                        <h3 className="text-sm font-semibold text-primary-300">
                          Key points
                        </h3>
                      </div>
                      <ul className="space-y-2">
                        {lesson.keyPoints.map((point, index) => (
                          <li
                            key={index}
                            className="flex gap-2.5 text-sm text-gray-300 leading-relaxed"
                          >
                            <span className="text-primary-500 font-mono text-xs mt-0.5 shrink-0">
                              {String(index + 1).padStart(2, "0")}
                            </span>
                            {point}
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {lesson.workedExample && (
                    <div className="mt-4 p-4 rounded-xl bg-surface border border-border/60">
                      <h3 className="text-sm font-semibold text-white mb-2">
                        Worked example
                      </h3>
                      <Markdown content={lesson.workedExample} />
                    </div>
                  )}

                  {lesson.commonMistakes.length > 0 && (
                    <div className="mt-4 p-4 rounded-xl bg-amber-500/5 border border-amber-500/20">
                      <h3 className="text-sm font-semibold text-amber-400 mb-2">
                        Watch out for
                      </h3>
                      <ul className="space-y-1.5">
                        {lesson.commonMistakes.map((mistake, index) => (
                          <li
                            key={index}
                            className="text-sm text-gray-300 flex gap-2 leading-relaxed"
                          >
                            <XCircle className="w-3.5 h-3.5 text-amber-500 shrink-0 mt-0.5" />
                            {mistake}
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {/* Provenance */}
                  {lesson.citations.length > 0 && (
                    <details className="mt-5 group">
                      <summary className="flex items-center gap-2 text-xs text-gray-500 cursor-pointer hover:text-gray-300 transition-colors list-none">
                        <Quote className="w-3.5 h-3.5" />
                        Sources ({lesson.citations.length}) — where this lesson
                        came from
                        <ChevronRight className="w-3 h-3 group-open:rotate-90 transition-transform" />
                      </summary>
                      <div className="mt-3 space-y-2">
                        {lesson.citations.map((citation) => (
                          <div
                            key={citation.chunkId}
                            className="p-3 rounded-lg bg-surface border border-border/60"
                          >
                            <div className="flex items-center gap-2 mb-1.5">
                              <Badge tone="neutral">{citation.sourceType}</Badge>
                              <span className="text-xs text-gray-400 truncate">
                                {citation.title || citation.topic || "Course material"}
                              </span>
                            </div>
                            <p className="text-xs text-gray-500 leading-relaxed">
                              {citation.excerpt}
                            </p>
                          </div>
                        ))}
                      </div>
                    </details>
                  )}

                  {/* Attribution */}
                  <div className="mt-5 pt-4 border-t border-border/60 flex flex-wrap items-center gap-x-4 gap-y-2 text-xs text-gray-600">
                    <span>
                      Generated by{" "}
                      <span className="text-gray-400">{lesson.generator}</span>
                      {wasGenerated ? " just now" : " earlier"} in{" "}
                      {lesson.generationMs < 1
                        ? "<1"
                        : Math.round(lesson.generationMs)}
                      ms
                    </span>
                    <div className="flex items-center gap-1 ml-auto">
                      <span className="mr-1">Helpful?</span>
                      {[1, 2, 3, 4, 5].map((value) => (
                        <button
                          key={value}
                          type="button"
                          onClick={() => void rate(value)}
                          aria-label={`Rate ${value} out of 5`}
                          className="p-0.5 transition-transform hover:scale-110"
                        >
                          <Star
                            className={`w-3.5 h-3.5 ${
                              rating !== null && value <= rating
                                ? "text-amber-400 fill-amber-400"
                                : "text-gray-600"
                            }`}
                          />
                        </button>
                      ))}
                    </div>
                  </div>
                </Card>

                {/* Practice */}
                {lesson.practiceQuestions && lesson.practiceQuestions.length > 0 && (
                  <Card>
                    <div className="flex items-center gap-2 mb-1">
                      <Target className="w-4 h-4 text-primary-400" />
                      <h3 className="font-semibold text-white">
                        Practice what you just read
                      </h3>
                    </div>
                    <p className="text-xs text-gray-500 mb-5">
                      Answer all of these correctly to close this gap.
                    </p>

                    <div className="space-y-4">
                      {lesson.practiceQuestions.map((question, index) => {
                        const state = practice[question.id] ?? { answer: "" };
                        const answered = Boolean(state.result);

                        return (
                          <div
                            key={question.id}
                            className="p-4 rounded-xl bg-surface border border-border/60"
                          >
                            <p className="text-sm text-gray-200 mb-3 leading-snug">
                              <span className="text-gray-500 font-mono text-xs mr-2">
                                {String(index + 1).padStart(2, "0")}
                              </span>
                              {question.text}
                            </p>

                            {question.options.length > 0 ? (
                              <div className="space-y-2">
                                {question.options.map((option) => {
                                  const selected = state.answer === option;
                                  const isAnswer =
                                    answered &&
                                    state.result?.correctAnswer === option;
                                  const isWrong =
                                    answered &&
                                    selected &&
                                    !state.result?.isCorrect;

                                  let tone =
                                    "border-border hover:border-gray-500 hover:bg-surface-hover";
                                  if (isAnswer) {
                                    tone = "border-emerald-500 bg-emerald-500/10";
                                  } else if (isWrong) {
                                    tone = "border-red-500 bg-red-500/10";
                                  } else if (selected) {
                                    tone = "border-primary-500 bg-primary-500/10";
                                  }

                                  return (
                                    <button
                                      key={option}
                                      type="button"
                                      disabled={answered}
                                      onClick={() =>
                                        setPractice((previous) => ({
                                          ...previous,
                                          [question.id]: { answer: option },
                                        }))
                                      }
                                      className={`w-full text-left px-3 py-2 rounded-lg border text-sm text-gray-300 transition-all disabled:cursor-default ${tone}`}
                                    >
                                      {option}
                                    </button>
                                  );
                                })}
                              </div>
                            ) : (
                              <input
                                type="text"
                                value={state.answer}
                                disabled={answered}
                                placeholder="Type your answer…"
                                onChange={(event) =>
                                  setPractice((previous) => ({
                                    ...previous,
                                    [question.id]: { answer: event.target.value },
                                  }))
                                }
                                className="w-full px-3 py-2 rounded-lg bg-surface border border-border text-sm text-gray-200 placeholder-gray-600 focus:outline-none focus:ring-2 focus:ring-primary-500/50 focus:border-primary-500 disabled:opacity-70"
                              />
                            )}

                            {!answered && (
                              <Button
                                size="sm"
                                variant="secondary"
                                className="mt-3"
                                disabled={!state.answer.trim() || state.submitting}
                                onClick={() => void submitPractice(question.id)}
                              >
                                {state.submitting ? (
                                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                                ) : (
                                  "Check answer"
                                )}
                              </Button>
                            )}

                            {answered && state.result && (
                              <div
                                className={`mt-3 p-3 rounded-lg border text-xs leading-relaxed ${
                                  state.result.isCorrect
                                    ? "bg-emerald-500/10 border-emerald-500/25 text-emerald-300"
                                    : "bg-red-500/10 border-red-500/25 text-red-300"
                                }`}
                              >
                                <div className="flex items-center gap-1.5 font-medium mb-1">
                                  {state.result.isCorrect ? (
                                    <CheckCircle2 className="w-3.5 h-3.5" />
                                  ) : (
                                    <XCircle className="w-3.5 h-3.5" />
                                  )}
                                  {state.result.feedback}
                                </div>
                                {state.result.explanation && (
                                  <p className="text-gray-400 mt-1.5">
                                    {state.result.explanation}
                                  </p>
                                )}
                                {state.result.gapClosed && (
                                  <p className="text-emerald-400 font-medium mt-2">
                                    Gap closed — nice work.
                                  </p>
                                )}
                              </div>
                            )}
                          </div>
                        );
                      })}
                    </div>
                  </Card>
                )}
              </>
            )}

            {/* Previously generated lessons */}
            {lessons.length > 0 && (
              <Card>
                <h3 className="text-sm font-semibold text-white mb-4">
                  Your lesson library
                </h3>
                <div className="space-y-2">
                  {lessons.map((entry) => (
                    <button
                      key={entry.id}
                      type="button"
                      onClick={() =>
                        entry.skillGapId && void openGap(entry.skillGapId)
                      }
                      disabled={!entry.skillGapId}
                      className="w-full flex items-center gap-3 p-3 rounded-lg bg-surface border border-border/60 hover:border-gray-600 transition-colors text-left disabled:opacity-60 disabled:cursor-default"
                    >
                      <BookOpen className="w-4 h-4 text-primary-400 shrink-0" />
                      <div className="min-w-0 flex-1">
                        <p className="text-sm text-gray-200 truncate">
                          {entry.title}
                        </p>
                        <p className="text-xs text-gray-500">
                          {entry.topic} · {entry.createdAt}
                        </p>
                      </div>
                      {!entry.viewed && <Badge tone="primary">New</Badge>}
                    </button>
                  ))}
                </div>
              </Card>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

export default function LessonsPage() {
  return (
    <Suspense
      fallback={
        <div className="flex items-center justify-center py-24">
          <Loader2 className="w-10 h-10 animate-spin text-primary-500" />
        </div>
      }
    >
      <LessonsView />
    </Suspense>
  );
}
