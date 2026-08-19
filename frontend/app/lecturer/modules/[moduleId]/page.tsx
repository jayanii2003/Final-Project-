"use client";

import React, { useState, useEffect } from 'react';
import { Card } from "@/components/Card";
import { Button } from "@/components/Button";
import Link from "next/link";
import {
  ArrowLeft, BookOpen, Users, FileSignature, UploadCloud,
  FileText, PlayCircle, Plus, Edit2, Trash2, CheckCircle2, AlertCircle, BarChart3
} from "lucide-react";
import {
  BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer,
  CartesianGrid, LineChart, Line
} from 'recharts';
import { getModule, getExams } from '@/lib/api';

export default function LecturerModuleDetails({ params }: { params: Promise<{ moduleId: string }> }) {
  const resolvedParams = React.use(params);
  const rawId = resolvedParams.moduleId;
  const moduleId = rawId.toUpperCase();

  const [activeTab, setActiveTab] = useState('overview');
  const [moduleData, setModuleData] = useState<any>({
    id: rawId,
    name: "Advanced Data Structures",
    code: moduleId,
    semester: "Semester 2",
    year: "Year 3",
    credits: 4,
    department: "Computer Science",
    lecturer: "Dr. John Smith",
    description: "Deep dive into trees, graphs, and dynamic programming. Focus on algorithm analysis and performance optimization strategies for complex applications.",
    learning_outcomes: "Analyze time and space complexity.\nImplement self-balancing search trees.\nSolve problems using dynamic programming.\nDesign efficient graph algorithms.",
    status: "Active",
    students_count: 95,
  });

  const [materials, setMaterials] = useState<any[]>([
    { id: "mat-1", title: "Lecture 01: Introduction to Trees.pdf", type: "PDF", size: "2.4 MB", date: "10 June 2026" },
    { id: "mat-2", title: "BST Operations Walkthrough.mp4", type: "Video", size: "145 MB", date: "12 June 2026" },
    { id: "mat-3", title: "Week 2 Reading Assignment.docx", type: "Document", size: "1.1 MB", date: "15 June 2026" },
  ]);

  const [exams, setExams] = useState<any[]>([
    { id: "exam-001", name: "Adaptive Database Exam", questions: 40, duration: "60 mins", avgScore: 78, status: "Completed" },
    { id: "exam-002", name: "Data Structures Midterm", questions: 25, duration: "90 mins", avgScore: 65, status: "Active" },
  ]);

  const [uploading, setUploading] = useState(false);

  useEffect(() => {
    async function loadData() {
      const data = await getModule(rawId);
      if (data) {
        setModuleData(data);
        if (data.materials) setMaterials(data.materials);
      }
      const examData = await getExams(moduleId);
      if (examData && examData.length > 0) {
        setExams(examData);
      }
    }
    loadData();
  }, [rawId, moduleId]);

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    if (!e.target.files || e.target.files.length === 0) return;
    const file = e.target.files[0];
    setUploading(true);

    const formData = new FormData();
    formData.append("file", file);

    try {
      const res = await fetch("/api/uploads/file", {
        credentials: "include",
        method: "POST",
        body: formData,
      });
      if (res.ok) {
        const uploaded = await res.json();
        setMaterials(prev => [
          ...prev,
          {
            id: `mat-${Date.now()}`,
            title: uploaded.filename,
            type: uploaded.type.includes("pdf") ? "PDF" : uploaded.type.includes("video") ? "Video" : "Document",
            size: uploaded.size,
            date: new Date().toLocaleDateString(),
            url: uploaded.url,
          }
        ]);
      }
    } catch (err) {
      console.error("Upload error:", err);
    } finally {
      setUploading(false);
    }
  };

  const handleDeleteMaterial = (id: string) => {
    setMaterials(prev => prev.filter(m => m.id !== id));
  };

  const performanceData = [
    { name: 'Quiz 1', avg: 72 },
    { name: 'Midterm', avg: 65 },
    { name: 'Quiz 2', avg: 78 },
  ];

  const skillDist = [
    { name: 'Beginner', count: 12 },
    { name: 'Intermediate', count: 45 },
    { name: 'Advanced', count: 38 },
  ];

  const outcomesList = moduleData.learning_outcomes
    ? moduleData.learning_outcomes.split('\n').filter(Boolean)
    : [
        "Analyze the time and space complexity of advanced algorithms.",
        "Implement self-balancing search trees (AVL, Red-Black).",
        "Solve complex problems using dynamic programming paradigms.",
        "Design efficient graph algorithms for real-world networking problems."
      ];

  const studentsList = [
    { id: "IT21001234", name: "John Doe", avgScore: 82, skillScore: 78, confidence: 85, status: "Excellent" },
    { id: "IT21005678", name: "Jane Smith", avgScore: 65, skillScore: 55, confidence: 45, status: "Needs Support" },
    { id: "IT21009012", name: "Alex Johnson", avgScore: 71, skillScore: 68, confidence: 92, status: "Good" },
    { id: "IT21003456", name: "Emily Davis", avgScore: 90, skillScore: 88, confidence: 89, status: "Excellent" },
  ];

  return (
    <div className="space-y-6 max-w-7xl mx-auto animate-in fade-in duration-500 pb-12">

      {/* Header */}
      <div className="flex flex-col md:flex-row md:items-start justify-between gap-6 mb-2">
        <div className="flex items-start gap-4">
          <Link href="/lecturer/modules" className="p-2 rounded-lg hover:bg-surface border border-transparent hover:border-border transition-all shrink-0 mt-1">
            <ArrowLeft className="w-5 h-5 text-gray-400" />
          </Link>
          <div>
            <div className="flex flex-wrap items-center gap-3">
              <h1 className="text-3xl font-bold text-white tracking-tight">{moduleData.name}</h1>
              <span className={`px-2 py-0.5 rounded text-xs font-medium border ${moduleData.status === 'Active' ? 'bg-emerald-500/10 text-emerald-400 border-emerald-500/20' : 'bg-gray-500/10 text-gray-400 border-gray-500/20'}`}>
                {moduleData.status || "Active"}
              </span>
            </div>
            <div className="flex flex-wrap items-center gap-4 mt-3 text-sm text-gray-400">
              <span className="font-medium text-amber-400">{moduleData.code}</span>
              <span>•</span>
              <span>{moduleData.semester}, {moduleData.year}</span>
              <span>•</span>
              <span>{moduleData.credits} Credits</span>
              <span>•</span>
              <span>{moduleData.department || "Computer Science"}</span>
            </div>
          </div>
        </div>
        <div className="flex gap-3">
          <Link href={`/lecturer/modules/add?edit=${moduleData.id}`}>
            <Button variant="outline" className="flex items-center gap-2">
              <Edit2 size={16} /> Edit Module
            </Button>
          </Link>
          <Link href="/lecturer/exams/create">
            <Button className="bg-amber-600 hover:bg-amber-700 text-white flex items-center gap-2">
              <Plus size={16} /> Create Exam
            </Button>
          </Link>
        </div>
      </div>

      {/* Tabs */}
      <div className="flex overflow-x-auto border-b border-border hide-scrollbar">
        <TabButton active={activeTab === 'overview'} onClick={() => setActiveTab('overview')} icon={<BookOpen size={16} />} label="Overview & Materials" />
        <TabButton active={activeTab === 'students'} onClick={() => setActiveTab('students')} icon={<Users size={16} />} label={`Students (${moduleData.students_count || 95})`} />
        <TabButton active={activeTab === 'exams'} onClick={() => setActiveTab('exams')} icon={<FileSignature size={16} />} label={`Exams (${exams.length})`} />
        <TabButton active={activeTab === 'analytics'} onClick={() => setActiveTab('analytics')} icon={<BarChart3 size={16} />} label="Analytics" />
      </div>

      <div className="mt-6">
        {/* OVERVIEW TAB */}
        {activeTab === 'overview' && (
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            <div className="lg:col-span-2 space-y-6">
              <Card>
                <h3 className="text-lg font-semibold text-white mb-4">Module Description</h3>
                <p className="text-gray-400 text-sm leading-relaxed">
                  {moduleData.description}
                </p>
                <h4 className="text-sm font-semibold text-white mt-6 mb-3">Learning Outcomes</h4>
                <ul className="list-disc pl-5 space-y-2 text-sm text-gray-400">
                  {outcomesList.map((outcome: string, idx: number) => (
                    <li key={idx}>{outcome}</li>
                  ))}
                </ul>
              </Card>

              <Card>
                <div className="flex justify-between items-center mb-6">
                  <h3 className="text-lg font-semibold text-white">Learning Materials</h3>
                  <label className="cursor-pointer bg-amber-600 hover:bg-amber-700 text-white px-3 py-1.5 rounded-lg text-sm font-medium flex items-center gap-2 transition-colors">
                    <UploadCloud size={16} /> {uploading ? "Uploading..." : "Upload File"}
                    <input type="file" onChange={handleFileUpload} className="hidden" />
                  </label>
                </div>
                <div className="space-y-3">
                  {materials.map((mat) => (
                    <MaterialRow
                      key={mat.id}
                      icon={mat.type === "PDF" ? <FileText /> : mat.type === "Video" ? <PlayCircle /> : <BookOpen />}
                      title={mat.title}
                      type={mat.type}
                      size={mat.size}
                      date={mat.date}
                      onDelete={() => handleDeleteMaterial(mat.id)}
                    />
                  ))}
                </div>
              </Card>
            </div>

            <div className="space-y-6">
              <Card className="bg-gradient-to-b from-surface to-surface-hover">
                <h3 className="text-sm font-semibold text-gray-400 uppercase tracking-wider mb-4">Quick Stats</h3>
                <div className="space-y-4">
                  <div className="flex justify-between items-center">
                    <span className="text-gray-300">Enrolled Students</span>
                    <span className="text-xl font-bold text-white">{moduleData.students_count || 95}</span>
                  </div>
                  <div className="flex justify-between items-center">
                    <span className="text-gray-300">Materials Uploaded</span>
                    <span className="text-xl font-bold text-white">{materials.length}</span>
                  </div>
                  <div className="flex justify-between items-center">
                    <span className="text-gray-300">Total Exams</span>
                    <span className="text-xl font-bold text-amber-400">{exams.length}</span>
                  </div>
                </div>
              </Card>
            </div>
          </div>
        )}

        {/* STUDENTS TAB */}
        {activeTab === 'students' && (
          <Card>
            <div className="flex justify-between items-center mb-6">
              <h3 className="text-lg font-bold text-white">Enrolled Students</h3>
              <span className="text-sm text-gray-400">{studentsList.length} Total</span>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="border-b border-border text-xs uppercase tracking-wider text-gray-500">
                    <th className="pb-3">Student Name</th>
                    <th className="pb-3">ID</th>
                    <th className="pb-3">Avg Score</th>
                    <th className="pb-3">Skill Score</th>
                    <th className="pb-3">AI Confidence</th>
                    <th className="pb-3">Status</th>
                    <th className="pb-3 text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border text-sm">
                  {studentsList.map((stu) => (
                    <tr key={stu.id} className="hover:bg-surface-hover/50">
                      <td className="py-3.5 font-medium text-white">{stu.name}</td>
                      <td className="py-3.5 font-mono text-amber-400">{stu.id}</td>
                      <td className="py-3.5 text-white font-bold">{stu.avgScore}%</td>
                      <td className="py-3.5 text-emerald-400">{stu.skillScore}%</td>
                      <td className="py-3.5 text-amber-400">{stu.confidence}%</td>
                      <td className="py-3.5">
                        <span className={`px-2 py-0.5 rounded text-xs font-semibold ${stu.status === 'Excellent' ? 'bg-emerald-500/10 text-emerald-400' : stu.status === 'Good' ? 'bg-blue-500/10 text-blue-400' : 'bg-red-500/10 text-red-400'}`}>
                          {stu.status}
                        </span>
                      </td>
                      <td className="py-3.5 text-right">
                        <Link href={`/lecturer/students/${stu.id}`}>
                          <Button size="sm" variant="outline">View Profile</Button>
                        </Link>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
        )}

        {/* EXAMS TAB */}
        {activeTab === 'exams' && (
          <Card>
            <div className="flex justify-between items-center mb-6">
              <h3 className="text-lg font-bold text-white">Module Examinations</h3>
              <Link href="/lecturer/exams/create">
                <Button size="sm" className="bg-amber-600 hover:bg-amber-700 text-white flex items-center gap-2">
                  <Plus size={16} /> Create Exam
                </Button>
              </Link>
            </div>
            <div className="space-y-4">
              {exams.map((ex) => (
                <div key={ex.id} className="p-4 rounded-xl border border-border bg-surface-hover flex flex-col sm:flex-row sm:items-center justify-between gap-4">
                  <div>
                    <div className="flex items-center gap-3 mb-1">
                      <h4 className="font-bold text-white text-lg">{ex.name}</h4>
                      <span className={`px-2 py-0.5 rounded text-xs font-semibold ${ex.status === 'Active' ? 'bg-emerald-500/10 text-emerald-400' : 'bg-gray-500/10 text-gray-400'}`}>
                        {ex.status}
                      </span>
                    </div>
                    <div className="flex gap-4 text-xs text-gray-400">
                      <span>{ex.questions || 20} Questions</span>
                      <span>•</span>
                      <span>Duration: {ex.duration}</span>
                      <span>•</span>
                      <span>Avg Score: <strong className="text-white">{ex.avgScore || 70}%</strong></span>
                    </div>
                  </div>
                  <div className="flex gap-2">
                    <Link href={`/student/exam/${ex.id}`}>
                      <Button size="sm" variant="outline">Preview Exam</Button>
                    </Link>
                  </div>
                </div>
              ))}
            </div>
          </Card>
        )}

        {/* ANALYTICS TAB */}
        {activeTab === 'analytics' && (
          <div className="space-y-6">
            <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
              <Card className="text-center p-6 border-t-4 border-t-amber-500">
                <div className="text-sm font-semibold text-gray-400 uppercase tracking-wider mb-2">Class Average Score</div>
                <div className="text-4xl font-black text-white">72<span className="text-xl text-gray-500 font-medium">%</span></div>
              </Card>
              <Card className="text-center p-6 border-t-4 border-t-emerald-500">
                <div className="text-sm font-semibold text-gray-400 uppercase tracking-wider mb-2">Highest Score</div>
                <div className="text-4xl font-black text-emerald-400">98<span className="text-xl text-gray-500 font-medium">%</span></div>
              </Card>
              <Card className="text-center p-6 border-t-4 border-t-red-500">
                <div className="text-sm font-semibold text-gray-400 uppercase tracking-wider mb-2">Lowest Score</div>
                <div className="text-4xl font-black text-red-400">34<span className="text-xl text-gray-500 font-medium">%</span></div>
              </Card>
            </div>

            <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
              <Card>
                <h3 className="font-semibold text-white mb-6">Exam Performance Trend</h3>
                <div className="h-72 w-full -ml-4">
                  <ResponsiveContainer width="100%" height="100%">
                    <LineChart data={performanceData}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#27272a" vertical={false} />
                      <XAxis dataKey="name" stroke="#9ca3af" axisLine={false} tickLine={false} />
                      <YAxis stroke="#9ca3af" axisLine={false} tickLine={false} domain={[0, 100]} />
                      <Tooltip contentStyle={{ backgroundColor: '#121214', border: '1px solid #27272a', borderRadius: '8px' }} />
                      <Line type="monotone" dataKey="avg" stroke="#f59e0b" strokeWidth={3} dot={{ r: 4, fill: '#121214', stroke: '#f59e0b', strokeWidth: 2 }} />
                    </LineChart>
                  </ResponsiveContainer>
                </div>
              </Card>

              <Card>
                <h3 className="font-semibold text-white mb-6">Class Skill Distribution</h3>
                <div className="h-72 w-full -ml-4">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={skillDist}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#27272a" vertical={false} />
                      <XAxis dataKey="name" stroke="#9ca3af" axisLine={false} tickLine={false} />
                      <YAxis stroke="#9ca3af" axisLine={false} tickLine={false} />
                      <Tooltip cursor={{ fill: '#27272a', opacity: 0.4 }} contentStyle={{ backgroundColor: '#121214', border: '1px solid #27272a', borderRadius: '8px' }} />
                      <Bar dataKey="count" fill="#10b981" radius={[4, 4, 0, 0]} barSize={40} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </Card>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

function TabButton({ active, onClick, icon, label }: any) {
  return (
    <button
      onClick={onClick}
      className={`flex items-center gap-2 px-5 py-4 font-medium text-sm transition-colors border-b-2 whitespace-nowrap cursor-pointer ${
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

function MaterialRow({ icon, title, type, size, date, onDelete }: any) {
  return (
    <div className="flex items-center justify-between p-4 rounded-xl border border-border bg-surface-hover group hover:border-amber-500/30 transition-colors">
      <div className="flex items-center gap-4">
        <div className="p-2 rounded-lg bg-surface border border-border text-amber-500 group-hover:bg-amber-500 group-hover:text-white transition-colors">
          {React.cloneElement(icon, { className: "w-5 h-5" })}
        </div>
        <div>
          <h4 className="text-sm font-semibold text-white">{title}</h4>
          <div className="flex gap-2 text-xs text-gray-500 mt-1">
            <span>{type}</span>
            <span>•</span>
            <span>{size}</span>
            <span>•</span>
            <span>{date}</span>
          </div>
        </div>
      </div>
      <div className="flex gap-2">
        <button
          onClick={onDelete}
          className="p-2 text-gray-400 hover:text-red-400 rounded-lg hover:bg-red-500/10 transition-colors cursor-pointer"
          title="Delete Material"
        >
          <Trash2 size={16} />
        </button>
      </div>
    </div>
  );
}
