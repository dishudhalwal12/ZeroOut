/** Shared types and DOS helpers for the Predictions page.
 *
 * Split from PredictionsPage.tsx to keep the page component focused on
 * fetching/filtering/rendering; these pure helpers (top ML drivers, DOS
 * urgency bar) are unit-tested through the page's rendering paths.
 */

export interface Prediction {
  id: number;
  facility_id: number;
  facility_name: string;
  medicine_id: number;
  medicine_name: string;
  medicine_code: string;
  available_stock: number;
  safety_stock: number;
  predicted_daily_demand: number;
  demand_low?: number | null;
  demand_high?: number | null;
  days_of_stock: number | null;
  dos_low?: number | null;
  dos_high?: number | null;
  predicted_stockout_date: string | null;
  stockout_date_earliest?: string | null;
  stockout_date_latest?: string | null;
  risk_level: string;
  model_name: string;
  mae: number | null;
  rmse: number | null;
  reorder_point: number;
  confidence_note: string;
  contributing_factors: string;
  model_feature_importances?: Record<string, number>;
}

export interface CompareData {
  prediction_id: number;
  selected_model: string;
  history_days: number;
  confidence_note: string;
  models: { model: string; mae: number | null; rmse: number | null }[];
  demand_low?: number | null;
  demand_high?: number | null;
  model_feature_importances?: Record<string, number>;
}

export function topDrivers(importances: Record<string, number> | undefined, limit = 3): [string, number][] {
  if (!importances) return [];
  return Object.entries(importances)
    .sort((a, b) => b[1] - a[1])
    .slice(0, limit);
}

/** Plain-English labels for raw ML feature names (backend FEATURE_NAMES). */
const FEATURE_LABELS: Record<string, string> = {
  lag_1: "Yesterday's demand",
  lag_2: 'Demand 2 days ago',
  lag_3: 'Demand 3 days ago',
  lag_7: "Last week's demand",
  lag_14: '2-week lag',
  lag_21: '3-week lag',
  roll7_mean: '7d rolling avg',
  rolling_7d_mean: '7d rolling avg',
  roll14_mean: '14d rolling avg',
  roll28_mean: '28d rolling avg',
  roll7_std: '7d volatility',
  roll14_std: '14d volatility',
  momentum_7: '7d trend momentum',
  momentum_28: '28d trend momentum',
  dow_sin: 'Day-of-week cycle',
  dow_cos: 'Day-of-week cycle',
  doy_sin: 'Seasonal cycle',
  doy_cos: 'Seasonal cycle',
  outbreak_accel: 'Surge acceleration',
  trend_index: 'Long-term trend',
};

/** Map a raw feature name to its plain-English label (humanized fallback). */
export function featureLabel(name: string): string {
  const mapped = FEATURE_LABELS[name];
  if (mapped) return mapped;
  const humanized = name.replace(/_/g, ' ').trim();
  return humanized.charAt(0).toUpperCase() + humanized.slice(1);
}

/**
 * Top drivers with plain-English labels: same-label features (e.g. dow_sin +
 * dow_cos) are merged, and sub-1% noise is hidden.
 */
export function friendlyTopDrivers(
  importances: Record<string, number> | undefined,
  limit = 3,
): [string, number][] {
  if (!importances) return [];
  const byLabel = new Map<string, number>();
  for (const [name, value] of Object.entries(importances)) {
    const label = featureLabel(name);
    byLabel.set(label, (byLabel.get(label) ?? 0) + value);
  }
  return [...byLabel.entries()]
    .filter(([, value]) => Math.round(value * 100) > 0)
    .sort((a, b) => b[1] - a[1])
    .slice(0, limit);
}

/** Clean metric formatting: 0 -> "0.000", null -> "N/A". */
export function formatMetric(value: number | null | undefined): string {
  return value == null ? 'N/A' : value.toFixed(3);
}


export function dosUrgencyPct(days: number | null): number {
  if (days == null) return 0;
  return Math.max(4, Math.min(100, Math.round((1 - days / 30) * 100)));
}
