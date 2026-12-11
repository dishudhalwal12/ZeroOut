import React, { useEffect, useRef, useState } from 'react';
import { Outlet, useLocation, useNavigate } from 'react-router-dom';
import { useAuth } from '../contexts/AuthContext';
import { useAccessibleDialog } from '../hooks/useAccessibleDialog';
import { SidebarNav } from '../components/layout/SidebarNav';
import { TopHeaderBar } from '../components/layout/TopHeaderBar';

const MOBILE_QUERY = '(max-width: 1023px)';

/** Screen-reader page titles per route for the navigation announcement. */
const ROUTE_TITLES: Record<string, string> = {
  '/': 'Overview',
  '/alerts': 'Risk & Audit Feed',
  '/assistant': 'Supply Copilot',
  '/predictions': 'Stockout Forecast',
  '/expiry': 'Expiry Radar (FEFO)',
  '/simulation': 'Scenario Lab',
  '/reports': 'Executive Insights',
  '/redistribution': 'Surplus Matching',
  '/transfers': 'Dispatch & Transfers',
  '/procurement': 'Order Planning',
  '/inventory': 'Live Stock Ledger',
  '/facilities': 'Care Network',
  '/medicines': 'Essential Formulary',
  '/users': 'Access Control',
  '/settings': 'Workspace Config',
};

/** Authenticated shell: skip link, navigation drawer, header, route focus management. */
export const DashboardLayout: React.FC = () => {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const drawerRef = useRef<HTMLElement | null>(null);
  const pageRef = useRef<HTMLDivElement | null>(null);
  const mainRef = useRef<HTMLElement | null>(null);
  const [routeAnnouncement, setRouteAnnouncement] = useState('');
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

  // Route transitions: move focus to <main> and announce the new page so
  // keyboard/screen-reader users land at the top of the new content.
  // The initial mount is skipped (focus stays wherever the browser put it).
  const isFirstRouteRef = useRef(true);
  useEffect(() => {
    if (isFirstRouteRef.current) {
      isFirstRouteRef.current = false;
      return;
    }
    if (window.scrollY > 0) window.scrollTo(0, 0);
    mainRef.current?.focus({ preventScroll: true });
    setRouteAnnouncement(`Navigated to ${ROUTE_TITLES[location.pathname] ?? 'ZeroOut'}`);
  }, [location.pathname]);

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

  const handleBack = () => {
    if (location.pathname === '/') navigate(0);
    else if (window.history.length > 1) navigate(-1);
    else navigate('/');
  };

  return (
    <div className="min-h-screen flex bg-transparent">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:px-3 focus:py-2 focus:bg-[#C7B8EA] focus:text-[#0D0D10] focus:rounded-lg focus:text-xs focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#C7B8EA] focus-visible:ring-offset-2 ring-offset-[#0B0B0D] focus-visible:ring-offset-[#09090B]"
      >
        Skip to main content
      </a>
      {/* Mobile backdrop */}
      {sidebarOpen && (
        <button
          type="button"
          aria-label="Close navigation overlay"
          className="fixed inset-0 z-30 bg-black/60 lg:hidden focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#C7B8EA] focus-visible:ring-offset-2 ring-offset-[#0B0B0D]"
          onClick={closeSidebar}
        />
      )}

      <SidebarNav
        user={user}
        userInitials={userInitials}
        isMobile={isMobile}
        sidebarOpen={sidebarOpen}
        drawerRef={drawerRef}
        onCloseSidebar={closeSidebar}
        onLogout={() => void handleLogout()}
      />

      {/* Main Content */}
      <div ref={pageRef} className="flex-1 flex flex-col min-w-0">
        <TopHeaderBar
          sidebarOpen={sidebarOpen}
          onOpenSidebar={openSidebar}
          onBack={handleBack}
          userEmail={user?.email}
        />
        <div className="sr-only" aria-live="polite">
          {routeAnnouncement}
        </div>
        <main
          id="main-content"
          ref={mainRef}
          tabIndex={-1}
          className="flex-1 p-4 sm:p-6 max-w-7xl w-full mx-auto focus:outline-none"
        >
          <Outlet />
        </main>
      </div>
    </div>
  );
};
