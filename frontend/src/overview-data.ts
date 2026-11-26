import type {Lineage} from './Provenance';

type Supplier = {id: number; name: string; location: string; lead_days: number; prices: Record<string, number>; received_count: number; on_time_count: number; overdue_open: number};
type Stock = {sku: string; product: string; category: string; warehouse: string; available: number; safety_stock: number; reorder_level: number; warning: string};
type Order = {id: number; supplier: string; sku: string; quantity: number; unit_price: number; due: string; eta: string | null; status: string; eta_exceptions: string[]};
type DemandPoint = {sku: string; date: string; units: number};
export type Overview = {lineage: Lineage; date: string; suppliers: Supplier[]; inventory: Stock[]; purchases: Order[]; risks: string[]; demand_history: DemandPoint[]; metrics: Record<string, number>};
