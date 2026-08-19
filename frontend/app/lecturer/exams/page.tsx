"use client";

import React, { useState, useEffect } from 'react';
import { Card } from "@/components/Card";
import { Button } from "@/components/Button";
import { Input } from "@/components/Input";
import Link from "next/link";
import { ApiError, deleteExam, getExams, getModules } from "@/lib/api";
import { AlertCircle, Loader2, Search, Plus, Filter, FileSignature, Target, Activity, Edit2, Copy, Trash2, Calendar } from "lucide-react";

interface ExamRow {
  id: string;
  name: string;
  module: string;
  moduleCode?: string;
  questions: number;
  duration: string;
  totalMarks: number;
  passingMarks: number;
  studentsAssigned: number;
  studentsCompleted: number;
  avgScore: number;
  highScore: number;
  lowScore: number;
  status: string;
  publishedDate: string;
  isAdaptive?: boolean;
}

export default function Examinations() {
  const [search, setSearch] = useState("");
  const [deleteExamId, setDeleteExamId] = useState<string | null>(null);

  // This page previously never called the exams API at all — it rendered three
  // hardcoded examinations regardless of what was actually published.
  const [exams, setExams] = useState<ExamRow[]>([]);
  const [modules, setModules] = useState<any[]>([]);
  const [selectedModule, setSelectedModule] = useState("All Modules");
  const [selectedStatus, setSelectedStatus] = useState("All Status");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;

    async function loadData() {
      try {
        const [liveExams, liveMods] = await Promise.all([
          getExams(),
          getModules(),
        ]);
        if (!active) return;
        setExams(liveExams as unknown as ExamRow[]);
        setModules(liveMods);
        setError(null);
      } catch (caught) {
        if (active) {
          setError(
            caught instanceof ApiError
              ? caught.detail
              : "Could not load examinations.",
          );
        }
      } finally {
        if (active) setLoading(false);
      }
    }

    void loadData();

    const handleSync = () => void loadData();
    window.addEventListener("aeg_modules_updated", handleSync);
    window.addEventListener("storage", handleSync);
    return () => {
      active = false;
      window.removeEventListener("aeg_modules_updated", handleSync);
      window.removeEventListener("storage", handleSync);
    };
  }, []);

  const moduleCodes = Array.from(
    new Set(
      modules
        .map((m) => String(m.code ?? "").trim())
        .filter(Boolean),
    ),
  ).sort();

  const statusOptions = Array.from(
    new Set(exams.map((e) => e.status).filter(Boolean)),
  ).sort();

  const term = search.trim().toLowerCase();
  const filteredExams = exams.filter(e => {
    const matchesSearch =
      !term ||
      e.name.toLowerCase().includes(term) ||
      (e.module || "").toLowerCase().includes(term);
    const matchesModule =
      selectedModule === "All Modules" ||
      e.moduleCode === selectedModule ||
      (e.module || "").includes(selectedModule);
    const matchesStatus =
      selectedStatus === "All Status" || e.status === selectedStatus;
    return matchesSearch && matchesModule && matchesStatus;
  });

  const handleDeleteConfirm = async () => {
    if (!deleteExamId) return;
    try {
      const result = await deleteExam(deleteExamId);
      if (result.archived) {
        // Exams with recorded attempts are archived, not deleted, so students'
        // graded results survive. Reflect the real outcome.
        setExams(prev =>
          prev.map(e =>
            e.id === deleteExamId ? { ...e, status: "Archived" } : e,
          ),
        );
        setError(result.message);
      } else {
        setExams(prev => prev.filter(e => e.id !== deleteExamId));
        setError(null);
      }
    } catch (caught) {
      setError(
        caught instanceof ApiError
          ? caught.detail
          : "That exam could not be removed.",
      );
    } finally {
      setDeleteExamId(null);
    }
  };

  const examToDelete = exams.find(e => e.id === deleteExamId);

  return (
    <div className="space-y-8 animate-in fade-in duration-500 max-w-7xl mx-auto pb-12">
      
      {/* Header & Controls */}
      <div className="flex flex-col md:flex-row justify-between items-start md:items-center gap-4">
        <div>
          <h1 className="text-3xl font-bold text-white tracking-tight">Examinations</h1>
          <p className="text-gray-400 mt-1">Manage, monitor, and analyze all your adaptive examinations.</p>
        </div>
        <Link href="/lecturer/exams/create">
          <Button className="flex items-center gap-2 bg-amber-600 hover:bg-amber-700 text-white">
            <Plus size={16} /> Create Examination
          </Button>
        </Link>
      </div>

      {error && (
        <Card className="p-4 border-amber-500/30">
          <div className="flex items-start gap-3">
            <AlertCircle className="w-5 h-5 text-amber-400 shrink-0 mt-0.5" />
            <p className="text-sm text-gray-300">{error}</p>
          </div>
        </Card>
      )}

      {loading && (
        <Card className="p-12 flex justify-center">
          <Loader2 className="w-8 h-8 animate-spin text-amber-500" />
        </Card>
      )}

      <Card className="p-4 flex flex-col md:flex-row gap-4">
        <div className="relative flex-1">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-5 h-5 text-gray-400" />
          <input 
            type="text" 
            placeholder="Search exams by name or module..." 
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="w-full pl-10 pr-4 py-2.5 bg-surface-hover border border-border rounded-lg text-white placeholder:text-gray-500 focus:outline-none focus:border-amber-500 transition-colors"
          />
        </div>
        <div className="flex gap-2 shrink-0">
          {/* Options come from the modules this lecturer actually owns; they
              were previously three hardcoded codes wired to nothing. */}
          <select
            value={selectedModule}
            onChange={(e) => setSelectedModule(e.target.value)}
            className="px-3 py-2.5 bg-surface-hover border border-border rounded-lg text-white focus:outline-none focus:border-amber-500"
          >
            <option value="All Modules">All Modules</option>
            {moduleCodes.map((code) => (
              <option key={code} value={code}>{code}</option>
            ))}
          </select>
          <select
            value={selectedStatus}
            onChange={(e) => setSelectedStatus(e.target.value)}
            className="px-3 py-2.5 bg-surface-hover border border-border rounded-lg text-white focus:outline-none focus:border-amber-500"
          >
            <option value="All Status">All Status</option>
            {statusOptions.map((status) => (
              <option key={status} value={status}>{status}</option>
            ))}
          </select>
          <div className="flex items-center gap-1.5 px-3 text-xs text-gray-500 whitespace-nowrap">
            <Filter size={16} />
            {filteredExams.length}/{exams.length}
          </div>
        </div>
      </Card>

      <div className="space-y-6">
        {filteredExams.map((exam) => (
          <ExamCard key={exam.id} exam={exam} onDeleteRequest={(id: string) => setDeleteExamId(id)} />
        ))}
      </div>

      {!loading && !error && filteredExams.length === 0 && (
        <Card className="text-center py-16">
          <FileSignature className="w-12 h-12 text-gray-600 mx-auto mb-3" />
          <p className="text-gray-300 text-lg font-medium">
            {exams.length === 0
              ? "No examinations published yet"
              : "No examinations match these filters"}
          </p>
          <p className="text-gray-500 text-sm mt-1">
            {exams.length === 0
              ? "Create an examination to make it available in the Student Portal."
              : "Try clearing the search or filters above."}
          </p>
        </Card>
      )}

      {/* Delete Exam Confirmation Modal */}
      {deleteExamId && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm p-4 animate-in fade-in duration-200">
          <Card className="max-w-md w-full p-6 border-red-500/30 bg-surface">
            <h3 className="text-xl font-bold text-white mb-2">Delete Examination</h3>
            <p className="text-gray-300 text-sm mb-6 leading-relaxed">
              Are you sure you want to delete <span className="font-semibold text-white">{examToDelete?.name}</span>? This action will remove it from the Student Portal.
            </p>
            <div className="flex justify-end gap-3">
              <Button variant="outline" onClick={() => setDeleteExamId(null)}>Cancel</Button>
              <Button className="bg-red-600 hover:bg-red-700 text-white" onClick={handleDeleteConfirm}>Delete</Button>
            </div>
          </Card>
        </div>
      )}
    </div>
  );
}

function ExamCard({ exam, onDeleteRequest }: any) {
  let statusColor = "bg-gray-500/10 text-gray-400 border-gray-500/20";
  let statusDot = "bg-gray-500";
  if (exam.status === "Active") {
    statusColor = "bg-emerald-500/10 text-emerald-400 border-emerald-500/20";
    statusDot = "bg-emerald-500";
  } else if (exam.status === "Upcoming") {
    statusColor = "bg-amber-500/10 text-amber-400 border-amber-500/20";
    statusDot = "bg-amber-500";
  } else if (exam.status === "Completed") {
    statusColor = "bg-blue-500/10 text-blue-400 border-blue-500/20";
    statusDot = "bg-blue-500";
  }

  const participationRate = exam.studentsAssigned > 0 ? Math.round((exam.studentsCompleted / exam.studentsAssigned) * 100) : 0;

  return (
    <Card className="flex flex-col lg:flex-row gap-6 relative overflow-hidden group hover:border-amber-500/50 transition-colors">
      
      {/* Status indicator bar */}
      <div className={`absolute left-0 top-0 bottom-0 w-1 ${statusDot}`} />

      {/* Main Info */}
      <div className="flex-1 space-y-4">
        <div className="flex justify-between items-start">
          <div>
            <div className="flex flex-wrap items-center gap-3 mb-1">
              <h2 className="text-xl font-bold text-white group-hover:text-amber-400 transition-colors">{exam.name}</h2>
              <span className={`px-2 py-0.5 rounded text-xs font-medium border ${statusColor}`}>
                {exam.status}
              </span>
            </div>
            <div className="text-sm text-gray-400">{exam.module}</div>
          </div>
          <div className="flex gap-2">
            <button className="p-1.5 text-gray-400 hover:text-white rounded-lg hover:bg-surface"><Edit2 size={16} /></button>
            <button className="p-1.5 text-gray-400 hover:text-white rounded-lg hover:bg-surface"><Copy size={16} /></button>
            <button onClick={() => onDeleteRequest(exam.id)} className="p-1.5 text-gray-400 hover:text-red-400 rounded-lg hover:bg-red-500/10"><Trash2 size={16} /></button>
          </div>
        </div>

        <div className="flex flex-wrap gap-x-6 gap-y-3 text-xs text-gray-400">
          <div className="flex items-center gap-1.5"><FileSignature className="w-4 h-4 text-amber-500" /> {exam.questions} Questions</div>
          <div className="flex items-center gap-1.5"><Target className="w-4 h-4 text-amber-500" /> {exam.duration}</div>
          <div className="flex items-center gap-1.5"><Activity className="w-4 h-4 text-amber-500" /> Passing: {exam.passingMarks}% ({exam.totalMarks} Marks)</div>
          <div className="flex items-center gap-1.5"><Calendar className="w-4 h-4 text-amber-500" /> Published: {exam.publishedDate}</div>
        </div>

        <div className="flex gap-3 pt-4 border-t border-border">
          <Link href={`/student/exam/${exam.id}`}>
            <Button variant="outline" size="sm">Preview Exam</Button>
          </Link>
          {/* The student result page renders a single named attempt, so it is
              not a lecturer view. Cohort analytics live in Reports. */}
          <Link href={`/lecturer/reports?exam=${encodeURIComponent(exam.id)}`}>
            <Button size="sm" className="bg-amber-600 hover:bg-amber-700 text-white">View Results</Button>
          </Link>
        </div>
      </div>

      {/* Statistics Block */}
      <div className="lg:w-[320px] shrink-0 p-4 bg-surface-hover rounded-xl border border-border grid grid-cols-2 gap-4">
        <div className="col-span-2">
          <div className="flex justify-between text-xs text-gray-400 mb-1">
            <span>Assigned Students</span>
            <span>{exam.studentsAssigned} Enrolled</span>
          </div>
          <div className="flex justify-between text-xs text-gray-400 mb-1">
            <span>Participation</span>
            <span>{participationRate}% ({exam.studentsCompleted}/{exam.studentsAssigned})</span>
          </div>
          <div className="h-1.5 w-full bg-surface rounded-full overflow-hidden">
            <div className={`h-full rounded-full ${statusDot}`} style={{ width: `${participationRate}%` }} />
          </div>
        </div>
        
        <div className="p-3 bg-surface rounded-lg border border-border">
          <div className="text-[10px] text-gray-500 uppercase tracking-wider mb-1">Avg Score</div>
          <div className="text-xl font-bold text-white">{exam.avgScore > 0 ? `${exam.avgScore}%` : '-'}</div>
        </div>
        
        <div className="p-3 bg-surface rounded-lg border border-border">
          <div className="text-[10px] text-gray-500 uppercase tracking-wider mb-1">High / Low</div>
          <div className="text-sm font-bold text-white mt-1">
            <span className="text-emerald-400">{exam.highScore > 0 ? exam.highScore : '-'}</span>
            <span className="text-gray-600 mx-1">/</span>
            <span className="text-red-400">{exam.lowScore > 0 ? exam.lowScore : '-'}</span>
          </div>
        </div>
      </div>
    </Card>
  );
}
