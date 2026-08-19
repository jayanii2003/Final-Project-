"use client";

import { Navbar } from "@/components/Navbar";
import { Card } from "@/components/Card";
import { Input } from "@/components/Input";
import { Button } from "@/components/Button";
import Link from "next/link";
import { BrainCircuit } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { ApiError, register } from "@/lib/api";

export default function StudentRegister() {
  const router = useRouter();
  
  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName] = useState("");
  const [studentId, setStudentId] = useState("");
  const [university, setUniversity] = useState("");
  const [faculty, setFaculty] = useState("");
  const [department, setDepartment] = useState("");
  const [degreeProgram, setDegreeProgram] = useState("");
  const [academicYear, setAcademicYear] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [loading, setLoading] = useState(false);

  const handleRegister = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setSuccess("");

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
      const fullName = `${firstName} ${lastName}`.trim();
      await register({
        email,
        full_name: fullName,
        password,
        role: "Student",
        department,
        university_id: studentId,
      });

      // Registration no longer mints a session — the account must be signed
      // into so the typing-biometric factor can start enrolling on first login.
      setSuccess("Account created. Taking you to sign-in…");
      setTimeout(() => {
        router.push("/student/login");
      }, 1200);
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
        <div className="w-full max-w-xl">
          <Card className="flex flex-col items-center">
            <div className="flex flex-col items-center gap-2 mb-8 text-center">
              <BrainCircuit className="w-10 h-10 text-primary-500 mb-2" />
              <h1 className="text-3xl font-bold text-white tracking-tight">Create your account</h1>
              <p className="text-gray-400">Join AEG and experience personalized learning</p>
            </div>

            {error && (
              <div className="p-3 mb-4 text-sm text-red-400 bg-red-500/10 border border-red-500/20 rounded-lg w-full text-center">
                {error}
              </div>
            )}

            {success && (
              <div className="p-3 mb-4 text-sm text-green-400 bg-green-500/10 border border-green-500/20 rounded-lg w-full text-center">
                {success}
              </div>
            )}

            <form className="w-full space-y-4" onSubmit={handleRegister}>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <Input 
                  label="First Name" 
                  placeholder="John" 
                  value={firstName}
                  onChange={(e) => setFirstName(e.target.value)}
                  required 
                />
                <Input 
                  label="Last Name" 
                  placeholder="Doe" 
                  value={lastName}
                  onChange={(e) => setLastName(e.target.value)}
                  required 
                />
              </div>
              
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <Input 
                  label="Student ID" 
                  placeholder="STU-12345" 
                  value={studentId}
                  onChange={(e) => setStudentId(e.target.value)}
                  required 
                />
                <Input 
                  label="University" 
                  placeholder="State University" 
                  value={university}
                  onChange={(e) => setUniversity(e.target.value)}
                  required 
                />
              </div>
              
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <Input 
                  label="Faculty" 
                  placeholder="Computer Science" 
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
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <Input 
                  label="Degree Program" 
                  placeholder="BSc. Computer Science" 
                  value={degreeProgram}
                  onChange={(e) => setDegreeProgram(e.target.value)}
                  required 
                />
                <Input 
                  label="Academic Year" 
                  placeholder="Year 2" 
                  value={academicYear}
                  onChange={(e) => setAcademicYear(e.target.value)}
                  required 
                />
              </div>

              <div className="space-y-4 pt-4 border-t border-border">
                <Input 
                  type="email" 
                  label="Email Address" 
                  placeholder="john@example.com" 
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  required 
                />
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
                  {loading ? "Registering..." : "Register as Student"}
                </Button>
              </div>
            </form>
            
            <p className="mt-6 text-sm text-gray-400">
              Already have an account?{' '}
              <Link href="/student/login" className="text-primary-400 hover:text-primary-300 font-medium">
                Log in
              </Link>
            </p>
          </Card>
        </div>
      </main>
    </div>
  );
}

