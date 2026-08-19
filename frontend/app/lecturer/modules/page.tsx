"use client";

import React, { useState, useEffect } from 'react';
import { Card } from "@/components/Card";
import { Button } from "@/components/Button";
import Link from "next/link";
import { Search, Plus, Filter, Users, FileSignature, BookOpen, Trash2, Calendar } from "lucide-react";
import { ApiError, deleteModule, getModules } from '@/lib/api';

interface ModuleRow {
  id: string;
  code: string;
  name: string;
  semester: string;
  year: string;
  credits: number;
  department?: string;
  students: number;
  exams: number;
  progress: number;
  status: string;
  lastUpdated: string;
}

export default function ManageModules() {
  const [search, setSearch] = useState("");
  const [deleteModuleId, setDeleteModuleId] = useState<string | null>(null);

  // Previously seeded with three invented modules, which rendered as real data
  // whenever the API was unreachable.
  const [modules, setModules] = useState<ModuleRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;

    async function loadData() {
      try {
        const liveData = await getModules();
        if (active) {
          setModules(liveData as unknown as ModuleRow[]);
          setError(null);
        }
      } catch (caught) {
        if (active) {
          setError(
            caught instanceof ApiError ? caught.detail : "Could not load modules.",
          );
        }
      } finally {
        if (active) setLoading(false);
      }
    }
    void loadData();

    const handleSync = () => loadData();
    window.addEventListener("aeg_modules_updated", handleSync);
    window.addEventListener("storage", handleSync);
    return () => {
      active = false;
      window.removeEventListener("aeg_modules_updated", handleSync);
      window.removeEventListener("storage", handleSync);
    };
  }, []);

  const filteredModules = modules.filter(m => 
    m.name.toLowerCase().includes(search.toLowerCase()) || 
    m.code.toLowerCase().includes(search.toLowerCase())
  );

  const handleDeleteConfirm = async () => {
    if (deleteModuleId) {
      await deleteModule(deleteModuleId);
      setModules(modules.filter(m => m.id !== deleteModuleId));
      setDeleteModuleId(null);
    }
  };

  const moduleToDelete = modules.find(m => m.id === deleteModuleId);

  return (
    <div className="space-y-8 animate-in fade-in duration-500 max-w-7xl mx-auto">
      
      {/* Header & Controls */}
      <div className="flex flex-col md:flex-row justify-between items-start md:items-center gap-4">
        <div>
          <h1 className="text-3xl font-bold text-white tracking-tight">Manage Modules</h1>
          <p className="text-gray-400 mt-1">Create, edit, and oversee all your assigned academic modules.</p>
        </div>
        <Link href="/lecturer/modules/add">
          <Button className="flex items-center gap-2 bg-amber-600 hover:bg-amber-700 text-white">
            <Plus size={16} /> Add New Module
          </Button>
        </Link>
      </div>

      <Card className="p-4 flex flex-col md:flex-row gap-4">
        <div className="relative flex-1">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-5 h-5 text-gray-400" />
          <input 
            type="text" 
            placeholder="Search by module name or code..." 
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="w-full pl-10 pr-4 py-2.5 bg-surface-hover border border-border rounded-lg text-white placeholder:text-gray-500 focus:outline-none focus:border-amber-500 transition-colors"
          />
        </div>
        <div className="flex gap-2 shrink-0">
          <select className="px-3 py-2.5 bg-surface-hover border border-border rounded-lg text-white focus:outline-none focus:border-amber-500">
            <option>All Semesters</option>
            <option>Semester 1</option>
            <option>Semester 2</option>
          </select>
          <select className="px-3 py-2.5 bg-surface-hover border border-border rounded-lg text-white focus:outline-none focus:border-amber-500">
            <option>All Status</option>
            <option>Active</option>
            <option>Archived</option>
          </select>
          <Button variant="outline" className="px-3">
            <Filter size={18} />
          </Button>
        </div>
      </Card>

      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
        {filteredModules.map((mod) => (
          <ModuleCard key={mod.id} module={mod} onDeleteRequest={(id: string) => setDeleteModuleId(id)} />
        ))}
      </div>

      {/* Delete Confirmation Modal */}
      {deleteModuleId && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm p-4 animate-in fade-in duration-200">
          <Card className="max-w-md w-full p-6 border-red-500/30 bg-surface">
            <h3 className="text-xl font-bold text-white mb-2">Delete Module</h3>
            <p className="text-gray-300 text-sm mb-6 leading-relaxed">
              Are you sure you want to delete <span className="font-semibold text-white">{moduleToDelete?.name} ({moduleToDelete?.code})</span>? This action cannot be undone and will remove it from the Student Portal immediately.
            </p>
            <div className="flex justify-end gap-3">
              <Button variant="outline" onClick={() => setDeleteModuleId(null)}>Cancel</Button>
              <Button className="bg-red-600 hover:bg-red-700 text-white" onClick={handleDeleteConfirm}>Delete</Button>
            </div>
          </Card>
        </div>
      )}
    </div>
  );
}

function ModuleCard({ module, onDeleteRequest }: any) {
  const isActive = module.status === "Active";

  return (
    <Card className="flex flex-col border-t-4 border-t-amber-500 hover:shadow-amber-500/10">
      <div className="flex justify-between items-start mb-4">
        <div className="w-12 h-12 rounded-xl bg-amber-500/10 text-amber-500 flex items-center justify-center border border-amber-500/20">
          <BookOpen className="w-6 h-6" />
        </div>
        <div className="flex items-center gap-2">
          <span className={`px-2 py-1 text-xs font-semibold rounded-md border ${isActive ? 'bg-emerald-500/10 text-emerald-400 border-emerald-500/20' : 'bg-gray-500/10 text-gray-400 border-gray-500/20'}`}>
            {module.status}
          </span>
          <button 
            onClick={() => onDeleteRequest(module.id)} 
            className="text-gray-400 hover:text-red-400 p-1.5 rounded-lg hover:bg-red-500/10 transition-colors"
            title="Delete Module"
          >
            <Trash2 size={18} />
          </button>
        </div>
      </div>

      <h3 className="text-xl font-bold text-white mb-1 line-clamp-1">{module.name}</h3>
      <div className="flex gap-2 text-sm text-gray-400 mb-2">
        <span className="font-medium text-amber-400">{module.code}</span>
        <span>â€¢</span>
        <span>{module.semester}, {module.year}</span>
        <span>â€¢</span>
        <span>{module.credits} Credits</span>
      </div>

      <div className="flex items-center gap-1.5 text-xs text-gray-500 mb-4">
        <Calendar className="w-3.5 h-3.5" />
        <span>Updated: {module.lastUpdated}</span>
      </div>

      <div className="grid grid-cols-2 gap-4 mb-6">
        <div className="p-3 bg-surface border border-border rounded-lg flex items-center gap-3">
          <Users className="w-5 h-5 text-gray-400" />
          <div>
            <div className="text-lg font-bold text-white leading-none">{module.students || 120}</div>
            <div className="text-[10px] text-gray-500 uppercase mt-1">Students</div>
          </div>
        </div>
        <div className="p-3 bg-surface border border-border rounded-lg flex items-center gap-3">
          <FileSignature className="w-5 h-5 text-gray-400" />
          <div>
            <div className="text-lg font-bold text-white leading-none">{module.exams || 0}</div>
            <div className="text-[10px] text-gray-500 uppercase mt-1">Exams</div>
          </div>
        </div>
      </div>

      <div className="mb-6">
        <div className="flex justify-between text-xs text-gray-400 mb-1">
          <span>Overall Progress</span>
          <span>{module.progress}%</span>
        </div>
        <div className="h-1.5 w-full bg-surface-hover rounded-full overflow-hidden">
          <div className="h-full bg-amber-500 rounded-full" style={{ width: `${module.progress}%` }} />
        </div>
      </div>

      <div className="mt-auto pt-4 border-t border-border flex gap-2">
        <Link href={`/lecturer/modules/${module.id}`} className="flex-1">
          <Button fullWidth className="bg-amber-600 hover:bg-amber-700 text-white">Open</Button>
        </Link>
        <Link href={`/lecturer/modules/add?edit=${module.id}`} className="flex-1">
          <Button variant="outline" fullWidth>Edit</Button>
        </Link>
      </div>
    </Card>
  );
}


