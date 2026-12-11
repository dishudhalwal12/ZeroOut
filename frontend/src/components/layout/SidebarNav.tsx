import React from 'react';
import { NavLink } from 'react-router-dom';
import {
  Boxes,
  ClipboardList,
  Compass,
  FlaskConical,
  GitCompareArrows,
  Hospital,
  Hourglass,
  LogOut,
  PieChart,
  Send,
  ShieldAlert,
  SlidersHorizontal,
  Tablets,
  Terminal,
  TrendingUp,
  UserCog,
  X,
} from 'lucide-react';
import { ZeroOutMark } from '../UI';
import type { User } from '../../contexts/AuthContext';

interface SidebarNavProps {
  user: User | null;
  userInitials: string;
  isMobile: boolean;
  sidebarOpen: boolean;
  drawerRef: React.Ref<HTMLElement>;
  onCloseSidebar: () => void;
  onLogout: () => void;
}

/** Primary navigation drawer: brand, sectioned nav links, user card, sign-out. */
export const SidebarNav: React.FC<SidebarNavProps> = ({
  user,
  userInitials,
  isMobile,
  sidebarOpen,
  drawerRef,
  onCloseSidebar,
  onLogout,
}) => {
  const navSections = [
    {
      heading: 'COMMAND',
      items: [
        { to: '/', label: 'Overview', icon: Compass },
        { to: '/alerts', label: 'Risk & Audit Feed', icon: ShieldAlert },
        { to: '/assistant', label: 'Supply Copilot', icon: Terminal },
      ],
    },
    {
      heading: 'INTELLIGENCE',
      items: [
        { to: '/predictions', label: 'Stockout Forecast', icon: TrendingUp },
        { to: '/expiry', label: 'Expiry Radar (FEFO)', icon: Hourglass },
        { to: '/simulation', label: 'Scenario Lab', icon: FlaskConical },
        { to: '/reports', label: 'Executive Insights', icon: PieChart },
      ],
    },
    {
      heading: 'EXECUTION',
      items: [
        { to: '/redistribution', label: 'Surplus Matching', icon: GitCompareArrows },
        { to: '/transfers', label: 'Dispatch & Transfers', icon: Send },
        { to: '/procurement', label: 'Order Planning', icon: ClipboardList },
      ],
    },
    {
      heading: 'DIRECTORY & SYSTEM',
      items: [
        { to: '/inventory', label: 'Live Stock Ledger', icon: Boxes },
        { to: '/facilities', label: 'Care Network', icon: Hospital },
        { to: '/medicines', label: 'Essential Formulary', icon: Tablets },
        ...(user?.role === 'System Administrator'
          ? [{ to: '/users', label: 'Access Control', icon: UserCog }]
          : []),
        { to: '/settings', label: 'Workspace Config', icon: SlidersHorizontal },
      ],
    },
  ];

  return (
    <aside
      id="primary-navigation-drawer"
      ref={drawerRef}
      aria-hidden={isMobile && !sidebarOpen}
      className={`fixed inset-y-0 left-0 z-40 w-64 h-screen overflow-hidden bg-[#09090B] text-white flex flex-col shrink-0 transition-transform duration-200 lg:sticky lg:top-0 lg:translate-x-0 lg:m-3 lg:h-[calc(100vh-1.5rem)] lg:rounded-2xl lg:shadow-2xl lg:border lg:border-white/[0.08] ${
        sidebarOpen ? 'translate-x-0' : '-translate-x-full max-lg:invisible'
      }`}
    >
      <div className="flex items-center justify-between px-5 py-4 border-b border-white/[0.08]">
        <div className="flex items-center gap-2.5">
          <ZeroOutMark className="h-9 w-9 text-white" />
          <div>
            <span className="font-bold text-base tracking-tight text-white block leading-tight">
              ZeroOut
            </span>
            <span className="text-[11px] text-[#C8E2B1]">Supply Intelligence</span>
          </div>
        </div>
        <button
          className="rounded lg:hidden text-[#E4E4EA] hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#C7B8EA] focus-visible:ring-offset-2 ring-offset-[#0B0B0D] focus-visible:ring-offset-[#09090B]"
          onClick={onCloseSidebar}
          aria-label="Close navigation"
        >
          <X className="w-5 h-5" />
        </button>
      </div>

      <nav aria-label="Primary navigation" className="flex-1 min-h-0 overflow-y-auto px-3 pb-3 pt-1">
        {navSections.map((section) => (
          <div key={section.heading}>
            <p className="px-3 pb-1.5 pt-4 text-[10px] font-semibold uppercase tracking-[0.14em] text-[#9A9AA6]">
              {section.heading}
            </p>
            <div className="space-y-1">
              {section.items.map((item) => {
                const Icon = item.icon;
                return (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    end={item.to === '/'}
                    onClick={onCloseSidebar}
                    className={({ isActive }) =>
                      `flex items-center gap-3 px-3 py-2 rounded-xl text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#C7B8EA] focus-visible:ring-offset-2 ring-offset-[#0B0B0D] focus-visible:ring-offset-[#09090B] ${
                        isActive
                          ? 'bg-[#C7B8EA] text-[#0D0D10] font-semibold shadow-sm'
                          : 'text-[#C9C9D2] hover:bg-white/[0.06] hover:text-white'
                      }`
                    }
                  >
                    <Icon className="w-4 h-4 shrink-0" />
                    <span>{item.label}</span>
                  </NavLink>
                );
              })}
            </div>
          </div>
        ))}
      </nav>

      <div className="p-3">
        <div className="rounded-xl border border-white/10 bg-[#1B1B1F] p-3">
          <div className="mb-3 flex items-center gap-2.5">
            <span aria-hidden="true" className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-[#242429] text-xs font-semibold text-[#C7B8EA]">
              {userInitials}
            </span>
            <div className="min-w-0">
              <p className="text-xs font-semibold text-white truncate">{user?.full_name}</p>
              <p className="text-[11px] text-[#C8E2B1] truncate">{user?.role}</p>
            </div>
          </div>
          <button
            onClick={onLogout}
            className="w-full flex items-center justify-center gap-2 px-3 py-2 rounded-xl border border-white/10 text-xs font-medium bg-[#242429] hover:bg-[#2C2C33] text-white transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#C7B8EA] focus-visible:ring-offset-2 ring-offset-[#0B0B0D] focus-visible:ring-offset-[#09090B]"
          >
            <LogOut className="w-3.5 h-3.5" />
            Sign Out
          </button>
        </div>
      </div>
    </aside>
  );
};
