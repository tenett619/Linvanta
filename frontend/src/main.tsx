import { useEffect, useState, type FormEvent } from 'react';
import { createRoot } from 'react-dom/client';
import { Alert, AppShell, Table } from './ui';
import { LanguageSelector, LocaleProvider, useLocale } from './i18n/LocaleProvider';
import { demoKey, demoLabel, receivedStatus } from './i18n/demo-text';
import type { MessageKey } from './i18n/messages';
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
const demoTabs = ['overview', 'suppliers', 'procurement', 'scenario'] as const;
const operationalTabs = [...Object.keys(pages) as Page[], 'Inventory Snapshot', 'AI Analyst'] as const;

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(path, options);
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(typeof body.detail === 'string' ? body.detail : 'Request failed');
  }
  return response.json();
}

function Simulator({data}: {data: Overview}) {
  const {t, number, date, money, percent} = useLocale();
  const [sku, setSku] = useState(data.inventory[0]?.sku ?? '');
  const [event, setEvent] = useState('supplier_delay');
  const [magnitude, setMagnitude] = useState(7);
  const [target, setTarget] = useState('');
  const [result, setResult] = useState<Result>();
  const [error, setError] = useState<MessageKey>();
  const [busy, setBusy] = useState(false);
  const candidates = event === 'shipment_delay'
    ? data.purchases.filter(row => row.sku === sku && row.eta && row.status !== receivedStatus).map(row => ({id: row.id, name: t('orderReference', {id: String(row.id)})}))
    : data.suppliers.filter(supplier => data.purchases.some(row => row.sku === sku && row.supplier === supplier.name && row.status !== receivedStatus));
  const selected = target || String(candidates[0]?.id ?? '');
  const needsTarget = event !== 'demand_increase';

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(undefined);
    setResult(undefined);
    try {
      setResult(await request<Result>('/api/demo/scenario', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({sku, event, magnitude, target_id: needsTarget ? Number(selected) : null}),
      }));
    } catch (failure) {
      setError(demoKey((failure as Error).message, 'scenarioError'));
    } finally {
      setBusy(false);
    }
  }

  const assumptions = result && demoKey(result.assumptions);
  if (!sku) return <Alert tone="neutral">{t('noScenarioProducts')}</Alert>;

  return <>
    <form onSubmit={submit} className="panel">
      <fieldset disabled={busy} onChange={() => {setResult(undefined); setError(undefined);}}>
        <label>{t('product')}<select value={sku} onChange={e => {setSku(e.target.value); setTarget('');}}>
          {[...new Set(data.inventory.map(row => row.sku))].map(value => <option key={value}>{value}</option>)}
        </select></label>
        <label>{t('event')}<select value={event} onChange={e => {setEvent(e.target.value); setTarget('');}}>
          <option value="supplier_delay">{t('supplierDelay')}</option>
          <option value="shipment_delay">{t('shipmentDelay')}</option>
          <option value="demand_increase">{t('demandIncrease')}</option>
        </select></label>
        {needsTarget && <label>{t('target')}<select value={selected} onChange={e => setTarget(e.target.value)}>
          {candidates.length === 0 && <option value="">{t('noTarget')}</option>}
          {candidates.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
        </select></label>}
        <label>{t(needsTarget ? 'delayDays' : 'increasePercent')}<input required type="number" min="1" max="100" value={magnitude || ''} onChange={e => setMagnitude(Number(e.target.value))} /></label>
        <button type="submit" disabled={needsTarget && !selected}>{t(busy ? 'calculating' : 'runSimulation')}</button>
      </fieldset>
    </form>
    {error && <Alert tone="error">{t(error)}</Alert>}
    {result && <section className="results" aria-live="polite">
      <h2>{t('horizon', {count: number(result.horizon)})}</h2>
      <Provenance value={result.lineage}/>
      <Table headers={(['case', 'closingInventory', 'unfulfilled', 'firstShortage', 'fulfillment'] as const).map(key => t(key))} rows={
        [result.baseline, result.disrupted].map((item, index) => [t(index ? 'disrupted' : 'baseline'), number(item.available), number(item.unfulfilled),
          item.first_shortage ? date(item.first_shortage) : t('none'), percent(item.fulfillment_pct / 100)])
      } />
      <div className="panel"><h3>{t('responseOptions')}</h3>
        <p>{t('expediteCost')} · {result.extra_cost === null ? t('noPrices') : money(result.extra_cost)}</p>
        <ul>{result.options.map(option => <li key={option}>{demoLabel(t, option, 'followUp')}</li>)}</ul>
        <p className="muted">{assumptions && <> {t(assumptions)}</>} {t('scenarioDisclosure')}</p>
      </div>
    </section>}
  </>;
}

function DemoWorkspace({tab}: {tab: typeof demoTabs[number]}) {
  const {t, number, money, date} = useLocale();
  const headers = (...keys: MessageKey[]) => keys.map(key => t(key));
  const [data, setData] = useState<Overview>();
  const [error, setError] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    request<Overview>('/api/demo/overview', {signal: controller.signal})
      .then(value => {if (!controller.signal.aborted) setData(value);})
      .catch(() => {if (!controller.signal.aborted) setError(true);});
    return () => controller.abort();
  }, []);
  return <div className="overview">
    {tab !== 'overview' && <h1>{t(tab === 'suppliers' ? 'supplierAnalytics' : tab)}</h1>}
    {data && <Provenance value={data.lineage}/>}
    {error && <Alert tone="error">{t('loadError')}</Alert>}
    {!data && !error && <p role="status">{t('loading')}</p>}
    {data && tab === 'overview' && <OverviewDashboard data={data} />}
    {data && tab === 'suppliers' && (data.suppliers.length ? <Table
      headers={headers('supplier', 'location', 'leadTime', 'priceUsd', 'onTime', 'overdueOpen')}
      rows={data.suppliers.map(row => [row.name, demoLabel(t, row.location), number(row.lead_days),
        Object.entries(row.prices).map(([code, price]) => code + ' ' + money(price)).join(' · ') || '—',
        row.received_count ? number(row.on_time_count) + ' / ' + number(row.received_count) : t('noSamples'),
        number(row.overdue_open)])} /> : <Alert tone="neutral">{t('noSuppliers')}</Alert>)}
    {data && tab === 'procurement' && (data.purchases.length ? <Table
      headers={headers('purchaseOrder', 'supplier', 'sku', 'quantity', 'unitPrice', 'due', 'eta', 'status')}
      rows={data.purchases.map(row => ['#' + row.id, row.supplier, row.sku, number(row.quantity),
        money(row.unit_price), date(row.due), row.eta ? date(row.eta) : '—',
        demoLabel(t, row.status, 'unknownStatus')])} /> : <Alert tone="neutral">{t('noOrders')}</Alert>)}
    {data && tab === 'scenario' && <Simulator data={data} />}
  </div>;
}

const sourceKeys = {ERPNext: 'erpSource', 'Manufacturing MRP': 'mrpSource',
  'Inventory Optimization': 'inventorySource', 'Olist Analytics': 'olistSource', Demo: 'demoData'} as const;

function App() {
  const {t} = useLocale();
  const [workspace, setWorkspace] = useState<typeof workspaces[number]>('Demo');
  const [operational, setOperational] = useState<typeof operationalTabs[number]>('Overview');
  const [demo, setDemo] = useState<typeof demoTabs[number]>('overview');
  const navigation = workspace === 'ERPNext' ? <nav className="sci-navigation" aria-label="ERPNext views">
    {operationalTabs.map(page => <button key={page} aria-current={page === operational ? 'page' : undefined}
      onClick={() => setOperational(page)}>{page}</button>)}
  </nav> : workspace === 'Demo' ? <nav className="sci-navigation" aria-label={t('demoViews')}>
    {demoTabs.map(page => <button key={page} aria-current={page === demo ? 'page' : undefined}
      onClick={() => setDemo(page)}>{t(page)}</button>)}
  </nav> : undefined;

  return <AppShell pages={workspaces} active={workspace} onNavigate={setWorkspace} navigation={navigation}
    pageLabel={page => page === 'Demo' ? t('demo') : page} navLabel={t('workspaces')}
    tagline={t('brand')} controls={<LanguageSelector/>} source={t(sourceKeys[workspace])}>
    {workspace === 'Inventory Optimization' ? <OptimizationPage/> :
      workspace === 'Manufacturing MRP' ? <MrpPage/> :
      workspace === 'Olist Analytics' ? <OlistAnalytics/> :
      workspace === 'Demo' ? <DemoWorkspace tab={demo}/> :
      operational === 'AI Analyst' ? <Analyst/> :
      operational === 'Inventory Snapshot' ? <InventoryPage/> :
      <IntelligenceDashboard page={operational}/>}
  </AppShell>;
}

createRoot(document.getElementById('root')!).render(<LocaleProvider><App /></LocaleProvider>);
