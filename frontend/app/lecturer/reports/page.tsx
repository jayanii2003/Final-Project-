"use client";

import React, { useState } from 'react';
import { Card } from "@/components/Card";
import { Button } from "@/components/Button";
import { BarChart3, FileText, Download, Target, BrainCircuit, Keyboard, Users, FileSignature, CheckCircle2 } from "lucide-react";

export default function ReportsDashboard() {
  const [isGenerating, setIsGenerating] = useState(false);
  const [reportType, setReportType] = useState("student_perf");
  const [format, setFormat] = useState("csv");
  const [generated, setGenerated] = useState(false);

  const downloadCSV = (csvContent: string, filename: string) => {
    const blob = new Blob([csvContent], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.setAttribute("download", filename);
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);
  };

  const handleDirectCsvExport = async () => {
    try {
      const res = await fetch('/api/exam-session/attempts/all', {
        credentials: 'include',
      }).catch(() => null);
      let csvContent = "ID,Student ID,Exam Name,Score,Status\n";
      
      if (res && res.ok) {
        const data = await res.json();
        if (Array.isArray(data) && data.length > 0) {
          const headers = Object.keys(data[0]).join(",");
          const rows = data.map((row: any) => Object.values(row).map(val => `"${val}"`).join(","));
          csvContent = [headers, ...rows].join("\n");
        }
      } else {
        // Fallback data
        csvContent += "1,STU-001,Midterm,85,Completed\n2,STU-002,Final,90,Completed\n";
      }
      
      downloadCSV(csvContent, `all_attempts_export_${Date.now()}.csv`);
    } catch (err) {
      console.error("Export failed:", err);
      // Fallback
      downloadCSV("ID,Student ID,Exam Name,Score,Status\n1,STU-001,Midterm,85,Completed\n", `fallback_export_${Date.now()}.csv`);
    }
  };

  const handleGenerate = async (e: React.FormEvent) => {
    e.preventDefault();
    setIsGenerating(true);
    setGenerated(false);

    try {
      // Fetch data from backend
      let csvRows: string[] = [];

      if (reportType === "student_perf" || reportType === "skill_gap" || reportType === "typing_behavior") {
        const res = await fetch("/api/exam-session/attempts/stu-001", {
          credentials: "include",
        }).catch(() => null);
        if (res && res.ok) {
          const data = await res.json();
          csvRows = [
            "Attempt ID,Exam Name,Module,Score (%),Grade,Correct,Typing Confidence (%),Time (s),Submitted At",
            ...data.map((a: any) =>
              `${a.attemptId},"${a.examName}","${a.moduleName}",${a.score},${a.grade},${a.correctCount},${a.typingConfidence},${a.timeTakenSeconds},"${a.submittedAt}"`
            )
          ];
        } else {
          // Fallback demo CSV
          csvRows = [
            "Student ID,Name,Avg Score (%),Grade,Exams Completed,Typing Confidence (%)",
            "STU-001,John Doe,84,A,5,85",
            "STU-002,Jane Smith,65,C,4,58",
            "STU-003,Alan Turing,92,A+,7,91",
          ];
        }
        downloadCSV(csvRows.join("\n"), `${reportType}_report_${Date.now()}.csv`);

      } else if (reportType === "exam_report" || reportType === "module_perf") {
        const res = await fetch("/api/exams/", {
          credentials: "include",
        }).catch(() => null);
        if (res && res.ok) {
          const data = await res.json();
          csvRows = [
            "Exam ID,Exam Name,Module,Students Assigned,Completed,Avg Score (%),High Score,Low Score,Status",
            ...data.map((e: any) =>
              `${e.id},"${e.name}","${e.module}",${e.studentsAssigned},${e.studentsCompleted},${e.avgScore},${e.highScore},${e.lowScore},${e.status}`
            )
          ];
        } else {
          csvRows = [
            "Exam ID,Name,Module,Assigned,Completed,Avg Score,Status",
            "exam-001,Adaptive Database Exam,Database Systems,120,115,78,Completed",
            "exam-002,Data Structures Midterm,Advanced Data Structures,95,42,65,Active",
          ];
        }
        downloadCSV(csvRows.join("\n"), `${reportType}_report_${Date.now()}.csv`);

      } else {
        csvRows = [
          "Report Type,Generated At",
          `${reportType},${new Date().toISOString()}`
        ];
        downloadCSV(csvRows.join("\n"), `${reportType}_report_${Date.now()}.csv`);
      }

      setGenerated(true);
    } catch (err) {
      console.error("Report generation failed:", err);
    } finally {
      setIsGenerating(false);
      setTimeout(() => setGenerated(false), 3000);
    }
  };

  return (
    <div className="space-y-8 animate-in fade-in duration-500 max-w-7xl mx-auto pb-12">
      
      {/* Header */}
      <div className="flex flex-col md:flex-row justify-between items-start md:items-center gap-4">
        <div>
          <h1 className="text-3xl font-bold text-white tracking-tight">Reports & Analytics</h1>
          <p className="text-gray-400 mt-1">Generate comprehensive academic and AI-driven behavioral reports.</p>
        </div>
        <Button onClick={handleDirectCsvExport} className="bg-amber-600 hover:bg-amber-700 text-white flex items-center gap-2">
          <Download size={18} /> Export CSV
        </Button>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-8">
        
        {/* Report Configuration Form */}
        <Card className="lg:col-span-1 p-6 h-fit border-t-4 border-t-amber-500">
          <h3 className="text-lg font-semibold text-white mb-6 flex items-center gap-2">
            <BarChart3 className="text-amber-500" /> Generate New Report
          </h3>
          
          <form onSubmit={handleGenerate} className="space-y-5">
            <div className="space-y-1.5">
              <label className="text-sm font-medium text-gray-300">Report Type</label>
              <select 
                value={reportType}
                onChange={e => setReportType(e.target.value)}
                className="w-full px-3 py-2 bg-surface-hover border border-border rounded-lg text-white focus:outline-none focus:border-amber-500" required>
                <option value="student_perf">Student Performance Report</option>
                <option value="module_perf">Module Performance Report</option>
                <option value="exam_report">Examination Report</option>
                <option value="question_analysis">Question Analysis</option>
                <option value="skill_gap">Skill Gap Report</option>
                <option value="typing_behavior">Typing Behaviour Report</option>
              </select>
            </div>

            <div className="space-y-1.5">
              <label className="text-sm font-medium text-gray-300">Target Module</label>
              <select className="w-full px-3 py-2 bg-surface-hover border border-border rounded-lg text-white focus:outline-none focus:border-amber-500" required>
                <option value="all">All Modules</option>
                <option value="SE3040">Software Engineering (SE3040)</option>
                <option value="CS301">Advanced Data Structures (CS301)</option>
              </select>
            </div>

            <div className="space-y-1.5">
              <label className="text-sm font-medium text-gray-300">Export Format</label>
              <select 
                value={format}
                onChange={e => setFormat(e.target.value)}
                className="w-full px-3 py-2 bg-surface-hover border border-border rounded-lg text-white focus:outline-none focus:border-amber-500" required>
                <option value="pdf">PDF Document (.pdf)</option>
                <option value="excel">Excel Spreadsheet (.xlsx)</option>
                <option value="csv">CSV File (.csv)</option>
              </select>
            </div>

            <div className="pt-4 border-t border-border">
              <Button type="submit" fullWidth className={`flex items-center justify-center gap-2 ${generated ? 'bg-emerald-600 hover:bg-emerald-700' : 'bg-amber-600 hover:bg-amber-700'} text-white`}>
                {generated ? <CheckCircle2 size={18} /> : <Download size={18} />}
                {isGenerating ? 'Generating...' : generated ? 'Downloaded!' : 'Generate & Download'}
              </Button>
            </div>
          </form>
        </Card>

        {/* Available Reports Library */}
        <div className="lg:col-span-2 space-y-6">
          <h3 className="text-xl font-bold text-white mb-4">Available Report Types</h3>
          
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <ReportTypeCard 
              icon={<Users />}
              title="Student Performance"
              desc="Comprehensive overview of student grades, progress, and overall standing across all modules."
              color="text-blue-500"
              bg="bg-blue-500/10"
            />
            <ReportTypeCard 
              icon={<Target />}
              title="Module Performance"
              desc="Analyze success rates, average marks, and topic completion for specific modules."
              color="text-emerald-500"
              bg="bg-emerald-500/10"
            />
            <ReportTypeCard 
              icon={<FileSignature />}
              title="Examination Report"
              desc="Detailed breakdown of exam results, participation rates, and high/low score distributions."
              color="text-purple-500"
              bg="bg-purple-500/10"
            />
            <ReportTypeCard 
              icon={<BrainCircuit />}
              title="Skill Gap Report"
              desc="AI-generated analysis of common weak topics and cognitive gaps across the entire class."
              color="text-amber-500"
              bg="bg-amber-500/10"
            />
            <ReportTypeCard 
              icon={<Keyboard />}
              title="Typing Behaviour Report"
              desc="Deep dive into student typing speeds, rhythm, dwell times, and calculated confidence scores."
              color="text-red-500"
              bg="bg-red-500/10"
            />
          </div>

          <Card className="mt-8">
            <h3 className="font-semibold text-white mb-4">Recent Generations</h3>
            <div className="space-y-3">
              <RecentReport title="Class Skill Gap Analysis (CS301)" date="Today, 10:45 AM" type="PDF" />
              <RecentReport title="Midterm Examination Results (SE3040)" date="Yesterday, 14:20 PM" type="Excel" />
              <RecentReport title="Student Performance Q1" date="12 June 2026, 09:15 AM" type="CSV" />
            </div>
          </Card>
        </div>

      </div>
    </div>
  );
}

function ReportTypeCard({ icon, title, desc, color, bg }: any) {
  return (
    <Card className="p-5 flex flex-col group hover:border-amber-500/50 transition-colors cursor-pointer">
      <div className={`w-10 h-10 rounded-lg ${bg} ${color} flex items-center justify-center mb-4 group-hover:scale-110 transition-transform`}>
        {React.cloneElement(icon, { className: "w-5 h-5" })}
      </div>
      <h4 className="font-semibold text-white mb-2">{title}</h4>
      <p className="text-xs text-gray-400 leading-relaxed flex-1">{desc}</p>
    </Card>
  );
}

function RecentReport({ title, date, type }: any) {
  return (
    <div className="flex items-center justify-between p-3 rounded-xl border border-border bg-surface-hover hover:border-amber-500/30 transition-colors group">
      <div className="flex items-center gap-3">
        <div className="p-2 rounded-lg bg-surface border border-border text-gray-400">
          <FileText size={16} />
        </div>
        <div>
          <div className="text-sm font-semibold text-white">{title}</div>
          <div className="text-xs text-gray-500 mt-0.5">{date}</div>
        </div>
      </div>
      <div className="flex items-center gap-3">
        <span className="text-[10px] font-bold uppercase tracking-wider text-gray-500 px-2 py-1 bg-surface rounded-md border border-border">
          {type}
        </span>
        <button className="p-1.5 text-gray-400 hover:text-white rounded-lg hover:bg-surface opacity-0 group-hover:opacity-100 transition-all">
          <Download size={16} />
        </button>
      </div>
    </div>
  );
}
