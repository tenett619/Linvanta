import { useState } from 'react';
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
      <DistributionDonut label="各仓可用库存件数" unit="件" items={Array.from(warehouses, ([label, value]) => ({label, value}))
        .sort((left, right) => right.value - left.value || left.label.localeCompare(right.label))} />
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

export function InboundEtaExceptions({orders}: {orders: Orders}) {
  const rows = orders.filter(order => order.eta_exceptions?.length).map(order =>
    ['#' + order.id, order.supplier, order.sku, order.due, order.eta ?? '—', order.eta_exceptions.join(' · ')]);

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
          rows={[...orders].sort((left, right) => left.due.localeCompare(right.due) || left.id - right.id)
            .map(order => ['#' + order.id, order.supplier, order.sku, order.quantity, order.due, order.status])} />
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
    {items.length > 0 && <p className="muted">未完成采购金额合计 · <strong>{usd.format(
      Array.from(values.values()).reduce((sum, cents) => sum + cents, 0) / 100)}</strong></p>}
    {items.length
      ? <ValueBars label="各供应商未完成采购单金额" items={items} formatValue={value => usd.format(value)} />
      : <Alert tone="neutral">当前没有未完成采购单金额。</Alert>}
  </section>;
}

export function DemandTrend({history, inventory}: {history: Overview['demand_history']; inventory: Overview['inventory']}) {
  const [last30, setLast30] = useState(false);
  const [selection, setSelection] = useState<string[]>();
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
  const ordered = [...skus].sort();
  const selected = ordered.filter(sku => (selection ?? ordered.slice(0, 3)).includes(sku));
  const end = points.at(-1)?.date;
  const cutoff = end && new Date(Date.parse(end + 'T00:00:00Z') - 29 * 86_400_000).toISOString().slice(0, 10);
  const visible = last30 && cutoff ? points.filter(point => point.date >= cutoff) : points;
  const names = new Map(inventory.map(row => [row.sku, row.product]));

  return <section className="panel">
    <h2>模拟历史需求</h2>
    <p className="muted">合成每日零部件需求 · 件／日 · 按 SKU 独立显示</p>
    {visible.length
      ? <>
        <p className="muted">{visible[0].date} 至 {end} · {visible.length} 个记录日</p>
        <div className="demo-demand-controls">
          <label>日期范围 <select value={last30 ? '30' : 'all'} onChange={event => setLast30(event.target.value === '30')}>
            <option value="all">全部历史</option><option value="30">最近 30 日</option>
          </select></label>
          <fieldset><legend>显示 SKU</legend>
            {ordered.map(sku => <label key={sku}>
              <input type="checkbox" checked={selected.includes(sku)} onChange={event => setSelection(
                event.target.checked ? [...selected, sku] : selected.filter(item => item !== sku))} />
              {names.has(sku) ? sku + ' · ' + names.get(sku) : sku}
            </label>)}
          </fieldset>
        </div>
        {selected.length ? <TrendLines label="各 SKU 模拟历史需求" data={visible}
          series={selected.map(sku => ({sku, index: ordered.indexOf(sku), name: names.get(sku) ?? sku}))} />
          : <Alert tone="neutral">请选择要显示的 SKU。</Alert>}
      </>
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
      ? <DistributionDonut label="采购订单状态分布" unit="单" items={[
        {label: '已收货', color: 'var(--chart-teal)'},
        {label: '待收货', color: 'var(--accent)'},
        {label: '逾期', color: '#b45309'},
      ].filter(item => counts.has(item.label)).map(item => ({...item, value: counts.get(item.label)!}))} />
      : <Alert tone="neutral">当前没有采购订单。</Alert>}
  </section>;
}
