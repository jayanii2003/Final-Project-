"use client";

/**
 * Exam result page.
 *
 * Reads the report handed over by the exam runner via `sessionStorage` for an
 * instant first paint, then falls back to fetching by `attemptId` so a reload or
 * a shared link still works. The previous version fell back to *hardcoded demo
 * data* when the API call failed, which meant a broken backend silently showed
 * a student someone else's invented score.
 */

import React, {
  Suspense,
  useCallback,
  useEffect,
  useMemo,
  useState,
} from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import {
  Activity,
  AlertCircle,
  ArrowRight,
  Award,
  BookOpen,
  Brain,
  CheckCircle2,
  Clock,
  Gauge,
  Loader2,
  Target,
  XCircle,
} from "lucide-react";

import { Badge, DIFFICULTY_TONE, GAP_TYPE_TONE, SEVERITY_TONE } from "@/components/Badge";
import { Button } from "@/components/Button";
import { Card } from "@/components/Card";
import { Meter, toneForScore } from "@/components/Meter";
import { ApiError, type ExamReport, type SkillGap, getAttemptDetail } from "@/lib/api";

const GAP_TYPE_COPY: Record<string, string> = {
  knowledge:
    "You answered confidently but incorrectly — a specific misconception is likely in play.",
  fluency:
    "You hesitated and answered incorrectly — the fundamentals need practice.",
  confidence:
    "You answered correctly but hesitantly — your understanding is better than it feels.",
};

function formatDuration(seconds: number): string {
  const safe = Math.max(0, Math.round(seconds));
  const minutes = Math.floor(safe / 60);
  const remainder = safe % 60;
  if (minutes === 0) return `${remainder}s`;
  return `${minutes}m ${String(remainder).padStart(2, "0")}s`;
}

// Split out because `useSearchParams` opts the component out of prerendering and
// must therefore live under a Suspense boundary.
function ResultView({ examId }: { examId: string }) {
  const router = useRouter();
  const searchParams = useSearchParams();
  const attemptId = searchParams.get("attempt");

  const [report, setReport] = useState<ExamReport | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const hydrate = useCallback(async () => {
    // 1. The runner stashes the full report (including skill gaps) on finish.
    try {
      const cached = sessionStorage.getItem(`aeg_exam_report_${examId}`);
      if (cached) {
        const parsed = JSON.parse(cached) as ExamReport;
        if (!attemptId || parsed.attemptId === attemptId) {
          setReport(parsed);
          setLoading(false);
          return;
        }
      }
    } catch {
      /* A corrupt cache entry is not worth surfacing — just refetch. */
    }

    // 2. Otherwise fetch by attempt id (reload, or a link from history).
    if (!attemptId) {
      setError("No attempt was specified for this result.");
      setLoading(false);
      return;
    }
    try {
      const detail = await getAttemptDetail(attemptId);
      setReport({
        attemptId: detail.attemptId,
        sessionId: "",
        examId,
        examName: detail.examName ?? "Exam",
        moduleName: detail.moduleName ?? "",
        moduleCode: detail.moduleCode ?? "",
        score: detail.score ?? 0,
        grade: detail.grade ?? "F",
        isPassed: Boolean(detail.isPassed),
        totalMarksEarned: 0,
        totalMarksPossible: 0,
        questionsAnswered: (detail.responses ?? []).length,
        correctCount: detail.correctCount ?? 0,
        incorrectCount: detail.incorrectCount ?? 0,
        timeTakenSeconds: detail.timeTakenSeconds ?? 0,
        submittedAt: detail.submittedAt ?? "",
        typingMetrics: detail.typingMetrics ?? {
          wpm: 0,
          confidenceScore: 0,
          confidenceBand: "Unknown",
          backspaceCount: 0,
          avgDwellMs: 0,
          avgFlightMs: 0,
          rhythmConsistency: 0,
          hesitationIndex: 0,
          stressIndex: 0,
          correctionRate: 0,
        },
        ability: {
          theta: detail.thetaScore ?? 0,
          thetaStandardError: detail.thetaStandardError ?? 1,
          percentile:
            Math.round(
              (100 / (1 + Math.exp(-1.7 * (detail.thetaScore ?? 0)))) * 10,
            ) / 10,
        },
        responses: (detail.responses ?? []).map((row: Record<string, any>) => ({
          questionId: row.questionId,
          questionText: row.questionText,
          topic: row.topic,
          difficulty: row.difficulty,
          marks: row.marks,
          isCorrect: row.isCorrect,
          marksAwarded: row.marksAwarded,
          studentAnswer: row.studentAnswer,
          correctAnswer: row.correctAnswer,
          explanation: row.explanation,
          timeTakenSeconds: row.timeTakenSeconds,
          confidence: row.confidence,
          sequenceIndex: row.sequenceIndex,
          thetaAfter: null,
        })),
        latencyMs: 0,
      });
    } catch (caught) {
      setError(
        caught instanceof ApiError
          ? caught.detail
          : "Could not load this result.",
      );
    } finally {
      setLoading(false);
    }
  }, [examId, attemptId]);

  useEffect(() => {
    void hydrate();
  }, [hydrate]);

  const gaps: SkillGap[] = useMemo(() => report?.skillGaps ?? [], [report]);
  const gapIds: string[] = useMemo(() => report?.skillGapIds ?? [], [report]);

  const topicBreakdown = useMemo(() => {
    if (!report) return [];
    const byTopic = new Map<
      string,
      { topic: string; correct: number; total: number }
    >();
    for (const response of report.responses) {
      const key = response.topic || "Unknown";
      const bucket = byTopic.get(key) ?? { topic: key, correct: 0, total: 0 };
      bucket.total += 1;
      if (response.isCorrect) bucket.correct += 1;
      byTopic.set(key, bucket);
    }
    return [...byTopic.values()]
      .map((entry) => ({
        ...entry,
        accuracy: entry.total ? (entry.correct / entry.total) * 100 : 0,
      }))
      .sort((a, b) => a.accuracy - b.accuracy);
  }, [report]);

  if (loading) {
    return (
      <div className="flex items-center justify-center py-24">
        <div className="flex flex-col items-center gap-4 text-gray-400">
          <Loader2 className="w-10 h-10 animate-spin text-primary-500" />
          <p>Loading your results…</p>
        </div>
      </div>
    );
  }

  if (error || !report) {
    return (
      <Card className="max-w-md mx-auto text-center mt-16">
        <AlertCircle className="w-10 h-10 text-red-400 mx-auto mb-4" />
        <h1 className="text-lg font-semibold text-white mb-2">
          Result unavailable
        </h1>
        <p className="text-sm text-gray-400 mb-6">{error}</p>
        <Button onClick={() => router.push("/student/history")}>
          View exam history
        </Button>
      </Card>
    );
  }

  const { typingMetrics: typing, ability } = report;

  return (
    <div className="space-y-6 max-w-5xl">
      {/* ── Headline ─────────────────────────────────────────────────────── */}
      <Card className="relative overflow-hidden">
        <div className="flex flex-col sm:flex-row sm:items-center gap-6">
          <div
            className={`w-24 h-24 rounded-2xl flex flex-col items-center justify-center shrink-0 border ${
              report.isPassed
                ? "bg-emerald-500/10 border-emerald-500/30"
                : "bg-red-500/10 border-red-500/30"
            }`}
          >
            <span
              className={`text-3xl font-black ${
                report.isPassed ? "text-emerald-400" : "text-red-400"
              }`}
            >
              {report.grade}
            </span>
            <span className="text-xs text-gray-500 font-mono">
              {report.score.toFixed(1)}%
            </span>
          </div>

          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-2 mb-1 flex-wrap">
              <h1 className="text-xl font-bold text-white truncate">
                {report.examName}
              </h1>
              <Badge tone={report.isPassed ? "success" : "danger"}>
                {report.isPassed ? "Passed" : "Not passed"}
              </Badge>
            </div>
            <p className="text-sm text-gray-400 mb-4">
              {report.moduleName}
              {report.moduleCode ? ` (${report.moduleCode})` : ""} ·{" "}
              {report.submittedAt}
            </p>

            <div className="grid grid-cols-2 sm:grid-cols-4 gap-4 text-sm">
              <div>
                <div className="text-gray-500 text-xs mb-0.5">Correct</div>
                <div className="text-white font-semibold">
                  {report.correctCount} / {report.questionsAnswered}
                </div>
              </div>
              <div>
                <div className="text-gray-500 text-xs mb-0.5">Marks</div>
                <div className="text-white font-semibold">
                  {report.totalMarksEarned || "—"}
                  {report.totalMarksPossible
                    ? ` / ${report.totalMarksPossible}`
                    : ""}
                </div>
              </div>
              <div>
                <div className="text-gray-500 text-xs mb-0.5">Time</div>
                <div className="text-white font-semibold">
                  {formatDuration(report.timeTakenSeconds)}
                </div>
              </div>
              <div>
                <div className="text-gray-500 text-xs mb-0.5">Percentile</div>
                <div className="text-white font-semibold">
                  {ability.percentile.toFixed(0)}
                  <span className="text-gray-500 text-xs">th</span>
                </div>
              </div>
            </div>
          </div>
        </div>
      </Card>

      {/* ── Ability + behaviour ──────────────────────────────────────────── */}
      <div className="grid md:grid-cols-2 gap-6">
        <Card>
          <div className="flex items-center gap-2 mb-5">
            <Target className="w-4 h-4 text-primary-400" />
            <h2 className="font-semibold text-white">Measured ability</h2>
          </div>

          <Meter
            label="Ability estimate (θ)"
            value={ability.theta + 3}
            max={6}
            hint={
              ability.theta >= 0
                ? `+${ability.theta.toFixed(2)}`
                : ability.theta.toFixed(2)
            }
            tone="primary"
            className="mb-5"
          />

          <p className="text-xs text-gray-500 leading-relaxed">
            Your ability was estimated from <em>which</em> questions you answered
            correctly, not just how many — a correct answer on a harder item
            counts for more. The margin of error is ±
            {ability.thetaStandardError.toFixed(2)}; the exam ended once that
            became small enough to be confident.
          </p>
        </Card>

        <Card>
          <div className="flex items-center gap-2 mb-5">
            <Activity className="w-4 h-4 text-primary-400" />
            <h2 className="font-semibold text-white">Typing behaviour</h2>
            <Badge tone={toneForScore(typing.confidenceScore) === "success" ? "success" : "warning"} className="ml-auto">
              {typing.confidenceBand}
            </Badge>
          </div>

          <Meter
            label="Confidence"
            value={typing.confidenceScore}
            className="mb-4"
          />
          <Meter
            label="Hesitation"
            value={typing.hesitationIndex}
            invert
            className="mb-4"
          />
          <Meter label="Stress" value={typing.stressIndex} invert className="mb-4" />

          <div className="grid grid-cols-3 gap-3 pt-3 border-t border-border/60 text-center">
            <div>
              <div className="text-sm font-semibold text-white">
                {Math.round(typing.wpm)}
              </div>
              <div className="text-[0.65rem] text-gray-500 uppercase tracking-wide">
                wpm
              </div>
            </div>
            <div>
              <div className="text-sm font-semibold text-white">
                {Math.round(typing.avgDwellMs)}
              </div>
              <div className="text-[0.65rem] text-gray-500 uppercase tracking-wide">
                dwell ms
              </div>
            </div>
            <div>
              <div className="text-sm font-semibold text-white">
                {typing.backspaceCount}
              </div>
              <div className="text-[0.65rem] text-gray-500 uppercase tracking-wide">
                corrections
              </div>
            </div>
          </div>
        </Card>
      </div>

      {/* ── Skill gaps ───────────────────────────────────────────────────── */}
      {gaps.length > 0 && (
        <Card>
          <div className="flex items-center gap-2 mb-2">
            <Brain className="w-4 h-4 text-primary-400" />
            <h2 className="font-semibold text-white">
              What to work on next
            </h2>
            <Badge tone="primary" className="ml-auto">
              {gaps.length} gap{gaps.length === 1 ? "" : "s"} found
            </Badge>
          </div>
          <p className="text-xs text-gray-500 mb-5">
            Each gap combines your accuracy with how you typed while answering, so
            a lucky guess and a confident mistake are treated differently.
          </p>

          <div className="space-y-3">
            {gaps.map((gap, index) => (
              <div
                key={`${gap.topic}-${index}`}
                className="p-4 rounded-xl bg-surface border border-border/60"
              >
                <div className="flex flex-wrap items-center gap-2 mb-2">
                  <h3 className="font-medium text-white">{gap.topic}</h3>
                  <Badge tone={SEVERITY_TONE[gap.severity] ?? "info"}>
                    {gap.severity}
                  </Badge>
                  <Badge tone={GAP_TYPE_TONE[gap.gapType] ?? "neutral"}>
                    {gap.gapType} gap
                  </Badge>
                  <span className="text-xs text-gray-500 ml-auto font-mono">
                    {gap.questionsCorrect}/{gap.questionsSeen} correct
                  </span>
                </div>

                <p className="text-xs text-gray-400 leading-relaxed mb-3">
                  {GAP_TYPE_COPY[gap.gapType] ?? gap.rationale}
                </p>

                <div className="grid sm:grid-cols-3 gap-3 mb-3">
                  <Meter label="Mastery" value={gap.mastery * 100} />
                  <Meter label="Accuracy" value={gap.accuracy} />
                  <Meter label="Confidence" value={gap.confidence} />
                </div>

                {gapIds[index] && (
                  <Link
                    href={`/student/lessons?gap=${encodeURIComponent(gapIds[index])}`}
                    className="inline-flex items-center gap-1.5 text-xs font-medium text-primary-400 hover:text-primary-300 transition-colors"
                  >
                    <BookOpen className="w-3.5 h-3.5" />
                    Open the micro-lesson for this gap
                    <ArrowRight className="w-3 h-3" />
                  </Link>
                )}
              </div>
            ))}
          </div>
        </Card>
      )}

      {gaps.length === 0 && report.score >= 65 && (
        <Card className="text-center">
          <Award className="w-8 h-8 text-emerald-400 mx-auto mb-3" />
          <h2 className="font-semibold text-white mb-1">
            No skill gaps detected
          </h2>
          <p className="text-sm text-gray-400">
            You answered accurately and confidently across every topic in this
            exam. Try a higher-difficulty assessment to keep stretching.
          </p>
        </Card>
      )}

      {/* ── Topic breakdown ─────────────────────────────────────────────── */}
      {topicBreakdown.length > 0 && (
        <Card>
          <div className="flex items-center gap-2 mb-5">
            <Gauge className="w-4 h-4 text-primary-400" />
            <h2 className="font-semibold text-white">Topic breakdown</h2>
          </div>
          <div className="space-y-4">
            {topicBreakdown.map((entry) => (
              <Meter
                key={entry.topic}
                label={entry.topic}
                value={entry.accuracy}
                hint={`${entry.correct}/${entry.total}`}
              />
            ))}
          </div>
        </Card>
      )}

      {/* ── Question review ─────────────────────────────────────────────── */}
      <Card>
        <div className="flex items-center gap-2 mb-5">
          <Clock className="w-4 h-4 text-primary-400" />
          <h2 className="font-semibold text-white">Question review</h2>
        </div>

        <div className="space-y-3">
          {report.responses.map((response) => (
            <details
              key={response.questionId}
              className="group rounded-xl bg-surface border border-border/60 overflow-hidden"
            >
              <summary className="flex items-start gap-3 p-4 cursor-pointer list-none hover:bg-surface-hover transition-colors">
                {response.isCorrect ? (
                  <CheckCircle2 className="w-5 h-5 text-emerald-400 shrink-0 mt-0.5" />
                ) : (
                  <XCircle className="w-5 h-5 text-red-400 shrink-0 mt-0.5" />
                )}
                <div className="min-w-0 flex-1">
                  <p className="text-sm text-gray-200 leading-snug">
                    {response.questionText}
                  </p>
                  <div className="flex flex-wrap items-center gap-2 mt-2">
                    <Badge
                      tone={DIFFICULTY_TONE[response.difficulty] ?? "warning"}
                    >
                      {response.difficulty}
                    </Badge>
                    <Badge>{response.topic}</Badge>
                    <span className="text-xs text-gray-500 font-mono">
                      {response.marksAwarded}/{response.marks} marks ·{" "}
                      {response.timeTakenSeconds}s
                    </span>
                  </div>
                </div>
              </summary>

              <div className="px-4 pb-4 pt-0 space-y-2 border-t border-border/60 mt-0">
                <div className="pt-3 text-xs">
                  <span className="text-gray-500">Your answer: </span>
                  <span
                    className={
                      response.isCorrect ? "text-emerald-400" : "text-red-400"
                    }
                  >
                    {response.studentAnswer || "(no answer)"}
                  </span>
                </div>
                {!response.isCorrect && response.correctAnswer && (
                  <div className="text-xs">
                    <span className="text-gray-500">Correct answer: </span>
                    <span className="text-emerald-400">
                      {response.correctAnswer}
                    </span>
                  </div>
                )}
                {response.explanation && (
                  <p className="text-xs text-gray-400 leading-relaxed pt-1">
                    {response.explanation}
                  </p>
                )}
                {response.confidence !== null && (
                  <div className="text-xs text-gray-500">
                    Typing confidence while answering:{" "}
                    <span className="text-gray-300 font-mono">
                      {Math.round(response.confidence)}/100
                    </span>
                  </div>
                )}
              </div>
            </details>
          ))}
        </div>
      </Card>

      {/* ── Next steps ──────────────────────────────────────────────────── */}
      <div className="flex flex-wrap gap-3">
        {gaps.length > 0 && (
          <Link href="/student/lessons">
            <Button className="flex items-center gap-2">
              <BookOpen className="w-4 h-4" />
              Start my micro-lessons
            </Button>
          </Link>
        )}
        <Link href="/student/history">
          <Button variant="secondary">Exam history</Button>
        </Link>
        <Link href="/student/dashboard">
          <Button variant="ghost">Back to dashboard</Button>
        </Link>
      </div>
    </div>
  );
}

export default function ExamResultPage({
  params,
}: {
  params: Promise<{ examId: string }>;
}) {
  const { examId } = React.use(params);
  return (
    <Suspense
      fallback={
        <div className="flex items-center justify-center py-24">
          <Loader2 className="w-10 h-10 animate-spin text-primary-500" />
        </div>
      }
    >
      <ResultView examId={examId} />
    </Suspense>
  );
}
