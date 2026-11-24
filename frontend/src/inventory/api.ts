import type {Lineage, QualityCheck} from '../Provenance';

export type Source = 'demo' | 'erpnext';
type Decimal = string | null;

type Snapshot = {
  source: Source;
  company: string | null;
  snapshot_id: string | number | null;
  synchronized_at: string | null;
  stale?: boolean;
  currency?: string | null;
  as_of_date?: string;
};

type InventoryKey = {sku: string; warehouse_id: string};

export type Balance = InventoryKey & {
  stock_uom: string | null;
  product?: string;
  category?: string;
  available_qty?: string;
  actual_qty: Decimal;
  projected_qty: Decimal;
  reserved_stock: Decimal;
  reserved_qty?: Decimal;
  unreserved_on_hand_qty: Decimal;
  valuation_rate?: Decimal;
  stock_value?: Decimal;
  item?: {product: string; category: string; safety_stock: Decimal};
};

export type Policy = InventoryKey & {
  stock_uom: string | null;
  item?: {stock_uom: string};
  warehouse_group_id?: string | null;
  safety_stock: Decimal;
  safety_stock_scope: 'item' | 'warehouse';
  reorder_point: Decimal;
  reorder_qty: Decimal;
  material_request_type?: string | null;
};

type Page<Row> = Snapshot & {lineage: Lineage; data_quality?: QualityCheck[]; items: Row[]; total: number; offset: number; limit: number};
export type SyncStatus = Snapshot & {
  state: 'not_configured' | 'never_synced' | 'running' | 'success' | 'failed';
};

export class InventoryError extends Error {
  constructor(readonly code: string, readonly source?: Source) {
    super(code);
  }
}

async function get<T>(path: string, signal: AbortSignal): Promise<T> {
  const response = await fetch(path, {signal, cache: 'no-store'});
  const body = await response.json().catch(() => null);
  if (!response.ok || !body) {
    const {code, source} = body?.detail ?? {};
    throw new InventoryError(code ?? 'request_failed',
      source === 'demo' || source === 'erpnext' ? source : undefined);
  }
  return body;
}

export function sameSnapshot(first: Snapshot, second: Snapshot) {
  return first.source === second.source && first.company === second.company &&
    first.snapshot_id === second.snapshot_id && first.synchronized_at === second.synchronized_at;
}

async function list<Row>(endpoint: string, signal: AbortSignal, pin: Snapshot, first?: Page<Row>) {
  const page = (offset: number) => get<Page<Row>>(
    `/api/erpnext/inventory/${endpoint}?limit=500&offset=${offset}&snapshot_id=${pin.snapshot_id}&company=${encodeURIComponent(pin.company ?? '')}`, signal);
  const initial = first ?? await page(0);
  const items = [...initial.items];
  while (items.length < initial.total) {
    const next = await page(items.length);
    if (!sameSnapshot(initial, next) || !next.items.length || next.total !== initial.total) {
      throw new InventoryError('snapshot_changed', initial.source);
    }
    items.push(...next.items);
    initial.stale ||= next.stale;
  }
  return {...initial, items};
}

export async function loadInventory(signal: AbortSignal) {
  const first = await get<Page<Balance>>('/api/erpnext/inventory/balances?limit=500&offset=0', signal);
  const [balances, policies] = await Promise.all([
    list<Balance>('balances', signal, first, first), list<Policy>('reorder-policies', signal, first),
  ]);
  if (!sameSnapshot(balances, policies)) throw new InventoryError('snapshot_changed', policies.source);
  return {balances, policies};
}

export function loadSyncStatus(signal: AbortSignal) {
  return get<SyncStatus>('/api/integrations/erpnext/inventory/status', signal);
}
