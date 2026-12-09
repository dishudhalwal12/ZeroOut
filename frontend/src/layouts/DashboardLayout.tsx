import React, { useEffect, useRef, useState } from 'react';
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import {
  Activity,
  AlertTriangle,
  ArrowLeft,
  ArrowLeftRight,
  BarChart3,
  Bot,
  Boxes,
  Building2,
  CalendarClock,
  FlaskConical,
  LayoutDashboard,
  LogOut,
  Menu,
  Pill,
  Settings,
  ShoppingCart,
  Sliders,
  Truck,
  Users,
  X,
} from 'lucide-react';
import { useAuth } from '../contexts/AuthContext';
import { useAccessibleDialog } from '../hooks/useAccessibleDialog';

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

  const navItems = [
    { to: '/', label: 'Central Dashboard', icon: LayoutDashboard },
    { to: '/predictions', label: 'Stockout Predictions', icon: Activity },
    { to: '/redistribution', label: 'Smart Redistribution', icon: ArrowLeftRight },
    { to: '/transfers', label: 'Transfer Management', icon: Truck },
    { to: '/procurement', label: 'Procurement Planning', icon: ShoppingCart },
    { to: '/expiry', label: 'Batch & Expiry (FEFO)', icon: CalendarClock },
    { to: '/simulation', label: 'What-If Simulation', icon: Sliders },
    { to: '/assistant', label: 'AI Decision Assistant', icon: Bot },
    { to: '/facilities', label: 'Facilities', icon: Building2 },
    { to: '/medicines', label: 'Medicine Catalogue', icon: Pill },
    { to: '/inventory', label: 'Inventory', icon: Boxes },
    { to: '/reports', label: 'Analytics & Reports', icon: BarChart3 },
    { to: '/alerts', label: 'Alerts & Audit', icon: AlertTriangle },
    ...(user?.role === 'System Administrator'
      ? [{ to: '/users', label: 'User Management', icon: Users }]
      : []),
    { to: '/settings', label: 'Settings', icon: Settings },
  ];

  const handleLogout = async () => {
    await logout();
    navigate('/login');
  };

  return (
    <div className="min-h-screen flex bg-white">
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
        className={`fixed inset-y-0 left-0 z-40 w-64 h-screen bg-brand-900 text-slate-100 flex flex-col shrink-0 transition-transform duration-200 lg:sticky lg:top-0 lg:translate-x-0 ${
          sidebarOpen ? 'translate-x-0' : '-translate-x-full max-lg:invisible'
        }`}
      >
        <div className="flex items-center justify-between px-5 py-4 border-b border-brand-800">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-lg bg-accent-700 flex items-center justify-center text-white font-bold">
              <FlaskConical className="w-5 h-5" />
            </div>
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

        <nav className="flex-1 overflow-y-auto px-3 py-4 space-y-1">
          {navItems.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.to === '/'}
                onClick={closeSidebar}
                className={({ isActive }) =>
                  `flex items-center gap-3 px-3 py-2 rounded-lg text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-300 focus-visible:ring-offset-2 focus-visible:ring-offset-brand-900 ${
                    isActive
                      ? 'bg-brand-700 text-white shadow-sm'
                      : 'text-slate-300 hover:bg-brand-800 hover:text-white'
                  }`
                }
              >
                <Icon className="w-4 h-4 shrink-0" />
                <span className="truncate">{item.label}</span>
              </NavLink>
            );
          })}
        </nav>

        <div className="p-4 border-t border-brand-800 bg-brand-900/80">
          <div className="mb-3">
            <p className="text-xs font-semibold text-white truncate">{user?.full_name}</p>
            <p className="text-[11px] text-accent-300 truncate">{user?.role}</p>
          </div>
          <button
            onClick={handleLogout}
            className="w-full flex items-center justify-center gap-2 px-3 py-2 rounded-lg text-xs font-medium bg-brand-800 hover:bg-brand-700 text-white transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-300 focus-visible:ring-offset-2 focus-visible:ring-offset-brand-900"
          >
            <LogOut className="w-3.5 h-3.5" />
            Sign Out
          </button>
        </div>
      </aside>

      {/* Main Content */}
      <div ref={pageRef} className="flex-1 flex flex-col min-w-0">
        <header className="bg-white border-b border-slate-200 px-4 sm:px-6 py-3 flex items-center justify-between sticky top-0 z-20">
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
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-medium border border-slate-500 bg-white text-slate-700 hover:bg-slate-100 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-700 focus-visible:ring-offset-2"
              aria-label="Go back"
            >
              <ArrowLeft className="w-3.5 h-3.5" />
              Back
            </button>
            <span className="text-xs font-medium px-2.5 py-1 rounded-full bg-amber-50 text-amber-800 border border-amber-200">
              Simulated Healthcare Network Data (Demo Mode)
            </span>
          </div>
          <div className="text-xs text-slate-600 hidden sm:block">
            Logged in as <span className="font-semibold text-slate-700">{user?.email}</span>
          </div>
        </header>

        <main id="main-content" className="flex-1 p-4 sm:p-6 max-w-7xl w-full mx-auto">
          <Outlet />
        </main>
      </div>
    </div>
  );
};
