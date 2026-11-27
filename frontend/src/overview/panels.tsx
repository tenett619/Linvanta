import { useLocale } from '../i18n/LocaleProvider';
import { demoLabel, demoRisk } from '../i18n/demo-text';
import { useMemo, useState } from 'react';
import { demandHistory, type Cadence } from './demand-history';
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
  const [cadence, setCadence] = useState<Cadence>('weekly');
  const [selection, setSelection] = useState<string[]>();
  const {points, rangeStart, rangeEnd, days, skus} = useMemo(
    () => demandHistory(history, last30, cadence), [history, last30, cadence],
  );
  const selected = skus.filter(sku => (selection ?? skus.slice(0, 3)).includes(sku));
  const unit = t(cadence === 'weekly' ? 'unitsPerWeek' : 'unitsPerDay');
  const names = new Map(inventory.map(row => [row.sku, row.product]));

  return <section className="panel">
    <h2>{t('historicalDemand')}</h2>
    <p className="muted">{t('historicalDemandIntro')}</p>
    {rangeStart && rangeEnd
      ? <>
        <p className="muted">{t('coverageDays', {range: dateRange(rangeStart, rangeEnd), count: number(days)})}</p>
        <div className="demo-demand-controls">
          <div className="demo-demand-options">
            <label>{t('aggregation')} <select value={cadence} onChange={event =>
              setCadence(event.target.value === 'daily' ? 'daily' : 'weekly')}>
              <option value="weekly">{t('weekly')}</option><option value="daily">{t('daily')}</option>
            </select></label>
            <label>{t('dateRange')} <select value={last30 ? '30' : 'all'} onChange={event => setLast30(event.target.value === '30')}>
              <option value="all">{t('allHistory')}</option><option value="30">{t('last30')}</option>
            </select></label>
          </div>
          <fieldset><legend>{t('showSkus')}</legend>
            {skus.map(sku => <label key={sku}>
              <input type="checkbox" checked={selected.includes(sku)} onChange={event => setSelection(
                event.target.checked ? [...selected, sku] : selected.filter(item => item !== sku))} />
              {names.has(sku) ? sku + ' · ' + demoLabel(t, names.get(sku) ?? sku) : sku}
            </label>)}
          </fieldset>
        </div>
        {selected.length ? <>
          <p className="chart-unit muted">{unit}{cadence === 'weekly' && <> · {t('weeklyDemandScope')}</>}</p>
          <TrendLines label={t('demandChart')} data={points} cadence={cadence} unit={unit}
            series={selected.map(sku => ({sku, index: skus.indexOf(sku), name: demoLabel(t, names.get(sku) ?? sku)}))} />
        </> : <Alert tone="neutral">{t('selectSku')}</Alert>}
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
