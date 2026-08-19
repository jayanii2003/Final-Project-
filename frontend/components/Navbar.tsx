import React from 'react';
import Link from 'next/link';
import { Button } from './Button';
import { BrainCircuit } from 'lucide-react';

export const Navbar = () => {
  return (
    <nav className="sticky top-0 z-50 glass border-b border-border/50">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
        <div className="flex justify-between items-center h-16">
          <div className="flex items-center gap-2">
            <BrainCircuit className="w-8 h-8 text-primary-500" />
            <span className="font-bold text-xl tracking-tight">AEG.</span>
          </div>
          
          <div className="hidden md:flex items-center gap-8 text-sm font-medium text-gray-300">
            <Link href="/" className="hover:text-white transition-colors">Home</Link>
            <Link href="/#features" className="hover:text-white transition-colors">Features</Link>
            <Link href="/#about" className="hover:text-white transition-colors">About</Link>
            <Link href="/#contact" className="hover:text-white transition-colors">Contact</Link>
          </div>

          <div className="flex items-center gap-4">
            <Link href="/staff/login" className="text-sm font-medium text-gray-400 hover:text-white transition-colors hidden lg:block mr-4">
              Staff Login
            </Link>
            <Link href="/student/login">
              <Button variant="ghost" size="sm">Login</Button>
            </Link>
            <Link href="/student/register">
              <Button variant="primary" size="sm">Get Started</Button>
            </Link>
          </div>
        </div>
      </div>
    </nav>
  );
};
