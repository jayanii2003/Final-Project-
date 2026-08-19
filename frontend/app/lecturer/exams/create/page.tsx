"use client";

import React, { useState } from 'react';
import { Card } from "@/components/Card";
import { Button } from "@/components/Button";
import { Input } from "@/components/Input";
import Link from "next/link";
import { ArrowLeft, Settings, Database, Calendar as CalendarIcon, CheckCircle2 } from "lucide-react";

export default function CreateExam() {
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [isAdaptive, setIsAdaptive] = useState(true);
  const [selectionMode, setSelectionMode] = useState('random');

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setIsSubmitting(true);
    window.location.href = "/lecturer/exams";
  };

  return (
    <div className="space-y-6 max-w-5xl mx-auto animate-in fade-in duration-500 pb-12">
      
      <div className="flex items-center gap-4">
        <Link href="/lecturer/exams" className="p-2 rounded-lg hover:bg-surface border border-transparent hover:border-border transition-all">
          <ArrowLeft className="w-5 h-5 text-gray-400" />
        </Link>
        <div>
          <h1 className="text-3xl font-bold text-white tracking-tight">Create Examination</h1>
          <p className="text-gray-400 mt-1">Configure and publish a new adaptive or standard examination.</p>
        </div>
      </div>

      <form onSubmit={handleSubmit} className="space-y-6">
        
        {/* Basic Information */}
        <Card className="p-6">
          <div className="flex items-center gap-2 mb-6">
            <div className="p-2 rounded-lg bg-amber-500/10 text-amber-500"><Settings size={20} /></div>
            <h3 className="text-lg font-semibold text-white">Basic Information</h3>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
            <Input label="Exam Title" placeholder="e.g. Midterm Assessment" required />
            <div className="space-y-1.5">
              <label className="text-sm font-medium text-gray-300">Target Module</label>
              <select className="w-full px-3 py-2 bg-surface border border-border rounded-lg text-white focus:outline-none focus:border-amber-500" required>
                <option value="">Select Module</option>
                <option value="SE3040">Software Engineering (SE3040)</option>
                <option value="CS301">Advanced Data Structures (CS301)</option>
              </select>
            </div>
            <div className="md:col-span-2 space-y-1.5">
              <label className="text-sm font-medium text-gray-300">Description / Instructions</label>
              <textarea 
                className="w-full px-3 py-2 bg-surface border border-border rounded-lg text-white placeholder:text-gray-500 focus:outline-none focus:border-amber-500 min-h-[80px]"
                placeholder="Instructions for the students..."
              />
            </div>
          </div>
        </Card>

        {/* Configuration */}
        <Card className="p-6">
          <div className="flex items-center gap-2 mb-6">
            <div className="p-2 rounded-lg bg-blue-500/10 text-blue-500"><Settings size={20} /></div>
            <h3 className="text-lg font-semibold text-white">Exam Configuration</h3>
          </div>
          
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-6 mb-6">
            <Input label="Duration (Minutes)" type="number" placeholder="60" required />
            <Input label="Total Questions" type="number" placeholder="20" required />
            <Input label="Passing Marks (%)" type="number" placeholder="50" required />
          </div>

          <div className="p-4 rounded-xl border border-amber-500/30 bg-amber-500/5 mb-6">
            <label className="flex items-center justify-between cursor-pointer">
              <div>
                <div className="font-semibold text-white mb-1">Adaptive Mode</div>
                <div className="text-sm text-gray-400">Questions will automatically adjust difficulty based on student's live performance and typing confidence.</div>
              </div>
              <div className="relative">
                <input type="checkbox" className="sr-only" checked={isAdaptive} onChange={() => setIsAdaptive(!isAdaptive)} />
                <div className={`block w-14 h-8 rounded-full transition-colors ${isAdaptive ? 'bg-amber-500' : 'bg-surface-hover border border-border'}`}></div>
                <div className={`dot absolute left-1 top-1 bg-white w-6 h-6 rounded-full transition-transform ${isAdaptive ? 'transform translate-x-6' : ''}`}></div>
              </div>
            </label>
          </div>

          {isAdaptive && (
            <div className="space-y-3">
              <label className="text-sm font-medium text-gray-300">Initial Difficulty Distribution</label>
              <div className="flex gap-4 items-center">
                <div className="flex-1 space-y-1"><label className="text-xs text-gray-500 uppercase">Beginner (%)</label><Input type="number" defaultValue="30" /></div>
                <div className="flex-1 space-y-1"><label className="text-xs text-gray-500 uppercase">Intermediate (%)</label><Input type="number" defaultValue="50" /></div>
                <div className="flex-1 space-y-1"><label className="text-xs text-gray-500 uppercase">Advanced (%)</label><Input type="number" defaultValue="20" /></div>
              </div>
            </div>
          )}
        </Card>

        {/* Question Selection */}
        <Card className="p-6">
          <div className="flex items-center gap-2 mb-6">
            <div className="p-2 rounded-lg bg-emerald-500/10 text-emerald-500"><Database size={20} /></div>
            <h3 className="text-lg font-semibold text-white">Question Selection</h3>
          </div>
          
          <div className="grid grid-cols-2 gap-4 mb-6">
            <div 
              className={`p-4 rounded-xl border cursor-pointer transition-colors ${selectionMode === 'random' ? 'border-amber-500 bg-amber-500/10' : 'border-border bg-surface-hover hover:border-gray-500'}`}
              onClick={() => setSelectionMode('random')}
            >
              <div className="flex items-center gap-2 mb-2">
                <div className={`w-4 h-4 rounded-full border flex items-center justify-center ${selectionMode === 'random' ? 'border-amber-500' : 'border-gray-500'}`}>
                  {selectionMode === 'random' && <div className="w-2 h-2 rounded-full bg-amber-500" />}
                </div>
                <div className="font-semibold text-white">Random Selection</div>
              </div>
              <p className="text-xs text-gray-400 pl-6">Automatically pull questions from the Question Bank based on your configuration parameters.</p>
            </div>
            
            <div 
              className={`p-4 rounded-xl border cursor-pointer transition-colors ${selectionMode === 'manual' ? 'border-amber-500 bg-amber-500/10' : 'border-border bg-surface-hover hover:border-gray-500'}`}
              onClick={() => setSelectionMode('manual')}
            >
              <div className="flex items-center gap-2 mb-2">
                <div className={`w-4 h-4 rounded-full border flex items-center justify-center ${selectionMode === 'manual' ? 'border-amber-500' : 'border-gray-500'}`}>
                  {selectionMode === 'manual' && <div className="w-2 h-2 rounded-full bg-amber-500" />}
                </div>
                <div className="font-semibold text-white">Manual Selection</div>
              </div>
              <p className="text-xs text-gray-400 pl-6">Hand-pick specific questions from your Question Bank to include in this exam.</p>
            </div>
          </div>
          
          {selectionMode === 'manual' && (
            <Button variant="outline" type="button" className="w-full border-dashed">
              + Browse Question Bank
            </Button>
          )}
        </Card>

        {/* Availability */}
        <Card className="p-6">
          <div className="flex items-center gap-2 mb-6">
            <div className="p-2 rounded-lg bg-purple-500/10 text-purple-500"><CalendarIcon size={20} /></div>
            <h3 className="text-lg font-semibold text-white">Availability</h3>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
            <Input label="Start Date & Time" type="datetime-local" required />
            <Input label="End Date & Time" type="datetime-local" required />
          </div>
        </Card>

        {/* Action Buttons */}
        <div className="flex justify-end gap-4 pt-4 border-t border-border">
          <Link href="/lecturer/exams">
            <Button variant="outline" type="button">Cancel</Button>
          </Link>
          <Button variant="outline" type="button">Save as Draft</Button>
          <Button type="submit" className="bg-amber-600 hover:bg-amber-700 text-white min-w-[150px]">
            {isSubmitting ? 'Publishing...' : 'Publish Exam'}
          </Button>
        </div>

      </form>
    </div>
  );
}
