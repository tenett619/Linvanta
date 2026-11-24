import {useEffect, useState, type FormEvent} from 'react';
import {Alert, KpiCard, Table} from '../ui';
import './mrp.css';
import {PolicyEvidence, StrategySummary, StrategyTable} from './PolicyComparison';
import type {Strategy} from './strategy';
import type {Result} from './types';
import {ScenarioAnalysis} from './ScenarioAnalysis';
import {ProcurementIntelligence} from '../procurement/ProcurementIntelligence';

type Options = {dataset: string; dataset_hash: string; default_start: string;
  finished_products: {sku: string; name: string; uom: string}[]};

async function get<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, init);
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(typeof body.detail === 'string' ? body.detail :
    Array.isArray(body.detail) ? body.detail.map((r: {msg: string}) => r.msg).join(' · ') : 'MRP data is unavailable');
  return body;
}
const number = (v: string | number) => Number(v).toLocaleString('en-US', {maximumFractionDigits: 6});

export function MrpPage() {
  const [options, setOptions] = useState<Options>();
  const [error, setError] = useState('');
  const [start, setStart] = useState('2026-05-18');
  const [horizon, setHorizon] = useState(4);
  const [model, setModel] = useState('XGBoost pooled');
  const [policy, setPolicy] = useState('consume_forecast');
  const [products, setProducts] = useState<string[]>([]);
  const [lead, setLead] = useState(0);
  const [reschedule, setReschedule] = useState(false);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<Result>();
  const [component, setComponent] = useState('');
  const [week, setWeek] = useState('');
  const [shortages, setShortages] = useState(false);
  const [explain, setExplain] = useState('');
  const [assumptionSku, setAssumptionSku] = useState('');
  const [allocated, setAllocated] = useState('');
  const [safety, setSafety] = useState('');
  const [integration, setIntegration] = useState(false);
  const [strategy, setStrategy] = useState<Strategy>();
  const [planView, setPlanView] = useState('compare');
  const [serviceLevel, setServiceLevel] = useState('.95');
  const [historyWeeks, setHistoryWeeks] = useState(52);
  const [leadVariability, setLeadVariability] = useState('auto');
  const [demandVariability, setDemandVariability] = useState('historical');
  useEffect(() => {
    const abort = new AbortController();
    get<Options>('/api/mrp/options', {signal: abort.signal}).then(setOptions)
      .catch(e => {if (!abort.signal.aborted) setError(e.message);});
    return () => abort.abort();
  }, []);
  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true); setError(''); setResult(undefined); setExplain(''); setStrategy(undefined);
    try {
      const value = await get<Result | Strategy>(integration ? '/api/mrp/integrated-preview' : '/api/mrp/preview', {method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({start_date: start, horizon_weeks: horizon, bucket_days: 7,
          finished_products: products, forecast_model: model, demand_policy: policy,
          production_lead_days: lead, reschedule_overdue_work: reschedule,
          allocated_stock: assumptionSku && allocated ? {[assumptionSku]: allocated} : {},
          safety_stock: assumptionSku && safety ? {[assumptionSku]: safety} : {},
          ...(integration ? {policy:{planning_date:start,service_level:serviceLevel,
            lookback_weeks:historyWeeks,lead_variability:leadVariability,
            demand_variability:demandVariability,forecast_model:model}} : {})})});
      if ('integrated' in value) {
        setStrategy(value); setResult(value.integrated); setPlanView('compare');
      } else {setResult(value);}
      setComponent(''); setWeek(''); setShortages(false);
    } catch (e) {setError((e as Error).message);}
    finally {setBusy(false);}
  }
  const visible = result?.materials.filter(r => (!component || r.sku === component) &&
    (!week || r.week === week) && (!shortages || Number(r.net_requirements) > 0)) ?? [];
  const recommendations = result?.recommendations.filter(r => (!component || r.sku === component) && (!week || r.week === week)) ?? [];
  return <div className="mrp-page">
    <h1>Manufacturing MRP Preview</h1>
    <Alert tone="neutral">SYNTHETIC · Frozen manufacturing data · Recommendations require review.
      Planning uses records known before the selected Monday. Four-week forecast totals are spread uniformly by week.</Alert>
    {!options && !error && <p role="status">Loading manufacturing dataset…</p>}
    {error && <Alert tone="error">{error}</Alert>}
    {options && <form className="panel" onSubmit={submit}>
      <fieldset disabled={busy} className="mrp-controls">
        <legend>Planning inputs</legend>
        <label>Start Monday<input required type="date" value={start} onChange={e => setStart(e.target.value)}/></label>
        <label>Weekly horizon<select value={horizon} onChange={e => setHorizon(Number(e.target.value))}>
          <option value={1}>1 week</option><option value={4}>4 weeks</option></select></label>
        <label>Demand policy<select value={policy} onChange={e => setPolicy(e.target.value)}>
          <option value="consume_forecast">Orders consume forecast</option><option value="orders_only">Confirmed orders only</option></select></label>
        <label>Published forecast<select value={model} disabled={policy === 'orders_only'} onChange={e => setModel(e.target.value)}>
          {['XGBoost pooled','Moving Average','ETS','XGBoost individual','Last observation'].map(m => <option key={m}>{m}</option>)}</select></label>
        <label>Production lead days · assumption<input required type="number" min="0" max="28" value={lead} onChange={e => setLead(Number(e.target.value))}/></label>
        <label>Finished products<select multiple value={products} onChange={e => setProducts(Array.from(e.target.selectedOptions).map(x => x.value))}>
          {options.finished_products.map(p => <option key={p.sku} value={p.sku}>{p.sku} · {p.name}</option>)}</select></label>
        <p className="muted">No selection includes all ten products. Use Ctrl or Command for multiple selections.
          Published forecasts cover holdout Mondays, with fewer complete four-week windows near the end.</p>
        <label className="mrp-check"><input type="checkbox" checked={reschedule} onChange={e => setReschedule(e.target.checked)}/>
          Assume overdue open Work Orders complete in the first planning week</label>
        <p className="muted">Without this assumption, overdue Work Orders block the preview. Firm WO materials are charged once in the first week.</p>
        <label className="mrp-check"><input type="checkbox" checked={integration} onChange={e => {
          setIntegration(e.target.checked);setResult(undefined);setStrategy(undefined);
          if(e.target.checked)setSafety('');
        }}/>Inventory Policy Integration</label>
        {integration && <>
          <p className="muted">Enabling clears the manual floor. Raw-material reserves come from Inventory Optimization.
            Both engines use the selected Monday, dataset and allocation assumptions.</p>
          <label>Policy service level<select value={serviceLevel} onChange={e=>setServiceLevel(e.target.value)}>
            <option value=".90">90%</option><option value=".95">95%</option><option value=".975">97.5%</option><option value=".99">99%</option></select></label>
          <label>Policy history · weeks<input required type="number" min="8" max="104" value={historyWeeks} onChange={e=>setHistoryWeeks(Number(e.target.value))}/></label>
          <label>Policy lead variability<select value={leadVariability} onChange={e=>setLeadVariability(e.target.value)}>
            <option value="auto">Auto</option><option value="demand_only">Demand only</option><option value="combined">Combined with evidence fallback</option></select></label>
          <label>Policy demand variability<select value={demandVariability} onChange={e=>setDemandVariability(e.target.value)}>
            <option value="historical">Historical demand</option><option value="forecast_error">Past forecast residuals</option></select></label>
        </>}
        <label>Optional stock assumption SKU<input required={Boolean(allocated || safety)} value={assumptionSku} onChange={e => setAssumptionSku(e.target.value)} placeholder="Exact manufacturing SKU"/></label>
        <label>Externally allocated stock<input type="number" min="0" step="0.001" value={allocated} onChange={e => setAllocated(e.target.value)}/></label>
        <label>Manual safety stock floor<input disabled={integration} type="number" min="0" step="0.001" value={safety} onChange={e => setSafety(e.target.value)}/></label>
        <button type="submit" disabled={busy}>{busy ? 'Calculating…' : 'Calculate MRP preview'}</button>
      </fieldset>
    </form>}
    {options && <ScenarioAnalysis planning={{start_date:start,horizon_weeks:horizon,finished_products:products,
      forecast_model:model,demand_policy:policy,production_lead_days:lead,reschedule_overdue_work:reschedule,
      allocated_stock:assumptionSku && allocated?{[assumptionSku]:allocated}:{},
      safety_stock:assumptionSku && safety?{[assumptionSku]:safety}:{},lookback_weeks:historyWeeks,
      service_level:serviceLevel,lead_variability:leadVariability,demand_variability:demandVariability}}/>}
    {options && <ProcurementIntelligence planning={{start_date:start,horizon_weeks:horizon,finished_products:products,
      forecast_model:model,demand_policy:policy,production_lead_days:lead,reschedule_overdue_work:reschedule,
      allocated_stock:assumptionSku && allocated?{[assumptionSku]:allocated}:{},
      safety_stock:assumptionSku && safety?{[assumptionSku]:safety}:{},lookback_weeks:historyWeeks,
      service_level:serviceLevel,lead_variability:leadVariability,demand_variability:demandVariability}}/>}
    {busy && <p role="status">Calculating demand, production and materials…</p>}
    {result && <div aria-live="polite">
      <p>Result for {result.source.as_of} cutoff · {result.parameters.horizon_weeks} weeks · {result.parameters.finished_products.length || 10} finished products</p>
      <p className="muted">Dataset {result.source.dataset} · Manifest {result.source.dataset_hash.slice(0,12)} · Calculation {result.calculation_id.slice(0,12)}</p>
      {strategy && <>
        <StrategySummary value={strategy}/>
        <label>MRP result view<select value={planView} onChange={e=>{
          setPlanView(e.target.value);setExplain('');
          setResult(e.target.value==='baseline'?strategy.baseline:strategy.integrated);
        }}><option value="compare">Compare baseline and integrated</option>
          <option value="baseline">Baseline MRP · no policy floor</option>
          <option value="integrated">Safety Stock-adjusted MRP</option></select></label>
      </>}
      <div className="kpi-grid">
        <KpiCard label="Planned production · Nos" value={number(result.summary.planned_production)}/>
        <KpiCard label="Material shortage buckets" value={result.summary.shortage_buckets}/>
        <KpiCard label="Recommended purchases by UOM" value={Object.entries(result.summary.purchase_by_uom).map(([u,q]) => number(q)+' '+u).join(' · ') || '0'}/>
        <KpiCard label="Earliest net requirement" value={result.summary.earliest_shortage ?? 'None'}/>
      </div>
      <details className="panel"><summary>Planning assumptions and exceptions</summary>
        <ul>{[...result.assumptions,...result.warnings].map((x,i) => <li key={i}>{x}</li>)}</ul>
      </details>
      <section className="panel"><h2>Demand and production</h2>
        <Table label="Demand and production" headers={['Week','FG SKU','Forecast','Booked orders','Delivered','Open orders','Past due','Consumed forecast','Effective demand','Opening free stock','Firm production','Planned production','Projected FG']}
          rows={result.demand_and_production.map(r => [r.week,r.sku,...[r.forecast,r.confirmed_orders,r.delivered,r.outstanding_orders,r.past_due_orders,r.consumed_forecast,r.effective_demand,r.opening_available,r.scheduled_production,r.planned_production,r.projected_balance].map(number)])}/>
      </section>
      <section className="panel"><h2>Weekly material requirements</h2>
        <div className="mrp-controls">
          <label>Component SKU<select value={component} onChange={e => setComponent(e.target.value)}><option value="">All components</option>
            {[...new Set(result.materials.map(r => r.sku))].map(s => <option key={s}>{s}</option>)}</select></label>
          <label>Planning week<select value={week} onChange={e => setWeek(e.target.value)}><option value="">All weeks</option>
            {[...new Set(result.materials.map(r => r.week))].map(s => <option key={s}>{s}</option>)}</select></label>
          <label className="mrp-check"><input type="checkbox" checked={shortages} onChange={e => setShortages(e.target.checked)}/>Net requirements only</label>
        </div>
        {strategy && planView==='compare' ? <StrategyTable value={strategy} component={component} week={week}
          shortages={shortages} onExplain={setExplain}/> : visible.length ? <Table label="Weekly MRP table" headers={['Week','Component / UOM','Opening available','Gross requirements','Scheduled receipts','Net available','Net requirements','Planned receipts','Conditional projected balance','Firm-only balance','Planned release',...(strategy && planView==='integrated'?['Policy / supply risk']:[]),'Evidence']}
          rows={visible.map(r => [r.week,r.sku+' / '+r.uom,...[r.opening_available,r.gross_requirements,r.scheduled_receipts,r.net_available,r.net_requirements,r.planned_order_receipts,r.projected_balance,r.firm_only_balance].map(number),r.planned_order_release_date ?? '—',
            ...(strategy && planView==='integrated'?[strategy.comparison.find(c=>c.sku===r.sku && c.week===r.week)?.risk_status??'Unavailable']:[]),
            <button onClick={() => setExplain(r.sku+'|'+r.week)}>Explain</button>])}/> : <p>No material rows match these filters.</p>}
      </section>
      <section className="panel"><h2>Procurement recommendations</h2>
        {recommendations.length ? <Table label="Procurement recommendations" headers={['Component / UOM','Week required','Supplier','Qty required','Opening free','Firm receipts','Net requirement','Purchase qty','Release date','Earliest feasible receipt','Lead time','Status']}
          rows={recommendations.map(r => [r.sku+' / '+r.uom,r.week,r.supplier ?? 'Unassigned',...[r.gross_requirements,r.opening_available,r.scheduled_receipts,r.net_requirements,r.planned_order_receipts].map(number),
            r.planned_order_release_date,r.earliest_feasible_receipt,r.lead_days+' days (n='+r.lead_samples+')',r.lead_time_shortage ? 'Release already late · shortage exposure' : 'Proposed'])}/> : <p>No purchases recommended for this selection.</p>}
      </section>
      {explain && <section className="panel" aria-label="Material explanation"><h2>Calculation evidence</h2>
        <button onClick={() => setExplain('')}>Close explanation</button>
        {result.materials.filter(r => r.sku+'|'+r.week === explain).map(r => <div key={explain}>
          <p>{r.sku} · {r.week} · {r.warehouse} · {r.uom}</p>
          {strategy && <PolicyEvidence value={strategy} sku={r.sku} week={r.week}/>}
          <p>Net requirement = max(0, safety floor + gross requirements − opening free stock − scheduled receipts).
            Conditional closing balance assumes the proposed purchases arrive on time. Firm-only balance excludes every proposed purchase.</p>
          <Table label="Opening stock evidence" headers={['Physical stock at cutoff','External allocations','Safety floor']}
            rows={result.opening_inventory.filter(i => i.sku === r.sku).map(i => [i.on_hand,i.allocated,i.safety_stock])}/>
          <Table label="BOM and production pegging" headers={['FG / Work Order','Source','Production qty','BOM coefficient','Gross qty','UOM']}
            rows={result.pegging.filter(p => p.sku === r.sku && p.week === r.week).map(p => [p.work_order ?? p.finished,p.source,p.production_qty ?? 'Remaining firm requirements',p.factor ?? 'WO material row',p.qty,p.uom])}/>
        </div>)}
      </section>}
    </div>}
  </div>;
}
