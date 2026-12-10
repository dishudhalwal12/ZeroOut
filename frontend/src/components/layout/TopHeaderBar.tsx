import React from 'react';
import { ArrowLeft, Menu } from 'lucide-react';

interface TopHeaderBarProps {
  sidebarOpen: boolean;
  onOpenSidebar: () => void;
  onBack: () => void;
  userEmail?: string;
}

/** Sticky top bar: mobile nav toggle, back button, demo badge, signed-in identity. */
export const TopHeaderBar: React.FC<TopHeaderBarProps> = ({ sidebarOpen, onOpenSidebar, onBack, userEmail }) => (
  <header className="bg-white/75 backdrop-blur-md border-b border-slate-200/80 px-4 sm:px-6 py-3 flex items-center justify-between sticky top-0 z-20">
    <div className="flex items-center gap-3">
      <button
        className="lg:hidden p-1.5 rounded-md text-slate-600 hover:bg-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-700 focus-visible:ring-offset-2"
        onClick={onOpenSidebar}
        aria-label="Open navigation"
        aria-expanded={sidebarOpen}
        aria-controls="primary-navigation-drawer"
      >
        <Menu className="w-5 h-5" />
      </button>
      <button
        type="button"
        onClick={onBack}
        className="inline-flex min-h-[32px] items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-medium border border-slate-500 bg-white/90 text-slate-900 shadow-sm hover:bg-slate-100 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-700 focus-visible:ring-offset-2"
        aria-label="Go back"
      >
        <ArrowLeft className="w-3.5 h-3.5" />
        Back
      </button>
      <span className="text-xs font-medium px-2.5 py-1 rounded-full bg-amber-50 text-amber-800 border border-amber-200">
        Simulated Healthcare Network Data (Demo Mode)
      </span>
    </div>
    <div className="text-xs text-slate-600 hidden sm:flex items-center rounded-full border border-slate-200/90 bg-white/70 px-3 py-1.5 shadow-sm">
      Logged in as <span className="ml-1 font-semibold text-slate-700">{userEmail}</span>
    </div>
  </header>
);
