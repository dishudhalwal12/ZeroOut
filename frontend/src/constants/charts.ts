// Shared chart palette for risk/expiry breakdowns (single source of truth
// for DashboardPage and ReportsPage).
export const RISK_COLORS: Record<string, string> = {
  Critical: '#dc2626',
  High: '#0f766e',
  Medium: '#b45309',
  Low: '#18181b',
};

export const EXPIRY_COLORS: Record<string, string> = {
  Expired: '#dc2626',
  Critical: '#b45309',
  'Approaching Expiry': '#0f766e',
  Safe: '#18181b',
};
