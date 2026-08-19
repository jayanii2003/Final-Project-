"use client";

import React, { useState, useEffect } from 'react';
import { Card } from "@/components/Card";
import { Button } from "@/components/Button";
import Link from "next/link";
import {
  History, Target, CheckCircle2, XCircle, Calendar,
  Keyboard, Loader2, Trophy, ChevronRight, AlertCircle
} from "lucide-react";
import { ApiError, getStudentAttempts } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";

interface Attempt {
  attemptId: string;
  examId: string;
  examName: string;
  moduleName: string;
  score: number;
  grade: string;
  correctCount: number;
  typingConfidence: number;
  timeTakenSeconds: number;
  submittedAt: string;
  status: string;
}

const GRADE_COLORS: Record<string, string> = {
  "A+": "text-emerald-400",
  "A": "text-emerald-400",
  "B": "text-blue-400",
  "C": "text-amber-400",
  "D": "text-orange-400",
  "F": "text-red-400",
};

function formatTime(seconds: number) {
  const m = Math.floor(seconds / 60);
  const s = seconds % 60;
  return `${m}m ${s}s`;
}

function formatDate(dateStr: string) {
  try {
    return new Date(dateStr).toLocaleDateString("en-US", {
      day: "numeric", month: "short", year: "numeric"
    });
  } catch {
    return dateStr;
  }
}

export default function ExamHistory() {
  const { user } = useAuth();
  const [attempts, setAttempts] = useState<Attempt[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!user) return;
    let active = true;

    (async () => {
      try {
        // The signed-in user's real id. This previously read the session cookie
        // from JavaScript (now impossible â€” it is httpOnly) and fell back to a
        // hardcoded "stu-001", so every student saw the same history.
        const data = await getStudentAttempts(user.id);
        if (active) setAttempts(data as unknown as Attempt[]);
      } catch (caught) {
        // An empty history is a legitimate state for a new student; it must not
        // be filled with demo attempts that look like real results.
        if (active) {
          setError(
            caught instanceof ApiError
              ? caught.detail
              : "Could not load your exam history.",
          );
        }
      } finally {
        if (active) setLoading(false);
      }
    })();

    return () => {
      active = false;
    };
  }, [user]);

  const totalPassed = attempts.filter(a => a.score >= 50).length;
  const avgScore = attempts.length
    ? Math.round(attempts.reduce((s, a) => s + a.score, 0) / attempts.length)
    : 0;
  const avgConfidence = attempts.length
    ? Math.round(attempts.reduce((s, a) => s + a.typingConfidence, 0) / attempts.length)
    : 0;

  return (
    <div className="space-y-8 animate-in fade-in duration-500 max-w-5xl mx-auto">

      {/* Header */}
      <div className="flex items-center gap-4">
        <div className="p-3 bg-primary-500/10 rounded-xl border border-primary-500/20 text-primary-500">
          <History className="w-8 h-8" />
        </div>
        <div>
          <h1 className="text-3xl font-bold text-white tracking-tight">Exam History</h1>
          <p className="text-gray-400 mt-1">
            Review your past examinations and AI performance analytics.
          </p>
        </div>
      </div>

      {/* Summary Stats */}
      {!loading && attempts.length > 0 && (
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
          {[
            { label: "Total Exams", value: attempts.length, color: "text-white" },
            { label: "Passed", value: totalPassed, color: "text-emerald-400" },
            { label: "Avg Score", value: `${avgScore}%`, color: "text-primary-400" },
            { label: "Avg Confidence", value: `${avgConfidence}%`, color: "text-amber-400" },
          ].map(({ label, value, color }) => (
            <Card key={label} className="text-center py-5">
              <div className={`text-2xl font-bold ${color}`}>{value}</div>
              <div className="text-xs text-gray-500 mt-1 uppercase tracking-wider">{label}</div>
            </Card>
          ))}
        </div>
      )}

      {/* A failed load must not be presented as "no exams taken" — that reads
          as a factual statement about the student's record. */}
      {error && !loading && (
        <Card className="p-4 border-amber-500/30">
          <div className="flex items-start gap-3">
            <AlertCircle className="w-5 h-5 text-amber-400 shrink-0 mt-0.5" />
            <div>
              <p className="text-sm text-gray-200 font-medium">
                Your history could not be loaded
              </p>
              <p className="text-sm text-gray-400 mt-0.5">{error}</p>
            </div>
          </div>
        </Card>
      )}

      {/* Attempts List */}
      {loading ? (
        <div className="flex justify-center py-20">
          <Loader2 className="w-8 h-8 animate-spin text-primary-500" />
        </div>
      ) : error ? null : attempts.length === 0 ? (
        <Card className="text-center py-16">
          <Trophy className="w-12 h-12 text-gray-600 mx-auto mb-3" />
          <p className="text-gray-400 text-lg font-medium">No exams taken yet</p>
          <p className="text-gray-600 text-sm mt-1">Complete an exam to see your results here.</p>
        </Card>
      ) : (
        <div className="space-y-5">
          {attempts.map(attempt => {
            const isPassed = attempt.score >= 50;
            const gradeColor = GRADE_COLORS[attempt.grade] || "text-white";
            return (
              <Card
                key={attempt.attemptId}
                className="flex flex-col md:flex-row gap-6 relative overflow-hidden group hover:border-primary-500/50 transition-all"
              >
                {/* Side indicator */}
                <div className={`absolute left-0 top-0 bottom-0 w-1 rounded-l-xl ${isPassed ? 'bg-emerald-500' : 'bg-red-500'}`} />

                <div className="flex-1 space-y-4 pl-3">
                  <div>
                    <div className="flex flex-wrap items-center gap-2 mb-0.5">
                      <h2 className="text-lg font-bold text-white group-hover:text-primary-400 transition-colors">
                        {attempt.examName}
                      </h2>
                    </div>
                    <div className="text-sm text-primary-400 font-medium">{attempt.moduleName}</div>
                  </div>

                  <div className="flex flex-wrap gap-x-6 gap-y-2 text-sm text-gray-400">
                    <div className="flex items-center gap-1.5">
                      <Calendar className="w-4 h-4" /> {formatDate(attempt.submittedAt)}
                    </div>
                    <div className="flex items-center gap-1.5">
                      <Target className="w-4 h-4" /> {formatTime(attempt.timeTakenSeconds)}
                    </div>
                    <div className="flex items-center gap-1.5">
                      <Keyboard className="w-4 h-4" />
                      AI Confidence: <span className="text-amber-400 font-medium ml-1">{attempt.typingConfidence}%</span>
                    </div>
                    <div className={`flex items-center gap-1.5 font-medium ${isPassed ? 'text-emerald-400' : 'text-red-400'}`}>
                      {isPassed ? <CheckCircle2 className="w-4 h-4" /> : <XCircle className="w-4 h-4" />}
                      {isPassed ? "Passed" : "Not Passed"}
                    </div>
                  </div>

                  <div className="pt-3 border-t border-border">
                    {/* The attempt id is required — the result page loads a
                        specific attempt, and without it the link renders
                        "Result unavailable". */}
                    <Link
                      href={`/student/exam/${attempt.examId}/result?attempt=${encodeURIComponent(attempt.attemptId)}`}
                    >
                      <Button size="sm" className="flex items-center gap-2">
                        View Full Report <ChevronRight className="w-4 h-4" />
                      </Button>
                    </Link>
                  </div>
                </div>

                {/* Score Block */}
                <div className="shrink-0 flex items-center justify-center p-6 bg-surface-hover rounded-xl border border-border min-w-[130px]">
                  <div className="text-center space-y-1">
                    <div className="text-xs text-gray-500 uppercase tracking-widest">Score</div>
                    <div className="text-4xl font-black text-white">
                      {Math.round(attempt.score)}<span className="text-lg text-gray-500 font-medium">%</span>
                    </div>
                    <div className={`text-lg font-bold ${gradeColor}`}>Grade {attempt.grade}</div>
                  </div>
                </div>
              </Card>
            );
          })}
        </div>
      )}
    </div>
  );
}

