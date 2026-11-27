import { receivedStatus } from './i18n/demo-text';
import { useLocale } from './i18n/LocaleProvider';
import type { Overview } from './overview-data';
import {
  DemandTrend, FollowUpQueue, InboundEtaExceptions, InventoryDistribution,
  OpenPoValue, OpenPurchaseOrders, PurchaseOrderStatus,
} from './overview/panels';
import { KpiCard } from './ui';

const metrics = [
  ['suppliers', 'suppliers'],
  ['open_orders', 'openOrders'],
  ['inventory_units', 'inventoryUnits'],
  ['in_transit', 'inTransit'],
  ['delayed_shipments', 'etaExceptions'],
  ['risks', 'followUps'],
] as const;

function OperationalKpiStrip({values}: {values: Overview['metrics']}) {
  const {t, number} = useLocale();
  return <section className="metrics" aria-label={t('keyMetrics')}>
    {metrics.map(([key, label]) => <KpiCard key={key} label={t(label)} value={number(values[key])}
      tone={(key === 'risks' || key === 'delayed_shipments') && values[key] > 0 ? 'warning' : 'default'} />)}
  </section>;
}

export function OverviewDashboard({data}: {data: Overview}) {
  const {t} = useLocale();
  const openOrders = data.purchases.filter(order => order.status !== receivedStatus);

  return <div className="overview">
    <div className="overview-heading">
      <p className="overview-brand">Linvanta</p>
      <h1>{t('overviewTitle')}</h1>
      <p>{t('overviewIntro')}</p>
    </div>
    <OperationalKpiStrip values={data.metrics} />
    <DemandTrend history={data.demand_history ?? []} inventory={data.inventory} />
    <div className="overview-grid">
      <InventoryDistribution inventory={data.inventory} />
      <div className="overview-stack">
        <PurchaseOrderStatus orders={data.purchases} />
        <OpenPoValue orders={openOrders} />
      </div>
    </div>
    <FollowUpQueue risks={data.risks} />
    <InboundEtaExceptions orders={openOrders} />
    <OpenPurchaseOrders orders={openOrders} />
  </div>;
}
