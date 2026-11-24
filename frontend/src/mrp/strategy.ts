import type {Material, Result} from './types';

export type Policy = {
  sku: string; warehouse: string; uom: string; available: boolean; reason: string | null;
  effective_lead_days: number | null;
  values: {safety_stock: string | null; reorder_point: string | null; target_stock: string | null;
    suggested_qty: string | null; lead_days: string | null; lead_samples: number;
    service_level: string; method: string; demand_samples: number; lead_basis: string; notes: string[]} | null;
};
export type Comparison = {
  sku: string; week: string; uom: string; baseline: Material; integrated: Material;
  additional_planned_receipt: string; policy_available: boolean; policy_reason: string | null; risk_status: string;
};
export type Strategy = {
  baseline: Result; integrated: Result; calculation_id: string; comparison: Comparison[]; policies: Policy[];
  policy_source: {as_of: string; dataset: string; dataset_hash: string};
  policy_parameters: {service_level: string; lookback_weeks: number};
  policy_assumptions: string[];
  integration_summary: {
    gross_by_uom: Record<string,string>; baseline_procurement_by_uom: Record<string,string>;
    integrated_procurement_by_uom: Record<string,string>; incremental_procurement_by_uom: Record<string,string>;
    safety_stock_related_components: number; late_release_components: number; unavailable_policy_components: number;
    earliest_net_requirement: string | null; earliest_firm_supply_shortage: string | null;
  };
};
export function filterComparisons(rows: Comparison[], component: string, week: string, shortages: boolean) {
  return rows.filter(r => (!component || r.sku===component) && (!week || r.week===week) &&
    (!shortages || Number(r.integrated.net_requirements)>0 || Number(r.baseline.net_requirements)>0));
}
