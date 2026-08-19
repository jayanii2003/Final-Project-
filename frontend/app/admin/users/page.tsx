"use client";

import React, { useState, useEffect } from 'react';
import { Card } from "@/components/Card";
import { Button } from "@/components/Button";
import { AlertCircle, Loader2, Search, Eye, Edit2, Trash2, Users, GraduationCap, ShieldAlert } from "lucide-react";
import { ApiError, getUsers, deleteUser } from "@/lib/api";

interface DirectoryUser {
  id: string;
  name: string;
  email: string;
  role: string;
  status: string;
  universityId?: string | null;
  department?: string | null;
  mfaEnabled?: boolean;
  attempts?: number;
  lastLoginAt?: string | null;
  createdDate?: string;
}

export default function UserManagement() {
  const [activeTab, setActiveTab] = useState<'students' | 'lecturers'>('students');
  const [search, setSearch] = useState("");
  const [selectedUser, setSelectedUser] = useState<DirectoryUser | null>(null);
  const [modalMode, setModalMode] = useState<'view' | 'edit' | 'delete' | null>(null);

  // No seeded placeholders: the original rendered four invented accounts when
  // the API was unreachable, which is indistinguishable from real data.
  const [users, setUsers] = useState<DirectoryUser[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        // The endpoint is paginated â€” it returns { total, users }, not an array.
        const data = await getUsers();
        if (active) setUsers(data.users as DirectoryUser[]);
      } catch (caught) {
        if (active) {
          setError(
            caught instanceof ApiError
              ? caught.detail
              : "Could not load the user directory.",
          );
        }
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, []);

  const studentsList = users.filter(u => u.role === "Student");
  const lecturersList = users.filter(u => u.role === "Lecturer");
  const currentList = activeTab === 'students' ? studentsList : lecturersList;

  const term = search.trim().toLowerCase();
  const filtered = currentList.filter(u =>
    !term ||
    u.name.toLowerCase().includes(term) ||
    u.email.toLowerCase().includes(term) ||
    (u.universityId || "").toLowerCase().includes(term)
  );

  const handleDeleteConfirm = async () => {
    if (!selectedUser) return;
    try {
      await deleteUser(selectedUser.id);
      setUsers(previous => previous.filter(u => u.id !== selectedUser.id));
      setModalMode(null);
      setSelectedUser(null);
    } catch (caught) {
      setError(
        caught instanceof ApiError
          ? caught.detail
          : "That user could not be deleted.",
      );
      setModalMode(null);
    }
  };

  return (
    <div className="space-y-8 animate-in fade-in duration-500 max-w-7xl mx-auto pb-12">
      
      {/* Header */}
      <div>
        <h1 className="text-3xl font-bold text-white tracking-tight">User Management</h1>
        <p className="text-gray-400 mt-1">Manage system students and lecturers across departments.</p>
      </div>

      {/* Tabs */}
      <div className="flex border-b border-border">
        <button 
          onClick={() => setActiveTab('students')}
          className={`flex items-center gap-2 px-6 py-3 font-semibold text-sm transition-colors border-b-2 ${
            activeTab === 'students' 
              ? 'border-purple-500 text-purple-400' 
              : 'border-transparent text-gray-400 hover:text-white'
          }`}
        >
          <Users size={18} /> Students ({studentsList.length})
        </button>
        <button 
          onClick={() => setActiveTab('lecturers')}
          className={`flex items-center gap-2 px-6 py-3 font-semibold text-sm transition-colors border-b-2 ${
            activeTab === 'lecturers' 
              ? 'border-purple-500 text-purple-400' 
              : 'border-transparent text-gray-400 hover:text-white'
          }`}
        >
          <GraduationCap size={18} /> Lecturers ({lecturersList.length})
        </button>
      </div>

      {/* Controls */}
      <Card className="p-4">
        <div className="relative">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-5 h-5 text-gray-400" />
          <input 
            type="text" 
            placeholder={`Search ${activeTab} by name, email, or ID...`} 
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="w-full pl-10 pr-4 py-2.5 bg-surface-hover border border-border rounded-lg text-white placeholder:text-gray-500 focus:outline-none focus:border-purple-500 transition-colors"
          />
        </div>
      </Card>

      {/* Table */}
      <Card className="overflow-hidden border-t-4 border-t-purple-500 p-0">
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="bg-surface-hover/60 border-b border-border">
                <th className="px-6 py-4 text-xs font-semibold text-gray-400 uppercase tracking-wider">
                  {activeTab === 'students' ? 'Student ID' : 'Employee ID'}
                </th>
                <th className="px-6 py-4 text-xs font-semibold text-gray-400 uppercase tracking-wider">Name</th>
                <th className="px-6 py-4 text-xs font-semibold text-gray-400 uppercase tracking-wider">Email</th>
                <th className="px-6 py-4 text-xs font-semibold text-gray-400 uppercase tracking-wider">Department</th>
                <th className="px-6 py-4 text-xs font-semibold text-gray-400 uppercase tracking-wider">Status</th>
                <th className="px-6 py-4 text-xs font-semibold text-gray-400 uppercase tracking-wider text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {filtered.map((user) => (
                <tr key={user.id} className="hover:bg-surface-hover/30 transition-colors group">
                  <td className="px-6 py-4 font-mono text-sm text-purple-400">{user.universityId || user.id}</td>
                  <td className="px-6 py-4 font-medium text-white">{user.name}</td>
                  <td className="px-6 py-4 text-sm text-gray-300">{user.email}</td>
                  <td className="px-6 py-4 text-sm text-gray-400">{user.department || "Computing"}</td>
                  <td className="px-6 py-4">
                    <span className={`px-2.5 py-1 text-xs font-semibold rounded-md border ${
                      user.status === 'Approved' 
                        ? 'bg-emerald-500/10 text-emerald-400 border-emerald-500/20' 
                        : (user.status === 'Pending' ? 'bg-amber-500/10 text-amber-400 border-amber-500/20' : 'bg-red-500/10 text-red-400 border-red-500/20')
                    }`}>
                      {user.status}
                    </span>
                  </td>
                  <td className="px-6 py-4 text-right">
                    <div className="flex justify-end gap-2">
                      <button onClick={() => { setSelectedUser(user); setModalMode('view'); }} className="p-1.5 text-gray-400 hover:text-white rounded-lg hover:bg-surface" title="View"><Eye size={16} /></button>
                      <button onClick={() => { setSelectedUser(user); setModalMode('edit'); }} className="p-1.5 text-gray-400 hover:text-white rounded-lg hover:bg-surface" title="Edit"><Edit2 size={16} /></button>
                      <button onClick={() => { setSelectedUser(user); setModalMode('delete'); }} className="p-1.5 text-gray-400 hover:text-red-400 rounded-lg hover:bg-red-500/10" title="Delete"><Trash2 size={16} /></button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      {/* View/Edit/Delete Modal Dialogs */}
      {modalMode && selectedUser && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm p-4 animate-in fade-in duration-200">
          <Card className="max-w-md w-full p-6 bg-surface">
            {modalMode === 'view' && (
              <div>
                <h3 className="text-xl font-bold text-white mb-4">User Information</h3>
                <div className="space-y-3 text-sm">
                  <div><span className="text-gray-400">Full Name:</span> <strong className="text-white">{selectedUser.name}</strong></div>
                  <div><span className="text-gray-400">Email:</span> <strong className="text-white">{selectedUser.email}</strong></div>
                  <div><span className="text-gray-400">Role:</span> <strong className="text-purple-400">{selectedUser.role}</strong></div>
                  <div><span className="text-gray-400">Department:</span> <strong className="text-white">{selectedUser.department}</strong></div>
                  <div><span className="text-gray-400">Status:</span> <strong className="text-emerald-400">{selectedUser.status}</strong></div>
                </div>
                <div className="mt-6 flex justify-end">
                  <Button variant="outline" onClick={() => setModalMode(null)}>Close</Button>
                </div>
              </div>
            )}

            {modalMode === 'edit' && (
              <div>
                <h3 className="text-xl font-bold text-white mb-4">Edit User Details</h3>
                <div className="space-y-4">
                  <div>
                    <label className="text-xs font-semibold text-gray-400 uppercase">Department</label>
                    <input 
                      type="text" 
                      defaultValue={selectedUser.department ?? ""} 
                      className="w-full mt-1 px-3 py-2 bg-surface-hover border border-border rounded-lg text-white"
                    />
                  </div>
                  <div>
                    <label className="text-xs font-semibold text-gray-400 uppercase">Account Status</label>
                    <select defaultValue={selectedUser.status} className="w-full mt-1 px-3 py-2 bg-surface-hover border border-border rounded-lg text-white">
                      <option value="Approved">Approved</option>
                      <option value="Pending">Pending</option>
                      <option value="Rejected">Rejected</option>
                    </select>
                  </div>
                </div>
                <div className="mt-6 flex justify-end gap-3">
                  <Button variant="outline" onClick={() => setModalMode(null)}>Cancel</Button>
                  <Button className="bg-purple-600 text-white" onClick={() => setModalMode(null)}>Save Changes</Button>
                </div>
              </div>
            )}

            {modalMode === 'delete' && (
              <div>
                <h3 className="text-xl font-bold text-white mb-2">Delete User Account</h3>
                <p className="text-gray-300 text-sm mb-6 leading-relaxed">
                  Are you sure you want to delete <span className="font-semibold text-white">{selectedUser.name}</span>? This will permanently remove them from the system.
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

