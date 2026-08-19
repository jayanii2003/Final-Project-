"use client";

import React, { useState, useEffect } from 'react';
import { Card } from "@/components/Card";
import { Button } from "@/components/Button";
import { Search, Eye, Trash2, BookOpen } from "lucide-react";
import { getModules, deleteModule } from "@/lib/api";

export default function AdminModuleManagement() {
  const [search, setSearch] = useState("");
  const [selectedModule, setSelectedModule] = useState<any | null>(null);
  const [modalMode, setModalMode] = useState<'view' | 'delete' | null>(null);

  const [modules, setModules] = useState<any[]>([
    { id: "se3040", name: "Software Engineering", code: "SE3040", lecturer: "Dr. John Smith", students: 120 },
    { id: "cs301", name: "Advanced Data Structures", code: "CS301", lecturer: "Dr. Alan Turing", students: 95 },
    { id: "cs303", name: "Database Systems", code: "CS303", lecturer: "Prof. Edgar Codd", students: 127 }
  ]);

  useEffect(() => {
    async function loadModules() {
      const liveData = await getModules();
      if (liveData && liveData.length > 0) {
        setModules(liveData.map(m => ({
          id: m.id,
          name: m.name,
          code: m.code,
          lecturer: m.lecturer_name || "Dr. John Smith",
          students: m.students || 120
        })));
      }
    }
    loadModules();
  }, []);

  const filtered = modules.filter(m => 
    m.name.toLowerCase().includes(search.toLowerCase()) || 
    m.code.toLowerCase().includes(search.toLowerCase()) ||
    m.lecturer.toLowerCase().includes(search.toLowerCase())
  );

  const handleDeleteConfirm = async () => {
    if (selectedModule) {
      await deleteModule(selectedModule.id);
      setModules(modules.filter(m => m.id !== selectedModule.id));
      setModalMode(null);
      setSelectedModule(null);
    }
  };

  return (
    <div className="space-y-8 animate-in fade-in duration-500 max-w-7xl mx-auto pb-12">
      
      {/* Header */}
      <div>
        <h1 className="text-3xl font-bold text-white tracking-tight">System Module Oversight</h1>
        <p className="text-gray-400 mt-1">Review all lecturer-created modules and manage inappropriate content.</p>
      </div>

      <Card className="p-4">
        <div className="relative">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-5 h-5 text-gray-400" />
          <input 
            type="text" 
            placeholder="Search modules by name, code, or lecturer..." 
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="w-full pl-10 pr-4 py-2.5 bg-surface-hover border border-border rounded-lg text-white placeholder:text-gray-500 focus:outline-none focus:border-purple-500 transition-colors"
          />
        </div>
      </Card>

      {/* Modules Table */}
      <Card className="overflow-hidden border-t-4 border-t-purple-500 p-0">
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="bg-surface-hover/60 border-b border-border">
                <th className="px-6 py-4 text-xs font-semibold text-gray-400 uppercase tracking-wider">Module Code</th>
                <th className="px-6 py-4 text-xs font-semibold text-gray-400 uppercase tracking-wider">Module Name</th>
                <th className="px-6 py-4 text-xs font-semibold text-gray-400 uppercase tracking-wider">Assigned Lecturer</th>
                <th className="px-6 py-4 text-xs font-semibold text-gray-400 uppercase tracking-wider">Students Enrolled</th>
                <th className="px-6 py-4 text-xs font-semibold text-gray-400 uppercase tracking-wider text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {filtered.map((mod) => (
                <tr key={mod.id} className="hover:bg-surface-hover/30 transition-colors">
                  <td className="px-6 py-4 font-mono text-sm text-purple-400">{mod.code}</td>
                  <td className="px-6 py-4 font-semibold text-white">{mod.name}</td>
                  <td className="px-6 py-4 text-sm text-gray-300">{mod.lecturer}</td>
                  <td className="px-6 py-4 text-sm text-gray-400">{mod.students} Students</td>
                  <td className="px-6 py-4 text-right">
                    <div className="flex justify-end gap-2">
                      <button onClick={() => { setSelectedModule(mod); setModalMode('view'); }} className="p-1.5 text-gray-400 hover:text-white rounded-lg hover:bg-surface" title="View"><Eye size={16} /></button>
                      <button onClick={() => { setSelectedModule(mod); setModalMode('delete'); }} className="p-1.5 text-gray-400 hover:text-red-400 rounded-lg hover:bg-red-500/10" title="Delete"><Trash2 size={16} /></button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      {/* Modals */}
      {modalMode && selectedModule && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm p-4 animate-in fade-in duration-200">
          <Card className="max-w-md w-full p-6 bg-surface">
            {modalMode === 'view' && (
              <div>
                <h3 className="text-xl font-bold text-white mb-4">Module Details</h3>
                <div className="space-y-3 text-sm">
                  <div><span className="text-gray-400">Code:</span> <strong className="text-purple-400">{selectedModule.code}</strong></div>
                  <div><span className="text-gray-400">Name:</span> <strong className="text-white">{selectedModule.name}</strong></div>
                  <div><span className="text-gray-400">Lecturer:</span> <strong className="text-white">{selectedModule.lecturer}</strong></div>
                  <div><span className="text-gray-400">Students:</span> <strong className="text-emerald-400">{selectedModule.students}</strong></div>
                </div>
                <div className="mt-6 flex justify-end">
                  <Button variant="outline" onClick={() => setModalMode(null)}>Close</Button>
                </div>
              </div>
            )}

            {modalMode === 'delete' && (
              <div>
                <h3 className="text-xl font-bold text-white mb-2">Delete Module</h3>
                <p className="text-gray-300 text-sm mb-6 leading-relaxed">
                  Are you sure you want to delete <span className="font-semibold text-white">{selectedModule.name}</span>? This will remove it from both the Lecturer Portal and Student Portal automatically.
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
