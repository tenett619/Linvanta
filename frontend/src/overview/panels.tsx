import { useLocale } from '../i18n/LocaleProvider';
import { demoLabel, demoRisk } from '../i18n/demo-text';
import { useState } from 'react';
import type { Overview } from '../overview-data';
import { Alert, Table } from '../ui';
import { DistributionDonut, TrendLines, ValueBars } from './charts';

type Orders = Overview['purchases'];


export function InventoryDistribution({inventory}: {inventory: Overview['inventory']}) {
  const {t, number} = useLocale();
  const warehouses = new Map<string, number>();
  for (const row of inventory) {
    warehouses.set(row.warehouse, (warehouses.get(row.warehouse) ?? 0) + row.available);
  }

  return <section className="panel">
    <h2>{t('inventory')}</h2>
    <p className="muted">{t('inventoryIntro')}</p>
    {inventory.length ? <>
      <DistributionDonut label={t('byWarehouse')} unit={t('units')} items={Array.from(warehouses, ([label, value]) => ({label: demoLabel(t, label), value}))
        .sort((left, right) => right.value - left.value || left.label.localeCompare(right.label))} />
      <Table headers={[t('warehouse'), t('sku'), t('available'), t('safetyStock'), t('reorderPoint'), t('status')]}
        rows={inventory.map(row => [demoLabel(t, row.warehouse), row.sku, number(row.available),
          number(row.safety_stock), number(row.reorder_level), demoLabel(t, row.warning, 'unknownStatus')])} />
    </> : <Alert tone="neutral">{t('noInventory')}</Alert>}
  </section>;
}

export function FollowUpQueue({risks}: {risks: Overview['risks']}) {
  const {t} = useLocale();
  return <section className="panel">
    <h2>{t('followUps')}</h2>
    {risks.length
      ? <ul className="risk-list">{risks.map((risk, index) => <li key={index}><Alert tone="warning">{demoRisk(t, risk)}</Alert></li>)}</ul>
      : <Alert tone="neutral">{t('noRisks')}</Alert>}
  </section>;
}

export function InboundEtaExceptions({orders}: {orders: Orders}) {
  const {t, date} = useLocale();
  const rows = orders.filter(order => order.eta_exceptions?.length).map(order =>
    ['#' + order.id, order.supplier, order.sku, date(order.due), order.eta ? date(order.eta) : '—',
      order.eta_exceptions.map(reason => demoLabel(t, reason, 'followUp')).join(' · ')]);

  return <section className="panel">
    <h2>{t('etaExceptions')}</h2>
    <p className="muted">{t('etaIntro')}</p>
    {rows.length
      ? <Table headers={[t('purchaseOrder'), t('supplier'), t('sku'), t('due'), t('eta'), t('exceptionReason')]} rows={rows} />
      : <Alert tone="neutral">{t('noEtaExceptions')}</Alert>}
  </section>;
}

export function OpenPurchaseOrders({orders}: {orders: Orders}) {
  const {t, date, number} = useLocale();
  return <section className="panel">
    <h2>{t('openOrders')}</h2>
    {orders.length
      ? <Table headers={[t('purchaseOrder'), t('supplier'), t('sku'), t('quantity'), t('due'), t('status')]}
          rows={[...orders].sort((left, right) => left.due.localeCompare(right.due) || left.id - right.id)
            .map(order => ['#' + order.id, order.supplier, order.sku, number(order.quantity), date(order.due), demoLabel(t, order.status, 'unknownStatus')])} />
      : <Alert tone="neutral">{t('noOpenOrders')}</Alert>}
  </section>;
}

export function OpenPoValue({orders}: {orders: Orders}) {
  const {t, money} = useLocale();
  const values = new Map<string, number>();
  for (const order of orders) {
    const cents = order.quantity * Math.round(order.unit_price * 100);
    values.set(order.supplier, (values.get(order.supplier) ?? 0) + cents);
  }
  const items = Array.from(values, ([label, cents]) => ({label, value: cents / 100}))
    .sort((left, right) => right.value - left.value || left.label.localeCompare(right.label));

  return <section className="panel">
    <h2>{t('valueBySupplier')}</h2>
    <p className="muted">{t('valueBasis')}</p>
    {items.length > 0 && <p className="muted">{t('valueTotal')} · <strong>{money(
      Array.from(values.values()).reduce((sum, cents) => sum + cents, 0) / 100)}</strong></p>}
    {items.length
      ? <ValueBars label={t('valueBySupplier')} items={items} formatValue={money} />
      : <Alert tone="neutral">{t('noOpenValue')}</Alert>}
  </section>;
}

export function DemandTrend({history, inventory}: {history: Overview['demand_history']; inventory: Overview['inventory']}) {
  const {t, dateRange, number} = useLocale();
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
    <h2>{t('historicalDemand')}</h2>
    <p className="muted">{t('historicalDemandIntro')}</p>
    {visible.length
      ? <>
        <p className="muted">{t('coverageDays', {range: dateRange(visible[0].date, visible[visible.length - 1].date), count: number(visible.length)})}</p>
        <div className="demo-demand-controls">
          <label>{t('dateRange')} <select value={last30 ? '30' : 'all'} onChange={event => setLast30(event.target.value === '30')}>
            <option value="all">{t('allHistory')}</option><option value="30">{t('last30')}</option>
          </select></label>
          <fieldset><legend>{t('showSkus')}</legend>
            {ordered.map(sku => <label key={sku}>
              <input type="checkbox" checked={selected.includes(sku)} onChange={event => setSelection(
                event.target.checked ? [...selected, sku] : selected.filter(item => item !== sku))} />
              {names.has(sku) ? sku + ' · ' + demoLabel(t, names.get(sku) ?? sku) : sku}
            </label>)}
          </fieldset>
        </div>
        {selected.length ? <TrendLines label={t('demandChart')} data={visible}
          series={selected.map(sku => ({sku, index: ordered.indexOf(sku), name: demoLabel(t, names.get(sku) ?? sku)}))} />
          : <Alert tone="neutral">{t('selectSku')}</Alert>}
      </>
      : <Alert tone="neutral">{t('noDemand')}</Alert>}
  </section>;
}

export function PurchaseOrderStatus({orders}: {orders: Orders}) {
  const {t} = useLocale();
  const counts = new Map<string, number>();
  for (const order of orders) {
    counts.set(order.status, (counts.get(order.status) ?? 0) + 1);
  }

  return <section className="panel">
    <h2>{t('orderStatus')}</h2>
    <p className="muted">{t('orderStatusIntro')}</p>
    {orders.length
      ? <DistributionDonut label={t('orderStatusChart')} unit={t('orders')} items={[
        {label: '已收货', color: 'var(--chart-teal)'},
        {label: '待收货', color: 'var(--accent)'},
        {label: '逾期', color: '#b45309'},
      ].filter(item => counts.has(item.label)).map(item => ({...item, label: demoLabel(t, item.label, 'unknownStatus'), value: counts.get(item.label)!}))} />
      : <Alert tone="neutral">{t('noOrders')}</Alert>}
  </section>;
}
