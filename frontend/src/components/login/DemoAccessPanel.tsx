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
  <div className="mt-6 pt-5 border-t border-white/10">
    <p className="text-xs font-semibold text-[#B4B4BE] uppercase tracking-wider mb-2.5">
      Demo Role Sign-In (Simulated Network)
    </p>
    <p className="text-[11px] text-[#B4B4BE] mb-2.5">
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
          className={
            role.key === 'facility_manager'
              ? 'text-left px-2.5 py-2 rounded-xl border border-transparent bg-[#C8E2B1] hover:bg-[#D6EBC2] transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#C7B8EA] focus-visible:ring-offset-2 ring-offset-[#0B0B0D]'
              : 'text-left px-2.5 py-2 rounded-xl border border-white/10 bg-[#242429] hover:border-[#C7B8EA] hover:bg-[#2A2438] transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#C7B8EA] focus-visible:ring-offset-2 ring-offset-[#0B0B0D]'
          }
        >
          <span className={`block text-xs font-semibold ${role.key === 'facility_manager' ? 'text-[#0D0D10]' : 'text-[#F8F8FA]'}`}>{role.label}</span>
          <span className={`block text-[10px] truncate ${role.key === 'facility_manager' ? 'text-[#2E3B1C]' : 'text-[#B4B4BE]'}`}>{role.email}</span>
        </button>
      ))}
    </div>
  </div>
);
