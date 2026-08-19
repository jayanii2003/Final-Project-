"use client";

import React, { useState } from 'react';
import { Card } from "@/components/Card";
import { Button } from "@/components/Button";
import { Input } from "@/components/Input";
import { ShieldCheck, User, Key, LogOut, CheckCircle2 } from "lucide-react";

export default function AdminProfile() {
  const [name, setName] = useState("Yomal Bimsara Wijesuriya");
  const [email, setEmail] = useState("admin@university.edu");
  const [isSaved, setIsSaved] = useState(false);

  const handleSave = (e: React.FormEvent) => {
    e.preventDefault();
    setIsSaved(true);
    setTimeout(() => setIsSaved(false), 800);
  };

  const handleLogout = () => {
    document.cookie = "admin_token=; path=/; max-age=0";
    window.location.href = "/admin/login";
  };

  return (
    <div className="space-y-8 animate-in fade-in duration-500 max-w-4xl mx-auto pb-12">
      
      {/* Header */}
      <div>
        <h1 className="text-3xl font-bold text-white tracking-tight">Admin Profile</h1>
        <p className="text-gray-400 mt-1">Manage your administrator profile details and security settings.</p>
      </div>

      {isSaved && (
        <Card className="p-4 bg-emerald-500/10 border-emerald-500/30 flex items-center gap-3 text-emerald-400">
          <CheckCircle2 size={20} />
          <span className="text-sm font-medium">Profile details updated successfully!</span>
        </Card>
      )}

      {/* Main Profile Info Card */}
      <Card className="p-6 border-t-4 border-t-purple-500">
        <div className="flex flex-col sm:flex-row items-center gap-6 mb-8 pb-8 border-b border-border">
          <div className="w-24 h-24 rounded-full bg-purple-500/20 text-purple-400 border-2 border-purple-500/30 flex items-center justify-center font-bold">
            <ShieldCheck size={48} />
          </div>
          <div className="text-center sm:text-left">
            <h2 className="text-2xl font-bold text-white mb-1">{name}</h2>
            <div className="text-sm text-purple-400 font-medium mb-1">System Administrator</div>
            <div className="text-xs text-gray-400">{email}</div>
          </div>
        </div>

        <form onSubmit={handleSave} className="space-y-6">
          <h3 className="text-lg font-semibold text-white flex items-center gap-2">
            <User className="text-purple-400" size={18} /> Personal Information
          </h3>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-6">
            <Input 
              label="Full Name" 
              value={name}
              onChange={(e) => setName(e.target.value)}
              required 
            />
            <Input 
              label="Email Address" 
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required 
            />
          </div>

          <div className="pt-4 border-t border-border flex justify-end gap-4">
            <Button type="submit" className="bg-purple-600 hover:bg-purple-700 text-white">
              Save Profile Changes
            </Button>
          </div>
        </form>
      </Card>

      {/* Security & Password Card */}
      <Card className="p-6">
        <h3 className="text-lg font-semibold text-white flex items-center gap-2 mb-6">
          <Key className="text-purple-400" size={18} /> Security & Credentials
        </h3>

        <div className="space-y-4 max-w-md">
          <Input type="password" label="Current Password" placeholder="••••••••" />
          <Input type="password" label="New Password" placeholder="••••••••" />
          <Input type="password" label="Confirm New Password" placeholder="••••••••" />
        </div>

        <div className="mt-6 pt-4 border-t border-border flex justify-between items-center">
          <Button variant="outline" className="border-red-500/30 text-red-400 hover:bg-red-500/10 flex items-center gap-2" onClick={handleLogout}>
            <LogOut size={16} /> Logout Administrator
          </Button>
          <Button variant="outline" className="border-purple-500/30 text-purple-400">
            Change Password
          </Button>
        </div>
      </Card>

    </div>
  );
}
