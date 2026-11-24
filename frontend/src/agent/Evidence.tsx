export type Coverage = {
  total: number; returned: number; omitted: number; offset: number; next_offset: number | null;
  unit: string; eligibility?: string; eligible?: number; ineligible?: number;
  unknown_outstanding?: number; unknown_stock?: number;
};
export type Source = {
  source: 'erpnext_inventory' | 'erpnext_analytics'; company: string; snapshot_id: number;
  extracted_at: string; currency: string; stale?: boolean; age_seconds?: number; filters?: Record<string, unknown>;
};
type Supplier = {
  supplier: string; name: string; orders: number;
  final_rate: string | null; final_on_time: number; final_samples: number;
  first_rate: string | null; first_on_time: number; first_samples: number;
  reliability: string | null; reliable_lines: number; matured_samples: number;
  lead_days: string | null; lead_samples: number;
};
type PurchaseLine = {
  line: string; po: string; sku: string; warehouse: string; supplier: string; due: string | null; overdue: boolean;
  outstanding: string; actual: string | null; projected: string | null; unreserved: string | null;
  order_uom: string | null; stock_uom: string | null; zero_stock: boolean;
};
type Risk = PurchaseLine & {
  tier: number; reason: string; action: string; supplier_final_on_time: number; supplier_final_samples: number;
};
type SectionBase = {summary: string; coverage: Coverage; source: Source};
export type Section = SectionBase & (
  {kind: 'suppliers'; rows: Supplier[]} |
  {kind: 'open_orders' | 'zero_stock'; rows: PurchaseLine[]; as_of: string; note: string} |
  {kind: 'risks'; rows: Risk[]; as_of: string; note: string}
);

function quantity(value: string | null, unit: string | null) {
  if (value == null) return 'Unavailable';
  const clean = value.includes('.') ? value.replace(/0+$/, '').replace(/\.$/, '') : value;
  return unit ? `${clean} ${unit}` : clean;
}

function sample(rate: string | null, numerator: number, denominator: number) {
  return rate == null ? 'Unavailable' : `${(Number(rate) * 100).toFixed(2)}% (${numerator}/${denominator})`;
}

export function CoverageNote({value}: {value: Coverage}) {
  return <div className="analyst-coverage">
    <p>{value.returned} of {value.total} {value.unit} shown
      {value.omitted > 0 && ` · ${value.omitted} outside this page · offset ${value.offset}`}.
      {value.next_offset !== null && ` Next offset ${value.next_offset}.`}
      {value.eligible !== undefined && ` ${value.eligible} eligible for final delivery rate, ${value.ineligible} ineligible.`}
      {!!value.unknown_outstanding && ` ${value.unknown_outstanding} PO lines have unknown outstanding quantity.`}
      {!!value.unknown_stock && ` ${value.unknown_stock} outstanding lines have unknown actual stock.`}
    </p>
    {value.eligibility && <p>{value.eligibility}</p>}
  </div>;
}

function Position({row}: {row: PurchaseLine}) {
  return <>{row.sku} · {row.warehouse ?? 'Unknown warehouse'}</>;
}

function Delivery({row}: {row: PurchaseLine}) {
  return <>{row.po} · {row.supplier}<br/>
    {quantity(row.outstanding, row.order_uom)} outstanding · Due {row.due ?? 'unknown'}{row.overdue && ' · Overdue'}</>;
}

export function Evidence({section}: {section: Section}) {
  const source = section.source;
  const title = {suppliers: 'Supplier comparison', risks: 'Prioritized risks',
    zero_stock: 'Zero-stock positions with outstanding POs', open_orders: 'Outstanding purchase orders'}[section.kind];
  return <section className="analyst-evidence">
    <h3>{title}</h3>
    {section.kind === 'suppliers' && section.rows.length > 0 &&
      <div className="analyst-table-scroll" role="region" aria-label="Supplier comparison table" tabIndex={0}>
        <table>
          <thead><tr>{['Supplier', 'Final on-time', 'First delivery on-time', 'Reliability score', 'Average lead time', 'POs']
            .map(name => <th scope="col" key={name}>{name}</th>)}</tr></thead>
          <tbody>{section.rows.map(row => <tr key={row.supplier}>
            <th scope="row">{row.name}</th>
            <td>{sample(row.final_rate, row.final_on_time, row.final_samples)}</td>
            <td>{sample(row.first_rate, row.first_on_time, row.first_samples)}</td>
            <td>{sample(row.reliability, row.reliable_lines, row.matured_samples)}</td>
            <td>{row.lead_days == null ? 'Unavailable' : `${Number(row.lead_days).toFixed(2)} days (n=${row.lead_samples})`}</td>
            <td>{row.orders}</td>
          </tr>)}</tbody>
        </table>
      </div>}
    {(section.kind === 'open_orders' || section.kind === 'zero_stock') && section.rows.length > 0 &&
      <div className="analyst-table-scroll" role="region" aria-label={title} tabIndex={0}>
        <table>
          <thead><tr>{['SKU and warehouse', 'Purchase order and supplier', 'Actual stock', 'Unreserved stock', 'Projected stock']
            .map(name => <th scope="col" key={name}>{name}</th>)}</tr></thead>
          <tbody>{section.rows.map(row => <tr key={row.line}>
            <th scope="row"><Position row={row}/></th><td><Delivery row={row}/></td>
            <td>{quantity(row.actual, row.stock_uom)}</td><td>{quantity(row.unreserved, row.stock_uom)}</td>
            <td>{quantity(row.projected, row.stock_uom)}</td>
          </tr>)}</tbody>
        </table>
      </div>}
    {section.kind === 'risks' && section.rows.length > 0 && <ol className="analyst-risks">
      {section.rows.map(row => <li key={row.line}>
        <strong>Priority {row.tier} · <Position row={row}/></strong>
        <p><strong>Observed evidence</strong> · <Delivery row={row}/><br/>
          Actual {quantity(row.actual, row.stock_uom)} · Projected {quantity(row.projected, row.stock_uom)} ·
          {' '}Supplier final on-time {row.supplier_final_samples ? `${row.supplier_final_on_time}/${row.supplier_final_samples}` : 'unavailable'}</p>
        <p><strong>Risk assessment</strong> · {row.reason}</p>
        <p><strong>Recommended action</strong> · {row.action}</p>
      </li>)}
    </ol>}
    <CoverageNote value={section.coverage}/>
    {section.kind !== 'suppliers' && <p className="muted">PO cutoff {section.as_of}. {section.note}</p>}
    <p className="muted">ERPNext analytics snapshot {source.snapshot_id} · {source.company} ·
      {' '}<time dateTime={source.extracted_at}>{source.extracted_at}</time></p>
  </section>;
}
