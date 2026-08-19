"use client";

import React, { useState, useEffect, Suspense } from 'react';
import { Card } from "@/components/Card";
import { Button } from "@/components/Button";
import { Input } from "@/components/Input";
import Link from "next/link";
import { useSearchParams, useRouter } from "next/navigation";
import { ArrowLeft, UploadCloud, AlertCircle, CheckCircle2 } from "lucide-react";
import { createModule, updateModule, getModule } from '@/lib/api';

function AddEditModuleContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const editId = searchParams.get("edit");
  const isEditing = Boolean(editId);

  const [isSubmitting, setIsSubmitting] = useState(false);
  const [validationError, setValidationError] = useState("");
  const [successMessage, setSuccessMessage] = useState("");

  const [formData, setFormData] = useState({
    name: "",
    code: "",
    semester: "1",
    year: "3",
    credits: 3,
    department: "Software Engineering",
    description: "",
    learning_outcomes: "",
    thumbnail: "",
  });

  useEffect(() => {
    async function loadExistingModule() {
      if (editId) {
        const existing = await getModule(editId);
        if (existing) {
          // Parse semester and year
          let semNum = "1";
          if (existing.semester && existing.semester.includes("2")) semNum = "2";

          let yrNum = "3";
          if (existing.year) {
            const match = existing.year.match(/\d/);
            if (match) yrNum = match[0];
          }

          setFormData({
            name: existing.name || "",
            code: existing.code || "",
            semester: semNum,
            year: yrNum,
            credits: existing.credits || 3,
            department: existing.department || "Computer Science",
            description: existing.description || "",
            learning_outcomes: existing.learningOutcomes || existing.learning_outcomes || "",
            thumbnail: existing.image_url || "",
          });
        }
      }
    }
    loadExistingModule();
  }, [editId]);

  const validateForm = () => {
    if (!formData.name.trim() || formData.name.trim().length < 3) {
      return "Please enter a valid Module Name (minimum 3 characters).";
    }
    if (!formData.code.trim() || formData.code.trim().length < 2) {
      return "Please enter a valid Module Code (e.g. CS301, SE3040).";
    }
    if (!formData.credits || Number(formData.credits) < 1 || Number(formData.credits) > 10) {
      return "Please specify valid Credits (between 1 and 10).";
    }
    if (!formData.department.trim()) {
      return "Department field is required.";
    }
    if (!formData.description.trim()) {
      return "Please provide a brief Module Description.";
    }
    if (!formData.learning_outcomes.trim()) {
      return "Please enter at least one Learning Outcome.";
    }
    return null;
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setValidationError("");
    setSuccessMessage("");

    const error = validateForm();
    if (error) {
      setValidationError(error);
      window.scrollTo({ top: 0, behavior: "smooth" });
      return;
    }

    setIsSubmitting(true);

    try {
      const payload = {
        name: formData.name.trim(),
        code: formData.code.trim().toUpperCase(),
        semester: `Semester ${formData.semester}`,
        year: `Year ${formData.year}`,
        credits: Number(formData.credits),
        department: formData.department.trim(),
        description: formData.description.trim(),
        learning_outcomes: formData.learning_outcomes.trim(),
        image_url: formData.thumbnail || null,
      };

      if (isEditing && editId) {
        await updateModule(editId, payload);
        setSuccessMessage("Module updated successfully! Synchronizing across portals...");
      } else {
        await createModule(payload);
        setSuccessMessage("Module created successfully! Synchronizing across portals...");
      }

      setTimeout(() => {
        router.push("/lecturer/modules");
      }, 1000);
    } catch (err: any) {
      setValidationError("Failed to save module. Please verify your details and try again.");
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleThumbnailUpload = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files[0]) {
      const file = e.target.files[0];
      setFormData(prev => ({ ...prev, thumbnail: file.name }));
    }
  };

  return (
    <div className="space-y-6 max-w-4xl mx-auto animate-in fade-in duration-500 pb-12">
      
      {/* Header */}
      <div className="flex items-center gap-4">
        <Link href="/lecturer/modules" className="p-2 rounded-lg hover:bg-surface border border-transparent hover:border-border transition-all">
          <ArrowLeft className="w-5 h-5 text-gray-400" />
        </Link>
        <div>
          <h1 className="text-3xl font-bold text-white tracking-tight">
            {isEditing ? "Edit Module" : "Create New Module"}
          </h1>
          <p className="text-gray-400 mt-1">
            {isEditing 
              ? `Update details and learning outcomes for ${formData.code || "module"}.` 
              : "Fill in the required information to create and assign a new academic module."}
          </p>
        </div>
      </div>

      {/* Validation Alert */}
      {validationError && (
        <Card className="p-4 bg-red-500/10 border-red-500/30 flex items-center gap-3 text-red-400 animate-in fade-in">
          <AlertCircle className="w-5 h-5 shrink-0" />
          <span className="text-sm font-medium">{validationError}</span>
        </Card>
      )}

      {/* Success Alert */}
      {successMessage && (
        <Card className="p-4 bg-emerald-500/10 border-emerald-500/30 flex items-center gap-3 text-emerald-400 animate-in fade-in">
          <CheckCircle2 className="w-5 h-5 shrink-0" />
          <span className="text-sm font-medium">{successMessage}</span>
        </Card>
      )}

      <form onSubmit={handleSubmit} className="space-y-6" noValidate>
        <Card className="p-6 border-t-4 border-t-amber-500">
          <h3 className="text-lg font-semibold text-white mb-6">Basic Module Information</h3>
          
          <div className="space-y-6">
            <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
              <Input 
                label="Module Name *" 
                placeholder="e.g. Software Engineering" 
                value={formData.name}
                onChange={(e) => setFormData({ ...formData, name: e.target.value })}
                required 
              />
              <Input 
                label="Module Code *" 
                placeholder="e.g. SE3040" 
                value={formData.code}
                onChange={(e) => setFormData({ ...formData, code: e.target.value })}
                required 
              />
            </div>
            
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-6">
              <div className="space-y-1.5">
                <label className="text-sm font-medium text-gray-300">Semester *</label>
                <select 
                  value={formData.semester}
                  onChange={(e) => setFormData({ ...formData, semester: e.target.value })}
                  className="w-full px-3 py-2 bg-surface border border-border rounded-lg text-white focus:outline-none focus:border-amber-500" 
                  required
                >
                  <option value="1">Semester 1</option>
                  <option value="2">Semester 2</option>
                </select>
              </div>
              <div className="space-y-1.5">
                <label className="text-sm font-medium text-gray-300">Academic Year *</label>
                <select 
                  value={formData.year}
                  onChange={(e) => setFormData({ ...formData, year: e.target.value })}
                  className="w-full px-3 py-2 bg-surface border border-border rounded-lg text-white focus:outline-none focus:border-amber-500" 
                  required
                >
                  <option value="1">Year 1</option>
                  <option value="2">Year 2</option>
                  <option value="3">Year 3</option>
                  <option value="4">Year 4</option>
                </select>
              </div>
              <Input 
                label="Credits *" 
                type="number" 
                placeholder="e.g. 3" 
                min="1" 
                max="10" 
                value={formData.credits}
                onChange={(e) => setFormData({ ...formData, credits: Number(e.target.value) })}
                required 
              />
            </div>

            <Input 
              label="Department *" 
              placeholder="e.g. Software Engineering" 
              value={formData.department}
              onChange={(e) => setFormData({ ...formData, department: e.target.value })}
              required 
            />
            
            <div className="space-y-1.5">
              <label className="text-sm font-medium text-gray-300">Module Description *</label>
              <textarea 
                value={formData.description}
                onChange={(e) => setFormData({ ...formData, description: e.target.value })}
                className="w-full px-3 py-2 bg-surface border border-border rounded-lg text-white placeholder:text-gray-500 focus:outline-none focus:border-amber-500 transition-colors min-h-[110px]"
                placeholder="Enter a detailed description of the module content and key topics covered..."
                required
              />
            </div>

            <div className="space-y-1.5">
              <label className="text-sm font-medium text-gray-300">Learning Outcomes *</label>
              <textarea 
                value={formData.learning_outcomes}
                onChange={(e) => setFormData({ ...formData, learning_outcomes: e.target.value })}
                className="w-full px-3 py-2 bg-surface border border-border rounded-lg text-white placeholder:text-gray-500 focus:outline-none focus:border-amber-500 transition-colors min-h-[110px]"
                placeholder="Enter specific learning outcomes (one per line)..."
                required
              />
            </div>
          </div>
        </Card>

        {/* Thumbnail Upload */}
        <Card className="p-6">
          <h3 className="text-lg font-semibold text-white mb-4">Module Thumbnail (Optional)</h3>
          <label className="border-2 border-dashed border-border rounded-xl p-8 flex flex-col items-center justify-center text-center hover:border-amber-500/50 hover:bg-surface-hover transition-colors cursor-pointer block">
            <div className="w-16 h-16 rounded-full bg-amber-500/10 text-amber-500 flex items-center justify-center mb-4 mx-auto">
              <UploadCloud className="w-8 h-8" />
            </div>
            <div className="font-semibold text-white mb-1">
              {formData.thumbnail ? `Selected: ${formData.thumbnail}` : "Click to upload module thumbnail"}
            </div>
            <p className="text-sm text-gray-400">PNG, JPG, SVG or GIF (max. 800x400px)</p>
            <input type="file" onChange={handleThumbnailUpload} className="hidden" accept="image/*" />
          </label>
        </Card>

        {/* Actions */}
        <div className="flex justify-end gap-4">
          <Link href="/lecturer/modules">
            <Button variant="outline" type="button">Cancel</Button>
          </Link>
          <Button 
            type="submit" 
            disabled={isSubmitting} 
            className="bg-amber-600 hover:bg-amber-700 text-white min-w-[160px]"
          >
            {isSubmitting ? (isEditing ? 'Saving Changes...' : 'Saving Module...') : (isEditing ? 'Save Changes' : 'Save Module')}
          </Button>
        </div>
      </form>
    </div>
  );
}

export default function AddModule() {
  return (
    <Suspense fallback={
      <div className="p-8 text-center text-gray-400">Loading module form...</div>
    }>
      <AddEditModuleContent />
    </Suspense>
  );
}
