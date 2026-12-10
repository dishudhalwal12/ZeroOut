import React from 'react';

export const DEMO_ROLES = [
  { key: 'network_admin', label: 'Network Admin', email: 'network@zeroout.ai' },
  { key: 'system_admin', label: 'System Admin', email: 'sysadmin@zeroout.ai' },
  { key: 'facility_manager', label: 'Facility A Manager', email: 'manager.a@zeroout.ai' },
  { key: 'procurement_officer', label: 'Procurement Officer', email: 'procurement@zeroout.ai' },
];

interface DemoAccessPanelProps {
  demoRoles: string[];
  scopedDemoOnly: boolean;
  onDemoLogin: (role: string) => void;
}

/** One-click demo role sign-in (server-gated; roles come from /api/auth/session). */
export const DemoAccessPanel: React.FC<DemoAccessPanelProps> = ({ demoRoles, scopedDemoOnly, onDemoLogin }) => (
  <div className="mt-6 pt-5 border-t border-slate-200">
    <p className="text-xs font-semibold text-slate-600 uppercase tracking-wider mb-2.5">
      Demo Role Sign-In (Simulated Network)
    </p>
    <p className="text-[11px] text-slate-600 mb-2.5">
      {scopedDemoOnly
        ? 'One-click demo sign-in for the simulated network. Privileged admin roles require credentialed login in production.'
        : 'Local development / demo seed only — server-gated sign-in, no passwords stored in the browser.'}
    </p>
    <div className="grid grid-cols-2 gap-2">
      {DEMO_ROLES.filter((role) => demoRoles.length === 0 || demoRoles.includes(role.key)).map((role) => (
        <button
          key={role.key}
          type="button"
          onClick={() => onDemoLogin(role.key)}
          className="text-left px-2.5 py-2 rounded-xl border border-slate-200 bg-white/70 hover:border-brand-700 hover:bg-brand-50 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-700 focus-visible:ring-offset-2"
        >
          <span className="block text-xs font-semibold text-slate-800">{role.label}</span>
          <span className="block text-[10px] text-slate-600 truncate">{role.email}</span>
        </button>
      ))}
    </div>
  </div>
);
