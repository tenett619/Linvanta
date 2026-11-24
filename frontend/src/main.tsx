import { useEffect, useState, type FormEvent } from 'react';
import { createRoot } from 'react-dom/client';
import { Alert, AppShell, Table } from './ui';
import { OverviewDashboard } from './OverviewDashboard';
import { Analyst } from './agent/Analyst';
import { InventoryPage } from './inventory/InventoryPage';
import { OlistAnalytics } from './olist/OlistAnalytics';
import { IntelligenceDashboard, pages, type Page } from './intelligence/Dashboard';
import type { Overview } from './overview-data';
import { Provenance, type Lineage } from './Provenance';
import { MrpPage } from './mrp/MrpPage';
import { OptimizationPage } from './optimization/OptimizationPage';
import './tokens.css';
import './style.css';

type Projection = {available: number; unfulfilled: number; first_shortage: string | null; fulfillment_pct: number};
type Result = {baseline: Projection; disrupted: Projection; extra_cost: number | null; horizon: number; assumptions: string; options: string[]; lineage: Lineage};

const workspaces = ['ERPNext', 'Manufacturing MRP', 'Inventory Optimization', 'Olist Analytics', 'Demo'] as const;
const demoTabs = ['总览', '供应商', '采购', '情景模拟'] as const;
const operationalTabs = [...Object.keys(pages) as Page[], 'Inventory Snapshot', 'AI Analyst'] as const;
const usd = new Intl.NumberFormat('en-US', {style: 'currency', currency: 'USD'});

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(path, options);
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(typeof body.detail === 'string' ? body.detail : '请求失败，请检查输入或重试。');
  }
  return response.json();
}

function Simulator({data}: {data: Overview}) {
  const [sku, setSku] = useState(data.inventory[0]?.sku ?? '');
  const [event, setEvent] = useState('supplier_delay');
  const [magnitude, setMagnitude] = useState(7);
  const [target, setTarget] = useState('');
  const [result, setResult] = useState<Result>();
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const candidates = event === 'shipment_delay'
    ? data.purchases.filter(row => row.sku === sku && row.eta && row.status !== '已收货').map(row => ({id: row.id, name: '采购单 #' + row.id}))
    : data.suppliers.filter(supplier => data.purchases.some(row => row.sku === sku && row.supplier === supplier.name && row.status !== '已收货'));
  const selected = target || String(candidates[0]?.id ?? '');
  const needsTarget = event !== 'demand_increase';

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError('');
    setResult(undefined);
    try {
      setResult(await request<Result>('/api/demo/scenario', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({sku, event, magnitude, target_id: needsTarget ? Number(selected) : null}),
      }));
    } catch (failure) {
      setError((failure as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return <>
    <form onSubmit={submit} className="panel">
      <fieldset disabled={busy} onChange={() => {setResult(undefined); setError('');}}>
        <label>产品<select value={sku} onChange={e => {setSku(e.target.value); setTarget('');}}>
          {[...new Set(data.inventory.map(row => row.sku))].map(value => <option key={value}>{value}</option>)}
        </select></label>
        <label>中断事件<select value={event} onChange={e => {setEvent(e.target.value); setTarget('');}}>
          <option value="supplier_delay">供应商交付延期</option>
          <option value="shipment_delay">运输延期</option>
          <option value="demand_increase">需求增加</option>
        </select></label>
        {needsTarget && <label>影响对象<select value={selected} onChange={e => setTarget(e.target.value)}>
          {candidates.length === 0 && <option value="">无可用对象</option>}
          {candidates.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
        </select></label>}
        <label>{needsTarget ? '延期天数' : '需求增幅（%）'}<input required type="number" min="1" max="100" value={magnitude || ''} onChange={e => setMagnitude(Number(e.target.value))} /></label>
        <button type="submit" disabled={needsTarget && !selected}>{busy ? '计算中…' : '运行模拟'}</button>
      </fieldset>
    </form>
    {error && <p role="alert">{error}</p>}
    {result && <section className="results" aria-live="polite">
      <h2>{result.horizon} 天模拟结果</h2>
      <Provenance value={result.lineage}/>
      <Table headers={['情景', '期末库存', '未履约件数', '首次缺货', '履约率']} rows={
        [result.baseline, result.disrupted].map((item, index) => [index ? '中断' : '基准', item.available, item.unfulfilled, item.first_shortage ?? '无', item.fulfillment_pct + '%'])
      } />
      <div className="panel"><h3>应对选项</h3>
        <p>估算额外加急成本：{result.extra_cost === null ? '缺少价格数据' : usd.format(result.extra_cost)}</p>
        <ul>{result.options.map(option => <li key={option}>{option}</li>)}</ul>
        <p className="muted">{result.assumptions} 模拟结果仅供比较。</p>
      </div>
    </section>}
  </>;
}

function DemoWorkspace({tab}: {tab: typeof demoTabs[number]}) {
  const [data, setData] = useState<Overview>();
  const [error, setError] = useState('');
  useEffect(() => {
    const controller = new AbortController();
    request<Overview>('/api/demo/overview', {signal: controller.signal})
      .then(value => {if (!controller.signal.aborted) setData(value);})
      .catch(failure => {if (!controller.signal.aborted) setError(failure.message);});
    return () => controller.abort();
  }, []);
  return <div className="overview">
    {tab !== '总览' && <h1>{tab}</h1>}
    {data && <Provenance value={data.lineage}/>}
    {error && <Alert tone="error">{error}</Alert>}
    {!data && !error && <p role="status">正在加载模拟数据…</p>}
    {data && tab === '总览' && <OverviewDashboard data={data} />}
    {data && tab === '供应商' && <Table headers={['供应商', '所在地', '交期（天）', '采购单价（USD）', '按时 / 已收货', '逾期待收货']} rows={
      data.suppliers.map(row => [row.name, row.location, row.lead_days, Object.entries(row.prices).map(([code, price]) => code + ' ' + usd.format(price)).join(' · '), row.received_count ? row.on_time_count + ' / ' + row.received_count : '暂无样本', row.overdue_open])
    } />}
    {data && tab === '采购' && <Table headers={['采购单', '供应商', 'SKU', '数量', '单价', '承诺交期', '运输预计到达', '状态']} rows={
      data.purchases.map(row => ['#' + row.id, row.supplier, row.sku, row.quantity, usd.format(row.unit_price), row.due, row.eta ?? '—', row.status])
    } />}
    {data && tab === '情景模拟' && <Simulator data={data} />}
  </div>;
}

function App() {
  const [workspace, setWorkspace] = useState<typeof workspaces[number]>('Demo');
  const [operational, setOperational] = useState<typeof operationalTabs[number]>('Overview');
  const [demo, setDemo] = useState<typeof demoTabs[number]>('总览');
  const navigation = workspace === 'ERPNext' ? <nav className="sci-navigation" aria-label="ERPNext views">
    {operationalTabs.map(page => <button key={page} aria-current={page === operational ? 'page' : undefined}
      onClick={() => setOperational(page)}>{page}</button>)}
  </nav> : workspace === 'Demo' ? <nav className="sci-navigation" aria-label="Demo views">
    {demoTabs.map(page => <button key={page} aria-current={page === demo ? 'page' : undefined}
      onClick={() => setDemo(page)}>{page}</button>)}
  </nav> : undefined;

  return <AppShell pages={workspaces} active={workspace} onNavigate={setWorkspace} navigation={navigation}
    source={workspace === 'ERPNext' ? 'Published ERPNext data' : workspace === 'Manufacturing MRP' ? 'SYNTHETIC manufacturing planning' : workspace === 'Inventory Optimization' ? 'SYNTHETIC inventory policies' : workspace === 'Olist Analytics' ? 'Historical Olist data' : 'Synthetic demo data'}>
    {workspace === 'Inventory Optimization' ? <OptimizationPage/> :
      workspace === 'Manufacturing MRP' ? <MrpPage/> :
      workspace === 'Olist Analytics' ? <OlistAnalytics/> :
      workspace === 'Demo' ? <DemoWorkspace tab={demo}/> :
      operational === 'AI Analyst' ? <Analyst/> :
      operational === 'Inventory Snapshot' ? <InventoryPage/> :
      <IntelligenceDashboard page={operational}/>}
  </AppShell>;
}

createRoot(document.getElementById('root')!).render(<App />);
