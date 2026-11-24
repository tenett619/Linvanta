import type {Lineage, QualityCheck} from '../Provenance';

export type Amount = string | null;
export type Filters = {company: string; snapshot_id: string; supplier: string; item: string; warehouse: string; date_from: string; date_to: string};
export const defaults: Filters = {company: '', snapshot_id: '', supplier: '', item: '', warehouse: '', date_from: '', date_to: ''};
type Option = {value: string; label: string};
export type Options = {companies: string[]; snapshots: {id: number; company: string}[]; snapshot_id: number; suppliers: Option[]; items: Option[]; warehouses: Option[]};
export type Definition = {definition: string; formula: string; known_limitations: string; category: string};
export type Procurement = {
  total_purchase_spend: Amount; purchase_order_count: number; average_purchase_order_value: Amount;
  outstanding_purchase_order_value: Amount; purchase_price_variance: {value: Amount; eligible_lines: number; excluded_lines: number};
  purchase_order_fulfillment_rate: Amount; purchase_receipt_count: number; purchase_receipt_value: Amount;
};
type Delivery = {
  first_delivery_on_time_rate: Amount; first_deliveries_with_due_date: number; completed_lines_with_due_date: number;
  on_time_completed_lines: number; completion_lead_samples: number; matured_lines: number; completed_orders: number;
  orders: {purchase_order: string; first_delivery_date: string | null; completion_date: string | null}[];
};
export type Supplier = {supplier: string; supplier_name: string | null; order_count: number; supplier_purchase_spend: Amount;
  supplier_on_time_delivery_rate: Amount; average_supplier_lead_time: Amount; supplier_reliability_score: Amount;
  supplier_delivery_performance: Delivery};
type Quantity = {stock_uom: string; actual_stock_quantity: Amount; projected_stock_quantity: Amount};
type Warehouse = {warehouse: string; stock_value: Amount; positions: number; value_share: Amount; stock_distribution: Quantity[]};
type Availability = {status: 'available' | 'unavailable'; reason?: string | null; value: Amount};
export type PurchaseLine = {id: string; po: string; supplier: string; date: string; item: string; uom: string;
  ordered: Amount; received: Amount; outstanding: Amount; rate: Amount; rate_uom: string; value: Amount; status: string | null};
export type ReceiptLine = {id: string; receipt: string; date: string; po: string | null; supplier: string; item: string; uom: string;
  qty: Amount; value: Amount; variance: Amount; po_rate: Amount; receipt_rate: Amount};
export type Bin = {name: string; item_code: string; description: string | null; item_group: string | null; warehouse: string;
  actual_qty: Amount; reserved_stock: Amount; projected_qty: Amount; valuation_rate: Amount; stock_value: Amount; stock_uom: string};
export type Voucher = {voucher_type: string; voucher_no: string; debit: Amount; credit: Amount; difference: Amount; balanced: boolean | null};
export type GlLine = {name: string; voucher_type: string; voucher_no: string; posting_date: string; account: string; debit: Amount; credit: Amount};
export type Data = {
  snapshot: {snapshot_id: number; company: string; currency: string; extracted_at: string; is_latest: boolean};
  lineage: Lineage;
  data_quality: Record<string, QualityCheck[]>;
  fulfillment_as_of: string;
  categories: {
    procurement: Procurement; supplier: Supplier[];
    fulfillment: {outstanding_purchase_orders: number; overdue_purchase_orders: number; partially_received_orders: number;
      fully_received_orders: number; unclassified_orders: number; receipt_completion_rate: Amount};
    inventory: {status: string; reason: string | null; position_count: number | null; total_inventory_value: Amount;
      quantities_by_stock_uom: Quantity[]; inventory_distribution_by_warehouse: Warehouse[];
      stock_value_by_item: {item: string; stock_value: Amount}[]; inventory_turnover: Availability; days_of_inventory: Availability};
    warehouse: {zero_stock_positions: number | null; warehouse_concentration: Amount; stock_movement_summary: {
      status: string; reason?: string; ledger_rows?: number; by_movement_type?: {voucher_type: string; stock_entry_type: string | null;
        voucher_count: number; ledger_rows: number; stock_value_change: Amount; quantities: {stock_uom: string; inbound: Amount; outbound: Amount}[]}[]
    }};
    financial: {inventory_valuation: Amount; stock_in_hand: Availability; stock_received_but_not_billed: Availability;
      inventory_to_stock_in_hand_difference: Amount; voucher_level_accounting_balance: Voucher[];
      gl_debit_credit_reconciliation: {ledger_rows: number; debit: Amount; credit: Amount; difference: Amount; voucher_count: number;
        unbalanced_vouchers: number; unknown_balance_vouchers: number}};
  };
  dashboard: {purchase_orders: PurchaseLine[]; receipt_lines: ReceiptLine[]; inventory: Bin[]; gl: GlLine[];
    spend_by_item: {item: string; value: Amount}[]; status_counts: Record<string, number>; supplier_metrics: Record<string, Procurement>;
    supplier_names: Record<string, string>; overall_delivery: Supplier[]};
};

const base = '/api/erpnext/kpis';
function query(filters: Partial<Filters>) {
  return new URLSearchParams(Object.entries(filters).filter(([, value]) => value)).toString();
}
const record = (value: unknown): value is Record<string, unknown> => !!value && typeof value === 'object' && !Array.isArray(value);
const hasArrays = (value: unknown, keys: string[]) => record(value) && keys.every(key => Array.isArray(value[key]));
const hasRecords = (value: unknown, keys: string[]) => record(value) && keys.every(key => record(value[key]));

async function get<T>(url: string, signal: AbortSignal, valid: (value: unknown) => boolean): Promise<T> {
  const response = await fetch(url, {signal});
  if (!response.ok) {
    if (response.status === 404) throw new Error('The selected analytics snapshot was not found. Select Latest successful or clear the filters.');
    if (response.status === 503) throw new Error('The analytics snapshot is unavailable. Check that an ERPNext analytics snapshot has been published, then retry.');
    throw new Error(`Analytics request failed (HTTP ${response.status}).`);
  }
  const body: unknown = await response.json();
  if (!valid(body)) throw new Error('The analytics API returned an unexpected response. Check that Linvanta is running the current backend.');
  return body as T;
}

export const fetchOptions = (filters: Partial<Filters>, signal: AbortSignal) => get<Options>(
  `${base}/filter-options?${query(filters)}`, signal,
  value => hasArrays(value, ['companies', 'snapshots', 'suppliers', 'items', 'warehouses']) && record(value) && Number.isSafeInteger(value.snapshot_id),
);
export const fetchDefinitions = (signal: AbortSignal) => get<{definitions: Record<string, Definition>}>(
  `${base}/definitions`, signal, value => record(value) && record(value.definitions) &&
    Object.values(value.definitions).every(item => record(item) && typeof item.formula === 'string' && typeof item.definition === 'string'),
);
export const fetchData = (filters: Filters, signal: AbortSignal) => get<Data>(
  `${base}?dashboard=true&${query(filters)}`, signal, value => {
    if (!record(value) || !record(value.snapshot) || !record(value.categories) || !record(value.dashboard) || !record(value.lineage) || !record(value.data_quality)) return false;
    const {snapshot, categories: c, dashboard: d} = value;
    return Number.isSafeInteger(snapshot.snapshot_id) && typeof snapshot.company === 'string' &&
      typeof snapshot.currency === 'string' && /^[A-Z]{3}$/.test(snapshot.currency) &&
      typeof snapshot.extracted_at === 'string' && Number.isFinite(Date.parse(snapshot.extracted_at)) &&
      hasRecords(c, ['procurement', 'inventory', 'warehouse', 'financial', 'fulfillment']) &&
      hasArrays(c, ['supplier']) && hasArrays(c.inventory, ['quantities_by_stock_uom', 'inventory_distribution_by_warehouse', 'stock_value_by_item']) &&
      hasRecords(c.warehouse, ['stock_movement_summary']) && hasRecords(c.financial, ['gl_debit_credit_reconciliation', 'stock_in_hand', 'stock_received_but_not_billed']) &&
      hasArrays(c.financial, ['voucher_level_accounting_balance']) &&
      hasArrays(d, ['purchase_orders', 'receipt_lines', 'inventory', 'gl', 'spend_by_item', 'overall_delivery']) &&
      hasRecords(d, ['supplier_metrics', 'supplier_names', 'status_counts']);
  },
);
