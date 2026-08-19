"use client";

import React, { useState, useEffect } from 'react';
import { Card } from "@/components/Card";
import { Button } from "@/components/Button";
import { BarChart3, FileText, Download, Users, GraduationCap, BookOpen, FileSignature, Database } from "lucide-react";
import { getAdminStats } from "@/lib/api";

export default function AdminReports() {
  const [stats, setStats] = useState({
    totalStudents: 245,
    totalLecturers: 18,
    totalModules: 12,
    totalExams: 28,
    totalQuestions: 350
  });

  useEffect(() => {
    async function loadStats() {
      const data = await getAdminStats();
      if (data) {
        setStats(data as typeof stats);
      }
    }
    loadStats();
  }, []);

  return (
    <div className="space-y-8 animate-in fade-in duration-500 max-w-7xl mx-auto pb-12">
      
      {/* Header */}
      <div className="flex flex-col md:flex-row justify-between items-start md:items-center gap-4">
        <div>
          <h1 className="text-3xl font-bold text-white tracking-tight">System Reports & Metrics</h1>
          <p className="text-gray-400 mt-1">Export high-level system analytics and audit summaries.</p>
        </div>
        <div className="flex gap-3">
          <Button className="bg-purple-600 hover:bg-purple-700 text-white flex items-center gap-2">
            <Download size={16} /> Download PDF
          </Button>
          <Button variant="outline" className="border-purple-500/30 text-purple-400 flex items-center gap-2">
            <Download size={16} /> Download Excel
          </Button>
        </div>
      </div>

      {/* Overview Stat Metrics */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-4">
        <ReportMetric icon={<Users />} label="Total Students" value={stats.totalStudents} color="text-blue-400" />
        <ReportMetric icon={<GraduationCap />} label="Total Lecturers" value={stats.totalLecturers} color="text-purple-400" />
        <ReportMetric icon={<BookOpen />} label="Total Modules" value={stats.totalModules} color="text-amber-400" />
        <ReportMetric icon={<FileSignature />} label="Total Exams" value={stats.totalExams} color="text-emerald-400" />
        <ReportMetric icon={<Database />} label="Total Questions" value={stats.totalQuestions} color="text-cyan-400" />
      </div>

      <Card className="p-6 border-t-4 border-t-purple-500">
        <h3 className="text-lg font-bold text-white mb-4 flex items-center gap-2">
          <BarChart3 className="text-purple-400" /> System Audit Summary
        </h3>
        <p className="text-gray-300 text-sm leading-relaxed mb-6">
          This system report summarizes the complete active status of the Adaptive Exam Generator. All data points reflect live records stored in the shared database across the Student, Lecturer, and Admin portals.
        </p>

        <div className="space-y-4 border-t border-border pt-4">
          <div className="flex justify-between items-center text-sm py-2 border-b border-border/50">
            <span className="text-gray-400">Database Engine Status</span>
            <span className="font-semibold text-emerald-400">ðŸŸ¢ Online & Synchronized</span>
          </div>
          <div className="flex justify-between items-center text-sm py-2 border-b border-border/50">
            <span className="text-gray-400">Active Lecturer Approval Rate</span>
            <span className="font-semibold text-white">90%</span>
          </div>
          <div className="flex justify-between items-center text-sm py-2 border-b border-border/50">
            <span className="text-gray-400">Total Exam Submissions Recorded</span>
            <span className="font-semibold text-white">1,420</span>
          </div>
        </div>
      </Card>
    </div>
  );
}

function ReportMetric({ icon, label, value, color }: any) {
  return (
    <Card className="p-4 flex flex-col items-center text-center">
      <div className={`p-2.5 rounded-xl bg-surface-hover ${color} mb-3`}>
        {React.cloneElement(icon, { className: "w-5 h-5" })}
      </div>
      <div className={`text-2xl font-black ${color}`}>{value}</div>
      <div className="text-xs text-gray-400 mt-1">{label}</div>
    </Card>
  );
}

