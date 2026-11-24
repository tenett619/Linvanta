export type Amount = string | null;
export type Health = {
  sku: string; name: string; warehouse: string; uom: string; supplier: string | null;
  on_hand: string; allocated: string; available: string; confirmed_incoming: string;
  overdue_incoming: string; inventory_position: string;
  average_weekly_demand: Amount; demand_standard_deviation: Amount; uncertainty_standard_deviation: Amount;
  variability_basis: string; demand_samples: number; lead_days: Amount; lead_weeks: Amount;
  lead_standard_deviation_weeks: Amount; lead_samples: number; lead_basis: string;
  service_level: string; z: string; method: string; coverage_weeks: Amount; cv: Amount;
  abc: string | null; xyz: string | null; annual_consumption_value: Amount; cost_basis: string;
  unit_cost: Amount; inventory_value_proxy: Amount; intermittent: boolean; slow_moving: boolean;
  safety_stock: Amount; reorder_point: Amount; target_stock: Amount; suggested_qty: Amount;
  status: string; notes: string[]; risks: string[]; excess_qty: Amount;
  first_shortage_date: string | null; expected_shortage_qty: Amount; shortage_value_proxy: Amount;
  demand_history: {week: string; qty: string}[];
  incoming_supply: {id: string; due: string; outstanding: string}[];
};
export type Filters = {status: string; abc: string; xyz: string; unit: string};
export function filterHealth(items: Health[], filters: Filters): Health[] {
  return items.filter(r => (!filters.status || r.status === filters.status) &&
    (!filters.abc || (r.abc ?? 'Unclassified') === filters.abc) &&
    (!filters.xyz || (r.xyz ?? 'Unclassified') === filters.xyz) &&
    (!filters.unit || r.uom === filters.unit));
}
