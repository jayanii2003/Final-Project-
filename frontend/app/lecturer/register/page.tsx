"use client";

import { useState } from "react";
import { Navbar } from "@/components/Navbar";
import { Card } from "@/components/Card";
import { Input } from "@/components/Input";
import { Button } from "@/components/Button";
import Link from "next/link";
import { GraduationCap, CheckCircle2 } from "lucide-react";
import { ApiError, register } from "@/lib/api";

export default function LecturerRegister() {
  const [fullName, setFullName] = useState("");
  const [employeeId, setEmployeeId] = useState("");
  const [email, setEmail] = useState("");
  const [contactNumber, setContactNumber] = useState("");
  const [faculty, setFaculty] = useState("");
  const [department, setDepartment] = useState("");
  const [designation, setDesignation] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");

  const [isSubmitted, setIsSubmitted] = useState(false);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  const handleRegister = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");

    if (password !== confirmPassword) {
      setError("Passwords do not match.");
      return;
    }
    if (password.length < 8) {
      setError("Choose a password of at least 8 characters.");
      return;
    }

    setLoading(true);
    try {
      await register({
        email,
        full_name: fullName,
        password,
        role: "Lecturer",
        department,
        university_id: employeeId,
      });
      setIsSubmitted(true);
    } catch (err) {
      setError(
        err instanceof ApiError ? err.detail : "Registration failed.",
      );
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen flex flex-col relative overflow-hidden">
      <Navbar />
      
      <main className="flex-1 flex items-center justify-center p-4">
        <div className="w-full max-w-2xl">
          {isSubmitted ? (
            <Card className="flex flex-col items-center text-center p-10 border-emerald-500/30 bg-emerald-500/5">
              <CheckCircle2 className="w-16 h-16 text-emerald-500 mb-6" />
              <h1 className="text-3xl font-bold text-white tracking-tight mb-4">Registration Submitted</h1>
              <p className="text-gray-300 text-lg mb-8 max-w-md leading-relaxed">
                Your registration has been submitted successfully. Please wait for administrator approval before logging in.
              </p>
              <Link href="/staff/login">
                <Button variant="outline" size="lg">Return to Login</Button>
              </Link>
            </Card>
          ) : (
            <Card className="flex flex-col items-center">
              <div className="flex flex-col items-center gap-2 mb-8 text-center">
                <GraduationCap className="w-10 h-10 text-primary-500 mb-2" />
                <h1 className="text-3xl font-bold text-white tracking-tight">Register as Lecturer</h1>
                <p className="text-gray-400">Join AEG to manage modules and create adaptive exams</p>
              </div>

              {error && (
                <div className="p-3 mb-4 text-sm text-red-400 bg-red-500/10 border border-red-500/20 rounded-lg w-full text-center">
                  {error}
                </div>
              )}

              <form className="w-full space-y-4" onSubmit={handleRegister}>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                  <Input 
                    label="Full Name" 
                    placeholder="Dr. John Smith" 
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                    required 
                  />
                  <Input 
                    label="Employee ID" 
                    placeholder="EMP-4050" 
                    value={employeeId}
                    onChange={(e) => setEmployeeId(e.target.value)}
                    required 
                  />
                </div>
                
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                  <Input 
                    type="email" 
                    label="University Email" 
                    placeholder="john.smith@university.edu" 
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    required 
                  />
                  <Input 
                    label="Contact Number" 
                    placeholder="+1 234 567 890" 
                    value={contactNumber}
                    onChange={(e) => setContactNumber(e.target.value)}
                    required 
                  />
                </div>
                
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                  <Input 
                    label="Faculty" 
                    placeholder="Computing" 
                    value={faculty}
                    onChange={(e) => setFaculty(e.target.value)}
                    required 
                  />
                  <Input 
                    label="Department" 
                    placeholder="Software Engineering" 
                    value={department}
                    onChange={(e) => setDepartment(e.target.value)}
                    required 
                  />
                  <Input 
                    label="Designation" 
                    placeholder="Senior Lecturer" 
                    value={designation}
                    onChange={(e) => setDesignation(e.target.value)}
                    required 
                  />
                </div>

                <div className="space-y-4 pt-4 border-t border-border">
                  <Input 
                    type="password" 
                    label="Password" 
                    placeholder="••••••••" 
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    required 
                  />
                  <Input 
                    type="password" 
                    label="Confirm Password" 
                    placeholder="••••••••" 
                    value={confirmPassword}
                    onChange={(e) => setConfirmPassword(e.target.value)}
                    required 
                  />
                </div>

                <div className="pt-6">
                  <Button type="submit" size="lg" fullWidth disabled={loading}>
                    {loading ? "Submitting..." : "Submit Registration"}
                  </Button>
                </div>
              </form>
              
              <p className="mt-6 text-sm text-gray-400">
                Already registered?{' '}
                <Link href="/staff/login" className="text-primary-400 hover:text-primary-300 font-medium">
                  Log in here
                </Link>
              </p>
            </Card>
          )}
        </div>
      </main>
    </div>
  );
}

