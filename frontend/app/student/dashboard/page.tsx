"use client";

import React, { useState, useEffect } from 'react';
import { Card } from "@/components/Card";
import { Button } from "@/components/Button";
import Link from "next/link";
import { Activity, BookOpen, Brain, Clock, ChevronRight, Target, AlertTriangle } from "lucide-react";
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid } from 'recharts';
import { getModules, getStudentAnalytics } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";

interface ProgressPoint {
  name: string;
  score: number;
}

export default function StudentDashboard() {
  const { user } = useAuth();
  const [moduleCount, setModuleCount] = useState(0);
  const [examCount, setExamCount] = useState(0);
  const [averageScore, setAverageScore] = useState<number | null>(null);
  const [openGaps, setOpenGaps] = useState(0);
  // Driven by real attempts. The chart previously plotted five invented weekly
  // scores, which looked like progress data for every student regardless of
  // whether they had sat an exam.
  const [progressData, setProgressData] = useState<ProgressPoint[]>([]);

  const userName = user?.full_name ?? "Student";

  useEffect(() => {
    if (!user) return;
    let active = true;

    (async () => {
      try {
        const [analytics, modules] = await Promise.all([
          getStudentAnalytics(user.id),
          getModules(),
        ]);
        if (!active) return;

        setModuleCount(Array.isArray(modules) ? modules.length : 0);
        setExamCount(analytics.summary?.examsTaken ?? 0);
        setAverageScore(analytics.summary?.averageScore ?? null);
        setOpenGaps(
          (analytics.skillGaps ?? []).filter(
            (gap: { status: string }) =>
              gap.status === "open" || gap.status === "remediating",
          ).length,
        );
        setProgressData(
          (analytics.timeline ?? []).map(
            (entry: { examName: string; score: number }, index: number) => ({
              name: entry.examName?.slice(0, 18) || `Exam ${index + 1}`,
              score: entry.score ?? 0,
            }),
          ),
        );
      } catch (error) {
        console.error("Failed to load dashboard data", error);
      }
    })();

    return () => {
      active = false;
    };
  }, [user]);

  return (
    <div className="space-y-8 animate-in fade-in slide-in-from-bottom-4 duration-500">
      
      {/* Welcome Section */}
      <div className="flex flex-col md:flex-row justify-between items-start md:items-end gap-4">
        <div>
          <h1 className="text-3xl font-bold text-white tracking-tight">Welcome back, {userName}! 👋</h1>
          <p className="text-gray-400 mt-1">Here's your learning progress for the current semester.</p>
        </div>
        <div className="flex gap-3">
          <Button variant="outline">View Full Report</Button>
          <Link href="/student/modules/mod-1">
             <Button>Continue Learning</Button>
          </Link>
        </div>
      </div>

      {/* Stats Overview */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <StatCard icon={<Target />} label="Overall Skill Score" value="84%" trend="+5%" />
        <StatCard icon={<BookOpen />} label="Enrolled Modules" value={moduleCount.toString()} />
        <StatCard icon={<Activity />} label="Exams Completed" value={examCount.toString()} />
        <StatCard icon={<Brain />} label="Average Score" value="78%" trend="+2%" />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        
        {/* Main Chart Area */}
        <div className="lg:col-span-2 space-y-6">
          <Card className="h-96 flex flex-col">
            <h3 className="text-lg font-semibold text-white mb-6">Learning Progress</h3>
            <div className="flex-1 w-full min-h-0">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={progressData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#27272a" vertical={false} />
                  <XAxis dataKey="name" stroke="#a1a1aa" fontSize={12} tickLine={false} axisLine={false} />
                  <YAxis stroke="#a1a1aa" fontSize={12} tickLine={false} axisLine={false} />
                  <Tooltip 
                    cursor={{fill: '#18181b'}}
                    contentStyle={{ backgroundColor: '#121214', border: '1px solid #27272a', borderRadius: '8px' }} 
                  />
                  <Bar dataKey="score" fill="#6366f1" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </Card>
          
          {/* Module List */}
          <Card>
            <div className="flex justify-between items-center mb-4">
              <h3 className="text-lg font-semibold text-white">Your Modules</h3>
              <Button variant="ghost" size="sm">View All</Button>
            </div>
            <div className="space-y-3">
              <ModuleItem title="Advanced Data Structures" code="CS301" progress={75} />
              <ModuleItem title="Artificial Intelligence" code="CS302" progress={40} />
              <ModuleItem title="Database Systems" code="CS303" progress={90} />
            </div>
          </Card>
        </div>

        {/* Right Sidebar Area */}
        <div className="space-y-6">
          {/* AI Recommendations */}
          <Card className="border-t-2 border-t-primary-500 bg-gradient-to-b from-primary-500/5 to-transparent">
            <div className="flex items-center gap-2 mb-4">
              <Brain className="w-5 h-5 text-primary-400" />
              <h3 className="text-lg font-semibold text-white">AI Insights</h3>
            </div>
            <div className="space-y-4">
              <div className="p-3 rounded-lg bg-red-500/10 border border-red-500/20 text-sm text-red-200 flex items-start gap-3">
                <AlertTriangle className="w-5 h-5 text-red-400 shrink-0 mt-0.5" />
                <p>You struggled with <strong>Dynamic Programming</strong> in your last exam. We've prepared a micro-lesson for you.</p>
              </div>
              <Button variant="outline" size="sm" fullWidth>View Micro-lesson</Button>
            </div>
          </Card>

          {/* Topic Strengths/Weaknesses */}
          <Card>
             <h3 className="text-lg font-semibold text-white mb-4">Topic Mastery</h3>
             <div className="space-y-4">
                <div>
                  <div className="text-sm text-gray-400 mb-2">Strong Topics</div>
                  <div className="flex flex-wrap gap-2">
                    <TopicBadge name="Binary Trees" type="strong" />
                    <TopicBadge name="SQL Joins" type="strong" />
                  </div>
                </div>
                <div>
                  <div className="text-sm text-gray-400 mb-2">Needs Review</div>
                  <div className="flex flex-wrap gap-2">
                    <TopicBadge name="Dynamic Programming" type="weak" />
                    <TopicBadge name="Graph Traversals" type="weak" />
                  </div>
                </div>
             </div>
          </Card>

          {/* Upcoming Exams */}
          <Card>
            <h3 className="text-lg font-semibold text-white mb-4">Upcoming Exams</h3>
            <div className="space-y-3">
              <div className="p-3 rounded-lg bg-surface-hover border border-border flex items-center justify-between">
                <div>
                  <div className="font-medium text-white text-sm">CS302 Midterm</div>
                  <div className="text-xs text-gray-400 flex items-center gap-1 mt-1">
                    <Clock className="w-3 h-3" /> Tomorrow, 10:00 AM
                  </div>
                </div>
                <Button size="sm">Enter</Button>
              </div>
            </div>
          </Card>
        </div>
      </div>
    </div>
  );
}

function StatCard({ icon, label, value, trend }: any) {
  return (
    <Card className="flex items-center gap-4">
      <div className="w-12 h-12 rounded-full bg-primary-500/10 text-primary-500 flex items-center justify-center">
        {React.cloneElement(icon, { className: "w-6 h-6" })}
      </div>
      <div>
        <div className="text-sm text-gray-400 font-medium">{label}</div>
        <div className="text-2xl font-bold text-white flex items-end gap-2">
          {value}
          {trend && <span className="text-sm font-medium text-emerald-400 mb-1">{trend}</span>}
        </div>
      </div>
    </Card>
  );
}

function ModuleItem({ title, code, progress }: any) {
  return (
    <Link href={`/student/modules/${code.toLowerCase()}`} className="block group">
      <div className="p-4 rounded-lg border border-border bg-surface hover:border-primary-500/50 transition-colors">
        <div className="flex justify-between items-center mb-2">
          <div>
            <div className="font-medium text-white group-hover:text-primary-400 transition-colors">{title}</div>
            <div className="text-xs text-gray-400">{code}</div>
          </div>
          <ChevronRight className="w-5 h-5 text-gray-500 group-hover:text-primary-400" />
        </div>
        <div className="w-full bg-surface-hover h-2 rounded-full overflow-hidden">
          <div className="bg-primary-500 h-full rounded-full" style={{ width: `${progress}%` }} />
        </div>
      </div>
    </Link>
  );
}

function TopicBadge({ name, type }: { name: string, type: 'strong' | 'weak' }) {
  const isStrong = type === 'strong';
  return (
    <span className={`px-2.5 py-1 rounded-md text-xs font-medium border ${
      isStrong 
        ? 'bg-emerald-500/10 border-emerald-500/20 text-emerald-400' 
        : 'bg-amber-500/10 border-amber-500/20 text-amber-400'
    }`}>
      {name}
    </span>
  );
}
