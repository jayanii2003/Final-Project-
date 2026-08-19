"use client";

import React, { useState, useEffect } from 'react';
import { Card } from "@/components/Card";
import { Button } from "@/components/Button";
import Link from "next/link";
import { Users, UserCheck, BookOpen, FileSignature, Database, ArrowRight, ShieldCheck, Activity } from "lucide-react";
import { getAdminStats } from "@/lib/api";

export default function AdminDashboard() {
  const [stats, setStats] = useState({
    adminName: "Yomal Bimsara Wijesuriya",
    adminRole: "System Administrator",
    totalStudents: 245,
    activeStudents: 238,
    totalLecturers: 18,
    pendingApprovals: 2,
    totalModules: 12,
    activeModules: 10,
    totalExams: 28,
    publishedExams: 24,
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
      
      {/* Welcome Section */}
      <Card className="p-6 bg-gradient-to-r from-surface to-surface-hover border-t-4 border-t-purple-500 relative overflow-hidden">
        <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-6 relative z-10">
          <div className="flex items-center gap-5">
            <div className="w-16 h-16 rounded-full bg-purple-500/20 text-purple-400 border-2 border-purple-500/30 flex items-center justify-center font-bold shrink-0">
              <ShieldCheck size={32} />
            </div>
            <div>
              <div className="text-xs text-purple-400 uppercase tracking-wider font-semibold mb-1">Welcome Back</div>
              <h1 className="text-2xl sm:text-3xl font-bold text-white tracking-tight">{stats.adminName}</h1>
              <p className="text-sm text-gray-400 mt-0.5">{stats.adminRole} â€¢ System Overview</p>
            </div>
          </div>
          <div className="flex gap-3">
            <Link href="/admin/approvals">
              <Button className="bg-purple-600 hover:bg-purple-700 text-white flex items-center gap-2">
                <UserCheck size={16} /> Pending Approvals ({stats.pendingApprovals})
              </Button>
            </Link>
          </div>
        </div>
      </Card>

      {/* Summary Cards Grid */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-6">
        
        {/* Students */}
        <SummaryCard 
          icon={<Users />}
          title="Students"
          mainValue={stats.totalStudents}
          mainLabel="Total Students"
          subValue={stats.activeStudents}
          subLabel="Active Students"
          link="/admin/users?role=Student"
          color="border-t-blue-500 text-blue-400 bg-blue-500/10"
        />

        {/* Lecturers */}
        <SummaryCard 
          icon={<UserCheck />}
          title="Lecturers"
          mainValue={stats.totalLecturers}
          mainLabel="Total Lecturers"
          subValue={stats.pendingApprovals}
          subLabel="Pending Approvals"
          subHighlight={stats.pendingApprovals > 0}
          link="/admin/approvals"
          color="border-t-purple-500 text-purple-400 bg-purple-500/10"
        />

        {/* Modules */}
        <SummaryCard 
          icon={<BookOpen />}
          title="Modules"
          mainValue={stats.totalModules}
          mainLabel="Total Modules"
          subValue={stats.activeModules}
          subLabel="Active Modules"
          link="/admin/modules"
          color="border-t-amber-500 text-amber-400 bg-amber-500/10"
        />

        {/* Examinations */}
        <SummaryCard 
          icon={<FileSignature />}
          title="Examinations"
          mainValue={stats.totalExams}
          mainLabel="Total Exams"
          subValue={stats.publishedExams}
          subLabel="Published Exams"
          link="/admin/exams"
          color="border-t-emerald-500 text-emerald-400 bg-emerald-500/10"
        />

        {/* Questions */}
        <SummaryCard 
          icon={<Database />}
          title="Questions"
          mainValue={stats.totalQuestions}
          mainLabel="Total Questions"
          subValue="Cross-Module"
          subLabel="Question Bank"
          link="/admin/modules"
          color="border-t-cyan-500 text-cyan-400 bg-cyan-500/10"
        />

      </div>

      {/* Recent Activity */}
      <Card>
        <div className="flex items-center gap-2 mb-6">
          <Activity className="text-purple-400 w-5 h-5" />
          <h3 className="text-lg font-bold text-white">Recent System Activity</h3>
        </div>

        <div className="space-y-4">
          <ActivityItem text="Lecturer Dr. John Smith added a new module SE3040." time="10 mins ago" type="module" />
          <ActivityItem text="Lecturer Dr. Alan Turing published exam Data Structures Midterm." time="45 mins ago" type="exam" />
          <ActivityItem text="Student Jane Smith completed Adaptive Database Exam (88%)." time="2 hours ago" type="student" />
          <ActivityItem text="New lecturer Dr. Sarah Connor registered and requested approval." time="3 hours ago" type="approval" />
        </div>
      </Card>
    </div>
  );
}

function SummaryCard({ icon, title, mainValue, mainLabel, subValue, subLabel, subHighlight, link, color }: any) {
  return (
    <Card className={`flex flex-col border-t-4 ${color.split(' ')[0]} hover:shadow-lg transition-all`}>
      <div className="flex justify-between items-start mb-4">
        <div className={`p-2.5 rounded-xl ${color.split(' ').slice(1).join(' ')} flex items-center justify-center`}>
          {React.cloneElement(icon, { className: "w-6 h-6" })}
        </div>
        <span className="text-xs font-semibold uppercase tracking-wider text-gray-400">{title}</span>
      </div>

      <div className="grid grid-cols-2 gap-4 mb-6">
        <div>
          <div className="text-3xl font-black text-white">{mainValue}</div>
          <div className="text-xs text-gray-400 mt-1">{mainLabel}</div>
        </div>
        <div>
          <div className={`text-2xl font-bold ${subHighlight ? 'text-amber-400 animate-pulse' : 'text-gray-200'}`}>{subValue}</div>
          <div className="text-xs text-gray-500 mt-1">{subLabel}</div>
        </div>
      </div>

      <div className="mt-auto pt-4 border-t border-border">
        <Link href={link}>
          <Button variant="outline" fullWidth className="flex justify-between items-center group hover:border-purple-500 hover:text-purple-400">
            <span>View All</span>
            <ArrowRight size={16} className="group-hover:translate-x-1 transition-transform" />
          </Button>
        </Link>
      </div>
    </Card>
  );
}

function ActivityItem({ text, time, type }: any) {
  return (
    <div className="flex items-start justify-between p-3 rounded-lg bg-surface-hover border border-border/50">
      <div className="flex items-center gap-3">
        <div className="w-2 h-2 rounded-full bg-purple-500" />
        <span className="text-sm text-gray-200">{text}</span>
      </div>
      <span className="text-xs text-gray-500 font-mono shrink-0 ml-4">{time}</span>
    </div>
  );
}

