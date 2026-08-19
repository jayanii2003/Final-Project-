"use client";

import React, { useState, useEffect } from 'react';
import { Card } from "@/components/Card";
import { Button } from "@/components/Button";
import { Input } from "@/components/Input";
import { Search, Plus, Edit2, Trash2, BookOpen, ChevronDown, ChevronRight, CheckCircle2 } from "lucide-react";
// `getModules` was used below but never imported — this file did not compile.
import {
  ApiError,
  createQuestion,
  deleteQuestion,
  getModules,
  getQuestions,
} from '@/lib/api';

interface BankQuestion {
  id: string;
  moduleCode: string;
  moduleName: string;
  topic: string;
  difficulty: string;
  marks: number;
  type: string;
  createdDate: string;
  text: string;
  correctAnswer?: string | null;
  explanation?: string | null;
  timesServed?: number;
  passRate?: number | null;
}

export default function QuestionBank() {
  const [search, setSearch] = useState("");
  const [selectedDifficulty, setSelectedDifficulty] = useState("All");
  const [selectedType, setSelectedType] = useState("All");
  const [expandedModules, setExpandedModules] = useState<Record<string, boolean>>({
    "SE3040": true,
    "CS303": true,
    "CS301": true
  });
  const [deleteQuestionId, setDeleteQuestionId] = useState<string | null>(null);

  // Add Question Modal state
  const [isAddModalOpen, setIsAddModalOpen] = useState(false);
  const [targetModuleCode, setTargetModuleCode] = useState("SE3040");
  const [newQuestionText, setNewQuestionText] = useState("");
  const [newTopic, setNewTopic] = useState("");
  const [newDifficulty, setNewDifficulty] = useState("Intermediate");
  const [newType, setNewType] = useState("MCQ");
  const [newMarks, setNewMarks] = useState(5);
  const [newOptions, setNewOptions] = useState("Option A, Option B, Option C, Option D");
  const [newCorrectAnswer, setNewCorrectAnswer] = useState("Option A");

  // Starts empty — the four hardcoded questions that used to seed this list
  // appeared identical to real bank content whenever the API was unreachable.
  const [questions, setQuestions] = useState<BankQuestion[]>([]);
  const [allModules, setAllModules] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;

    async function loadData() {
      try {
        // Both endpoints are paginated/wrapped now: questions returns
        // { total, includesAnswers, questions }.
        const [questionPage, moduleList] = await Promise.all([
          getQuestions({ limit: 500 }),
          getModules(),
        ]);
        if (!active) return;
        setQuestions(questionPage.questions as BankQuestion[]);
        setAllModules(moduleList);
        setExpandedModules(prev => {
          const next = { ...prev };
          moduleList.forEach((m: any) => {
            if (next[m.code] === undefined) next[m.code] = true;
          });
          return next;
        });
        setLoadError(null);
      } catch (caught) {
        if (active) {
          setLoadError(
            caught instanceof ApiError
              ? caught.detail
              : "Could not load the question bank.",
          );
        }
      } finally {
        if (active) setLoading(false);
      }
    }

    void loadData();

    const handleSync = () => void loadData();
    window.addEventListener("aeg_modules_updated", handleSync);
    window.addEventListener("storage", handleSync);
    return () => {
      active = false;
      window.removeEventListener("aeg_modules_updated", handleSync);
      window.removeEventListener("storage", handleSync);
    };
  }, []);

  const toggleModule = (moduleCode: string) => {
    setExpandedModules(prev => ({ ...prev, [moduleCode]: !prev[moduleCode] }));
  };

  const filteredQuestions = questions.filter(q => {
    const matchesSearch = q.text.toLowerCase().includes(search.toLowerCase()) ||
                          q.topic.toLowerCase().includes(search.toLowerCase()) ||
                          q.moduleCode.toLowerCase().includes(search.toLowerCase()) ||
                          q.moduleName.toLowerCase().includes(search.toLowerCase());
    const matchesDiff = selectedDifficulty === "All" || q.difficulty === selectedDifficulty;
    const matchesType = selectedType === "All" || q.type === selectedType;
    return matchesSearch && matchesDiff && matchesType;
  });

  // Combine modules from questions and allModules so newly created modules immediately show a section
  const modulesListMap = new Map();
  allModules.forEach(m => {
    modulesListMap.set(m.code.toUpperCase(), { code: m.code.toUpperCase(), name: m.name });
  });
  questions.forEach(q => {
    if (!modulesListMap.has(q.moduleCode.toUpperCase())) {
      modulesListMap.set(q.moduleCode.toUpperCase(), { code: q.moduleCode.toUpperCase(), name: q.moduleName || q.moduleCode });
    }
  });
  const modulesList = Array.from(modulesListMap.values());

  const handleDeleteConfirm = async () => {
    if (!deleteQuestionId) return;
    try {
      await deleteQuestion(deleteQuestionId);
      setQuestions(prev => prev.filter(q => q.id !== deleteQuestionId));
      setLoadError(null);
    } catch (caught) {
      // A question with recorded answers is refused (409) to protect graded
      // results — surface that instead of dropping it from the list anyway.
      setLoadError(
        caught instanceof ApiError
          ? caught.detail
          : "That question could not be deleted.",
      );
    } finally {
      setDeleteQuestionId(null);
    }
  };

  const handleAddQuestionSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const modObj = modulesList.find(m => m.code === targetModuleCode);
    const isChoice = newType === "MCQ" || newType.toLowerCase().includes("choice");
    const optionList = newOptions
      .split(',')
      .map(o => o.trim())
      .filter(Boolean);

    const payload = {
      module_code: targetModuleCode,
      module_name: modObj?.name || targetModuleCode,
      topic: newTopic || "General",
      difficulty: newDifficulty,
      type: newType,
      marks: Number(newMarks),
      text: newQuestionText,
      // The API accepts a real array now, and validates that the correct answer
      // is one of the options — so a broken MCQ is rejected at creation rather
      // than becoming an unanswerable item in a live exam.
      options: isChoice ? optionList : null,
      correct_answer: newCorrectAnswer,
    };

    try {
      const res = await createQuestion(payload);
      setQuestions(prev => [
        {
          id: res.question_id,
          moduleCode: targetModuleCode.toUpperCase(),
          moduleName: payload.module_name,
          topic: payload.topic,
          difficulty: newDifficulty,
          marks: Number(newMarks),
          type: newType,
          createdDate: new Date().toISOString().split('T')[0],
          text: newQuestionText,
          correctAnswer: newCorrectAnswer,
        },
        ...prev,
      ]);
      setIsAddModalOpen(false);
      setNewQuestionText("");
      setNewTopic("");
      setLoadError(null);
    } catch (caught) {
      // Previously this fell through to a "fallback local add" that invented an
      // id and showed the question as saved when it had not been persisted.
      setLoadError(
        caught instanceof ApiError
          ? caught.detail
          : "The question could not be created.",
      );
    }
  };

  return (
    <div className="space-y-8 animate-in fade-in duration-500 max-w-7xl mx-auto pb-12">
      
      {/* Header */}
      <div className="flex flex-col md:flex-row justify-between items-start md:items-center gap-4">
        <div>
          <h1 className="text-3xl font-bold text-white tracking-tight">Question Bank</h1>
          <p className="text-gray-400 mt-1">Organized question library grouped by academic modules.</p>
        </div>
        <Button 
          onClick={() => setIsAddModalOpen(true)}
          className="bg-amber-600 hover:bg-amber-700 text-white flex items-center gap-2"
        >
          <Plus size={16} /> Add Question
        </Button>
      </div>

      {/* Controls */}
      <Card className="p-4 flex flex-col md:flex-row gap-4">
        <div className="relative flex-1">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-5 h-5 text-gray-400" />
          <input 
            type="text" 
            placeholder="Search questions, topics, or modules..." 
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="w-full pl-10 pr-4 py-2.5 bg-surface-hover border border-border rounded-lg text-white placeholder:text-gray-500 focus:outline-none focus:border-amber-500 transition-colors"
          />
        </div>
        <div className="flex gap-2 shrink-0">
          <select 
            value={selectedDifficulty} 
            onChange={(e) => setSelectedDifficulty(e.target.value)}
            className="px-3 py-2.5 bg-surface-hover border border-border rounded-lg text-white focus:outline-none focus:border-amber-500"
          >
            <option value="All">All Difficulties</option>
            <option value="Beginner">Beginner</option>
            <option value="Intermediate">Intermediate</option>
            <option value="Advanced">Advanced</option>
          </select>

          <select 
            value={selectedType} 
            onChange={(e) => setSelectedType(e.target.value)}
            className="px-3 py-2.5 bg-surface-hover border border-border rounded-lg text-white focus:outline-none focus:border-amber-500"
          >
            <option value="All">All Question Types</option>
            <option value="MCQ">MCQ</option>
            <option value="Descriptive">Descriptive</option>
            <option value="Short Answer">Short Answer</option>
          </select>
        </div>
      </Card>

      {/* Module Grouped Accordions */}
      <div className="space-y-6">
        {modulesList.map((mod) => {
          const modQuestions = filteredQuestions.filter(q => q.moduleCode === mod.code);
          const isExpanded = expandedModules[mod.code] ?? true;

          return (
            <Card key={mod.code} className="overflow-hidden border-t-4 border-t-amber-500 p-0">
              {/* Module Accordion Header */}
              <div className="p-5 bg-surface-hover/60 flex items-center justify-between border-b border-border">
                <button 
                  onClick={() => toggleModule(mod.code)}
                  className="flex items-center gap-3 text-left hover:text-amber-400 transition-colors cursor-pointer"
                >
                  {isExpanded ? <ChevronDown className="w-5 h-5 text-amber-500" /> : <ChevronRight className="w-5 h-5 text-gray-400" />}
                  <div className="w-9 h-9 rounded-lg bg-amber-500/10 text-amber-500 flex items-center justify-center font-bold text-sm border border-amber-500/20">
                    <BookOpen size={18} />
                  </div>
                  <div>
                    <h3 className="text-lg font-bold text-white leading-none">{mod.name}</h3>
                    <div className="text-xs text-gray-400 mt-1 font-mono">{mod.code} • {modQuestions.length} Questions</div>
                  </div>
                </button>

                <Button 
                  size="sm" 
                  onClick={() => {
                    setTargetModuleCode(mod.code);
                    setIsAddModalOpen(true);
                  }}
                  className="bg-amber-600 hover:bg-amber-700 text-white flex items-center gap-1.5"
                >
                  <Plus size={16} /> Add Question
                </Button>
              </div>

              {/* Module Questions List */}
              {isExpanded && (
                <div>
                  {modQuestions.length > 0 ? (
                    <div className="overflow-x-auto">
                      <table className="w-full text-left border-collapse">
                        <thead>
                          <tr className="bg-surface/50 border-b border-border">
                            <th className="px-6 py-3 text-xs font-semibold text-gray-400 uppercase tracking-wider">Question ID</th>
                            <th className="px-6 py-3 text-xs font-semibold text-gray-400 uppercase tracking-wider">Topic</th>
                            <th className="px-6 py-3 text-xs font-semibold text-gray-400 uppercase tracking-wider min-w-[280px]">Question</th>
                            <th className="px-6 py-3 text-xs font-semibold text-gray-400 uppercase tracking-wider">Attributes</th>
                            <th className="px-6 py-3 text-xs font-semibold text-gray-400 uppercase tracking-wider">Created Date</th>
                            <th className="px-6 py-3 text-xs font-semibold text-gray-400 uppercase tracking-wider text-right">Actions</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-border">
                          {modQuestions.map((q) => (
                            <tr key={q.id} className="hover:bg-surface-hover/30 transition-colors group">
                              <td className="px-6 py-4 font-mono text-xs text-amber-400">{q.id}</td>
                              <td className="px-6 py-4 font-medium text-sm text-white">{q.topic}</td>
                              <td className="px-6 py-4">
                                <div className="text-sm text-gray-300 line-clamp-2" title={q.text}>{q.text}</div>
                              </td>
                              <td className="px-6 py-4">
                                <div className="flex flex-wrap gap-1.5 text-[10px] font-medium">
                                  <span className="px-2 py-0.5 rounded bg-surface border border-border text-gray-300">{q.difficulty}</span>
                                  <span className="px-2 py-0.5 rounded bg-surface border border-border text-gray-300">{q.type}</span>
                                  <span className="px-2 py-0.5 rounded bg-amber-500/10 border border-amber-500/20 text-amber-400">{q.marks} Marks</span>
                                </div>
                              </td>
                              <td className="px-6 py-4 text-xs text-gray-500">{q.createdDate}</td>
                              <td className="px-6 py-4 text-right">
                                <div className="flex justify-end gap-2">
                                  <button onClick={() => setDeleteQuestionId(q.id)} className="p-1.5 text-gray-400 hover:text-red-400 rounded-lg hover:bg-red-500/10 transition-colors cursor-pointer" title="Delete"><Trash2 size={16} /></button>
                                </div>
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  ) : (
                    <div className="p-8 text-center text-gray-500 text-sm">
                      No questions found for this module matching filters.
                    </div>
                  )}
                </div>
              )}
            </Card>
          );
        })}
      </div>

      {/* Add Question Modal */}
      {isAddModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm p-4 animate-in fade-in duration-200">
          <Card className="max-w-xl w-full p-6 bg-surface border-amber-500/30">
            <h3 className="text-xl font-bold text-white mb-4">Add New Question</h3>
            <form onSubmit={handleAddQuestionSubmit} className="space-y-4">
              <div className="grid grid-cols-2 gap-4">
                <div>
                  <label className="text-xs font-semibold text-gray-400 uppercase">Module</label>
                  <select 
                    value={targetModuleCode} 
                    onChange={e => setTargetModuleCode(e.target.value)}
                    className="w-full mt-1 px-3 py-2 bg-surface-hover border border-border rounded-lg text-white text-sm focus:outline-none focus:border-amber-500"
                  >
                    {modulesList.map(m => (
                      <option key={m.code} value={m.code}>{m.name} ({m.code})</option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="text-xs font-semibold text-gray-400 uppercase">Topic</label>
                  <Input 
                    placeholder="e.g. Design Patterns" 
                    value={newTopic}
                    onChange={e => setNewTopic(e.target.value)}
                    required
                  />
                </div>
              </div>

              <div>
                <label className="text-xs font-semibold text-gray-400 uppercase">Question Text</label>
                <textarea 
                  rows={3}
                  placeholder="Enter the full question text..."
                  value={newQuestionText}
                  onChange={e => setNewQuestionText(e.target.value)}
                  className="w-full mt-1 p-3 bg-surface-hover border border-border rounded-lg text-white text-sm focus:outline-none focus:border-amber-500"
                  required
                />
              </div>

              <div className="grid grid-cols-3 gap-4">
                <div>
                  <label className="text-xs font-semibold text-gray-400 uppercase">Difficulty</label>
                  <select 
                    value={newDifficulty} 
                    onChange={e => setNewDifficulty(e.target.value)}
                    className="w-full mt-1 px-3 py-2 bg-surface-hover border border-border rounded-lg text-white text-sm focus:outline-none focus:border-amber-500"
                  >
                    <option value="Beginner">Beginner</option>
                    <option value="Intermediate">Intermediate</option>
                    <option value="Advanced">Advanced</option>
                  </select>
                </div>

                <div>
                  <label className="text-xs font-semibold text-gray-400 uppercase">Type</label>
                  <select 
                    value={newType} 
                    onChange={e => setNewType(e.target.value)}
                    className="w-full mt-1 px-3 py-2 bg-surface-hover border border-border rounded-lg text-white text-sm focus:outline-none focus:border-amber-500"
                  >
                    <option value="MCQ">MCQ</option>
                    <option value="Short Answer">Short Answer</option>
                    <option value="Descriptive">Descriptive</option>
                  </select>
                </div>

                <div>
                  <label className="text-xs font-semibold text-gray-400 uppercase">Marks</label>
                  <Input 
                    type="number"
                    value={newMarks}
                    onChange={e => setNewMarks(Number(e.target.value))}
                    required
                  />
                </div>
              </div>

              {newType === "MCQ" && (
                <div className="space-y-3 pt-2">
                  <div>
                    <label className="text-xs font-semibold text-gray-400 uppercase">Options (comma separated)</label>
                    <Input 
                      placeholder="Option A, Option B, Option C, Option D"
                      value={newOptions}
                      onChange={e => setNewOptions(e.target.value)}
                    />
                  </div>
                  <div>
                    <label className="text-xs font-semibold text-gray-400 uppercase">Correct Answer</label>
                    <Input 
                      placeholder="Exact text of correct option"
                      value={newCorrectAnswer}
                      onChange={e => setNewCorrectAnswer(e.target.value)}
                    />
                  </div>
                </div>
              )}

              <div className="flex justify-end gap-3 pt-4 border-t border-border">
                <Button variant="outline" type="button" onClick={() => setIsAddModalOpen(false)}>Cancel</Button>
                <Button type="submit" className="bg-amber-600 hover:bg-amber-700 text-white">Save Question</Button>
              </div>
            </form>
          </Card>
        </div>
      )}

      {/* Delete Question Confirmation Modal */}
      {deleteQuestionId && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm p-4 animate-in fade-in duration-200">
          <Card className="max-w-md w-full p-6 border-red-500/30 bg-surface">
            <h3 className="text-xl font-bold text-white mb-2">Delete Question</h3>
            <p className="text-gray-300 text-sm mb-6 leading-relaxed">
              Are you sure you want to delete question <span className="font-mono text-amber-400">{deleteQuestionId}</span>? This action will remove it from future exams.
            </p>
            <div className="flex justify-end gap-3">
              <Button variant="outline" onClick={() => setDeleteQuestionId(null)}>Cancel</Button>
              <Button className="bg-red-600 hover:bg-red-700 text-white" onClick={handleDeleteConfirm}>Delete</Button>
            </div>
          </Card>
        </div>
      )}
    </div>
  );
}
