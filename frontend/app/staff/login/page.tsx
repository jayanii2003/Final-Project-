"use client";

import { GraduationCap } from "lucide-react";

import { LoginForm } from "@/components/LoginForm";
import { Navbar } from "@/components/Navbar";

export default function StaffLogin() {
  return (
    <div className="min-h-screen flex flex-col relative overflow-hidden">
      <Navbar />
      <main className="flex-1 flex items-center justify-center p-4">
        <LoginForm
          role="Lecturer"
          title="Instructor sign-in"
          subtitle="Manage your modules, question banks and exams"
          icon={<GraduationCap className="w-10 h-10 text-primary-500 mb-2" />}
          destination="/lecturer/dashboard"
          registerHref="/lecturer/register"
          registerLabel="Request an account"
          demoHint={{
            email: "john.smith@university.edu",
            password: "password123",
          }}
        />
      </main>
    </div>
  );
}
