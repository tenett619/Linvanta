import { useEffect, useState, type ReactNode } from 'react';
import { Alert, KpiCard, Table } from '../ui';
import { Provenance, Quality } from '../Provenance';
import { Chart } from './Charts';
import { FilterBar } from './FilterBar';
import { fetchOlist, type Delivery, type Filters, type Freight, type Options, type Results } from './api';
import './olist.css';

const pages = [
  ['overview', 'Overview'], ['delivery-performance', 'Delivery Performance'], ['freight', 'Freight Analytics'],
  ['sellers', 'Seller Performance'], ['geography', 'Geographic Analysis'],
] as const;
type Page = keyof Results;

const whole = new Intl.NumberFormat('en-US');
const decimal = new Intl.NumberFormat('en-US', {maximumFractionDigits: 2});
const currency = new Intl.NumberFormat('en-US', {style: 'currency', currency: 'BRL', currencyDisplay: 'code'});
const compactCurrency = new Intl.NumberFormat('en-US', {style: 'currency', currency: 'BRL',
  currencyDisplay: 'code', notation: 'compact', maximumFractionDigits: 1});
const percent = new Intl.NumberFormat('en-US', {style: 'percent', maximumFractionDigits: 2});
const integer = (value: number) => whole.format(value);
const ratio = (value: number | null) => value === null ? '—' : percent.format(value);
const brl = (value: string | number | null) => value === null ? '—' : currency.format(Number(value));
const days = (value: number | null) => value === null ? '—' : decimal.format(value) + ' days';

function Metrics({items}: {items: [string, string | number][]}) {
  return <div className="metrics">{items.map(([label, value]) =>
    <KpiCard key={label} label={label} value={value} />
  )}</div>;
}

function Panel({title, note, children}: {title: string; note?: string; children: ReactNode}) {
  return <section className="panel"><h2>{title}</h2>{note && <p className="muted">{note}</p>}{children}</section>;
}

function Empty({children}: {children: ReactNode}) {
  return <Alert tone="neutral">{children}</Alert>;
}

function DeliveryMetrics({data}: {data: Delivery}) {
  return <Metrics items={[
    ['Total orders', integer(data.total_orders)], ['Delivered orders', integer(data.delivered_orders)],
    ['Eligible deliveries', integer(data.eligible_orders)], ['On-time deliveries', integer(data.on_time_orders)],
    ['On-time rate', ratio(data.on_time_rate)], ['Average delivery time', days(data.avg_delivery_days)],
    ['Average delivery delay', days(data.avg_delay_days)],
  ]} />;
}

function FreightMetrics({data}: {data: Freight}) {
  return <Metrics items={[
    ['Recorded freight', brl(data.freight_brl)], ['Item product value', brl(data.product_value_brl)],
    ['Freight / product value', ratio(data.freight_to_product_value_ratio)], ['Order item rows', integer(data.item_rows)],
  ]} />;
}

function Exclusions({data}: {data: Delivery}) {
  return <p className="muted olist-note">
    Delivery KPI exclusions · {integer(data.excluded_delivery_timestamp)} missing or invalid actual/estimated dates
    {' · '}{integer(data.excluded_purchase_timestamp)} missing or invalid purchase dates
    {' · '}{integer(data.excluded_delivery_chronology)} invalid delivery chronology
  </p>;
}

function StatePanel({title, rows, note}: {title: string; rows: Results['geography']['customer_states']; note: string}) {
  return <Panel title={title} note={note}>
    {rows.length ? <>
      <Chart label="Orders" data={rows.slice(0, 10).map(row => ({label: row.state, value: row.total_orders}))} format={integer} />
      <Table label={title} headers={['State', 'Orders', 'Delivered', 'Eligible', 'On-time rate']}
        rows={rows.map(row => [row.state, integer(row.total_orders), integer(row.delivered_orders),
          integer(row.eligible_orders), ratio(row.on_time_rate)])} />
    </> : <Empty>No states match these filters.</Empty>}
  </Panel>;
}

function PageContent({result, offset, setOffset, error}: {
  result: { [K in Page]: {page: K; data: Results[K]} }[Page];
  offset: number;
  setOffset: (offset: number) => void;
  error: string;
}) {
  switch (result.page) {
    case 'overview': {
      const {delivery, freight, reviews, order_months, missing_months, order_statuses, product_categories} = result.data;
      const months = [...order_months.map(row => ({label: row.month, value: row.orders})),
        ...missing_months.map(month => ({label: month, value: null}))]
        .sort((a, b) => a.label.localeCompare(b.label));
      if (!delivery.total_orders) return <Empty>No orders match these filters.</Empty>;
      return <>
        <DeliveryMetrics data={delivery} />
        <Exclusions data={delivery} />
        <Panel title="Orders by purchase month" note="Counts distinct orders in each selected status cohort. Edge months can be partial. Gaps have no matching records.">
          {months.length ? <Chart label="Recorded orders by purchase month" variant="line" data={months} format={integer}/>
            : <Empty>No purchase dates match these filters.</Empty>}
          {missing_months.length > 0 && <p className="muted">Months with no matching records: {missing_months.join(', ')}</p>}
          <details><summary>Monthly order counts</summary>
            <Table label="Monthly order counts" headers={['Month', 'Recorded orders']}
              rows={months.map(row => [row.label, row.value == null ? 'No matching records' : integer(row.value)])}/>
          </details>
        </Panel>
        <Panel title="Order status distribution" note="Order status from the published historical dataset.">
          <Chart label="Orders by status" data={order_statuses.map(row => ({label: row.status ?? 'Unknown', value: row.orders}))} format={integer}/>
        </Panel>
        <Panel title="Product categories" note="Order item rows grouped by category. An order can contain more than one category.">
          {product_categories.length ? <>
            <Chart label="Item rows in the top 10 categories" data={product_categories.slice(0, 10).map(row =>
              ({label: row.category?.replaceAll('_', ' ') ?? 'Unknown', value: row.item_rows}))} format={integer}/>
            <details><summary>All category counts</summary><Table label="All category counts"
              headers={['Category', 'Item rows', 'Associated orders']}
              rows={product_categories.map(row => [row.category?.replaceAll('_', ' ') ?? 'Unknown',
                integer(row.item_rows), integer(row.associated_orders)])}/></details>
          </> : <Empty>No order items match these filters.</Empty>}
        </Panel>
        <FreightMetrics data={freight} />
        <Panel title="Review score distribution" note="One observation per review and order pair.">
          {reviews.length ? <Chart label="Reviews" format={integer}
            data={reviews.map(row => ({label: row.review_score === null ? 'Missing' : String(row.review_score), value: row.review_rows}))} />
            : <Empty>No reviews match these filters.</Empty>}
        </Panel>
      </>;
    }
    case 'delivery-performance': {
      const {summary, months} = result.data;
      if (!summary.total_orders) return <Empty>No orders match these filters.</Empty>;
      return <>
        <DeliveryMetrics data={summary} />
        <Exclusions data={summary} />
        <Panel title="On-time delivery by purchase month" note="Delivered on or before the estimated calendar date.">
          {months.some(month => month.on_time_rate !== null)
            ? <Chart label="On-time rate" variant="line" domain={[0, 1]} format={ratio}
                data={months.map(row => ({label: row.month, value: row.on_time_rate}))} />
            : <Empty>No eligible deliveries match these filters.</Empty>}
        </Panel>
        <Panel title="Delivery time by purchase month">
          {months.some(month => month.avg_delivery_days !== null)
            ? <Chart label="Average delivery time" variant="line" format={days}
                data={months.map(row => ({label: row.month, value: row.avg_delivery_days}))} />
            : <Empty>No eligible deliveries match these filters.</Empty>}
        </Panel>
      </>;
    }
    case 'freight': {
      const {summary, months} = result.data;
      if (!summary.item_rows) return <Empty>No order items match these filters.</Empty>;
      return <>
        <FreightMetrics data={summary} />
        <Panel title="Recorded freight by purchase month" note="Freight summed once per matching order item.">
          <Chart label="Recorded freight" variant="line" format={brl} formatAxis={value => compactCurrency.format(value)}
            data={months.map(row => ({label: row.month, value: row.freight_brl === null ? null : Number(row.freight_brl)}))} />
        </Panel>
        <Panel title="Freight relative to product value">
          <Chart label="Freight / product value" variant="line" format={ratio}
            data={months.map(row => ({label: row.month, value: row.freight_to_product_value_ratio}))} />
        </Panel>
      </>;
    }
    case 'sellers': {
      const {items, total, limit} = result.data;
      if (!total) return <Empty>No sellers match these filters.</Empty>;
      const currentOffset = result.data.offset;
      const waiting = offset !== currentOffset;
      const previousUnavailable = waiting || currentOffset === 0;
      const nextUnavailable = waiting || currentOffset + limit >= total;
      return <Panel title="Seller-associated orders" note="Delivery is measured at order level. An order can be associated with multiple sellers.">
        <Table label="Seller performance results" headers={['Seller ID', 'State', 'Orders', 'Delivered', 'Eligible', 'On-time rate', 'Avg. delivery']}
          rows={items.map(row => [<code>{row.seller_id}</code>, row.seller_state, integer(row.total_orders),
            integer(row.delivered_orders), integer(row.eligible_orders), ratio(row.on_time_rate), days(row.avg_delivery_days)])} />
        <div className="olist-pagination">
          <span role="status">{waiting && !error ? 'Loading sellers…' :
            `${integer(currentOffset + 1)}–${integer(currentOffset + items.length)} of ${integer(total)} sellers`}</span>
          <button type="button" className="olist-secondary" aria-disabled={previousUnavailable}
            onClick={() => {if (!previousUnavailable) setOffset(Math.max(0, currentOffset - limit));}}>Previous</button>
          <button type="button" className="olist-secondary" aria-disabled={nextUnavailable}
            onClick={() => {if (!nextUnavailable) setOffset(currentOffset + limit);}}>Next</button>
        </div>
      </Panel>;
    }
    case 'geography':
      return <div className="olist-split">
        <StatePanel title="Customer destinations" rows={result.data.customer_states} note="Top 10 states by order count. Each order has one customer state." />
        <StatePanel title="Seller origins" rows={result.data.seller_states} note="Top 10 states by associated orders. A multi-state order appears once per seller state." />
      </div>;
  }
}

type Result = Parameters<typeof PageContent>[0]['result'];

export function OlistAnalytics() {
  const [page, setPage] = useState<Page>('overview');
  const [options, setOptions] = useState<Options>();
  const [filters, setFilters] = useState<Filters>({});
  const [offset, setOffset] = useState(0);
  const [result, setResult] = useState<Result>();
  const [error, setError] = useState('');
  const [optionsError, setOptionsError] = useState('');
  const [revision, setRevision] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    setOptionsError('');
    fetchOlist<Options>('filters', {}, controller.signal).then(setOptions).catch(failure => {
      if (!controller.signal.aborted) setOptionsError(failure.message);
    });
    return () => controller.abort();
  }, [revision]);

  useEffect(() => {
    const controller = new AbortController();
    setError('');
    fetchOlist<Results[Page]>(page, {...filters, ...(page === 'sellers' ? {offset} : {})}, controller.signal)
      .then(data => {if (!controller.signal.aborted) setResult({page, data} as Result);})
      .catch(failure => {
        if (!controller.signal.aborted) setError(failure.message);
      });
    return () => controller.abort();
  }, [page, filters, offset, revision]);

  const retry = () => {setOptions(undefined); setResult(undefined); setRevision(value => value + 1);};
  const current = result?.page === page ? result : undefined;
  const changedSource = current && options && current.data.lineage.snapshot_id !== options.lineage.snapshot_id;

  return <div className="olist-workspace" lang="en">
    <header className="olist-heading">
      <h1>E-commerce Logistics Analytics</h1>
      <p className="muted">Historical Brazilian marketplace data</p>
    </header>
    <nav className="olist-nav" aria-label="E-commerce analytics views">
      {pages.map(([key, label]) => <button key={key} type="button" aria-current={page === key ? 'page' : undefined}
        onClick={() => {
          if (key === page) return;
          setResult(undefined);
          setPage(key);
          setOffset(0);
        }}>{label}</button>)}
    </nav>
    {options && <Provenance value={options.lineage}/>}
    {options && <FilterBar options={options} onApply={values => {
      setResult(undefined);
      setOffset(0);
      setFilters({...values});
    }} />}
    {!options && !optionsError && <p className="muted" role="status">Loading filter options…</p>}
    {optionsError && <Alert tone="error">{optionsError} <button type="button" onClick={retry}>Retry</button></Alert>}
    {error && !optionsError && <Alert tone="error">{error} <button type="button" onClick={retry}>Retry</button></Alert>}
    {!result && !error && !optionsError && <p className="muted" role="status">Loading analytics…</p>}
    {changedSource ? <Alert tone="warning">The marketplace dataset changed during loading. Reload to use one dataset.
      {' '}<button onClick={retry}>Reload dataset</button></Alert> : current && <>
      <Provenance value={current.data.lineage}/>
      {current.page === 'overview' && <Quality groups={{'Order coverage': current.data.data_quality}}/>}
      <PageContent result={current} offset={offset} setOffset={setOffset} error={error}/>
    </>}
  </div>;
}
