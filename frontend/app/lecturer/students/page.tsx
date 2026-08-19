"use client";

import React, { useState } from 'react';
import { Card } from "@/components/Card";
import { Button } from "@/components/Button";
import Link from "next/link";
import { Search, Filter, ExternalLink, Activity, Keyboard, BrainCircuit } from "lucide-react";

export default function StudentMonitor() {
  const [search, setSearch] = useState("");

  const students = [
    {
      id: "IT21001234",
      name: "John Doe",
      modules: 3,
      examsCompleted: 5,
      avgScore: 82,
      skillScore: 78,
      typingConfidence: 85,
      weakTopics: ["Dynamic Programming", "Normalization"],
      status: "Excellent"
    },
    {
      id: "IT21005678",
      name: "Jane Smith",
      modules: 4,
      examsCompleted: 4,
      avgScore: 65,
      skillScore: 55,
      typingConfidence: 45,
      weakTopics: ["Graph Traversal", "Design Patterns"],
      status: "Needs Support"
    },
    {
      id: "IT21009012",
      name: "Alex Johnson",
      modules: 3,
      examsCompleted: 2,
      avgScore: 71,
      skillScore: 68,
      typingConfidence: 92,
      weakTopics: ["State Management"],
      status: "Good"
    }
  ];

  const filtered = students.filter(s => 
    s.name.toLowerCase().includes(search.toLowerCase()) || 
    s.id.toLowerCase().includes(search.toLowerCase())
  );

  return (
    <div className="space-y-8 animate-in fade-in duration-500 max-w-7xl mx-auto pb-12">
      
      {/* Header */}
      <div className="flex flex-col md:flex-row justify-between items-start md:items-center gap-4">
        <div>
          <h1 className="text-3xl font-bold text-white tracking-tight">Student Monitor</h1>
          <p className="text-gray-400 mt-1">Track student learning progress and analyze their AI-identified skill gaps.</p>
        </div>
      </div>

      <Card className="p-4 flex flex-col md:flex-row gap-4">
        <div className="relative flex-1">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-5 h-5 text-gray-400" />
          <input 
            type="text" 
            placeholder="Search by student name or ID..." 
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="w-full pl-10 pr-4 py-2.5 bg-surface-hover border border-border rounded-lg text-white placeholder:text-gray-500 focus:outline-none focus:border-amber-500 transition-colors"
          />
        </div>
        <div className="flex gap-2 shrink-0">
          <select className="px-3 py-2.5 bg-surface-hover border border-border rounded-lg text-white focus:outline-none focus:border-amber-500">
            <option>All Modules</option>
            <option>SE3040</option>
            <option>CS301</option>
            <option>CS303</option>
          </select>
          <select className="px-3 py-2.5 bg-surface-hover border border-border rounded-lg text-white focus:outline-none focus:border-amber-500">
            <option>All Status</option>
            <option>Excellent</option>
            <option>Good</option>
            <option>Needs Support</option>
          </select>
          <Button variant="outline" className="px-3">
            <Filter size={18} />
          </Button>
        </div>
      </Card>

      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
        {filtered.map((student) => (
          <StudentCard key={student.id} student={student} />
        ))}
      </div>
    </div>
  );
}

function StudentCard({ student }: any) {
  let statusColor = "bg-gray-500/10 text-gray-400 border-gray-500/20";
  if (student.status === "Excellent") statusColor = "bg-emerald-500/10 text-emerald-400 border-emerald-500/20";
  if (student.status === "Good") statusColor = "bg-blue-500/10 text-blue-400 border-blue-500/20";
  if (student.status === "Needs Support") statusColor = "bg-red-500/10 text-red-400 border-red-500/20";

  return (
    <Card className="flex flex-col border-t-4 border-t-amber-500 hover:shadow-amber-500/10 relative overflow-hidden">
      
      <div className="flex justify-between items-start mb-4">
        <div>
          <h3 className="text-xl font-bold text-white mb-1">{student.name}</h3>
          <div className="text-sm font-mono text-amber-400">{student.id}</div>
        </div>
        <span className={`px-2 py-0.5 rounded text-xs font-medium border ${statusColor}`}>
          {student.status}
        </span>
      </div>

      <div className="flex gap-x-6 gap-y-2 text-sm text-gray-400 mb-6 flex-wrap">
        <div><span className="text-white font-medium">{student.modules}</span> Modules</div>
        <div><span className="text-white font-medium">{student.examsCompleted}</span> Exams</div>
      </div>

      {/* Metrics */}
      <div className="grid grid-cols-3 gap-3 mb-6">
        <MetricCard label="Avg Score" value={student.avgScore} icon={<Activity className="w-3 h-3" />} color="text-white" />
        <MetricCard label="Skill Score" value={student.skillScore} icon={<BrainCircuit className="w-3 h-3" />} color={student.skillScore > 70 ? 'text-emerald-400' : 'text-amber-400'} />
        <MetricCard label="Confidence" value={student.typingConfidence} icon={<Keyboard className="w-3 h-3" />} color={student.typingConfidence > 70 ? 'text-emerald-400' : (student.typingConfidence < 50 ? 'text-red-400' : 'text-amber-400')} />
      </div>

      {/* Weak Topics */}
      <div className="mb-6 flex-1">
        <div className="text-xs text-gray-500 uppercase tracking-wider mb-2">Identified Weak Topics</div>
        <div className="flex flex-wrap gap-2">
          {student.weakTopics.map((topic: string, i: number) => (
            <span key={i} className="px-2 py-1 bg-red-500/10 text-red-400 border border-red-500/20 rounded-md text-xs font-medium">
              {topic}
            </span>
          ))}
        </div>
      </div>

      <div className="mt-auto pt-4 border-t border-border">
        <Link href={`/lecturer/students/${student.id}`}>
          <Button fullWidth variant="outline" className="flex justify-center items-center gap-2 group hover:border-amber-500 hover:text-amber-500">
            View Full Profile <ExternalLink size={16} className="group-hover:translate-x-1 transition-transform" />
          </Button>
        </Link>
      </div>
    </Card>
  );
}

function MetricCard({ label, value, icon, color }: any) {
  return (
    <div className="p-3 bg-surface-hover rounded-xl border border-border text-center">
      <div className="flex items-center justify-center gap-1 text-[10px] text-gray-500 uppercase tracking-wider mb-1">
        {icon} {label}
      </div>
      <div className={`text-lg font-bold ${color}`}>{value}<span className="text-xs text-gray-500 font-medium ml-0.5">%</span></div>
    </div>
  );
}
