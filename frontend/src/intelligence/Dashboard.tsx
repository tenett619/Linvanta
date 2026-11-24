import { useEffect, useState } from 'react';
import { Alert } from '../ui';
import { Provenance, Quality } from '../Provenance';
import { defaults, fetchData, fetchDefinitions, fetchOptions, type Data, type Definition, type Filters, type Options } from './api';
import { FinancialPage, InventoryAnalytics, Overview, ProcurementPage, SuppliersPage } from './pages';
import './dashboard.css';

export const pages = {
  Overview: {title: 'Supply Chain Overview', view: Overview},
  Procurement: {title: 'Procurement Analytics', view: ProcurementPage},
  Suppliers: {title: 'Supplier Intelligence', view: SuppliersPage},
  Inventory: {title: 'Inventory Intelligence', view: InventoryAnalytics},
  Financial: {title: 'Financial Analytics', view: FinancialPage},
};
export type Page = keyof typeof pages;
const labels: Record<keyof Filters, string> = {company: 'Company', snapshot_id: 'Snapshot', supplier: 'Supplier', item: 'Item / SKU', warehouse: 'Warehouse', date_from: 'From', date_to: 'Through'};
const optional = (['supplier', 'item', 'warehouse'] as const);

function FilterBar({filters, options, update}: {filters: Filters; options?: Options; update: (f: Filters) => void}) {
  const [draft, setDraft] = useState(filters);
  const datesInvalid = !!(draft.date_from && draft.date_to && draft.date_from > draft.date_to);
  const set = (key: keyof Filters, value: string) => setDraft(current => ({
    ...current, ...(key === 'company' ? {snapshot_id: ''} : {}),
    ...(key === 'company' || key === 'snapshot_id' ? {supplier: '', item: '', warehouse: ''} : {}), [key]: value,
  }));
  const sameScope = draft.company === filters.company && draft.snapshot_id === filters.snapshot_id;
  return <form className="panel sci-filters" aria-label="Analytics filters" onSubmit={e => {e.preventDefault(); if (!datesInvalid) update(draft);}}>
    <fieldset>
      <label>Company<select value={draft.company} onChange={e => set('company', e.target.value)}>
        <option value="">Latest published company</option>
        {[...new Set([draft.company, ...(options?.companies ?? [])])].filter(Boolean).map(name => <option key={name}>{name}</option>)}
      </select></label>
      <label>Analytics snapshot<select value={draft.snapshot_id} onChange={e => set('snapshot_id', e.target.value)} disabled={!options}>
        <option value="">Latest successful</option>
        {options?.snapshots.filter(r => !draft.company || r.company === draft.company).map(r => <option key={r.id} value={r.id}>Snapshot {r.id}</option>)}
      </select></label>
      {optional.map((key, index) => {
        const choices = sameScope ? options?.[(['suppliers', 'items', 'warehouses'] as const)[index]] : undefined;
        return <label key={key}>{labels[key]}<select value={draft[key]} disabled={!choices} onChange={e => set(key, e.target.value)}>
          <option value="">All</option>
          {draft[key] && !choices?.some(row => row.value === draft[key]) && <option>{draft[key]}</option>}
          {choices?.map(row => <option key={row.value} value={row.value}>{key === 'item' ? `${row.value} · ${row.label}` : row.value}</option>)}
        </select></label>;
      })}
      <label>From<input type="date" value={draft.date_from} onChange={e => set('date_from', e.target.value)}/></label>
      <label>Through<input type="date" value={draft.date_to} onChange={e => set('date_to', e.target.value)}/></label>
    </fieldset>
    <div className="sci-actions">
      <button type="submit" className="sci-primary" disabled={datesInvalid || JSON.stringify(draft) === JSON.stringify(filters)}>Apply filters</button>
      <button type="button" onClick={() => {setDraft(defaults); update(defaults);}}>Clear all filters</button>
    </div>
    {datesInvalid && <Alert tone="error">The start date must be on or before the end date.</Alert>}
  </form>;
}

export function IntelligenceDashboard({page}: {page: Page}) {
  const [filters, setFilters] = useState(defaults);
  const [options, setOptions] = useState<Options>();
  const [optionError, setOptionError] = useState('');
  const [definitions, setDefinitions] = useState<Record<string, Definition>>({});
  const [definitionError, setDefinitionError] = useState('');
  const [retry, setRetry] = useState(0);
  const [result, setResult] = useState<{key: string; data?: Data; error?: string}>();
  const key = JSON.stringify(filters);
  const {company, snapshot_id} = filters;
  const current = result?.key === key ? result : undefined;
  const snapshot = current?.data?.snapshot;
  const update = (next: Filters) => {
    if (JSON.stringify(next) === key) return;
    if (next.company !== company || next.snapshot_id !== snapshot_id) {setOptions(undefined); setOptionError('');}
    setFilters(next);
  };
  useEffect(() => {
    const abort = new AbortController();
    fetchOptions({company, snapshot_id}, abort.signal).then(value => {
      if (!abort.signal.aborted) {setOptions(value); setOptionError('');}
    }).catch(error => {if (!abort.signal.aborted) setOptionError(error.message);});
    return () => abort.abort();
  }, [company, snapshot_id, retry]);
  useEffect(() => {
    const abort = new AbortController();
    fetchDefinitions(abort.signal).then(value => {
      if (!abort.signal.aborted) {setDefinitions(value.definitions); setDefinitionError('');}
    }).catch(error => {if (!abort.signal.aborted) setDefinitionError(error.message);});
    return () => abort.abort();
  }, [retry]);
  useEffect(() => {
    const abort = new AbortController();
    fetchData(filters, abort.signal).then(data => {
      if (!abort.signal.aborted) setResult({key, data});
    }).catch(error => {if (!abort.signal.aborted) setResult({key, error: error.message});});
    return () => abort.abort();
  }, [filters, key, retry]);
  const retryLoad = () => {setResult(undefined); setRetry(value => value + 1);};
  const {title, view: View} = pages[page];
  return <div className="sci">
    <header className="sci-heading">
      <div><h1>{title}</h1><p>ERPNext manufacturing analytics</p></div>
      {snapshot && <div className="sci-snapshot" aria-label="Snapshot metadata">
        <strong>Snapshot {snapshot.snapshot_id} · {snapshot.currency}</strong>
        <span>{snapshot.company}</span>
        <time dateTime={snapshot.extracted_at}>Extracted {new Date(snapshot.extracted_at).toISOString().replace('T', ' ').slice(0, 19)} UTC</time>
        {!snapshot.is_latest && <span>Historical snapshot</span>}
      </div>}
    </header>
    <FilterBar key={key} filters={filters} options={options} update={update}/>
    <div className="sci-active" aria-label="Active filters">
      {Object.entries(filters).filter(([, value]) => value).map(([field, value]) => <span className="badge" key={field}>{labels[field as keyof Filters]} · {value}</span>)}
      {!snapshot_id && <span className="badge">Latest successful snapshot</span>}
      {current?.data && <span className="muted">Fulfillment as of {current.data.fulfillment_as_of}</span>}
    </div>
    {snapshot && options && snapshot.snapshot_id !== options.snapshot_id && <Alert tone="warning">
      Filter options and metrics came from different analytics snapshots. Reload before changing filters.
      {' '}<button onClick={retryLoad}>Reload snapshot</button>
    </Alert>}
    {(optionError || definitionError) && !current?.error && <Alert tone="warning">
      {optionError ? `Filter options: ${optionError}` : 'KPI definitions could not be loaded.'} <button onClick={retryLoad}>Retry</button>
    </Alert>}
    {current?.error ? <Alert tone="error">{current.error} <button onClick={retryLoad}>Retry</button></Alert> :
      !current?.data ? <div role="status" aria-label="Loading analytics" className="metrics sci-skeleton">
        {Array.from({length: 6}, (_, n) => <div className="kpi-card" key={n} aria-hidden="true"/>)}
      </div> : <>
        <Provenance value={current.data.lineage}/>
        <Quality groups={current.data.data_quality}/>
        {Object.keys(definitions).length > 0 && <details className="panel sci-glossary"><summary>KPI definitions</summary>
          <dl>{Object.entries(definitions).map(([name, def]) => <div key={name}><dt>{name.replaceAll('_', ' ')}</dt>
            <dd>{def.definition}. {def.formula}. {def.known_limitations}</dd></div>)}</dl>
        </details>}
        <View key={key} data={current.data} definitions={definitions} selectSupplier={supplier => update({...filters, supplier})}/>
      </>}
  </div>;
}
