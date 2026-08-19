"use client";

import { ShieldCheck } from "lucide-react";

import { LoginForm } from "@/components/LoginForm";
import { Navbar } from "@/components/Navbar";

export default function AdminLogin() {
  return (
    <div className="min-h-screen flex flex-col relative overflow-hidden">
      <Navbar />
      <main className="flex-1 flex items-center justify-center p-4">
        <LoginForm
          role="Admin"
          title="Administrator sign-in"
          subtitle="System supervision and user management"
          icon={<ShieldCheck className="w-10 h-10 text-primary-500 mb-2" />}
          destination="/admin/dashboard"
          demoHint={{ email: "admin@university.edu", password: "admin123" }}
        />
      </main>
    </div>
  );
}
