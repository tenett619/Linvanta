import type {Lineage, QualityCheck} from '../Provenance';

export type Filters = {
  date_from?: string;
  date_to?: string;
  customer_state?: string;
  seller_state?: string;
  order_status?: string;
  seller_id?: string;
};

export type SellerOption = { seller_id: string; state: string };
export type Options = {
  lineage: Lineage;
  date_range: { start: string | null; end: string | null };
  customer_states: string[];
  seller_states: string[];
  order_statuses: string[];
  sellers: SellerOption[];
};

export type Delivery = {
  total_orders: number;
  delivered_orders: number;
  eligible_orders: number;
  on_time_orders: number;
  excluded_delivery_timestamp: number;
  excluded_purchase_timestamp: number;
  excluded_delivery_chronology: number;
  on_time_rate: number | null;
  avg_delivery_days: number | null;
  avg_delay_days: number | null;
};

export type Freight = {
  item_rows: number;
  freight_brl: string | null;
  product_value_brl: string | null;
  ratio_eligible_item_rows: number;
  freight_to_product_value_ratio: number | null;
};

type GeographyRow = Delivery & { state: string };
export type Results = {
  overview: { lineage: Lineage; data_quality: QualityCheck[];
    order_months: {month: string; orders: number}[]; missing_months: string[];
    order_statuses: {status: string | null; orders: number}[];
    product_categories: {category: string | null; item_rows: number; associated_orders: number}[];
    delivery: Delivery; freight: Freight; reviews: {review_score: number | null; review_rows: number}[] };
  'delivery-performance': { lineage: Lineage; summary: Delivery; months: (Delivery & {month: string})[] };
  freight: { lineage: Lineage; summary: Freight; months: (Freight & {month: string})[] };
  sellers: { lineage: Lineage; total: number; limit: number; offset: number; items: (Delivery & {seller_id: string; seller_state: string})[] };
  geography: { lineage: Lineage; customer_states: GeographyRow[]; seller_states: GeographyRow[] };
};

export async function fetchOlist<T>(endpoint: string, query: Filters & {
  seller_prefix?: string; offset?: number; limit?: number;
}, signal: AbortSignal): Promise<T> {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value !== undefined && value !== '') search.set(key, String(value));
  }
  const response = await fetch('/api/olist/' + endpoint + '?' + search, {signal});
  const body = await response.json().catch(() => null);
  if (!response.ok) {
    throw new Error(typeof body?.detail === 'string' ? body.detail : 'Could not load Olist analytics. Check the selected filters and try again.');
  }
  return body as T;
}
