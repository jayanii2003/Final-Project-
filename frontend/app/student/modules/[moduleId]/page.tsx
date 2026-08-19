"use client";

import React, { useState, useEffect } from 'react';
import { Card } from "@/components/Card";
import { Button } from "@/components/Button";
import Link from "next/link";
import { ArrowLeft, BookOpen, FileText, Video, File as FileIcon, Calendar, Clock, Trophy } from "lucide-react";
import { ApiError, getExams, getModule } from "@/lib/api";

interface ModuleData {
  id: string;
  code: string;
  name: string;
  description?: string;
  semester?: number;
  year?: number;
  lecturer?: string;
  credits?: number;
  department?: string;
  learningOutcomes?: string[] | string;
  materials?: any[];
}

interface ExamData {
  id: string;
  name: string;
  duration_minutes: number;
  total_marks: number;
  status: string;
  module_code: string;
}

export default function ModuleDetail({ params }: { params: Promise<{ moduleId: string }> }) {
  const resolvedParams = React.use(params);
  const moduleId = resolvedParams.moduleId;
  
  const [activeTab, setActiveTab] = useState('overview');
  const [moduleData, setModuleData] = useState<ModuleData | null>(null);
  const [exams, setExams] = useState<ExamData[]>([]);
  const [loading, setLoading] = useState(true);

  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;

    async function loadData() {
      setLoading(true);
      setError(null);
      try {
        // Through the shared client, so the call is same-origin and carries the
        // session cookie. A direct call to the backend's own address arrived
        // without it and every module reported "Failed to load".
        const mod = (await getModule(moduleId)) as unknown as ModuleData;
        if (!active) return;
        setModuleData(mod);

        if (mod?.code) {
          try {
            const examList = (await getExams(mod.code)) as unknown as ExamData[];
            if (active) setExams(examList ?? []);
          } catch {
            // The module itself loaded; an empty exam list is not a failure.
            if (active) setExams([]);
          }
        }
      } catch (caught) {
        if (active) {
          setError(
            caught instanceof ApiError ? caught.detail : "Could not load this module.",
          );
        }
      } finally {
        if (active) setLoading(false);
      }
    }

    void loadData();
    return () => {
      active = false;
    };
  }, [moduleId]);

  if (loading) {
    return <div className="p-8 text-center text-gray-400">Loading module details...</div>;
  }

  if (!moduleData) {
    return (
      <div className="p-8 text-center space-y-3">
        <p className="text-red-400">{error || "Could not load this module."}</p>
        <Link href="/student/modules">
          <Button variant="secondary" size="sm">Back to my modules</Button>
        </Link>
      </div>
    );
  }

  // The API sends the outcomes as one newline separated string. Treating it as
  // an array crashed the page, because a string passes a `.length > 0` guard and
  // then has no `.map`.
  const rawOutcomes = moduleData.learningOutcomes;
  const outcomes: string[] = Array.isArray(rawOutcomes)
    ? rawOutcomes.filter(Boolean)
    : typeof rawOutcomes === "string"
      ? rawOutcomes.split(/\r?\n/).map((line) => line.trim()).filter(Boolean)
      : [];

  const materials = moduleData.materials || [
    { id: 1, title: 'Lecture 1: Introduction', type: 'pdf', size: '2.4 MB', date: 'Oct 12, 2023' },
    { id: 2, title: 'Tutorial 1 Recording', type: 'video', size: '145 MB', date: 'Oct 15, 2023' },
    { id: 3, title: 'Assignment 1 Requirements', type: 'doc', size: '1.2 MB', date: 'Oct 18, 2023' },
  ];

  return (
    <div className="space-y-6 max-w-7xl mx-auto animate-in fade-in duration-500 pb-12">
      {/* Header Profile Card */}
      <Card className="p-6 bg-gradient-to-r from-surface to-surface-hover border-t-4 border-t-blue-500 relative overflow-hidden">
        <div className="absolute right-0 top-0 w-64 h-64 bg-blue-500/5 rounded-full blur-3xl -translate-y-1/2 translate-x-1/2"></div>
        
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-6 relative z-10">
          <div className="flex items-center gap-6">
            <Link href="/student/modules" className="p-2 rounded-lg hover:bg-surface border border-transparent hover:border-border transition-all">
              <ArrowLeft className="w-5 h-5 text-gray-400" />
            </Link>
            <div className="w-20 h-20 rounded-full bg-blue-500/20 text-blue-500 border-2 border-blue-500/30 flex items-center justify-center">
              <BookOpen size={32} />
            </div>
            <div>
              <div className="flex items-center gap-3 mb-1">
                <h1 className="text-3xl font-bold text-white tracking-tight">{moduleData.name}</h1>
                <span className="px-2 py-0.5 rounded text-xs font-medium bg-blue-500/10 text-blue-400 border border-blue-500/20">{moduleData.code}</span>
              </div>
              <div className="flex items-center gap-4 text-sm text-gray-400">
                <span>Semester {moduleData.semester || 1}</span>
                <span>•</span>
                <span>Year {moduleData.year || 3}</span>
                <span>•</span>
                <span>Lecturer: {moduleData.lecturer || 'TBA'}</span>
              </div>
              <p className="text-sm text-gray-500 mt-2 line-clamp-2 max-w-2xl">{moduleData.description || 'No description available for this module.'}</p>
            </div>
          </div>
        </div>
      </Card>

      {/* Tabs */}
      <div className="flex overflow-x-auto border-b border-border hide-scrollbar">
        <TabButton active={activeTab === 'overview'} onClick={() => setActiveTab('overview')} label="Overview" />
        <TabButton active={activeTab === 'materials'} onClick={() => setActiveTab('materials')} label="Learning Materials" />
        <TabButton active={activeTab === 'exams'} onClick={() => setActiveTab('exams')} label="Exams" />
        <TabButton active={activeTab === 'progress'} onClick={() => setActiveTab('progress')} label="My Progress" />
      </div>

      <div className="mt-6">
        {activeTab === 'overview' && (
          <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
            <Card className="md:col-span-2 p-6">
              <h3 className="text-lg font-semibold text-white mb-4">Module Description</h3>
              <p className="text-gray-400 mb-6">{moduleData.description || 'N/A'}</p>
              
              <h3 className="text-lg font-semibold text-white mb-4">Learning Outcomes</h3>
              <ul className="list-disc list-inside text-gray-400 space-y-2">
                {outcomes.length > 0 ? (
                  outcomes.map((outcome, idx) => (
                    <li key={idx}>{outcome}</li>
                  ))
                ) : (
                  <>
                    <li>Understand the core principles of {moduleData.name}</li>
                    <li>Apply concepts in practical scenarios</li>
                    <li>Develop critical thinking and problem-solving skills</li>
                  </>
                )}
              </ul>
            </Card>
            <Card className="p-6">
              <h3 className="text-lg font-semibold text-white mb-4">Details</h3>
              <div className="space-y-4">
                <div>
                  <div className="text-xs text-gray-500 uppercase">Credits</div>
                  <div className="text-white font-medium">{moduleData.credits || 4}</div>
                </div>
                <div>
                  <div className="text-xs text-gray-500 uppercase">Department</div>
                  <div className="text-white font-medium">{moduleData.department || 'Computer Science'}</div>
                </div>
              </div>
            </Card>
          </div>
        )}

        {activeTab === 'materials' && (
          <Card className="p-6">
            <h3 className="text-lg font-semibold text-white mb-6">Learning Materials</h3>
            <div className="space-y-4">
              {materials.map((item, idx) => (
                <div key={idx} className="flex items-center justify-between p-4 bg-surface-hover rounded-xl border border-border">
                  <div className="flex items-center gap-4">
                    <div className={`p-3 rounded-lg ${item.type === 'pdf' ? 'bg-red-500/10 text-red-500' : item.type === 'video' ? 'bg-blue-500/10 text-blue-500' : 'bg-gray-500/10 text-gray-400'}`}>
                      {item.type === 'pdf' ? <FileText size={24} /> : item.type === 'video' ? <Video size={24} /> : <FileIcon size={24} />}
                    </div>
                    <div>
                      <div className="text-white font-medium">{item.title}</div>
                      <div className="text-sm text-gray-500">{item.size} • Uploaded on {item.date}</div>
                    </div>
                  </div>
                  <Button variant="outline" size="sm">Download</Button>
                </div>
              ))}
            </div>
          </Card>
        )}

        {activeTab === 'exams' && (
          <div className="space-y-4">
            <h3 className="text-lg font-semibold text-white mb-4">Module Exams</h3>
            {exams.length > 0 ? (
              exams.map((exam) => (
                <Card key={exam.id} className="p-6">
                  <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
                    <div>
                      <div className="flex items-center gap-3 mb-2">
                        <h4 className="text-xl font-bold text-white">{exam.name}</h4>
                        <span className={`px-2 py-0.5 rounded text-xs font-medium ${exam.status === 'Active' ? 'bg-emerald-500/10 text-emerald-400 border border-emerald-500/20' : exam.status === 'Upcoming' ? 'bg-blue-500/10 text-blue-400 border border-blue-500/20' : 'bg-gray-500/10 text-gray-400 border border-gray-500/20'}`}>
                          {exam.status || 'Active'}
                        </span>
                      </div>
                      <div className="flex items-center gap-4 text-sm text-gray-400">
                        <span className="flex items-center gap-1"><Clock size={14} /> {exam.duration_minutes || 60} mins</span>
                        <span className="flex items-center gap-1"><Trophy size={14} /> {exam.total_marks || 100} Marks</span>
                      </div>
                    </div>
                    <div>
                      {(exam.status === 'Active' || !exam.status) && (
                        <Link href={`/student/exam/${exam.id}`}>
                          <Button className="bg-emerald-600 hover:bg-emerald-700 text-white w-full md:w-auto">Start Exam</Button>
                        </Link>
                      )}
                    </div>
                  </div>
                </Card>
              ))
            ) : (
              <Card className="p-8 text-center text-gray-400">
                No exams available for this module yet.
              </Card>
            )}
          </div>
        )}

        {activeTab === 'progress' && (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
            <Card className="p-6">
              <h3 className="text-lg font-semibold text-white mb-6">Overall Progress</h3>
              <div className="flex justify-around mb-8">
                <div className="text-center">
                  <div className="text-4xl font-black text-blue-500 mb-2">80%</div>
                  <div className="text-sm text-gray-400">Skill Score</div>
                </div>
                <div className="text-center">
                  <div className="text-4xl font-black text-amber-500 mb-2">8/12</div>
                  <div className="text-sm text-gray-400">Completed Lessons</div>
                </div>
              </div>
            </Card>
            <Card className="p-6">
              <h3 className="text-lg font-semibold text-white mb-6">Topic Mastery</h3>
              <div className="space-y-4">
                <SkillBar topic="Introduction" score={95} />
                <SkillBar topic="Core Concepts" score={80} color="bg-blue-500" />
                <SkillBar topic="Advanced Topics" score={45} color="bg-amber-500" />
                <SkillBar topic="Practical Application" score={60} color="bg-blue-500" />
              </div>
            </Card>
          </div>
        )}
      </div>
    </div>
  );
}

function TabButton({ active, onClick, label }: { active: boolean, onClick: () => void, label: string }) {
  return (
    <button 
      onClick={onClick}
      className={`px-5 py-4 font-medium text-sm transition-colors border-b-2 whitespace-nowrap ${
        active 
          ? 'border-blue-500 text-blue-500' 
          : 'border-transparent text-gray-400 hover:text-white hover:border-gray-600'
      }`}
    >
      {label}
    </button>
  );
}

function SkillBar({ topic, score, color = "bg-emerald-500" }: { topic: string, score: number, color?: string }) {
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
