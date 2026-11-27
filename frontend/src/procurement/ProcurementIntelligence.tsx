import {useState,type FormEvent} from 'react';
import {Alert,Table,KpiCard} from '../ui';
import {RfqComparison} from './RfqComparison';
import {comparisons,historicalRows,type Intelligence,type Allocation} from './view';
const n=(v:string|number|null|undefined)=>v==null?'Unavailable':Number(v).toLocaleString('en-US',{maximumFractionDigits:6});
const pct=(v:string|null)=>v==null?'Unavailable':n(Number(v)*100)+'%';
async function post<T>(path:string,body:unknown):Promise<T> {
 const response=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
 const data=await response.json();
 if(!response.ok)throw new Error(typeof data.detail==='string'?data.detail:JSON.stringify(data.detail));return data;
}
export function ProcurementIntelligence({planning}:{planning:Record<string,unknown>}) {
 const [data,setData]=useState<Intelligence>(),[busy,setBusy]=useState(false),[error,setError]=useState('');
 async function submit(event:FormEvent) {
  event.preventDefault();setBusy(true);setData(undefined);setError('');
  try {setData(await post<Intelligence>('/api/procurement/intelligence/preview',{context:{...planning,mode:'historical'}}));}
  catch(e){setError((e as Error).message);}finally{setBusy(false);}
 }
 return <details className="panel"><summary>Procurement Intelligence · supplier evaluation and MRP sourcing</summary>
  <h2>Procurement Intelligence</h2>
  <RfqComparison/>
  <Alert tone="neutral">HISTORICAL / SYNTHETIC · Uses this page’s planning date and unchanged MRP recommendations.
   Historical sourcing is not formal approval. Prices are historical transactions, not current quotations.</Alert>
  <p>Operational spend and supplier dashboards remain in ERPNext Procurement / Suppliers. This section evaluates sourcing decisions for the independent manufacturing cohort.</p>
  <form onSubmit={submit}><fieldset disabled={busy}><legend>Read-only decision preview</legend>
   <p>Planning {String(planning.start_date)} · {String(planning.horizon_weeks)} weeks. Clear manual safety floors and review the overdue-WO assumption above.</p>
   <button>{busy?'Evaluating source evidence…':'Evaluate procurement intelligence'}</button>
  </fieldset></form>
  {busy&&<p role="status">Reading historical prices, receipt evidence and MRP proposals…</p>}
  {error&&<Alert tone="error">{error}</Alert>}
  {data&&<ProcurementResults key={data.calculation_id} value={data}/>}
 </details>;
}
export function ProcurementResults({value}:{value:Intelligence}) {
 const [sku,setSku]=useState(value.recommendations[0]?.sku??value.materials[0]?.sku??'');
 const [supplier,setSupplier]=useState(''),[query,setQuery]=useState('');
 const [recommendation,setRecommendation]=useState(value.recommendations[0]?.id??'');
 const [allocation,setAllocation]=useState<Allocation>(),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const rows=comparisons(value,sku,supplier);
 const recommendations=value.recommendations.filter(r=>r.sku===sku);
 const history=historicalRows(rows.flatMap(r=>r.price.history),query);
 const matched=value.materials.find(r=>r.sku===sku);
 async function allocate(event:FormEvent) {
  event.preventDefault();setBusy(true);setError('');setAllocation(undefined);
  try {setAllocation(await post<Allocation>('/api/procurement/allocation/preview',{context:value.planning_context,recommendation_id:recommendation,expected_mrp_calculation_id:value.mrp_calculation_id}));}
  catch(e){setError((e as Error).message);}finally{setBusy(false);}
 }
 return <div aria-live="polite">
  <p>{value.source.classification} · As-of {value.source.as_of} · Dataset {value.source.dataset} · Manifest {value.source.dataset_hash.slice(0,12)} · MRP {value.mrp_calculation_id.slice(0,12)}</p>
  <div className="kpi-grid">
   <KpiCard label="Historical ordered line value · charges excluded" value={Object.entries(value.summary.spend_by_currency).map(([c,v])=>c+' '+n(v)).join(' · ')}/>
   <KpiCard label="Observed suppliers / active status" value={value.summary.observed_suppliers+' / unavailable'}/>
   <KpiCard label="Historical material-supplier relationships" value={value.summary.eligible_historical_relationships}/>
   <KpiCard label="Largest supplier ordered-value share by currency" value={Object.entries(value.summary.largest_supplier_share_by_currency).map(([currency,row])=>currency+' '+pct(row.share)).join(' · ')||'Unavailable'}/>
   <KpiCard label="Single observed source materials" value={value.summary.single_source_materials}/>
   <KpiCard label="Suppliers crossing historical delivery thresholds" value={value.summary.supplier_delivery_risks}/>
   <KpiCard label="High price-volatility materials" value={value.summary.volatile_materials}/>
   <KpiCard label="MRP recommendations awaiting review" value={value.summary.procurement_recommendations}/>
  </div>
  <div className="mrp-controls"><label>Procurement material<select value={sku} onChange={e=>{setSku(e.target.value);setSupplier('');setAllocation(undefined);setRecommendation(value.recommendations.find(r=>r.sku===e.target.value)?.id??'');}}>
   {value.materials.map(m=><option key={m.sku} value={m.sku}>{m.sku} · {m.name}</option>)}</select></label>
   <label>Supplier evidence filter · does not change allocation eligibility<select value={supplier} onChange={e=>setSupplier(e.target.value)}><option value="">All observed suppliers</option>
    {value.suppliers.map(s=><option key={s.supplier} value={s.supplier}>{s.name}</option>)}</select></label></div>
  <p>{matched?.sourcing_exposure}. Single sourcing is an exposure, not proof that a supplier is unreliable.</p>
  <h3>Material-specific supplier comparison</h3>
  {rows.length?<Table label="Eligible historical suppliers" headers={['Supplier','Relationship','Latest historical price / currency / UOM','Date / price samples','Weighted historical price','Supplier-wide final lead / n','Supplier-wide completed PO OTD / n','Line fulfillment','MOQ / capacity / current approval']}
   rows={rows.map(r=>[r.delivery.name,r.evidence,n(r.price.latest_price)+' '+r.currency+'/'+r.uom,r.price.latest_date+' / '+r.price.samples,n(r.price.weighted_average_price),n(r.delivery.lead_mean)+' / '+r.delivery.lead_samples,pct(r.delivery.otd)+' / '+r.delivery.otd_samples,pct(r.delivery.fulfillment),'Unavailable'])}/>:<p>No verified historical sourcing relationship matches these filters.</p>}
  <h3>Supplier scorecard and risk</h3>
  <Table label="Evidence-based scorecard" headers={['Supplier','Price / delivery / lead / fulfillment scores','Composite','Evidence coverage','Quality','Risk / reasons']}
   rows={rows.map(r=>[r.supplier,Object.entries(r.scorecard.dimensions).map(([k,v])=>k+': '+n(v)).join(' · '),n(r.scorecard.composite),r.scorecard.evidence_coverage+'/4 · missing '+r.scorecard.missing.join(', '),'Unavailable',r.delivery.risk.level+' · '+r.delivery.risk.reasons.join(' · ')])}/>
  {rows.map(r=><p key={r.supplier+r.currency+r.uom}>{r.scorecard.methodology} Weights: {Object.entries(r.scorecard.weights).map(([k,v])=>k+' '+pct(v)).join(' · ')}. Evidence {r.delivery.evidence}.</p>)}
  <p>Evidence thresholds: {value.rules.minimum_samples} / {value.rules.reliable_samples} observations.
   OTD risk cutoffs: {pct(value.rules.critical_otd)} critical, {pct(value.rules.high_otd)} high, {pct(value.rules.medium_otd)} review.
   Long lead: {value.rules.long_lead_days} days; high lead CV: {pct(value.rules.high_lead_cv)}; price CV warning: {pct(value.rules.price_cv_warning)}.</p>
  <details><summary>All supplier risks and material dependencies</summary>
   <Table label="Historical supplier risks" headers={['Supplier','OTD / eligible PO count','Lead mean / CV','Risk / reason']}
    rows={value.suppliers.map(s=>[s.name,pct(s.otd)+' / '+s.otd_samples,n(s.lead_mean)+' / '+pct(s.lead_cv),s.risk.level+' · '+s.risk.reasons.join(' · ')])}/>
   <Table label="Material sourcing dependencies" headers={['Material','Observed sources','Exposure']} rows={value.materials.map(m=>[m.sku,m.observed_suppliers,m.sourcing_exposure])}/>
  </details>
  <h3>Historical price analysis</h3>
  <Table label="Price statistics" headers={['Supplier','Mean / weighted mean','Minimum / maximum','CV / first-to-latest change','Evidence']}
   rows={rows.map(r=>[r.supplier,n(r.price.average_price)+' / '+n(r.price.weighted_average_price),n(r.price.minimum_price)+' / '+n(r.price.maximum_price),pct(r.price.price_cv)+' / '+pct(r.price.price_change),r.price.samples+' observed lines; '+r.price.excluded+' excluded'])}/>
  <details><summary>Historical price transactions</summary><label>Search price evidence<input value={query} onChange={e=>setQuery(e.target.value)} placeholder="PO child ID or date"/></label>
   {history.length?<Table label="Historical price evidence" headers={['PO child','Booked date','Quantity','Unit rate','Currency / stock UOM']} rows={history.map(r=>[r.id,r.date,n(r.qty),n(r.price),r.currency+' / '+r.uom])}/>:<p>No price observations match this search.</p>}
  </details>
  <details><summary>Actual lead-time distribution and PO evidence</summary>
   <Table label="Supplier lead distribution" headers={['Supplier','Declared quote lead','Observed mean / median','Min / max','Std / CV','Sample / evidence','Mean nonnegative delay / partial frequency']}
    rows={rows.map(r=>{const d=r.delivery;return [d.supplier,n(d.quote_lead_days),n(d.lead_mean)+' / '+n(d.lead_median),n(d.lead_min)+' / '+n(d.lead_max),n(d.lead_std)+' / '+pct(d.lead_cv),d.lead_samples+' / '+d.evidence,n(d.average_delay)+' / '+pct(d.partial_delivery_frequency)];})}/>
   <Table label="Completed PO lead evidence" headers={['Supplier','PO','Order date','Final completion','Observed lead days']} rows={rows.flatMap(r=>r.delivery.lead_events.map(e=>[r.supplier,e.purchase_order,e.order_date,e.completion_date,n(e.lead_days)]))}/>
  </details>
  <h3>Procurement allocation</h3>
  <p>Allocation uses this saved preview context. Changes to planning inputs require re-evaluating procurement intelligence.</p>
  <Alert tone="warning">Indicative historical-price analysis. Missing approval, capacity, MOQ and current quotes prevent operational validation.
   Normal lead-time feasibility is enforced; required dates are never moved to make an allocation look feasible.</Alert>
  <form onSubmit={allocate}><fieldset disabled={busy||!recommendations.length}><legend>Select unchanged MRP recommendation</legend>
   <label>MRP required receipt<select value={recommendation} onChange={e=>{setRecommendation(e.target.value);setAllocation(undefined);}}>
    {recommendations.map(r=><option key={r.id} value={r.id}>{r.week} · {r.planned_order_receipts} {r.uom} · release {r.planned_order_release_date}</option>)}</select></label>
   <button>{busy?'Comparing sourcing strategies…':'Compare allocation strategies'}</button>
  </fieldset></form>
  {!recommendations.length&&<p>No MRP purchase recommendation for this material.</p>}
  {busy&&<p role="status">Checking sourcing evidence and unchanged receipt deadlines…</p>}
  {error&&<Alert tone="error">{error}</Alert>}
  {allocation&&<AllocationResults value={allocation}/>}
  <details><summary>Spend and concentration source evidence · manufacturing cohort only</summary>
   <p>Ordered source line values, not paid spend, document-rounded ERP totals or landed cost. Raw category is unclassified; currencies and units remain separate.</p>
   <Table label="Manufacturing spend evidence" headers={['Scope','Key','Currency','Ordered line value','Supplier share','Quantity by UOM']} rows={value.spend_evidence.map(r=>[r.dimension,r.key,r.currency,n(r.value),r.share==null?'—':pct(r.share),Object.entries(r.quantity_by_uom).map(([u,q])=>n(q)+' '+u).join(' · ')])}/>
  </details>
  <details><summary>Eligibility, missing information and methodology</summary><ul>{value.limitations.map(s=><li key={s}>{s}</li>)}</ul></details>
 </div>;
}
export function AllocationResults({value}:{value:Allocation}) {
 return <section aria-label="Sourcing allocation results">
  <p>MRP {value.recommendation.sku} · required {value.recommendation.required_material_date} · {value.recommendation.planned_order_receipts} {value.recommendation.uom}.
   No purchase order is created. Historical price differences are not realized savings.</p>
  <p>Unchanged MRP calculation {value.mrp_calculation_id.slice(0,12)} · Safety floor {n(value.recommendation.safety_stock)} ·
   firm-only balance {n(value.recommendation.firm_only_balance)} · gross requirement {n(value.recommendation.gross_requirements)} ·
   confirmed incoming {n(value.recommendation.scheduled_receipts)} · lead {value.recommendation.lead_days} days (n={value.recommendation.lead_samples}).
   {value.recommendation.lead_basis}</p>
  <Table label="Sourcing strategy comparison" headers={['Strategy','Validation','Allocated / unallocated','Currency / estimated purchase cost','Weighted unit cost','Estimated scenario saving vs original supplier','Largest share','Reason / delivery risk']}
   rows={value.plans.map(p=>[p.strategy,p.status+' · '+p.allocation_kind,n(p.allocated_qty)+' / '+n(p.unallocated_qty),(p.currency??'Unavailable')+' '+n(p.estimated_purchase_cost),n(p.weighted_average_unit_cost),n(p.estimated_scenario_saving),pct(p.largest_supplier_share),p.reason??p.delivery_risk])}/>
  {!value.plans.some(p=>p.allocations.length)&&<p>No supplier allocation satisfies the selected timing and evidence rules. Required quantities remain unallocated.</p>}
  <Table label="Indicative supplier allocations" headers={['Strategy / supplier','Quantity / UOM','Historical unit price / estimated cost','Earliest indicative date / required date','Lead difference vs MRP days','Missing constraints']}
   rows={value.plans.flatMap(p=>p.allocations.map(a=>[p.strategy+' / '+a.supplier,n(a.qty)+' '+a.uom,n(a.historical_unit_price)+' / '+n(a.estimated_purchase_cost),a.earliest_indicative_receipt+' / '+a.required_receipt_date,a.mrp_lead_discrepancy_days,a.missing_constraints.join(', ')]))}/>
  {value.excluded_candidates.length>0&&<Alert tone="warning">{value.excluded_candidates.map(r=>r.supplier+': '+r.reason).join(' · ')}</Alert>}
  <p>Balanced sourcing requires all positively weighted dimensions; missing weights are not redistributed. Diversification requires multiple evidenced on-time sources.
   Existing manufacturing data has one historical supplier per SKU. No global optimum, current quote, landed cost or supplier delivery guarantee is claimed.</p>
 </section>;
}
