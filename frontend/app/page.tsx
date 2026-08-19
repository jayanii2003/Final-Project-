import { Navbar } from "@/components/Navbar";
import { Button } from "@/components/Button";
import Link from "next/link";
import { Brain, Activity, Target, Zap } from "lucide-react";

export default function Home() {
  return (
    <div className="min-h-screen flex flex-col relative overflow-hidden">
      {/* Background gradients */}
      <div className="absolute top-0 inset-x-0 h-[500px] pointer-events-none overflow-hidden -z-10">
        <div className="absolute top-0 left-1/2 -translate-x-1/2 w-[800px] h-[400px] opacity-30 bg-primary-500/30 blur-[120px] rounded-full" />
      </div>

      <Navbar />

      <main className="flex-1 flex flex-col items-center justify-center px-4 sm:px-6 lg:px-8 pt-20 pb-32">
        <div className="max-w-4xl w-full text-center space-y-8">
          <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full border border-border/50 bg-surface/50 backdrop-blur-sm text-sm text-gray-300 mx-auto">
            <span className="flex h-2 w-2 rounded-full bg-primary-500 animate-pulse"></span>
            Introducing Adaptive Exam Generator v1.0
          </div>
          
          <h1 className="text-5xl md:text-7xl font-extrabold tracking-tight text-white leading-tight">
            Examinations that <br className="hidden md:block" />
            <span className="text-gradient">adapt to you.</span>
          </h1>
          
          <p className="text-lg md:text-xl text-gray-400 max-w-2xl mx-auto leading-relaxed">
            Experience the next generation of assessment. Our AI-powered platform personalizes every question based on your skill level and analyzes your typing behavior to provide deeper learning insights.
          </p>
          
          <div className="flex flex-col sm:flex-row items-center justify-center gap-4 pt-4">
            <Link href="/student/register" className="w-full sm:w-auto">
              <Button size="lg" fullWidth>Start Learning Now</Button>
            </Link>
            <Link href="/#features" className="w-full sm:w-auto">
              <Button variant="secondary" size="lg" fullWidth>Explore Features</Button>
            </Link>
          </div>
        </div>

        {/* Features Section Grid */}
        <div id="features" className="grid grid-cols-1 md:grid-cols-2 gap-6 mt-32 max-w-5xl w-full">
          <FeatureCard 
            icon={<Brain className="w-6 h-6 text-primary-500" />}
            title="Adaptive Engine"
            description="Questions adjust in real-time based on your answers to perfectly match your current knowledge level."
          />
          <FeatureCard 
            icon={<Activity className="w-6 h-6 text-primary-500" />}
            title="TypingDNA Analysis"
            description="We analyze your typing rhythm, speed, and corrections to better understand your confidence and cognitive load."
          />
          <FeatureCard 
            icon={<Zap className="w-6 h-6 text-primary-500" />}
            title="AI Micro-lessons"
            description="Receive personalized learning materials and explanations instantly targeting your weakest areas after every exam."
          />
          <FeatureCard 
            icon={<Target className="w-6 h-6 text-primary-500" />}
            title="Actionable Insights"
            description="Visual dashboards that track your true mastery of subjects rather than just a simple test score."
          />
        </div>
      </main>
    </div>
  );
}

function FeatureCard({ icon, title, description }: { icon: React.ReactNode, title: string, description: string }) {
  return (
    <div className="glass-card p-6 flex flex-col gap-4 text-left group">
      <div className="h-12 w-12 rounded-xl bg-surface flex items-center justify-center border border-border group-hover:border-primary-500/50 transition-colors">
        {icon}
      </div>
      <h3 className="text-xl font-semibold text-white">{title}</h3>
      <p className="text-gray-400 leading-relaxed">{description}</p>
    </div>
  );
}
