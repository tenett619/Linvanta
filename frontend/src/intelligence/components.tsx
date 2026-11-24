import { useState, type ReactNode } from 'react';
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { KpiCard } from '../ui';
import type { Amount, Definition } from './api';

export const missing = 'Unavailable';
type Numeric = Amount | number | undefined;
export const number = (value: Numeric) => value == null ? missing : Number(value).toLocaleString('en-US', {maximumFractionDigits: 9});
export const percent = (value: Numeric) => value == null ? missing : new Intl.NumberFormat('en-US', {style: 'percent', maximumFractionDigits: 1}).format(Number(value));
export const money = (value: Numeric, currency: string, precision = 2) => value == null ? missing :
  new Intl.NumberFormat('en-US', {style: 'currency', currency, minimumFractionDigits: 2, maximumFractionDigits: precision}).format(Number(value));

export function Cards({items, definitions}: {items: {id: string; label: string; value: string | number; warning?: boolean}[]; definitions: Record<string, Definition>}) {
  return <div className="metrics sci-metrics">{items.map(({id, label, value, warning}) => {
    const definition = definitions[id === 'gl_credit' ? 'gl_debit_credit_reconciliation' : id];
    return <div key={label} className="sci-card">
      <KpiCard label={label} value={value} tone={warning ? 'warning' : 'default'}/>
      {definition && <details className="sci-definition"><summary aria-label={`Definition of ${label}`}>?</summary>
        <div><strong>{definition.definition}</strong><p>{definition.formula}</p><p>{definition.known_limitations}</p></div>
      </details>}
    </div>;
  })}</div>;
}

export type SeriesRow = {label: string; value: Numeric; second?: Numeric};
const axis = new Intl.NumberFormat('en-US', {notation: 'compact', maximumFractionDigits: 1});
export function Chart({title, rows, format = number, secondLabel, valueLabel = 'Value'}: {
  title: string; rows: SeriesRow[]; format?: (value: Numeric) => string; secondLabel?: string; valueLabel?: string;
}) {
  const [shown, setShown] = useState(true);
  const [second, setSecond] = useState(true);
  const valid = rows.filter(row => row.value != null || row.second != null);
  const plot = valid.slice(0, 10).map((row, i) => ({...row, key: i + 1, value: row.value == null ? null : Number(row.value),
    second: row.second == null ? null : Number(row.second)}));
  return <section className="panel sci-chart">
    <h2>{title}</h2>
    {valid.length === 0 ? <p className="muted">No values for the selected filters.</p> : <>
      {secondLabel && <div className="sci-series">
        <button aria-pressed={shown} onClick={() => setShown(!shown)}>{valueLabel}</button>
        <button aria-pressed={second} onClick={() => setSecond(!second)}>{secondLabel}</button>
      </div>}
      <div className="sci-plot" aria-label={title}>
        <ResponsiveContainer width="100%" height="100%" minWidth={0}>
          <BarChart data={plot} margin={{left: 0, right: 10, top: 6, bottom: 0}} accessibilityLayer>
            <CartesianGrid stroke="var(--line)" vertical={false}/>
            <XAxis dataKey="key" tickLine={false} fontSize={11} tickFormatter={key => {
              const label = plot[key - 1]?.label ?? '';
              return plot.length <= 4 ? label.length > 14 ? label.slice(0, 13) + '…' : label : String(key);
            }}/>
            <YAxis width={50} tickFormatter={value => axis.format(value)} tickLine={false} fontSize={11}/>
            <Tooltip labelFormatter={label => plot.find(row => row.key === label)?.label ?? label}
              formatter={value => format(Number(value))}/>
            {shown && <Bar name={valueLabel} dataKey="value" fill="var(--accent)" radius={[4, 4, 0, 0]} isAnimationActive={false}/>}
            {secondLabel && second && <Bar name={secondLabel} dataKey="second" fill="var(--chart-teal)" radius={[4, 4, 0, 0]} isAnimationActive={false}/>}
          </BarChart>
        </ResponsiveContainer>
      </div>
      <details className="sci-chart-data"><summary>{valid.length > 10 ? 'Show all data · chart shows first 10' : 'View chart data'}</summary>
        <ol>{valid.map(row => <li key={row.label}>
          {row.label}
          <strong>{format(row.value)}{secondLabel ? ` / ${format(row.second)}` : ''}</strong>
        </li>)}</ol>
      </details>
    </>}
  </section>;
}

type SortValue = string | number | null | undefined;
export type Column<Row> = {label: string; value: (row: Row) => SortValue; render?: (row: Row) => ReactNode; numeric?: boolean};

export function DataTable<Row>({title, rows, columns, rowId}: {title: string; rows: Row[]; columns: Column<Row>[]; rowId: (row: Row) => string}) {
  const [query, setQuery] = useState('');
  const [sort, setSort] = useState<{column: number; desc: boolean}>();
  const [page, setPage] = useState(1);
  const q = query.trim().toLowerCase();
  const matching = rows.filter(row => !q || columns.some(c => String(c.value(row) ?? '').toLowerCase().includes(q)));
  if (sort) {
    const column = columns[sort.column];
    matching.sort((a, b) => {
      const x = column.value(a), y = column.value(b);
      if (x == null) return y == null ? 0 : 1;
      if (y == null) return -1;
      const comparison = column.numeric ? Number(x) - Number(y) : String(x).localeCompare(String(y), 'en', {numeric: true});
      return sort.desc ? -comparison : comparison;
    });
  }
  const size = 8;
  const pages = Math.max(1, Math.ceil(matching.length / size));
  const current = Math.min(page, pages);
  return <section className="panel sci-table">
    <div className="sci-table-heading"><h2>{title}</h2>
      <label><span className="sci-sr">Search {title}</span><input type="search" placeholder="Search table" value={query}
        onChange={e => {setQuery(e.target.value); setPage(1);}}/></label>
    </div>
    {!matching.length ? <p role="status" className="muted">No matching records.</p> : <>
      <div className="table-wrap" role="region" aria-label={title} tabIndex={0}><table>
        <thead><tr>{columns.map((column, index) => <th key={column.label} scope="col"
          aria-sort={sort?.column === index ? sort.desc ? 'descending' : 'ascending' : undefined}>
          <button onClick={() => {setSort({column: index, desc: sort?.column === index && !sort.desc}); setPage(1);}}>
            {column.label}{sort?.column === index && <span aria-hidden="true">{sort.desc ? ' ↓' : ' ↑'}</span>}
          </button>
        </th>)}</tr></thead>
        <tbody>{matching.slice((current - 1) * size, current * size).map(row => <tr key={rowId(row)}>
          {columns.map(column => <td key={column.label}>{column.render ? column.render(row) : column.value(row) ?? '—'}</td>)}
        </tr>)}</tbody>
      </table></div>
      <div className="sci-pagination">
        <span role="status">{(current - 1) * size + 1}–{Math.min(current * size, matching.length)} of {matching.length}</span>
        <button disabled={current <= 1} onClick={() => setPage(current - 1)}>Previous</button>
        <button disabled={current >= pages} onClick={() => setPage(current + 1)}>Next</button>
      </div>
    </>}
  </section>;
}
