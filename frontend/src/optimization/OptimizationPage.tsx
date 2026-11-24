import {useEffect, useState, type FormEvent} from 'react';
import {Alert, KpiCard, Table} from '../ui';
import {Chart, DataTable, number, money, type Column} from '../intelligence/components';
import {filterHealth, type Health, type Filters} from './view';
import './optimization.css';

type Options = {dataset: string; skus: {sku: string; name: string; uom: string; cohort: string}[]};
type Result = {items: Health[]; recommendations: Health[]; matrix: Record<string,number>;
  calculation_id: string; source: {dataset: string; dataset_hash: string; target: string; as_of: string};
  parameters: {review_weeks: number; service_level: string}; assumptions: string[];
  abc_cohort_size: number; turnover: {status: string; reason: string};
  summary: {sku_count: number; below_reorder_count: number; critical_count: number; excess_count: number;
    insufficient_count: number; average_coverage_weeks: string | null; inventory_value_proxy: string | null;
    suggested_by_uom: Record<string,string>; abc_unclassified: number; xyz_unclassified: number}};
const statuses = ['CRITICAL','BELOW REORDER POINT','HEALTHY','EXCESS','INSUFFICIENT DATA'];
const emptyFilters: Filters = {status: '', abc: '', xyz: '', unit: ''};
async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, init);
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(typeof body.detail === 'string' ? body.detail :
    Array.isArray(body.detail) ? body.detail.map((r:{msg:string}) => r.msg).join(' · ') : 'Inventory preview unavailable');
  return body;
}

export function OptimizationPage() {
  const [options, setOptions] = useState<Options>();
  const [optionRetry, setOptionRetry] = useState(0);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<Result>();
  const [date, setDate] = useState('2026-11-09');
  const [cohort, setCohort] = useState('raw_consumption');
  const [selected, setSelected] = useState<string[]>([]);
  const [service, setService] = useState('.95');
  const [review, setReview] = useState(1);
  const [lookback, setLookback] = useState(52);
  const [variability, setVariability] = useState('historical');
  const [leadMethod, setLeadMethod] = useState('auto');
  const [model, setModel] = useState('XGBoost pooled');
  const [abcA, setAbcA] = useState('80');
  const [abcB, setAbcB] = useState('95');
  const [xyzX, setXyzX] = useState('0.5');
  const [xyzY, setXyzY] = useState('1');
  const [excess, setExcess] = useState('1.5');
  const [scenarioSku, setScenarioSku] = useState('');
  const [allocated, setAllocated] = useState('');
  const [leadOverride, setLeadOverride] = useState('');
  const [filters, setFilters] = useState(emptyFilters);
  const [detail, setDetail] = useState('');
  useEffect(() => {
    const abort = new AbortController();
    request<Options>('/api/inventory/optimization/options',{signal:abort.signal}).then(v => {setOptions(v);setError('');})
      .catch(e => {if (!abort.signal.aborted) setError(e.message);});
    return () => abort.abort();
  },[optionRetry]);
  async function submit(event: FormEvent) {
    event.preventDefault();setBusy(true);setError('');setResult(undefined);setDetail('');
    try {
      setResult(await request<Result>('/api/inventory/optimization/preview',{
        method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({
          planning_date:date,cohort,selected_skus:selected,service_level:service,review_weeks:review,
          lookback_weeks:lookback,demand_variability:variability,lead_variability:leadMethod,forecast_model:model,
          abc_a:Number(abcA)/100,abc_b:Number(abcB)/100,xyz_x:xyzX,xyz_y:xyzY,excess_multiplier:excess,
          allocated_stock:scenarioSku && allocated!=='' ? {[scenarioSku]:allocated} : {},
          lead_time_override_days:scenarioSku && leadOverride!=='' ? {[scenarioSku]:leadOverride} : {}})}));
      setFilters(emptyFilters);
    } catch(e) {setError((e as Error).message);} finally {setBusy(false);}
  }
  const rows = filterHealth(result?.items ?? [], filters);
  const active = result?.items.find(r => r.sku === detail);
  const recommendations = rows.filter(r => Number(r.suggested_qty ?? 0)>0 || r.status==='CRITICAL');
  const numeric = (label:string,key:keyof Health):Column<Health> => ({
    label,value:r=>r[key] as string|null,numeric:true,render:r=>number(r[key] as string|null)});
  function setFilter(key:keyof Filters,value:string) {setFilters(f=>({...f,[key]:value}));}
  const units = [...new Set(rows.map(r=>r.uom))];
  const chartUnit = filters.unit || units[0];
  const stockRows = rows.filter(r=>r.uom===chartUnit);
  return <div className="optimization-page">
    <h1>Inventory Optimization</h1>
    <Alert tone="neutral">SYNTHETIC manufacturing policy preview · Estimates use observations before the selected Monday.
      Monetary values use nominal synthetic unit costs. Recommendations require review.</Alert>
    {error && <Alert tone="error">{error}</Alert>}
    {!options && <><p role="status">Manufacturing dataset options are unavailable or loading.</p>
      <button onClick={()=>setOptionRetry(x=>x+1)}>Retry dataset options</button></>}
    {options && <form className="panel" onSubmit={submit}><fieldset disabled={busy} className="optimization-controls">
      <legend>Inventory policy</legend>
      <label>Planning Monday<input type="date" required value={date} onChange={e=>setDate(e.target.value)}/></label>
      <label>Demand cohort<select value={cohort} onChange={e=>{setCohort(e.target.value);setSelected([]);setScenarioSku('');setAllocated('');setLeadOverride('');}}>
        <option value="raw_consumption">Raw materials · actual consumption</option>
        <option value="finished_demand">Finished goods · booked demand</option></select></label>
      <label>Service level<select value={service} onChange={e=>setService(e.target.value)}>
        <option value=".90">90%</option><option value=".95">95%</option><option value=".975">97.5%</option><option value=".99">99%</option></select></label>
      <label>Review period · weeks<input required type="number" min="1" max="8" value={review} onChange={e=>setReview(Number(e.target.value))}/></label>
      <label>Historical weeks<input required type="number" min="8" max="104" value={lookback} onChange={e=>setLookback(Number(e.target.value))}/></label>
      <label>Demand uncertainty<select value={variability} onChange={e=>setVariability(e.target.value)}>
        <option value="historical">Historical demand standard deviation</option><option value="forecast_error">Past forecast residual standard deviation</option></select></label>
      <label>Lead-time method<select value={leadMethod} onChange={e=>setLeadMethod(e.target.value)}>
        <option value="auto">Auto · combined with ≥5 samples</option><option value="demand_only">Demand variability only</option>
        <option value="combined">Combined · fall back if samples insufficient</option></select></label>
      <label>Residual forecast model<select disabled={variability!=='forecast_error'} value={model} onChange={e=>setModel(e.target.value)}>
        {['XGBoost pooled','Moving Average','ETS','XGBoost individual','Last observation'].map(m=><option key={m}>{m}</option>)}</select></label>
      <label>A cumulative threshold · %<input required type="number" min="1" max="98" value={abcA} onChange={e=>setAbcA(e.target.value)}/></label>
      <label>B cumulative threshold · %<input required type="number" min="2" max="99" value={abcB} onChange={e=>setAbcB(e.target.value)}/></label>
      <label>X maximum CV<input required type="number" min=".01" max="10" step=".01" value={xyzX} onChange={e=>setXyzX(e.target.value)}/></label>
      <label>Y maximum CV<input required type="number" min=".02" max="20" step=".01" value={xyzY} onChange={e=>setXyzY(e.target.value)}/></label>
      <label>Excess threshold × target<input required type="number" min="1" max="10" step=".1" value={excess} onChange={e=>setExcess(e.target.value)}/></label>
      <label>SKUs · blank selects cohort<select multiple value={selected} onChange={e=>setSelected(Array.from(e.target.selectedOptions).map(x=>x.value))}>
        {options.skus.filter(s=>s.cohort===cohort).map(s=><option key={s.sku} value={s.sku}>{s.sku} · {s.name}</option>)}</select></label>
      <label>Optional scenario SKU<select required={allocated!=='' || leadOverride!==''} value={scenarioSku} onChange={e=>setScenarioSku(e.target.value)}>
        <option value="">None</option>{options.skus.filter(s=>s.cohort===cohort).map(s=><option key={s.sku}>{s.sku}</option>)}</select></label>
      <label>Allocated quantity · stock UOM<input type="number" min="0" step=".001" value={allocated} onChange={e=>setAllocated(e.target.value)}/></label>
      <label>Constant lead override · days<input type="number" min="0" max="180" step=".01" value={leadOverride} onChange={e=>setLeadOverride(e.target.value)}/></label>
      <button type="submit">{busy?'Calculating…':'Calculate inventory policy'}</button>
    </fieldset></form>}
    {busy && <p role="status">Calculating inventory policies and dated exposure…</p>}
    {result && <div aria-live="polite">
      <p>{result.source.dataset} · {result.source.target} · As of {result.source.as_of} · Manifest {result.source.dataset_hash.slice(0,12)} · Calculation {result.calculation_id.slice(0,12)}</p>
      <div className="metrics">
        <KpiCard label="SKUs analyzed" value={result.summary.sku_count}/>
        <KpiCard label="At/below reorder point" value={result.summary.below_reorder_count}/>
        <KpiCard label="Critical projected shortages" value={result.summary.critical_count}/>
        <KpiCard label="Excess inventory" value={result.summary.excess_count}/>
        <KpiCard label="Mean coverage · eligible SKUs · weeks" value={number(result.summary.average_coverage_weeks)}/>
        <KpiCard label="Nominal inventory value proxy · USD" value={money(result.summary.inventory_value_proxy,'USD')}/>
        <KpiCard label="Suggested quantities by unit" value={Object.entries(result.summary.suggested_by_uom).map(([u,q])=>number(q)+' '+u).join(' · ')||'Unavailable'}/>
      </div>
      <details className="panel"><summary>Source assumptions, formula limits and turnover</summary>
        <ul>{result.assumptions.map(a=><li key={a}>{a}</li>)}</ul><p>{result.turnover.status} · {result.turnover.reason}</p>
        <p>Classification uses the complete {result.abc_cohort_size}-SKU cohort before SKU selection.
          Unclassified ABC {result.summary.abc_unclassified}; XYZ {result.summary.xyz_unclassified}.
          Mean-demand projections identify conditional timing exposure and do not estimate stockout probabilities.</p>
      </details>
      <div className="panel optimization-controls">
        <label>Status<select value={filters.status} onChange={e=>setFilter('status',e.target.value)}><option value="">All statuses</option>{statuses.map(s=><option key={s}>{s}</option>)}</select></label>
        <label>ABC class<select value={filters.abc} onChange={e=>setFilter('abc',e.target.value)}><option value="">All</option>{['A','B','C','Unclassified'].map(s=><option key={s}>{s}</option>)}</select></label>
        <label>XYZ class<select value={filters.xyz} onChange={e=>setFilter('xyz',e.target.value)}><option value="">All</option>{['X','Y','Z','Unclassified'].map(s=><option key={s}>{s}</option>)}</select></label>
        <label>Stock UOM<select value={filters.unit} onChange={e=>setFilter('unit',e.target.value)}><option value="">All</option>{[...new Set(result.items.map(r=>r.uom))].map(s=><option key={s}>{s}</option>)}</select></label>
        <button onClick={()=>setFilters(emptyFilters)}>Clear table filters</button>
      </div>
      <DataTable title="Inventory health · search and sort" rows={rows} rowId={r=>r.sku} columns={[
        {label:'SKU',value:r=>r.sku,render:r=><button onClick={()=>setDetail(r.sku)}>{r.sku} · {r.name}</button>},
        {label:'ABC/XYZ',value:r=>(r.abc??'?')+(r.xyz??'?')},{label:'UOM',value:r=>r.uom},
        numeric('On hand','on_hand'),numeric('Allocated','allocated'),numeric('Available','available'),
        numeric('Confirmed incoming','confirmed_incoming'),numeric('Inventory position','inventory_position'),
        numeric('Lead days','lead_days'),numeric('Safety stock','safety_stock'),numeric('Reorder point','reorder_point'),
        numeric('Target stock','target_stock'),numeric('Suggested qty','suggested_qty'),{label:'Status',value:r=>r.status}]}/>
      <section className="panel"><h2>ABC/XYZ matrix</h2>
        <Table label="ABC XYZ matrix" headers={['Annual value / Variability','X · CV low','Y · CV middle','Z · CV high']} rows={'ABC'.split('').map(a=>[a,...'XYZ'.split('').map(x=>
          <button onClick={()=>setFilters({...emptyFilters,abc:a,xyz:x})} aria-label={a+x+' items'}>{result.matrix[a+x]}</button>)])}/>
        <p className="muted">AX calls for close value control with stable demand; AZ needs careful variability review.
          CX can use a simple policy; CZ merits review for intermittent or low-value demand. Classes do not assign an automatic policy.</p>
      </section>
      <div className="optimization-charts">
        <Chart title="Available inventory coverage · weeks" rows={rows.map(r=>({label:r.sku,value:r.coverage_weeks}))}/>
        <Chart title={'Reorder point vs position · '+(chartUnit??'stock unit')} rows={stockRows.map(r=>({label:r.sku,value:r.reorder_point,second:r.inventory_position}))}
          valueLabel="Reorder point" secondLabel="Inventory position"/>
        <Chart title="Historical demand variability · CV" rows={rows.map(r=>({label:r.sku,value:r.cv}))}/>
        <Chart title="Supplier lead-time exposure · days" rows={rows.map(r=>({label:r.sku,value:r.lead_days}))}/>
      </div>
      <DataTable title="Replenishment recommendations" rows={recommendations} rowId={r=>r.sku} columns={[
        {label:'SKU / UOM',value:r=>r.sku+' / '+r.uom},{label:'Supplier',value:r=>r.supplier},
        numeric('Inventory position','inventory_position'),numeric('Reorder point','reorder_point'),numeric('Target','target_stock'),
        numeric('Suggested quantity','suggested_qty'),numeric('Lead days','lead_days'),
        {label:'First projected shortage',value:r=>r.first_shortage_date},
        {label:'Action',value:r=>Number(r.suggested_qty??0)>0?'Review proposed replenishment':'Review/expedite existing supply'},
        {label:'Evidence',value:r=>r.status,render:r=><button onClick={()=>setDetail(r.sku)}>Explain {r.status}</button>}]}/>
      {active && <section className="panel" aria-label="Inventory policy explanation"><h2>{active.sku} · {active.name}</h2>
        <button onClick={()=>setDetail('')}>Close explanation</button>
        <p>{active.warehouse} · {active.uom} · {active.status} · {active.demand_samples} weekly observations · {active.lead_samples} completed lead observations</p>
        <p>Uncertainty basis: {active.variability_basis}. Lead basis: {active.lead_basis}.</p>
        <p>Safety stock method: {active.method}. Z {active.z} at {Number(active.service_level)*100}% service.
          Demand-only SS = Z × σd × √L. Combined SS = Z × √(L × σd² + mean demand² × σL²).
          L and σL are in weeks. ROP = mean demand × L + SS. Target = mean demand × (L + review weeks) + SS.
          Suggested purchase = max(0, target − inventory position), rounded to purchasing units.</p>
        <Table label="Policy input and output evidence" headers={['Measure','Value']} rows={[
          ['Mean demand / week',number(active.average_weekly_demand)],['Historical standard deviation',number(active.demand_standard_deviation)],
          ['Selected uncertainty standard deviation',number(active.uncertainty_standard_deviation)],['Lead mean / weeks',number(active.lead_weeks)],
          ['Lead standard deviation / weeks',number(active.lead_standard_deviation_weeks)],['Coverage / weeks',number(active.coverage_weeks)],
          ['Safety stock',number(active.safety_stock)],['Reorder point',number(active.reorder_point)],['Target',number(active.target_stock)],
          ['Suggested qty',number(active.suggested_qty)],['Excess above target',number(active.excess_qty)],
          ['Projected maximum shortage',number(active.expected_shortage_qty)],['Shortage value proxy USD',money(active.shortage_value_proxy,'USD')],
          ['Annual consumption value proxy USD',money(active.annual_consumption_value,'USD')]]}/>
        <ul>{[...active.notes,...active.risks].map((r,i)=><li key={i}>{r}</li>)}</ul>
        <DataTable title="Source demand history" rows={active.demand_history} rowId={r=>r.week} columns={[
          {label:'Week',value:r=>r.week},{label:'Quantity · '+active.uom,value:r=>r.qty,numeric:true}]}/>
        <DataTable title="Known incoming supply" rows={active.incoming_supply} rowId={r=>r.id} columns={[
          {label:'Source line',value:r=>r.id},{label:'Promised date',value:r=>r.due},{label:'Outstanding qty',value:r=>r.outstanding,numeric:true}]}/>
      </section>}
    </div>}
  </div>;
}
