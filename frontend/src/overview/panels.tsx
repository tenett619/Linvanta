import type { Overview } from '../overview-data';
import { Alert, Table } from '../ui';
import { DistributionDonut, TrendLines, ValueBars } from './charts';

type Orders = Overview['purchases'];
const usd = new Intl.NumberFormat('en-US', {style: 'currency', currency: 'USD'});

export function InventoryDistribution({inventory}: {inventory: Overview['inventory']}) {
  const warehouses = new Map<string, number>();
  for (const row of inventory) {
    warehouses.set(row.warehouse, (warehouses.get(row.warehouse) ?? 0) + row.available);
  }

  return <section className="panel">
    <h2>库存分布</h2>
    <p className="muted">按仓库比较可用件数，按 SKU 核对库存阈值。</p>
    {inventory.length ? <>
      <DistributionDonut label="各仓可用库存件数" unit="件" items={Array.from(warehouses, ([label, value]) => ({label, value}))} />
      <Table headers={['仓库', 'SKU', '可用量', '安全库存', '补货点', '状态']}
        rows={inventory.map(row => [row.warehouse, row.sku, row.available, row.safety_stock, row.reorder_level, row.warning])} />
    </> : <Alert tone="neutral">当前没有库存记录。</Alert>}
  </section>;
}

export function FollowUpQueue({risks}: {risks: Overview['risks']}) {
  return <section className="panel">
    <h2>待跟进事项</h2>
    {risks.length
      ? <ul className="risk-list">{risks.map((risk, index) => <li key={index}><Alert tone="warning">{risk}</Alert></li>)}</ul>
      : <Alert tone="neutral">当前没有待跟进事项。</Alert>}
  </section>;
}

export function InboundEtaExceptions({orders, date}: {orders: Orders; date: string}) {
  const rows = orders.flatMap(order => {
    const {eta} = order;
    if (!eta || (eta <= order.due && eta >= date)) return [];
    const reasons = [];
    if (eta > order.due) reasons.push('晚于承诺交期');
    if (eta < date) reasons.push('预计到达日已过');
    return [['#' + order.id, order.supplier, order.sku, order.due, eta, reasons.join(' · ')]];
  });

  return <section className="panel">
    <h2>在途到货异常</h2>
    <p className="muted">仅包含有预计到达日期的未完成采购单，按模拟快照日期判断。</p>
    {rows.length
      ? <Table headers={['采购单', '供应商', 'SKU', '承诺交期', '预计到达', '异常原因']} rows={rows} />
      : <Alert tone="neutral">当前没有在途到货异常。</Alert>}
  </section>;
}

export function OpenPurchaseOrders({orders}: {orders: Orders}) {
  return <section className="panel">
    <h2>未完成采购单</h2>
    {orders.length
      ? <Table headers={['采购单', '供应商', 'SKU', '数量', '承诺交期', '状态']}
          rows={orders.map(order => ['#' + order.id, order.supplier, order.sku, order.quantity, order.due, order.status])} />
      : <Alert tone="neutral">当前没有未完成采购单。</Alert>}
  </section>;
}

export function OpenPoValue({orders}: {orders: Orders}) {
  const values = new Map<string, number>();
  for (const order of orders) {
    const cents = order.quantity * Math.round(order.unit_price * 100);
    values.set(order.supplier, (values.get(order.supplier) ?? 0) + cents);
  }
  const items = Array.from(values, ([label, cents]) => ({label, value: cents / 100}))
    .sort((left, right) => right.value - left.value || left.label.localeCompare(right.label));

  return <section className="panel">
    <h2>各供应商未完成采购单金额</h2>
    <p className="muted">订购数量 × 采购单价，以 USD 表示，未含运费和税费。</p>
    {items.length
      ? <ValueBars label="各供应商未完成采购单金额" items={items} formatValue={value => usd.format(value)} />
      : <Alert tone="neutral">当前没有未完成采购单金额。</Alert>}
  </section>;
}

export function DemandTrend({history}: {history: Overview['demand_history']}) {
  const byDate = new Map<string, Record<string, number>>();
  const skus = new Set<string>();
  for (const {date, sku, units} of history) {
    skus.add(sku);
    const values = byDate.get(date) ?? Object.create(null) as Record<string, number>;
    values[sku] = units;
    byDate.set(date, values);
  }
  const points = Array.from(byDate, ([date, values]) => ({date, values}))
    .sort((left, right) => left.date.localeCompare(right.date));

  return <section className="panel">
    <h2>模拟历史需求</h2>
    <p className="muted">模拟快照前 30 日的每日需求 · 按 SKU 展示件数</p>
    {points.length
      ? <TrendLines label="各 SKU 模拟历史需求" data={points} series={[...skus].sort()} />
      : <Alert tone="neutral">当前没有模拟历史需求记录。</Alert>}
  </section>;
}

export function PurchaseOrderStatus({orders}: {orders: Orders}) {
  const counts = new Map<string, number>();
  for (const order of orders) {
    counts.set(order.status, (counts.get(order.status) ?? 0) + 1);
  }

  return <section className="panel">
    <h2>采购订单状态</h2>
    <p className="muted">模拟快照中的全部采购单 · 每张单计一次</p>
    {orders.length
      ? <DistributionDonut label="采购订单状态分布" unit="单" items={Array.from(counts, ([label, value]) => ({label, value}))} />
      : <Alert tone="neutral">当前没有采购订单。</Alert>}
  </section>;
}
