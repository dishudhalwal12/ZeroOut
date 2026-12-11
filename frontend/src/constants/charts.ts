// Shared chart palette for risk/expiry breakdowns (single source of truth
// for DashboardPage and ReportsPage), unified with the mobile ZeroOut
// Obsidian / Lavender / Sage language. Every fill below meets >= 3:1
// against the #1B1B1F card surface (asserted in src/test/contrast.test.ts).
export const CHART_LAVENDER = '#C7B8EA';
export const CHART_SAGE = '#C8E2B1';
export const CHART_CORAL = '#F04438';
// High risk: muted warm sand (luxury palette) — replaces harsh orange.
// Ink #0D0D10 on sand measures 13.34:1; sand on card measures 11.81:1.
export const CHART_SAND = '#E6D5A7';
export const CHART_AMBER = CHART_SAND;

export const RISK_COLORS: Record<string, string> = {
  Critical: CHART_CORAL,
  High: CHART_AMBER,
  Medium: CHART_LAVENDER,
  Low: CHART_SAGE,
};

export const CHART_ACCENT_LAVENDER = CHART_LAVENDER;
export const CHART_FALLBACK_COLOR = '#9A9AA6';

export const EXPIRY_COLORS: Record<string, string> = {
  Expired: CHART_CORAL,
  Critical: CHART_AMBER,
  'Approaching Expiry': CHART_LAVENDER,
  Safe: CHART_SAGE,
};

/** Dark floating chart tooltip shared by every Recharts surface. */
export const CHART_TOOLTIP_STYLE = {
  backgroundColor: '#1B1B1F',
  border: '1px solid rgba(255,255,255,0.12)',
  borderRadius: '12px',
  boxShadow: '0 12px 32px -12px rgba(0,0,0,0.65)',
  color: '#F8F8FA',
};

export const CHART_TOOLTIP_ITEM_STYLE = { color: '#F8F8FA' };
export const CHART_TOOLTIP_LABEL_STYLE = { color: '#B4B4BE' };
export const CHART_GRID_STROKE = 'rgba(255,255,255,0.07)';
export const CHART_TICK_FILL = '#9A9AA6';
