"use client";

import React, { useState, useEffect } from 'react';
import { Card } from "@/components/Card";
import { Button } from "@/components/Button";
import { AlertCircle, UserCheck, CheckCircle2, XCircle, Clock, Loader2, Search } from "lucide-react";
import { ApiError, approveUser, getPendingApprovals, rejectUser } from "@/lib/api";

interface PendingLecturer {
  id: string;
  name: string;
  email: string;
  department: string;
  universityId?: string | null;
  authProvider?: string;
  registrationDate: string;
}

export default function LecturerApproval() {
  const [search, setSearch] = useState("");
  // Starts empty rather than pre-seeded with invented lecturers: the original
  // showed two fake pending requests whenever the API was unreachable, so an
  // admin could "approve" people who did not exist.
  const [pendingLecturers, setPendingLecturers] = useState<PendingLecturer[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const data = await getPendingApprovals();
        if (active) setPendingLecturers(data as PendingLecturer[]);
      } catch (caught) {
        if (active) {
          setError(
            caught instanceof ApiError
              ? caught.detail
              : "Could not load the approval queue.",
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

  const decide = async (id: string, approve: boolean) => {
    setBusyId(id);
    setError(null);
    try {
      await (approve ? approveUser(id) : rejectUser(id));
      setPendingLecturers((previous) => previous.filter((l) => l.id !== id));
    } catch (caught) {
      setError(
        caught instanceof ApiError
          ? caught.detail
          : "That action could not be completed.",
      );
    } finally {
      setBusyId(null);
    }
  };

  const term = search.trim().toLowerCase();
  const filtered = pendingLecturers.filter(
    (l) =>
      !term ||
      l.name.toLowerCase().includes(term) ||
      l.email.toLowerCase().includes(term) ||
      (l.department || "").toLowerCase().includes(term),
  );

  return (
    <div className="space-y-8 animate-in fade-in duration-500 max-w-7xl mx-auto pb-12">
      
      {/* Header */}
      <div className="flex flex-col md:flex-row justify-between items-start md:items-center gap-4">
        <div>
          <h1 className="text-3xl font-bold text-white tracking-tight">Lecturer Approval Queue</h1>
          <p className="text-gray-400 mt-1">Review new lecturer registration requests and grant system access.</p>
        </div>
        <div className="px-3 py-1.5 rounded-full bg-amber-500/10 border border-amber-500/20 text-amber-400 text-sm font-semibold flex items-center gap-2">
          <Clock size={16} /> {pendingLecturers.length} Pending Requests
        </div>
      </div>

      {error && (
        <Card className="p-4 border-red-500/30">
          <div className="flex items-start gap-3">
            <AlertCircle className="w-5 h-5 text-red-400 shrink-0 mt-0.5" />
            <p className="text-sm text-gray-300">{error}</p>
          </div>
        </Card>
      )}

      <Card className="p-4">
        <div className="relative">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-5 h-5 text-gray-400" />
          <input 
            type="text" 
            placeholder="Search pending lecturers by name, email, or department..." 
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="w-full pl-10 pr-4 py-2.5 bg-surface-hover border border-border rounded-lg text-white placeholder:text-gray-500 focus:outline-none focus:border-purple-500 transition-colors"
          />
        </div>
      </Card>

      {/* Approvals Table */}
      <Card className="overflow-hidden border-t-4 border-t-purple-500 p-0">
        {loading ? (
          <div className="p-12 flex justify-center">
            <Loader2 className="w-8 h-8 animate-spin text-primary-500" />
          </div>
        ) : filtered.length > 0 ? (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="bg-surface-hover/60 border-b border-border">
                  <th className="px-6 py-4 text-xs font-semibold text-gray-400 uppercase tracking-wider">Lecturer Name</th>
                  <th className="px-6 py-4 text-xs font-semibold text-gray-400 uppercase tracking-wider">Email Address</th>
                  <th className="px-6 py-4 text-xs font-semibold text-gray-400 uppercase tracking-wider">Department</th>
                  <th className="px-6 py-4 text-xs font-semibold text-gray-400 uppercase tracking-wider">Registration Date</th>
                  <th className="px-6 py-4 text-xs font-semibold text-gray-400 uppercase tracking-wider text-right">Approval Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {filtered.map((lec) => (
                  <tr key={lec.id} className="hover:bg-surface-hover/30 transition-colors">
                    <td className="px-6 py-4 font-semibold text-white">{lec.name}</td>
                    <td className="px-6 py-4 text-sm text-gray-300">{lec.email}</td>
                    <td className="px-6 py-4 text-sm text-gray-400">{lec.department}</td>
                    <td className="px-6 py-4 text-xs text-gray-500 font-mono">{lec.registrationDate}</td>
                    <td className="px-6 py-4 text-right">
                      <div className="flex justify-end gap-3">
                        <Button
                          onClick={() => void decide(lec.id, true)}
                          size="sm"
                          disabled={busyId === lec.id}
                          className="bg-emerald-600 hover:bg-emerald-700 text-white flex items-center gap-1.5"
                        >
                          {busyId === lec.id ? (
                            <Loader2 size={16} className="animate-spin" />
                          ) : (
                            <CheckCircle2 size={16} />
                          )}{" "}
                          Approve
                        </Button>
                        <Button
                          onClick={() => void decide(lec.id, false)}
                          size="sm"
                          variant="outline"
                          disabled={busyId === lec.id}
                          className="border-red-500/30 text-red-400 hover:bg-red-500/10 flex items-center gap-1.5"
                        >
                          <XCircle size={16} /> Reject
                        </Button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="p-12 text-center text-gray-500 flex flex-col items-center">
            <UserCheck className="w-12 h-12 mb-4 opacity-20" />
            <p>No pending lecturer registration requests at this time.</p>
          </div>
        )}
      </Card>
    </div>
  );
}
