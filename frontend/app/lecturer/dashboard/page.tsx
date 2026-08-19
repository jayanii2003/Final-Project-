"use client";

import React, { useState, useEffect } from 'react';
import { Card } from "@/components/Card";
import { Button } from "@/components/Button";
import Link from "next/link";
import { Users, BookOpen, FileSignature, TrendingUp, Plus, Eye, BarChart3, Bell } from "lucide-react";
import { BarChart, Bar, LineChart, Line, PieChart, Pie, Cell, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid, Legend } from 'recharts';
import { getModules, getCurrentUser } from '@/lib/api';

export default function LecturerDashboard() {
  const [userName, setUserName] = useState("Dr. John Smith");
  const [modules, setModules] = useState<any[]>([]);
  const [recentNotifications, setRecentNotifications] = useState<any[]>([
    { id: 1, title: "System Alert", desc: "Welcome to your Adaptive Exam Generator dashboard.", time: "Just now", type: "info" },
    { id: 2, title: "AI Alert: SE3040", desc: "30% of students struggled with Design Patterns.", time: "2h ago", type: "alert" },
    { id: 3, title: "Exam Complete", desc: "Midterm exam for CS301 has concluded.", time: "2d ago", type: "success" },
  ]);

  useEffect(() => {
    async function loadData() {
      // 1. Load User Name
      if (typeof window !== "undefined") {
        const storedUser = localStorage.getItem("aeg_user");
        if (storedUser) {
          try {
            const parsed = JSON.parse(storedUser);
            const name = parsed.display_name || `${parsed.first_name || ''} ${parsed.last_name || ''}`.trim() || parsed.name;
            if (name) setUserName(name);
          } catch {}
        }
      }
      const user = await getCurrentUser();
      if (user?.full_name) {
        setUserName(user.full_name);
      }

      // 2. Load Modules
      const liveMods = await getModules();
      if (liveMods) {
        setModules(liveMods as typeof modules);
      }
    }

    loadData();

    // 3. Real-time event listener for single source of truth sync
    const handleSync = (e: any) => {
      loadData();
      if (e?.detail && e.detail.name) {
        setRecentNotifications(prev => [
          {
            id: Date.now(),
            title: `New Module Active: ${e.detail.code}`,
            desc: `Module "${e.detail.name}" was successfully registered.`,
            time: "Just now",
            type: "success"
          },
          ...prev
        ]);
      }
    };

    window.addEventListener("aeg_modules_updated", handleSync);
    window.addEventListener("storage", handleSync);
    return () => {
      window.removeEventListener("aeg_modules_updated", handleSync);
      window.removeEventListener("storage", handleSync);
    };
  }, []);

  // Performance data per module dynamically generated
  const modulePerformanceData = modules.map(m => ({
    name: m.code,
    avgScore: m.progress && m.progress > 0 ? m.progress : 70
  }));

  const trendData = [
    { week: 'Week 1', score: 65 },
    { week: 'Week 2', score: 68 },
    { week: 'Week 3', score: 72 },
    { week: 'Week 4', score: 75 },
    { week: 'Week 5', score: 81 },
  ];

  const difficultyData = [
    { name: 'Beginner', value: 30 },
    { name: 'Intermediate', value: 50 },
    { name: 'Advanced', value: 20 },
  ];
  const COLORS = ['#10b981', '#f59e0b', '#ef4444'];

  const totalStudents = modules.reduce((sum, m) => sum + (m.students || 0), 0) || 342;
  const totalExams = modules.reduce((sum, m) => sum + (m.exams || 0), 0) || 18;

  return (
    <div className="space-y-8 animate-in fade-in duration-500 pb-12 max-w-7xl mx-auto">
      
      {/* Header */}
      <div className="flex flex-col md:flex-row md:items-end justify-between gap-4">
        <div>
          <h1 className="text-3xl font-bold text-white tracking-tight">Welcome, {userName}</h1>
          <p className="text-gray-400 mt-1">Here is the latest live overview of your assigned modules and student performance.</p>
        </div>
      </div>

      {/* KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-6">
        <KPICard icon={<BookOpen />} title="Assigned Modules" value={modules.length.toString()} trend={`${modules.filter(m => m.status === 'Active').length} Active Modules`} />
        <KPICard icon={<Users />} title="Total Students" value={totalStudents.toString()} trend="Enrolled across modules" />
        <KPICard icon={<FileSignature />} title="Exams Created" value={totalExams.toString()} trend="Active in system" />
        <KPICard icon={<TrendingUp />} title="Avg Class Score" value="74%" trend="+4% improvement" isHighlight />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        
        {/* Main Charts */}
        <div className="lg:col-span-2 space-y-6">
          <Card>
            <h3 className="font-semibold text-white mb-6">Average Marks per Module</h3>
            <div className="h-72 w-full -ml-4">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={modulePerformanceData.length > 0 ? modulePerformanceData : [{ name: 'SE3040', avgScore: 78 }]}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#27272a" vertical={false} />
                  <XAxis dataKey="name" stroke="#9ca3af" axisLine={false} tickLine={false} />
                  <YAxis stroke="#9ca3af" axisLine={false} tickLine={false} />
                  <Tooltip 
                    cursor={{ fill: '#27272a', opacity: 0.4 }}
                    contentStyle={{ backgroundColor: '#121214', border: '1px solid #27272a', borderRadius: '8px' }}
                  />
                  <Bar dataKey="avgScore" fill="#f59e0b" radius={[4, 4, 0, 0]} barSize={40} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </Card>

          <Card>
            <h3 className="font-semibold text-white mb-6">Overall Student Performance Trend</h3>
            <div className="h-72 w-full -ml-4">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={trendData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#27272a" vertical={false} />
                  <XAxis dataKey="week" stroke="#9ca3af" axisLine={false} tickLine={false} />
                  <YAxis stroke="#9ca3af" axisLine={false} tickLine={false} domain={[50, 100]} />
                  <Tooltip 
                    contentStyle={{ backgroundColor: '#121214', border: '1px solid #27272a', borderRadius: '8px' }}
                  />
                  <Line type="monotone" dataKey="score" stroke="#f59e0b" strokeWidth={3} dot={{ r: 4, fill: '#121214', stroke: '#f59e0b', strokeWidth: 2 }} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </Card>
        </div>

        {/* Sidebar Info */}
        <div className="space-y-6">
          <Card>
            <h3 className="font-semibold text-white mb-6">Question Difficulty Distribution</h3>
            <div className="h-48 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie
                    data={difficultyData}
                    cx="50%"
                    cy="50%"
                    innerRadius={60}
                    outerRadius={80}
                    paddingAngle={5}
                    dataKey="value"
                  >
                    {difficultyData.map((entry, index) => (
                      <Cell key={`cell-${index}`} fill={COLORS[index % COLORS.length]} />
                    ))}
                  </Pie>
                  <Tooltip contentStyle={{ backgroundColor: '#121214', border: '1px solid #27272a', borderRadius: '8px' }} />
                  <Legend verticalAlign="bottom" height={36} iconType="circle" />
                </PieChart>
              </ResponsiveContainer>
            </div>
            <p className="text-xs text-gray-400 text-center mt-2">Distribution across your entire question bank.</p>
          </Card>

          <Card className="border-t-4 border-t-amber-500">
            <h3 className="font-semibold text-white mb-4">Recent Activity & Notifications</h3>
            <div className="space-y-4">
              {recentNotifications.map(item => (
                <NotificationItem key={item.id} title={item.title} desc={item.desc} time={item.time} type={item.type} />
              ))}
            </div>
            <Button variant="outline" fullWidth className="mt-4">View All</Button>
          </Card>
        </div>
      </div>
    </div>
  );
}

function KPICard({ icon, title, value, trend, isHighlight }: any) {
  return (
    <Card className={`flex flex-col p-6 ${isHighlight ? 'border-amber-500/50 bg-amber-500/5' : ''}`}>
      <div className="flex items-center gap-3 mb-4">
        <div className={`p-2 rounded-lg ${isHighlight ? 'bg-amber-500/20 text-amber-500' : 'bg-surface-hover text-gray-400'}`}>
          {React.cloneElement(icon, { className: "w-5 h-5" })}
        </div>
        <div className="text-sm font-medium text-gray-400">{title}</div>
      </div>
      <div className="text-4xl font-black text-white mb-2">{value}</div>
      <div className="text-xs text-gray-500 font-medium">{trend}</div>
    </Card>
  );
}

function NotificationItem({ title, desc, time, type }: any) {
  return (
    <div className="flex items-start gap-3 border-b border-border/50 pb-3 last:border-0 last:pb-0">
      <div className="mt-0.5 shrink-0">
        {type === 'alert' && <div className="w-2 h-2 rounded-full bg-red-500 mt-1.5" />}
        {type === 'info' && <div className="w-2 h-2 rounded-full bg-blue-500 mt-1.5" />}
        {type === 'success' && <div className="w-2 h-2 rounded-full bg-emerald-500 mt-1.5" />}
      </div>
      <div>
        <div className="text-sm font-semibold text-white">{title}</div>
        <div className="text-xs text-gray-400 line-clamp-1">{desc}</div>
        <div className="text-[10px] text-gray-500 mt-1">{time}</div>
      </div>
    </div>
  );
}

