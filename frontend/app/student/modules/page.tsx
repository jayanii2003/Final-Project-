"use client";

import React, { useState, useEffect } from 'react';
import { Card } from "@/components/Card";
import { Button } from "@/components/Button";
import Link from "next/link";
import { BookOpen, User, Calendar } from "lucide-react";
import { getModules } from '@/lib/api';

export default function MyModules() {
  const [modules, setModules] = useState<any[]>([
    {
      id: "se3040",
      name: "Software Engineering",
      code: "SE3040",
      lecturer: "Dr. John Smith",
      semester: "Semester 2",
      academicYear: "Year 3",
      description: "Learn advanced software engineering principles and design patterns.",
      progress: 62,
      skillScore: 82,
      lessonsCompleted: 8,
      totalLessons: 12,
      examsCompleted: 3,
      totalExams: 5,
      upcomingExam: "20 July 2026",
      status: "Active"
    },
    {
      id: "cs301",
      name: "Advanced Data Structures",
      code: "CS301",
      lecturer: "Dr. Alan Turing",
      semester: "Semester 2",
      academicYear: "Year 3",
      description: "Deep dive into trees, graphs, and dynamic programming.",
      progress: 75,
      skillScore: 88,
      lessonsCompleted: 8,
      totalLessons: 10,
      examsCompleted: 3,
      totalExams: 4,
      upcomingExam: "25 July 2026",
      status: "Active"
    },
    {
      id: "cs303",
      name: "Database Systems",
      code: "CS303",
      lecturer: "Prof. Edgar Codd",
      semester: "Semester 1",
      academicYear: "Year 3",
      description: "Relational database design, normalization, and SQL optimization.",
      progress: 100,
      skillScore: 92,
      lessonsCompleted: 15,
      totalLessons: 15,
      examsCompleted: 4,
      totalExams: 4,
      upcomingExam: null,
      status: "Completed"
    }
  ]);

  useEffect(() => {
    async function loadLiveData() {
      const liveData = await getModules();
      if (liveData && liveData.length > 0) {
        setModules(liveData.map(m => ({
          id: m.id,
          name: m.name,
          code: m.code,
          lecturer: "Dr. John Smith",
          semester: m.semester,
          academicYear: m.year,
          description: m.description,
          progress: m.progress || 50,
          skillScore: 80,
          lessonsCompleted: 5,
          totalLessons: 10,
          examsCompleted: m.exams || 0,
          totalExams: m.exams || 2,
          upcomingExam: m.status === 'Active' ? 'Upcoming' : null,
          status: m.status
        })));
      }
    }
    loadLiveData();
  }, []);

  return (
    <div className="space-y-8 animate-in fade-in duration-500">
      
      <div>
        <h1 className="text-3xl font-bold text-white tracking-tight">My Modules</h1>
        <p className="text-gray-400 mt-1">Manage your enrolled modules and track your progress.</p>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
        {modules.map((mod) => (
          <Card key={mod.id} className="flex flex-col border-t-4 border-t-primary-500 hover:shadow-primary-500/20">
            <div className="flex justify-between items-start mb-4">
              <div className="p-3 bg-primary-500/10 rounded-lg text-primary-500 border border-primary-500/20">
                <BookOpen className="w-6 h-6" />
              </div>
              <div className={`px-2.5 py-1 text-xs font-semibold rounded-full border ${
                mod.status === 'Active' 
                  ? 'bg-emerald-500/10 text-emerald-400 border-emerald-500/20' 
                  : 'bg-gray-500/10 text-gray-400 border-gray-500/20'
              }`}>
                {mod.status === 'Active' ? '🟢 Active' : '⚪ Completed'}
              </div>
            </div>

            <h2 className="text-xl font-bold text-white mb-1 line-clamp-1">{mod.name}</h2>
            <div className="flex gap-2 text-sm text-gray-400 mb-4">
              <span className="font-medium text-primary-300">{mod.code}</span>
              <span>•</span>
              <span>{mod.semester}, {mod.academicYear}</span>
            </div>

            <div className="text-sm text-gray-400 mb-6 flex items-center gap-2">
              <User className="w-4 h-4" /> Lecturer: <span className="text-white">{mod.lecturer}</span>
            </div>

            {/* Progress Section */}
            <div className="space-y-4 mb-6">
              <div>
                <div className="flex justify-between text-sm mb-1">
                  <span className="text-gray-400 font-medium">Progress</span>
                  <span className="text-white font-medium">{mod.progress}%</span>
                </div>
                <div className="w-full bg-surface-hover h-2 rounded-full overflow-hidden">
                  <div className="bg-primary-500 h-full rounded-full" style={{ width: `${mod.progress}%` }} />
                </div>
              </div>

              <div className="grid grid-cols-2 gap-4 pt-2">
                <div className="p-3 rounded-lg bg-surface border border-border">
                  <div className="text-xs text-gray-500 uppercase tracking-wider mb-1">Skill Score</div>
                  <div className="text-lg font-bold text-emerald-400">{mod.skillScore}%</div>
                </div>
                <div className="p-3 rounded-lg bg-surface border border-border">
                  <div className="text-xs text-gray-500 uppercase tracking-wider mb-1">Upcoming Exam</div>
                  <div className="text-sm font-medium text-white flex items-center gap-1">
                    {mod.upcomingExam ? (
                      <>
                        <Calendar className="w-3.5 h-3.5 text-primary-400" />
                        {mod.upcomingExam}
                      </>
                    ) : 'None'}
                  </div>
                </div>
              </div>

              <div className="grid grid-cols-2 gap-4 text-sm text-gray-400">
                <div className="flex flex-col">
                  <span>Lessons</span>
                  <span className="text-white font-medium">{mod.lessonsCompleted} / {mod.totalLessons}</span>
                </div>
                <div className="flex flex-col">
                  <span>Exams</span>
                  <span className="text-white font-medium">{mod.examsCompleted} / {mod.totalExams}</span>
                </div>
              </div>
            </div>

            <div className="mt-auto pt-4 border-t border-border">
              <Link href={`/student/modules/${mod.id}`}>
                <Button fullWidth>Open Module</Button>
              </Link>
            </div>
          </Card>
        ))}
      </div>
    </div>
  );
}
