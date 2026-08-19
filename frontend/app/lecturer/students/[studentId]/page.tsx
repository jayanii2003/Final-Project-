"use client";

import React, { useState } from 'react';
import { Card } from "@/components/Card";
import { Button } from "@/components/Button";
import Link from "next/link";
import { ArrowLeft, User, Activity, Keyboard, BrainCircuit, Target, TrendingUp, AlertCircle, FileSignature } from "lucide-react";
import { Radar, RadarChart, PolarGrid, PolarAngleAxis, PolarRadiusAxis, ResponsiveContainer, LineChart, Line, XAxis, YAxis, Tooltip, CartesianGrid } from 'recharts';

export default function StudentProfile({ params }: { params: Promise<{ studentId: string }> }) {
  const resolvedParams = React.use(params);
  const studentId = resolvedParams.studentId.toUpperCase();
  const [activeTab, setActiveTab] = useState('overview');

  const typingData = [
    { subject: 'Speed', A: 85, fullMark: 100 },
    { subject: 'Rhythm', A: 65, fullMark: 100 },
    { subject: 'Confidence', A: 45, fullMark: 100 },
    { subject: 'Consistency', A: 70, fullMark: 100 },
    { subject: 'Accuracy', A: 90, fullMark: 100 },
  ];

  const trendData = [
    { name: 'Exam 1', score: 65, confidence: 50 },
    { name: 'Exam 2', score: 68, confidence: 55 },
    { name: 'Exam 3', score: 62, confidence: 45 },
    { name: 'Exam 4', score: 65, confidence: 48 },
  ];

  return (
    <div className="space-y-6 max-w-7xl mx-auto animate-in fade-in duration-500 pb-12">
      
      {/* Header Profile Card */}
      <Card className="p-6 bg-gradient-to-r from-surface to-surface-hover border-t-4 border-t-amber-500 relative overflow-hidden">
        {/* Background Decoration */}
        <div className="absolute right-0 top-0 w-64 h-64 bg-amber-500/5 rounded-full blur-3xl -translate-y-1/2 translate-x-1/2"></div>
        
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-6 relative z-10">
          <div className="flex items-center gap-6">
            <Link href="/lecturer/students" className="p-2 rounded-lg hover:bg-surface border border-transparent hover:border-border transition-all">
              <ArrowLeft className="w-5 h-5 text-gray-400" />
            </Link>
            <div className="w-20 h-20 rounded-full bg-amber-500/20 text-amber-500 border-2 border-amber-500/30 flex items-center justify-center">
              <User size={32} />
            </div>
            <div>
              <div className="flex items-center gap-3 mb-1">
                <h1 className="text-3xl font-bold text-white tracking-tight">Jane Smith</h1>
                <span className="px-2 py-0.5 rounded text-xs font-medium bg-red-500/10 text-red-400 border border-red-500/20">Needs Support</span>
              </div>
              <div className="flex items-center gap-4 text-sm text-gray-400">
                <span className="font-mono text-amber-400">{studentId}</span>
                <span>•</span>
                <span>jane.smith@university.edu</span>
                <span>•</span>
                <span>BSc Software Engineering (Year 3)</span>
              </div>
            </div>
          </div>
          <div className="flex gap-3">
            <Button variant="outline" onClick={() => alert(`Direct message channel opened with ${studentId}`)}>Message Student</Button>
            <Button className="bg-amber-600 hover:bg-amber-700 text-white" onClick={() => window.print()}>Generate PDF Report</Button>
          </div>
        </div>
      </Card>

      {/* Tabs */}
      <div className="flex overflow-x-auto border-b border-border hide-scrollbar">
        <TabButton active={activeTab === 'overview'} onClick={() => setActiveTab('overview')} icon={<Activity size={16} />} label="Performance Overview" />
        <TabButton active={activeTab === 'skills'} onClick={() => setActiveTab('skills')} icon={<BrainCircuit size={16} />} label="Skill Gap Analysis" />
        <TabButton active={activeTab === 'typing'} onClick={() => setActiveTab('typing')} icon={<Keyboard size={16} />} label="Typing Behaviour Analytics" />
        <TabButton active={activeTab === 'history'} onClick={() => setActiveTab('history')} icon={<FileSignature size={16} />} label="Examination History" />
      </div>

      <div className="mt-6">
        {activeTab === 'overview' && (
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            
            <div className="lg:col-span-2 space-y-6">
              {/* Metrics Grid */}
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
                <MetricCard label="Avg Score" value="65%" sub="4 Exams" color="text-white" />
                <MetricCard label="Skill Score" value="55%" sub="Needs Work" color="text-amber-400" />
                <MetricCard label="Confidence" value="45%" sub="Low" color="text-red-400" />
                <MetricCard label="Progress" value="42%" sub="Overall" color="text-blue-400" />
              </div>

              {/* Trend Chart */}
              <Card>
                <h3 className="font-semibold text-white mb-6">Performance & Confidence Trend</h3>
                <div className="h-72 w-full -ml-4">
                  <ResponsiveContainer width="100%" height="100%">
                    <LineChart data={trendData}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#27272a" vertical={false} />
                      <XAxis dataKey="name" stroke="#9ca3af" axisLine={false} tickLine={false} />
                      <YAxis stroke="#9ca3af" axisLine={false} tickLine={false} domain={[0, 100]} />
                      <Tooltip contentStyle={{ backgroundColor: '#121214', border: '1px solid #27272a', borderRadius: '8px' }} />
                      <Line type="monotone" dataKey="score" name="Exam Score" stroke="#10b981" strokeWidth={3} dot={{ r: 4, fill: '#121214', stroke: '#10b981', strokeWidth: 2 }} />
                      <Line type="monotone" dataKey="confidence" name="Typing Confidence" stroke="#ef4444" strokeWidth={3} strokeDasharray="5 5" dot={{ r: 4, fill: '#121214', stroke: '#ef4444', strokeWidth: 2 }} />
                    </LineChart>
                  </ResponsiveContainer>
                </div>
              </Card>
            </div>

            {/* Sidebar */}
            <div className="space-y-6">
              <Card className="border-t-4 border-t-red-500 bg-red-500/5">
                <div className="flex items-center gap-2 mb-4">
                  <AlertCircle className="w-5 h-5 text-red-500" />
                  <h3 className="font-semibold text-white">AI Intervention Required</h3>
                </div>
                <p className="text-sm text-gray-400 leading-relaxed mb-4">
                  Jane is showing a significant drop in typing confidence (-12%) accompanied by high dwell times when answering questions related to <strong className="text-white">Graph Traversal</strong> and <strong className="text-white">Design Patterns</strong>.
                </p>
                <div className="space-y-3">
                  <div className="text-xs font-semibold uppercase tracking-wider text-gray-500">Recommended Actions</div>
                  <Button size="sm" variant="outline" className="w-full justify-start text-amber-400 border-amber-500/30 hover:bg-amber-500/10">Assign Micro-Lesson: Graphs</Button>
                  <Button size="sm" variant="outline" className="w-full justify-start text-amber-400 border-amber-500/30 hover:bg-amber-500/10">Assign Practice Quiz</Button>
                </div>
              </Card>

              <Card>
                <h3 className="font-semibold text-white mb-4">Current Modules</h3>
                <div className="space-y-3">
                  <ModuleProgress name="Advanced Data Structures" code="CS301" progress={65} />
                  <ModuleProgress name="Software Engineering" code="SE3040" progress={42} />
                  <ModuleProgress name="Database Systems" code="CS303" progress={88} />
                </div>
              </Card>
            </div>
          </div>
        )}

        {activeTab === 'skills' && (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
            <Card>
              <h3 className="font-semibold text-white mb-6">Topic Mastery (Strongest)</h3>
              <div className="space-y-4">
                <SkillBar topic="Database Normalization" score={92} />
                <SkillBar topic="SQL Queries" score={88} />
                <SkillBar topic="Software Testing" score={85} />
                <SkillBar topic="UML Diagrams" score={78} />
              </div>
            </Card>
            <Card className="border-t-4 border-t-red-500">
              <h3 className="font-semibold text-white mb-6">Identified Skill Gaps (Weakest)</h3>
              <div className="space-y-4">
                <SkillBar topic="Graph Traversal" score={32} color="bg-red-500" />
                <SkillBar topic="Design Patterns" score={38} color="bg-red-500" />
                <SkillBar topic="Dynamic Programming" score={45} color="bg-amber-500" />
                <SkillBar topic="System Architecture" score={52} color="bg-amber-500" />
              </div>
            </Card>
          </div>
        )}

        {activeTab === 'typing' && (
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            <Card className="lg:col-span-1 flex flex-col items-center text-center justify-center p-6">
              <h3 className="font-semibold text-white mb-4">Typing Behaviour Profile</h3>
              <div className="h-64 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <RadarChart cx="50%" cy="50%" outerRadius="70%" data={typingData}>
                    <PolarGrid stroke="#27272a" />
                    <PolarAngleAxis dataKey="subject" tick={{ fill: '#9ca3af', fontSize: 12 }} />
                    <PolarRadiusAxis angle={30} domain={[0, 100]} tick={false} axisLine={false} />
                    <Radar name="Student" dataKey="A" stroke="#f59e0b" fill="#f59e0b" fillOpacity={0.4} />
                  </RadarChart>
                </ResponsiveContainer>
              </div>
            </Card>
            <Card className="lg:col-span-2 p-6">
              <h3 className="font-semibold text-white mb-6">Detailed Typing Metrics</h3>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-4 mb-8">
                <MetricCard label="Avg Speed" value="45" sub="WPM" color="text-white" />
                <MetricCard label="Backspaces" value="12" sub="Per Min" color="text-red-400" />
                <MetricCard label="Dwell Time" value="142" sub="ms (High)" color="text-red-400" />
                <MetricCard label="Flight Time" value="210" sub="ms" color="text-amber-400" />
              </div>
              <div className="p-4 rounded-xl bg-surface-hover border border-border">
                <h4 className="text-sm font-semibold text-white mb-2">AI Behavioral Analysis</h4>
                <p className="text-sm text-gray-400 leading-relaxed">
                  The student exhibits a high dwell time (key press duration) and elevated backspace usage when attempting advanced programming questions. This physiological response pattern is highly correlated with low cognitive confidence and hesitation. Interventions targeting foundational understanding are recommended before presenting complex problem-solving scenarios.
                </p>
              </div>
            </Card>
          </div>
        )}

        {activeTab === 'history' && (
          <Card className="p-12 flex flex-col items-center justify-center text-center">
            <div className="w-16 h-16 rounded-full bg-surface-hover flex items-center justify-center text-gray-500 mb-4">
              <FileSignature className="w-8 h-8" />
            </div>
            <h3 className="text-xl font-bold text-white mb-2">Examination History</h3>
            <p className="text-gray-400 mb-6">This section lists all examinations completed by this student.</p>
            <Button variant="outline">View All Exams</Button>
          </Card>
        )}

      </div>
    </div>
  );
}

function TabButton({ active, onClick, icon, label }: any) {
  return (
    <button 
      onClick={onClick}
      className={`flex items-center gap-2 px-5 py-4 font-medium text-sm transition-colors border-b-2 whitespace-nowrap ${
        active 
          ? 'border-amber-500 text-amber-500' 
          : 'border-transparent text-gray-400 hover:text-white hover:border-gray-600'
      }`}
    >
      {icon}
      {label}
    </button>
  );
}

function MetricCard({ label, value, sub, color }: any) {
  return (
    <div className="p-4 bg-surface rounded-xl border border-border text-center">
      <div className="text-xs text-gray-500 uppercase tracking-wider mb-2">{label}</div>
      <div className={`text-2xl font-black ${color}`}>{value}</div>
      <div className="text-xs text-gray-400 mt-1">{sub}</div>
    </div>
  );
}

function ModuleProgress({ name, code, progress }: any) {
  return (
    <div className="p-3 bg-surface-hover rounded-xl border border-border">
      <div className="flex justify-between items-start mb-2">
        <div className="text-sm font-semibold text-white line-clamp-1">{name}</div>
        <div className="text-xs font-mono text-amber-400 ml-2">{code}</div>
      </div>
      <div className="flex justify-between text-xs text-gray-400 mb-1">
        <span>Progress</span>
        <span>{progress}%</span>
      </div>
      <div className="h-1.5 w-full bg-surface rounded-full overflow-hidden">
        <div className="h-full bg-amber-500 rounded-full" style={{ width: `${progress}%` }} />
      </div>
    </div>
  );
}

function SkillBar({ topic, score, color = "bg-emerald-500" }: any) {
  return (
    <div>
      <div className="flex justify-between text-sm mb-1">
        <span className="text-gray-300 font-medium">{topic}</span>
        <span className="text-white font-bold">{score}%</span>
      </div>
      <div className="h-2 w-full bg-surface-hover rounded-full overflow-hidden">
        <div className={`h-full ${color} rounded-full`} style={{ width: `${score}%` }} />
      </div>
    </div>
  );
}
