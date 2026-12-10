import React, { useEffect, useRef, useState } from 'react';
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import {
  ArrowLeft,
  Boxes,
  ClipboardList,
  Compass,
  FlaskConical,
  GitCompareArrows,
  Hospital,
  Hourglass,
  LogOut,
  Menu,
  PieChart,
  Send,
  ShieldAlert,
  SlidersHorizontal,
  Sparkles,
  Tablets,
  TrendingUp,
  UserCog,
  X,
} from 'lucide-react';
import { useAuth } from '../contexts/AuthContext';
import { useAccessibleDialog } from '../hooks/useAccessibleDialog';
import { ZeroOutMark } from '../components/UI';

const MOBILE_QUERY = '(max-width: 1023px)';

export const DashboardLayout: React.FC = () => {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const drawerRef = useRef<HTMLElement | null>(null);
  const pageRef = useRef<HTMLDivElement | null>(null);
  const [isMobile, setIsMobile] = useState<boolean>(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return false;
    return window.matchMedia(MOBILE_QUERY).matches;
  });

  useEffect(() => {
    if (typeof window.matchMedia !== 'function') return;
    const query = window.matchMedia(MOBILE_QUERY);
    const onChange = (event: MediaQueryListEvent) => setIsMobile(event.matches);
    query.addEventListener('change', onChange);
    return () => query.removeEventListener('change', onChange);
  }, []);

  // Closed mobile drawer: remove it from the tab order and accessibility tree
  // entirely (inert + aria-hidden + visibility), not just off-screen.
  useEffect(() => {
    const drawer = drawerRef.current;
    if (!drawer) return;
    if (isMobile && !sidebarOpen) drawer.setAttribute('inert', '');
    else drawer.removeAttribute('inert');
  }, [isMobile, sidebarOpen]);

  // Open mobile drawer: background content behind the overlay is inert so
  // Tab can never escape behind the drawer.
  useEffect(() => {
    const page = pageRef.current;
    if (!page) return;
    if (isMobile && sidebarOpen) page.setAttribute('inert', '');
    else page.removeAttribute('inert');
  }, [isMobile, sidebarOpen]);

  const closeSidebar = () => {
    // Remove background inert synchronously so focus restoration to the
    // toggle (performed by useAccessibleDialog cleanup) targets a live element.
    pageRef.current?.removeAttribute('inert');
    setSidebarOpen(false);
  };

  const openSidebar = () => {
    drawerRef.current?.removeAttribute('inert');
    setSidebarOpen(true);
  };

  useAccessibleDialog(drawerRef, isMobile && sidebarOpen, closeSidebar);

  const navSections = [
    {
      heading: 'COMMAND',
      items: [
        { to: '/', label: 'Overview', icon: Compass },
        { to: '/alerts', label: 'Risk & Audit Feed', icon: ShieldAlert },
        { to: '/assistant', label: 'Supply Copilot', icon: Sparkles },
      ],
    },
    {
      heading: 'INTELLIGENCE',
      items: [
        { to: '/predictions', label: 'Demand & Stockout Forecast', icon: TrendingUp },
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

  const userInitials = (user?.full_name ?? '')
    .trim()
    .split(/\s+/)
    .filter(Boolean)
    .map((part) => part[0])
    .slice(0, 2)
    .join('')
    .toUpperCase();

  const handleLogout = async () => {
    await logout();
    navigate('/login');
  };

  return (
    <div className="min-h-screen flex bg-transparent">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:px-3 focus:py-2 focus:bg-brand-800 focus:text-white focus:rounded-lg focus:text-xs focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-300 focus-visible:ring-offset-2 focus-visible:ring-offset-brand-900"
      >
        Skip to main content
      </a>
      {/* Mobile backdrop */}
      {sidebarOpen && (
        <button
          type="button"
          aria-label="Close navigation overlay"
          className="fixed inset-0 z-30 bg-slate-900/50 lg:hidden focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-700 focus-visible:ring-offset-2"
          onClick={closeSidebar}
        />
      )}

      {/* Sidebar */}
      <aside
        id="primary-navigation-drawer"
        ref={drawerRef}
        aria-hidden={isMobile && !sidebarOpen}
        className={`fixed inset-y-0 left-0 z-40 w-64 h-screen overflow-hidden bg-brand-900 text-white flex flex-col shrink-0 transition-transform duration-200 lg:sticky lg:top-0 lg:translate-x-0 lg:m-3 lg:h-[calc(100vh-1.5rem)] lg:rounded-2xl lg:shadow-2xl lg:border lg:border-white/10 ${
          sidebarOpen ? 'translate-x-0' : '-translate-x-full max-lg:invisible'
        }`}
      >
        <div className="flex items-center justify-between px-5 py-4 border-b border-white/10">
          <div className="flex items-center gap-2.5">
            <ZeroOutMark className="h-9 w-9 text-white" />
            <div>
              <span className="font-bold text-base tracking-tight text-white block leading-tight">
                ZeroOut
              </span>
              <span className="text-[11px] text-emerald-100">Supply Intelligence</span>
            </div>
          </div>
          <button
            className="rounded lg:hidden text-emerald-100 hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-300 focus-visible:ring-offset-2 focus-visible:ring-offset-brand-900"
            onClick={closeSidebar}
            aria-label="Close navigation"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <nav className="flex-1 min-h-0 overflow-y-auto px-3 pb-3 pt-1">
          {navSections.map((section) => (
            <div key={section.heading}>
              <p className="px-3 pb-1.5 pt-4 text-[10px] font-semibold uppercase tracking-[0.14em] text-slate-300">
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
                onClick={closeSidebar}
                className={({ isActive }) =>
                  `flex items-center gap-3 px-3 py-2 rounded-xl text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-300 focus-visible:ring-offset-2 focus-visible:ring-offset-brand-900 ${
                    isActive
                      ? 'bg-white text-brand-900 font-semibold shadow-sm'
                      : 'text-slate-300 hover:bg-white/10 hover:text-white'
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
          <div className="rounded-xl border border-white/10 bg-brand-800/80 p-3">
            <div className="mb-3 flex items-center gap-2.5">
              <span aria-hidden="true" className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-white/10 text-xs font-semibold text-white">
                {userInitials}
              </span>
              <div className="min-w-0">
            <p className="text-xs font-semibold text-white truncate">{user?.full_name}</p>
            <p className="text-[11px] text-accent-300 truncate">{user?.role}</p>
              </div>
            </div>
          <button
            onClick={handleLogout}
            className="w-full flex items-center justify-center gap-2 px-3 py-2 rounded-xl border border-white/15 text-xs font-medium bg-brand-800 hover:bg-brand-700 text-white transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-300 focus-visible:ring-offset-2 focus-visible:ring-offset-brand-900"
          >
            <LogOut className="w-3.5 h-3.5" />
            Sign Out
            </button>
          </div>
        </div>
      </aside>

      {/* Main Content */}
      <div ref={pageRef} className="flex-1 flex flex-col min-w-0">
        <header className="bg-white/75 backdrop-blur-md border-b border-slate-200/80 px-4 sm:px-6 py-3 flex items-center justify-between sticky top-0 z-20">
          <div className="flex items-center gap-3">
            <button
              className="lg:hidden p-1.5 rounded-md text-slate-600 hover:bg-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-700 focus-visible:ring-offset-2"
              onClick={openSidebar}
              aria-label="Open navigation"
              aria-expanded={sidebarOpen}
              aria-controls="primary-navigation-drawer"
            >
              <Menu className="w-5 h-5" />
            </button>
            <button
              type="button"
              onClick={() => (location.pathname === '/' ? navigate(0) : window.history.length > 1 ? navigate(-1) : navigate('/'))}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-medium border border-slate-500 bg-white/90 text-slate-900 shadow-sm hover:bg-slate-100 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-700 focus-visible:ring-offset-2"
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
            Logged in as <span className="ml-1 font-semibold text-slate-700">{user?.email}</span>
          </div>
        </header>

        <main id="main-content" className="flex-1 p-4 sm:p-6 max-w-7xl w-full mx-auto">
          <Outlet />
        </main>
      </div>
    </div>
  );
};
