export interface DashboardSummary {
  total_facilities: number;
  total_medicines: number;
  total_inventory_units: number;
  critical_stockout_risks: number;
  approaching_expiry_batches: number;
  facilities_with_surplus: number;
  pending_redistribution_proposals: number;
  pending_procurement_recommendations: number;
  estimated_shortages_preventable: number;
  expiry_breakdown: Record<string, number>;
  predictions_warmup_status?: string;
}

export interface RecentAlert {
  id: number;
  severity: string;
  title: string;
  message: string;
  is_resolved: boolean;
}

export interface RecentAuditLog {
  id: number;
  action: string;
  entity_type: string;
  description: string;
  timestamp: string;
}

export interface RiskDistributionPoint {
  risk_level: string;
  count: number;
}

export interface ConsumptionTrendPoint {
  date: string;
  quantity_consumed: number;
}

export interface FacilityComparisonPoint {
  facility_code: string;
  total_units: number;
}

export interface ExpiryChartPoint {
  name: string;
  value: number;
}
