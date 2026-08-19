"use client";

import { BrainCircuit } from "lucide-react";

import { LoginForm } from "@/components/LoginForm";
import { Navbar } from "@/components/Navbar";

export default function StudentLogin() {
  return (
    <div className="min-h-screen flex flex-col relative overflow-hidden">
      <Navbar />
      <main className="flex-1 flex items-center justify-center p-4">
        <LoginForm
          role="Student"
          title="Welcome back"
          subtitle="Sign in to your student account"
          icon={<BrainCircuit className="w-10 h-10 text-primary-500 mb-2" />}
          destination="/student/dashboard"
          registerHref="/student/register"
          demoHint={{ email: "jane.smith@student.edu", password: "password123" }}
        />
      </main>
    </div>
  );
}
