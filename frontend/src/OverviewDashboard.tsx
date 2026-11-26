import type { Overview } from './overview-data';
import {
  DemandTrend, FollowUpQueue, InboundEtaExceptions, InventoryDistribution,
  OpenPoValue, OpenPurchaseOrders, PurchaseOrderStatus,
} from './overview/panels';
import { KpiCard } from './ui';

const metrics = [
  ['suppliers', '供应商'],
  ['open_orders', '未完成采购单'],
  ['inventory_units', '库存总件数'],
  ['in_transit', '在途运输'],
  ['delayed_shipments', '在途到货异常'],
  ['risks', '待跟进事项'],
] as const;

function OperationalKpiStrip({values}: {values: Overview['metrics']}) {
  return <section className="metrics" aria-label="关键运营指标">
    {metrics.map(([key, label]) => <KpiCard key={key} label={label} value={values[key]}
      tone={(key === 'risks' || key === 'delayed_shipments') && values[key] > 0 ? 'warning' : 'default'} />)}
  </section>;
}

export function OverviewDashboard({data}: {data: Overview}) {
  const openOrders = data.purchases.filter(order => order.status !== '已收货');

  return <div className="overview">
    <div className="overview-heading">
      <p className="overview-brand">Linvanta</p>
      <h1>运营总览</h1>
      <p>查看模拟场景中的供应、库存与运输状态。</p>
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
