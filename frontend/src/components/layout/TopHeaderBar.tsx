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
  <header className="bg-[#0B0B0D]/80 backdrop-blur-md border-b border-white/[0.08] px-4 sm:px-6 py-3 flex items-center justify-between sticky top-0 z-20">
    <div className="flex items-center gap-3">
      <button
        className="lg:hidden p-1.5 rounded-md text-[#B4B4BE] hover:bg-[#242429] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#C7B8EA] focus-visible:ring-offset-2 ring-offset-[#0B0B0D]"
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
        className="inline-flex min-h-[32px] items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-medium border border-white/15 bg-[#242429] text-[#F8F8FA] shadow-sm hover:bg-[#2C2C33] transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#C7B8EA] focus-visible:ring-offset-2 ring-offset-[#0B0B0D]"
        aria-label="Go back"
      >
        <ArrowLeft className="w-3.5 h-3.5" />
        Back
      </button>
      <span className="text-xs font-medium px-2.5 py-1 rounded-full bg-[#1B1B1F] text-[#C8E2B1] border border-[#C8E2B1]/25">
        Simulated Healthcare Network Data (Demo Mode)
      </span>
    </div>
    <div className="text-xs text-[#B4B4BE] hidden sm:flex items-center rounded-full border border-white/10 bg-[#1B1B1F] px-3 py-1.5 shadow-sm">
      Logged in as <span className="ml-1 font-semibold text-[#E4E4EA]">{userEmail}</span>
    </div>
  </header>
);
