import {useState,type FormEvent} from 'react';
import {Alert,KpiCard,Table} from '../ui';
import {filterAttribution,initialScenarios,parseIdentities,type Analysis,type ScenarioChoice,type ScenarioRef} from './scenario-view';

const n=(v:string|number|null|undefined)=>v==null?'Unavailable':Number(v).toLocaleString('en-US',{maximumFractionDigits:6});
const quantities=(values:Record<string,string>)=>Object.entries(values).map(([u,v])=>n(v)+' '+u).join(' · ')||'0';
type Planning = {start_date:string;horizon_weeks:number;finished_products:string[];forecast_model:string;demand_policy:string;production_lead_days:number;reschedule_overdue_work:boolean;allocated_stock:Record<string,string>;safety_stock?:Record<string,string>;lookback_weeks:number;service_level:string;lead_variability:string;demand_variability:string};

export function ScenarioAnalysis({planning}:{planning:Planning}) {
 const [scenarios,setScenarios]=useState(initialScenarios);
 const [mode,setMode]=useState('historical');
 const [supplierText,setSupplierText]=useState(['','','']),[componentText,setComponentText]=useState(['','','']);
 const [busy,setBusy]=useState(false),[error,setError]=useState('');
 const [analysis,setAnalysis]=useState<Analysis>();
 function update(index:number,key:keyof ScenarioChoice,value:string|number|string[]) {
  setScenarios(rows=>rows.map((row,i)=>i===index?{...row,[key]:value}:row));
 }
 async function submit(event:FormEvent) {
  event.preventDefault();setBusy(true);setError('');setAnalysis(undefined);
  try {
   const response=await fetch('/api/mrp/scenario-analysis',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({context:{...planning,mode},scenarios:scenarios.map((s,i)=>({...s,suppliers:parseIdentities(supplierText[i]),components:parseIdentities(componentText[i])}))})});
   const value=await response.json();
   if(!response.ok)throw new Error(typeof value.detail==='string'?value.detail:JSON.stringify(value.detail));
   setAnalysis(value);
  }catch(e){setError((e as Error).message);}finally{setBusy(false);}
 }
 return <section className="panel" aria-label="Scenario Analysis">
  <h2>Scenario Analysis</h2>
  <Alert tone="neutral">HISTORICAL / SYNTHETIC · Retrospective reconstruction. Forecast publication time is unverified.
   New purchase recommendations remain conditional; material shortages do not imply a feasible production schedule.</Alert>
  <p>Uses planning inputs above: {planning.start_date}, {planning.horizon_weeks} weeks,
   {planning.finished_products.length||10} finished products, {planning.lookback_weeks} historical weeks.
   Both engines share this date and source. The overdue-WO assumption above remains required where applicable.
   Clear manual safety floors; scenario reserves come from Inventory Optimization.</p>
  <form onSubmit={submit}>
   <fieldset disabled={busy} className="mrp-controls"><legend>Scenario assumptions</legend>
    <label>Scenario mode<select value={mode} onChange={e=>setMode(e.target.value)}>
     <option value="historical">Historical / synthetic</option><option value="operational">Operational · source adapter unavailable</option></select></label>
    <p>Demand stress changes only unconsumed forecast, once. Confirmed bookings and past consumption stay fixed.
     Delay moves eligible confirmed raw PO arrivals only. Empty selectors mean all; supplier and component selectors intersect.</p>
    {scenarios.map((s,i)=><div className="scenario-case" key={i}>
     <label>Scenario {i+1} name<input required maxLength={64} value={s.name} onChange={e=>update(i,'name',e.target.value)}/></label>
     <label>Service level<select value={s.service_level} onChange={e=>update(i,'service_level',e.target.value)}>
      <option value=".90">90%</option><option value=".95">95%</option><option value=".99">99%</option></select></label>
     <label>Demand stress<select value={s.demand_multiplier} onChange={e=>update(i,'demand_multiplier',e.target.value)}>
      <option value=".90">-10%</option><option value="1">Base</option><option value="1.10">+10%</option><option value="1.20">+20%</option></select></label>
     <label>Confirmed PO delay<select value={s.delay_days} onChange={e=>update(i,'delay_days',Number(e.target.value))}>
      {[0,3,7,14].map(d=><option key={d} value={d}>{d} days</option>)}</select></label>
     <label>Delay suppliers · exact IDs<input value={supplierText[i]} onChange={e=>setSupplierText(rows=>rows.map((v,j)=>j===i?e.target.value:v))} placeholder="Comma-separated IDs; empty = all"/></label>
     <label>Delay components · exact SKUs<input value={componentText[i]} onChange={e=>setComponentText(rows=>rows.map((v,j)=>j===i?e.target.value:v))} placeholder="Comma-separated SKUs; empty = all"/></label>
    </div>)}
    <button type="submit">{busy?'Analyzing scenarios…':'Compare scenarios and sensitivity'}</button>
   </fieldset>
  </form>
  {busy&&<p role="status">Recalculating policy, MPS, netting, attribution and risk…</p>}
  {error&&<Alert tone="error">{error}</Alert>}
  {analysis&&<ScenarioResults analysis={analysis}/>}
 </section>;
}

export function ScenarioResults({analysis,initialSelection}:{analysis:Analysis;initialSelection?:string}) {
 const [selected,setSelected]=useState(initialSelection??analysis.requested[0].calculation_id);
 const [sku,setSku]=useState(''),[week,setWeek]=useState(''),[changed,setChanged]=useState(false);
 const [basis,setBasis]=useState('policy');
 const result=analysis.results[selected];
 const attribution=basis==='policy'?result.attribution:result.versus_reference;
 const rows=filterAttribution(attribution.weekly,sku,week,changed);
 const risks=result.lead_risks.filter(r=>(!sku||r.sku===sku)&&(!week||r.planned_receipt_date===week));
 const refs=[...analysis.requested,...Object.values(analysis.sensitivity).flat()];
 const selections=refs.filter((r,i)=>refs.findIndex(s=>s.calculation_id===r.calculation_id)===i);
 function compareTable(label:string,variants:ScenarioRef[]) {
  return <section><h3>{label}</h3><Table label={label} headers={['Scenario','Production · Nos','Gross requirements by UOM','Baseline purchases','Integrated purchases','Increment vs baseline','Conditional ending stock','Firm-shortage components / periods','Reserve net periods','Critical components','Overdue releases','Inspect']}
   rows={variants.map(ref=>{const r=analysis.results[ref.calculation_id],s=r.summary;return [ref.name,n(s.planned_production),quantities(s.gross_by_uom),quantities(s.baseline_procurement_by_uom),quantities(s.integrated_procurement_by_uom),quantities(s.incremental_procurement_by_uom),quantities(s.ending_projected_inventory_by_uom),s.shortage_components+' / '+s.shortage_periods,s.reserve_net_requirement_periods,s.critical_components,s.overdue_order_releases,<button onClick={()=>{setSelected(ref.calculation_id);setSku('');setWeek('');}}>Inspect</button>];})}/></section>;
 }
 return <div aria-live="polite">
  <h3>Executive summary</h3>
  <p>{analysis.planning_context.classification} · Planning {analysis.planning_context.start_date} · As-of {analysis.planning_context.as_of_date}
   · Forecast trained through {analysis.planning_context.forecast_data_cutoff??'Not used'} · {analysis.forecast.status}</p>
  <p>Dataset {analysis.source.dataset} · Manifest {analysis.source.dataset_hash.slice(0,12)} · Analysis {analysis.calculation_id.slice(0,12)}</p>
  <Alert tone="warning">{analysis.forecast.availability} Safety-stock service levels are policy assumptions, not measured fill rates or stockout probabilities.</Alert>
  <label>Selected scenario<select value={selected} onChange={e=>{setSelected(e.target.value);setSku('');setWeek('');}}>
   {selections.map(r=><option key={r.calculation_id} value={r.calculation_id}>{r.name}</option>)}</select></label>
  <p>Selected assumptions: {Number(result.scenario.service_level)*100}% service · unconsumed forecast ×{result.scenario.demand_multiplier}
   · confirmed PO delay {result.scenario.delay_days} days · Calculation {result.calculation_id.slice(0,12)}</p>
  <div className="kpi-grid">
   <KpiCard label="Planned production · Nos" value={n(result.summary.planned_production)}/>
   <KpiCard label="Planned procurement by UOM" value={quantities(result.summary.integrated_procurement_by_uom)}/>
   <KpiCard label="Increment vs same-scenario baseline" value={quantities(result.summary.incremental_procurement_by_uom)}/>
   <KpiCard label="Critical components" value={result.summary.critical_components}/>
   <KpiCard label="Overdue planned releases" value={result.summary.overdue_order_releases}/>
   <KpiCard label="Earliest firm-only shortage" value={result.summary.earliest_projected_shortage??'None'}/>
  </div>
  {compareTable('Scenario comparison',analysis.requested)}
  {compareTable('Service level sensitivity · other inputs fixed',analysis.sensitivity.service_level)}
  <p>Higher service generally raises reserves and procurement; no measured operational service benefit is inferred. Quantities remain separate by UOM.</p>
  {compareTable('Demand sensitivity · analytical stress, not new forecasts',analysis.sensitivity.demand)}
  {compareTable('Supplier delay analysis · all eligible confirmed raw PO receipts',analysis.sensitivity.supplier_delay)}
  <p>Late existing POs can leave a shortfall before arrival and excess stock afterward. Review expediting or revised supply dates
   before approving incremental purchases. This calculation does not cancel existing POs or reschedule production.</p>
  <p>Cross-scenario reference: {Number(analysis.results[analysis.reference].scenario.service_level)*100}% service, base demand, no delay.</p>
  <h3>SKU-level procurement attribution</h3>
  <div className="mrp-controls">
   <label>Attribution basis<select value={basis} onChange={e=>setBasis(e.target.value)}><option value="policy">Same-scenario baseline vs policy integration</option><option value="reference">Reference integrated plan vs selected scenario</option></select></label>
   <label>Scenario component<select value={sku} onChange={e=>setSku(e.target.value)}><option value="">All components</option>{[...new Set(attribution.weekly.map(r=>r.sku))].map(s=><option key={s}>{s}</option>)}</select></label>
   <label>Scenario week<select value={week} onChange={e=>setWeek(e.target.value)}><option value="">All weeks</option>{[...new Set(attribution.weekly.map(r=>r.week))].map(w=><option key={w}>{w}</option>)}</select></label>
   <label className="mrp-check"><input type="checkbox" checked={changed} onChange={e=>setChanged(e.target.checked)}/>Changed receipt quantities only</label>
  </div>
  <Table label="Procurement additions, reductions and timing" headers={['SKU / UOM','Gross added','Gross reduced','Net increment','Offsetting receipt volume · counted once']}
   rows={attribution.by_sku.filter(r=>!sku||r.sku===sku).map(r=>[r.sku+' / '+r.uom,n(r.gross_additions),n(r.gross_reductions),n(r.net_increment),n(r.timing_reallocation)])}/>
  {rows.length?<Table label="Weekly scenario attribution" headers={['SKU / week / UOM','Gross · before / after','Confirmed · before / after','Opening · before / after','Reserve · before / after','Purchase · before / after','Signed increment','Closing · before / after','Release · before / after','Drivers / timing context']}
   rows={rows.map(r=>[r.sku+' / '+r.week+' / '+r.uom,...['gross_requirements','scheduled_receipts','opening_available','safety_stock','planned_order_receipts'].map(key=>n(r.baseline[key as keyof typeof r.baseline])+' / '+n(r.scenario[key as keyof typeof r.scenario])),n(r.incremental_procurement),n(r.baseline.projected_balance)+' / '+n(r.scenario.projected_balance),(r.baseline.planned_order_release_date??'—')+' / '+(r.scenario.planned_order_release_date??'—'),r.drivers.join(' · ')+(r.later_confirmed_supply_ids?.length?' · Later confirmed supply: '+r.later_confirmed_supply_ids.join(', '):'')])}/>:<p>No attribution rows match these filters.</p>}
  <h3>Inventory policy evidence</h3>
  <Table label="Scenario inventory policies" headers={['SKU / UOM','Safety stock','ROP','Target','Mean lead days / sample','Method / availability']}
   rows={result.policies.filter(p=>!sku||p.sku===sku).map(p=>[p.sku+' / '+p.uom,n(p.values?.safety_stock),n(p.values?.reorder_point),n(p.values?.target_stock),n(p.values?.lead_days)+' / '+(p.values?.lead_samples??0),p.available?p.values?.method:p.reason])}/>
  <h3>Supplier lead-time risk</h3>
  <p>CRITICAL: firm shortage and normal new supply cannot arrive by requirement. HIGH: passed release or insufficient reserve lead time.
   MEDIUM: release within {analysis.planning_context.approaching_release_days} calendar days; LOW: more buffer. Fewer than five completed leads is INSUFFICIENT DATA.
   Overdue days use the selected historical planning Monday. No suggested date is a supplier delivery commitment.</p>
  {risks.length?<Table label="Scenario supplier lead risks" headers={['SKU','Risk','Required / planned receipt','Average lead / observations','Release / overdue days','Earliest feasible new receipt · assumption','Impact']}
   rows={risks.map(r=>[r.sku,r.classification,r.required_material_date+' / '+r.planned_receipt_date,n(r.average_lead_days)+' / '+r.lead_samples,r.planned_release_date+' / '+r.overdue_days,r.earliest_feasible_new_receipt,r.reason])}/>:<p>No purchase recommendations for this selection.</p>}
  <details><summary>Original demand, forecast and scenario evidence</summary>
   <Table label="Scenario demand evidence" headers={['FG / week','Original forecast','Confirmed bookings','Delivered','Past-due backlog','Stressed forecast','Effective demand / MPS']}
    rows={result.demand_evidence.map(r=>{const m=result.integrated.demand_and_production.find(x=>x.sku===r.sku&&x.week===r.week);return [r.sku+' / '+r.week,n(r.original_forecast),n(r.confirmed),n(r.delivered),n(r.backlog),n(r.stressed_forecast),n(m?.effective_demand)+' / '+n(m?.planned_production)];})}/>
   <Table label="Confirmed supply delay evidence" headers={['Source line','Type','SKU','Outstanding','Original due','Scenario due','Applied delay','Originally overdue · not revived']}
    rows={result.supply_evidence.map(r=>[r.id,r.source_kind,r.sku,n(r.outstanding),r.original_due,r.scenario_due,r.delay_applied_days,r.original_overdue?'Yes':'No'])}/>
  </details>
  <details><summary>Scenario assumptions and exceptions</summary><ul>{[...result.assumptions,...result.warnings].map((s,i)=><li key={i}>{s}</li>)}</ul></details>
 </div>;
}
