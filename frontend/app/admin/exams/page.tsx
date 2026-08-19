"use client";

import React, { useState, useEffect } from 'react';
import { Card } from "@/components/Card";
import { Button } from "@/components/Button";
import { Search, Eye, Trash2, FileSignature } from "lucide-react";
import { getExams, deleteExam } from "@/lib/api";

export default function AdminExamManagement() {
  const [search, setSearch] = useState("");
  const [selectedExam, setSelectedExam] = useState<any | null>(null);
  const [modalMode, setModalMode] = useState<'view' | 'delete' | null>(null);

  const [exams, setExams] = useState<any[]>([
    { id: "exam-001", name: "Adaptive Database Exam", module: "Database Systems (CS303)", lecturer: "Prof. Edgar Codd", status: "Completed" },
    { id: "exam-002", name: "Data Structures Midterm", module: "Advanced Data Structures (CS301)", lecturer: "Dr. Alan Turing", status: "Active" },
    { id: "exam-003", name: "Software Architecture Quiz", module: "Software Engineering (SE3040)", lecturer: "Dr. John Smith", status: "Upcoming" }
  ]);

  useEffect(() => {
    async function loadExams() {
      const liveData = await getExams();
      if (liveData && liveData.length > 0) {
        setExams(liveData.map(e => ({
          id: e.id,
          name: e.name,
          module: e.module,
          lecturer: "Dr. John Smith",
          status: e.status
        })));
      }
    }
    loadExams();
  }, []);

  const filtered = exams.filter(e => 
    e.name.toLowerCase().includes(search.toLowerCase()) || 
    e.module.toLowerCase().includes(search.toLowerCase()) ||
    e.lecturer.toLowerCase().includes(search.toLowerCase())
  );

  const handleDeleteConfirm = async () => {
    if (selectedExam) {
      await deleteExam(selectedExam.id);
      setExams(exams.filter(e => e.id !== selectedExam.id));
      setModalMode(null);
      setSelectedExam(null);
    }
  };

  return (
    <div className="space-y-8 animate-in fade-in duration-500 max-w-7xl mx-auto pb-12">
      
      {/* Header */}
      <div>
        <h1 className="text-3xl font-bold text-white tracking-tight">System Examination Oversight</h1>
        <p className="text-gray-400 mt-1">Monitor all examinations published across modules. Administrators cannot create exams.</p>
      </div>

      <Card className="p-4">
        <div className="relative">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-5 h-5 text-gray-400" />
          <input 
            type="text" 
            placeholder="Search exams by title, module, or lecturer..." 
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="w-full pl-10 pr-4 py-2.5 bg-surface-hover border border-border rounded-lg text-white placeholder:text-gray-500 focus:outline-none focus:border-purple-500 transition-colors"
          />
        </div>
      </Card>

      {/* Exams Table */}
      <Card className="overflow-hidden border-t-4 border-t-purple-500 p-0">
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="bg-surface-hover/60 border-b border-border">
                <th className="px-6 py-4 text-xs font-semibold text-gray-400 uppercase tracking-wider">Exam Title</th>
                <th className="px-6 py-4 text-xs font-semibold text-gray-400 uppercase tracking-wider">Module</th>
                <th className="px-6 py-4 text-xs font-semibold text-gray-400 uppercase tracking-wider">Created By</th>
                <th className="px-6 py-4 text-xs font-semibold text-gray-400 uppercase tracking-wider">Status</th>
                <th className="px-6 py-4 text-xs font-semibold text-gray-400 uppercase tracking-wider text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {filtered.map((exam) => (
                <tr key={exam.id} className="hover:bg-surface-hover/30 transition-colors">
                  <td className="px-6 py-4 font-semibold text-white">{exam.name}</td>
                  <td className="px-6 py-4 text-sm text-purple-400 font-medium">{exam.module}</td>
                  <td className="px-6 py-4 text-sm text-gray-300">{exam.lecturer}</td>
                  <td className="px-6 py-4">
                    <span className={`px-2.5 py-1 text-xs font-semibold rounded-md border ${
                      exam.status === 'Active' 
                        ? 'bg-emerald-500/10 text-emerald-400 border-emerald-500/20' 
                        : (exam.status === 'Completed' ? 'bg-blue-500/10 text-blue-400 border-blue-500/20' : 'bg-amber-500/10 text-amber-400 border-amber-500/20')
                    }`}>
                      {exam.status}
                    </span>
                  </td>
                  <td className="px-6 py-4 text-right">
                    <div className="flex justify-end gap-2">
                      <button onClick={() => { setSelectedExam(exam); setModalMode('view'); }} className="p-1.5 text-gray-400 hover:text-white rounded-lg hover:bg-surface" title="View"><Eye size={16} /></button>
                      <button onClick={() => { setSelectedExam(exam); setModalMode('delete'); }} className="p-1.5 text-gray-400 hover:text-red-400 rounded-lg hover:bg-red-500/10" title="Delete"><Trash2 size={16} /></button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      {/* Modals */}
      {modalMode && selectedExam && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm p-4 animate-in fade-in duration-200">
          <Card className="max-w-md w-full p-6 bg-surface">
            {modalMode === 'view' && (
              <div>
                <h3 className="text-xl font-bold text-white mb-4">Examination Information</h3>
                <div className="space-y-3 text-sm">
                  <div><span className="text-gray-400">Exam Title:</span> <strong className="text-white">{selectedExam.name}</strong></div>
                  <div><span className="text-gray-400">Target Module:</span> <strong className="text-purple-400">{selectedExam.module}</strong></div>
                  <div><span className="text-gray-400">Created By:</span> <strong className="text-white">{selectedExam.lecturer}</strong></div>
                  <div><span className="text-gray-400">Status:</span> <strong className="text-emerald-400">{selectedExam.status}</strong></div>
                </div>
                <div className="mt-6 flex justify-end">
                  <Button variant="outline" onClick={() => setModalMode(null)}>Close</Button>
                </div>
              </div>
            )}

            {modalMode === 'delete' && (
              <div>
                <h3 className="text-xl font-bold text-white mb-2">Delete Examination</h3>
                <p className="text-gray-300 text-sm mb-6 leading-relaxed">
                  Are you sure you want to delete <span className="font-semibold text-white">{selectedExam.name}</span>? This will remove it from both Lecturer and Student portals.
                </p>
                <div className="flex justify-end gap-3">
                  <Button variant="outline" onClick={() => setModalMode(null)}>Cancel</Button>
                  <Button className="bg-red-600 hover:bg-red-700 text-white" onClick={handleDeleteConfirm}>Confirm Delete</Button>
                </div>
              </div>
            )}
          </Card>
        </div>
      )}
    </div>
  );
}
