import {Alert, KpiCard, Table} from '../ui';
import {filterComparisons, type Strategy} from './strategy';

const n = (value: string | number | null | undefined) => value == null ? 'Unavailable' :
  Number(value).toLocaleString('en-US',{maximumFractionDigits:6});
const totals = (values: Record<string,string>) => Object.entries(values).map(([u,q])=>n(q)+' '+u).join(' · ') || '0';

export function StrategySummary({value}: {value: Strategy}) {
  const s=value.integration_summary;
  return <section className="panel">
    <h2>Inventory Policy Integration</h2>
    <p>Policy cutoff {value.policy_source.as_of} · Service {Number(value.policy_parameters.service_level)*100}% ·
      History {value.policy_parameters.lookback_weeks} weeks · Calculation {value.calculation_id.slice(0,12)}</p>
    <div className="kpi-grid">
      <KpiCard label="Gross requirements · unchanged" value={totals(s.gross_by_uom)}/>
      <KpiCard label="Baseline planned purchases" value={totals(s.baseline_procurement_by_uom)}/>
      <KpiCard label="Integrated planned purchases" value={totals(s.integrated_procurement_by_uom)}/>
      <KpiCard label="Incremental safety reserve purchases" value={totals(s.incremental_procurement_by_uom)}/>
      <KpiCard label="Components affected by safety reserves" value={s.safety_stock_related_components}/>
      <KpiCard label="Components with late releases" value={s.late_release_components}/>
      <KpiCard label="Earliest net requirement" value={s.earliest_net_requirement ?? 'None'}/>
      <KpiCard label="Earliest firm-supply shortage" value={s.earliest_firm_supply_shortage ?? 'None'}/>
    </div>
    <p>Safety stock is a minimum closing balance. ROP, target stock and optimization purchase suggestions
      are explanatory values. Planned MRP purchases are recommendations, separate from confirmed supply.</p>
    {s.unavailable_policy_components>0 && <Alert tone="warning">{s.unavailable_policy_components} component policies
      are unavailable. Baseline netting is retained for those SKUs and requires review.</Alert>}
  </section>;
}

export function StrategyTable({value,component,week,shortages,onExplain}: {
  value:Strategy;component:string;week:string;shortages:boolean;onExplain:(key:string)=>void;
}) {
  const rows=filterComparisons(value.comparison,component,week,shortages);
  return rows.length ? <Table label="Baseline versus integrated MRP" headers={[
    'Week','Component / UOM','Gross · same','Confirmed receipts · same','Opening · baseline / integrated',
    'Safety floor','Net requirement · baseline / integrated','Planned receipt · baseline / integrated',
    'Signed receipt change','Closing · baseline / integrated','Firm-only balance',
    'Release · baseline / integrated','Late release · baseline / integrated','Risk / policy','Evidence',
  ]} rows={rows.map(r=>[
    r.week,r.sku+' / '+r.uom,n(r.baseline.gross_requirements),n(r.baseline.scheduled_receipts),
    n(r.baseline.opening_available)+' / '+n(r.integrated.opening_available),
    r.policy_available?n(r.integrated.safety_stock):'Unavailable · baseline retained',
    n(r.baseline.net_requirements)+' / '+n(r.integrated.net_requirements),
    n(r.baseline.planned_order_receipts)+' / '+n(r.integrated.planned_order_receipts),
    n(r.additional_planned_receipt),
    n(r.baseline.projected_balance)+' / '+n(r.integrated.projected_balance),n(r.integrated.firm_only_balance),
    (r.baseline.planned_order_release_date??'—')+' / '+(r.integrated.planned_order_release_date??'—'),
    (r.baseline.lead_time_shortage?'Yes':'No')+' / '+(r.integrated.lead_time_shortage?'Yes':'No'),
    r.risk_status,<button onClick={()=>onExplain(r.sku+'|'+r.week)}>Explain</button>,
  ])}/> : <p>No comparison rows match these filters.</p>;
}

export function PolicyEvidence({value,sku,week}: {value:Strategy;sku:string;week:string}) {
  const p=value.policies.find(r=>r.sku===sku);
  const c=value.comparison.find(r=>r.sku===sku && r.week===week);
  if(!p || !c)return null;
  const basePurchase=value.baseline.recommendations.find(r=>r.sku===sku && r.week===week);
  const integratedPurchase=value.integrated.recommendations.find(r=>r.sku===sku && r.week===week);
  return <section aria-label="Integrated inventory policy evidence">
    <h3>Safety reserve and incremental procurement</h3>
    {!p.available && <Alert tone="warning">{p.reason}. This SKU retains baseline netting.</Alert>}
    <Table label="Inventory policy comparison evidence" headers={['Measure','Baseline','Integrated / policy']} rows={[
      ['Opening available',n(c.baseline.opening_available),n(c.integrated.opening_available)],
      ['Gross material requirements',n(c.baseline.gross_requirements),n(c.integrated.gross_requirements)],
      ['Confirmed scheduled receipts',n(c.baseline.scheduled_receipts),n(c.integrated.scheduled_receipts)],
      ['Balance before planned receipt',n(c.baseline.net_available),n(c.integrated.net_available)],
      ['Safety floor',n(c.baseline.safety_stock),p.available?n(p.values?.safety_stock):'Unavailable'],
      ['Net requirement',n(c.baseline.net_requirements),n(c.integrated.net_requirements)],
      ['Planned receipt',n(c.baseline.planned_order_receipts),n(c.integrated.planned_order_receipts)],
      ['Conditional closing balance',n(c.baseline.projected_balance),n(c.integrated.projected_balance)],
      ['Required receipt date',week,week],
      ['Planned order release date',c.baseline.planned_order_release_date??'—',c.integrated.planned_order_release_date??'—'],
      ['Earliest feasible new receipt · scenario',basePurchase?.earliest_feasible_receipt??'No new purchase',integratedPurchase?.earliest_feasible_receipt??'No new purchase'],
      ['Signed incremental receipt','—',n(c.additional_planned_receipt)],
      ['ROP · reporting only','—',n(p.values?.reorder_point)],
      ['Target stock · reporting only','—',n(p.values?.target_stock)],
      ['Optimization suggestion · not added to MRP','—',n(p.values?.suggested_qty)],
      ['Policy lead mean / effective whole days','—',n(p.values?.lead_days)+' / '+n(p.effective_lead_days)],
      ['Policy method','—',p.values?.method??'Unavailable'],
    ]}/>
    <p>{c.risk_status}. Conditional closing balances assume planned purchases arrive when required.
      A negative firm-only balance remains a supply risk until actual supply is approved and available.</p>
    <p>Demand samples {p.values?.demand_samples??0}; completed lead observations {p.values?.lead_samples??0}.
      {p.values?.lead_basis}</p>
    <ul>{[...(p.values?.notes??[]),...value.policy_assumptions].map((text,i)=><li key={i}>{text}</li>)}</ul>
  </section>;
}
