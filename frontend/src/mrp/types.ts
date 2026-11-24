type Production = {week: string; sku: string; forecast: string; confirmed_orders: string; delivered: string;
  consumed_forecast: string; outstanding_orders: string; past_due_orders: string; effective_demand: string;
  opening_available: string; scheduled_production: string; planned_production: string; projected_balance: string};
export type Material = {sku: string; week: string; warehouse: string; uom: string; opening_available: string;
  gross_requirements: string; scheduled_receipts: string; net_available: string; net_requirements: string;
  shortage: string; safety_stock: string; planned_order_receipts: string; projected_balance: string; firm_only_balance: string;
  planned_order_release_date: string | null; lead_time_shortage: boolean};
type Recommendation = Material & {supplier: string; lead_days: number; lead_samples: number;
  lead_basis: string; earliest_feasible_receipt: string};
type Peg = {sku: string; finished: string; week: string; qty: string; uom: string; source: string;
  production_qty?: string; factor?: string; work_order?: string; required_date?: string};
export type Result = {calculation_id: string; source: {classification: string; dataset: string; dataset_hash: string;
  forecast_hash: string | null; as_of: string}; parameters: {horizon_weeks: number; finished_products: string[]};
  summary: {planned_production: string; shortage_buckets: number; purchase_by_uom: Record<string,string>;
    earliest_shortage: string | null}; demand_and_production: Production[]; materials: Material[];
  recommendations: Recommendation[]; pegging: Peg[]; assumptions: string[]; warnings: string[];
  opening_inventory: {sku: string; uom: string; on_hand: string; allocated: string; safety_stock: string}[]};

