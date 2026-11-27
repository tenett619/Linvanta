import {useEffect, useState, type FormEvent} from 'react';
import {Alert, Table} from '../ui';

const units = ['Nos', 'Kg', 'Meter'];
const displayUnit = (unit: string) => unit === 'Nos' ? 'PCS' : unit;
const noReference = 'No external reference assigned';
const incoterms = ['EXW', 'FCA', 'CPT', 'CIP', 'DAP', 'DPU', 'DDP', 'FAS', 'FOB', 'CFR', 'CIF'];
const unknown = 'UNVERIFIED';
const wrapCell = {whiteSpace: 'normal', minWidth: '10rem', overflowWrap: 'anywhere'} as const;

type Requirement = {
  buyer_part_number: string; description: string; drawing_revision: string;
  quantity: string; uom: string; required_date: string;
};
type Quote = {
  id: string; supplier: string; supplier_part_number: string | null; drawing_revision: string | null;
  specification: string; unit_price: string | null; currency: string | null; moq: string | null;
  lead_days: string | number | null; payment_terms: string | null; incoterm: string | null;
  delivery_location: string | null; valid_through: string | null;
};
type Decision = {quote_id: string; rationale: string};
type OfferResult = {
  quote_id: string; status: 'COMPARABLE' | 'EXCLUDED' | 'UNVERIFIED';
  issues: string[]; risks: string[]; estimated_delivery_date: string | null;
  purchase_qty: string | null; excess_qty: string | null; quoted_subtotal: string | null;
  group: string | null; price_rank: number | null;
};
type Details = {requirement: Requirement; as_of: string; expected_suppliers: string[]};
type SavedDecision = Decision & {state: 'current' | 'needs_review'; supplier: string; revision: number};
type Revision = {quotation: Quote; revision: number; active: boolean; recorded_at: string; source: string};
type Summary = Details & {id: string; buyer_reference: string | null; display_description: string; date_label: string; source: string; status: string; version: number; archived_at: string | null;
  quote_count: number; missing_suppliers: string[]; awarded_supplier: string | null; decision: SavedDecision | null};
type RecordDetail = Summary & {quotations: Revision[]; history: Revision[]; results: OfferResult[]};

const api = '/api/procurement/rfq/records';
const statuses = ['Draft', 'Sent', 'Quotes Received', 'Evaluated', 'Awarded', 'Closed'];

function value(form: FormData, name: string) {
  return String(form.get(name) ?? '').trim();
}

function optionally(form: FormData, name: string) {
  return value(form, name) || null;
}

async function request<T>(endpoint: string, method = 'GET', body?: unknown): Promise<T> {
  const response = await fetch(api + endpoint, {
    method, ...(body === undefined ? {} : {headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)}),
  });
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    const detail = error.detail;
    throw new Error(typeof detail === 'string' ? detail : Array.isArray(detail)
      ? detail.map(item => item.loc.slice(1).join(' · ') + ' — ' + item.msg).join('; ')
      : 'RFQ request failed. Please try again.');
  }
  return response.json();
}

function QuoteForm({quote, uom, busy, save, cancel}: {
  quote?: Quote; uom: string; busy: boolean; save: (event: FormEvent<HTMLFormElement>) => void; cancel: () => void;
}) {
  const step = uom === 'Nos' ? '1' : '0.001';
  return <form onSubmit={save}>
    <fieldset className="mrp-controls" disabled={busy}>
      <legend>{quote ? 'Edit quotation' : 'Add supplier quotation'}</legend>
      <label>Supplier<input name="supplier" required maxLength={160} defaultValue={quote?.supplier} readOnly={!!quote}/></label>
      <label>Supplier part number<input name="supplier_part_number" maxLength={160} defaultValue={quote?.supplier_part_number ?? ''}/></label>
      <label>Quoted Drawing Revision<input name="drawing_revision" maxLength={160} defaultValue={quote?.drawing_revision ?? ''}/></label>
      <label>Specification confirmation<select name="specification" defaultValue={quote?.specification ?? 'unconfirmed'}>
        <option value="unconfirmed">Unconfirmed</option><option value="confirmed">Buyer confirmed</option><option value="mismatched">Mismatch</option>
      </select></label>
      <label>Unit price per {displayUnit(uom)}<input name="unit_price" type="number" min="0.000001" max="999999.999999" step="0.000001" defaultValue={quote?.unit_price ?? ''}/></label>
      <label>Currency<input name="currency" placeholder="USD, CNY, EUR" pattern="[A-Za-z]{3}" maxLength={3} defaultValue={quote?.currency ?? ''}/></label>
      <label>MOQ ({displayUnit(uom)})<input name="moq" type="number" min={step} max="999999999.999" step={step} defaultValue={quote?.moq ?? ''}/></label>
      <label>Quoted lead time (calendar days)<input name="lead_days" type="number" min="0" max="3650" step="1" defaultValue={quote?.lead_days ?? ''}/></label>
      <label>Payment terms<input name="payment_terms" maxLength={160} defaultValue={quote?.payment_terms ?? ''}/></label>
      <label>Incoterm<select name="incoterm" defaultValue={quote?.incoterm ?? ''}>
        <option value="">Unverified</option>{incoterms.map(term => <option key={term}>{term}</option>)}
      </select></label>
      <label>Named delivery location<input name="delivery_location" maxLength={160} defaultValue={quote?.delivery_location ?? ''}/></label>
      <label>Valid through<input name="valid_through" type="date" defaultValue={quote?.valid_through ?? ''}/></label>
      <button>{quote ? 'Save revision' : 'Add quotation'}</button>
      {quote && <button type="button" onClick={cancel}>Cancel edit</button>}
    </fieldset>
  </form>;
}

function detailsFrom(form: FormData): Details {
  return {
    requirement: {
      buyer_part_number: value(form, 'buyer_part_number'), description: value(form, 'description'),
      drawing_revision: value(form, 'drawing_revision'), quantity: value(form, 'quantity'),
      uom: value(form, 'uom'), required_date: value(form, 'required_date'),
    },
    as_of: value(form, 'as_of'),
    expected_suppliers: value(form, 'expected_suppliers').split('\n').map(name => name.trim()).filter(Boolean),
  };
}

function DetailsForm({rfq, busy, save, cancel}: {rfq?: RecordDetail; busy: boolean;
  save: (event: FormEvent<HTMLFormElement>) => void; cancel: () => void}) {
  const req = rfq?.requirement;
  return <form onSubmit={save}>
    <fieldset className="mrp-controls" disabled={busy}>
      <legend>{rfq ? 'Edit RFQ details' : 'Create RFQ'}</legend>
      <label>Buyer part number<input name="buyer_part_number" required maxLength={160} defaultValue={req?.buyer_part_number}/></label>
      <label>Part description<input name="description" required maxLength={160} defaultValue={req?.description} placeholder="Optional: RFQ-reference · Part description"/></label>
      <label>Required Drawing Revision<input name="drawing_revision" required maxLength={160} defaultValue={req?.drawing_revision}/></label>
      <label>Required quantity<input name="quantity" required type="number" min="0.001" max="999999999.999" step="0.001" defaultValue={req?.quantity}/></label>
      <label>Stock UOM<select name="uom" defaultValue={req?.uom}>{units.map(unit => <option key={unit} value={unit}>{displayUnit(unit)}</option>)}</select></label>
      <label>Required delivery date<input name="required_date" required type="date" defaultValue={req?.required_date}/></label>
      <label>Comparison date (assumed PO date)<input name="as_of" required type="date" defaultValue={rfq?.as_of ?? new Date().toISOString().slice(0, 10)}/></label>
      <label>Expected suppliers (one per line)<textarea name="expected_suppliers" rows={3} defaultValue={rfq?.expected_suppliers.join('\n')}/></label>
      <button>{rfq ? 'Save RFQ details' : 'Create RFQ'}</button>
      <button type="button" onClick={cancel}>Cancel</button>
    </fieldset>
  </form>;
}

const quoteText = (q: Quote) => [
  q.supplier, (q.supplier_part_number ?? unknown) + ' / ' + (q.drawing_revision ?? unknown),
  q.specification === 'unconfirmed' ? unknown : q.specification,
  (q.currency ?? unknown) + ' ' + (q.unit_price ?? unknown), q.moq ?? unknown,
  q.lead_days ?? unknown, q.payment_terms ?? unknown, (q.incoterm ?? unknown) + ' / ' + (q.delivery_location ?? unknown),
  q.valid_through ?? unknown,
];

export function RfqComparison() {
  const [records, setRecords] = useState<Summary[]>();
  const [rfq, setRfq] = useState<RecordDetail>();
  const [showAll, setShowAll] = useState(false);
  const [editDetails, setEditDetails] = useState(false);
  const [editing, setEditing] = useState<Quote>();
  const [formVersion, setFormVersion] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  async function run(operation: () => Promise<void>) {
    setBusy(true);
    setError('');
    setNotice('');
    try {
      await operation();
    } catch (failure) {
      setError((failure as Error).message);
    } finally {
      setBusy(false);
    }
  }

  function load() {
    return run(async () => setRecords(await request<Summary[]>('')));
  }

  useEffect(() => {void load();}, []);

  function show(record: RecordDetail) {
    setRfq(record);
    setRecords(old => [record, ...(old ?? []).filter(row => row.id !== record.id)]);
    setEditing(undefined);
    setEditDetails(false);
    setFormVersion(version => version + 1);
  }

  function save(method: string, suffix: string, body: unknown, message: string) {
    const path = rfq ? '/' + rfq.id + suffix + '?version=' + rfq.version : suffix;
    return run(async () => {
      show(await request<RecordDetail>(path, method, body));
      setNotice(message);
    });
  }

  function saveDetails(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const payload = detailsFrom(new FormData(event.currentTarget));
    void save(rfq ? 'PUT' : 'POST', '', payload, rfq ? 'RFQ details saved.' : 'RFQ created.');
  }

  function saveQuote(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const quote: Quote = {
      id: editing?.id ?? 'new', supplier: value(form, 'supplier'),
      supplier_part_number: optionally(form, 'supplier_part_number'), drawing_revision: optionally(form, 'drawing_revision'),
      specification: value(form, 'specification'), unit_price: optionally(form, 'unit_price'),
      currency: optionally(form, 'currency')?.toUpperCase() ?? null, moq: optionally(form, 'moq'),
      lead_days: optionally(form, 'lead_days'), payment_terms: optionally(form, 'payment_terms'),
      incoterm: optionally(form, 'incoterm'), delivery_location: optionally(form, 'delivery_location'),
      valid_through: optionally(form, 'valid_through'),
    };
    void save(editing ? 'PUT' : 'POST', '/quotations' + (editing ? '/' + encodeURIComponent(editing.id) : ''), quote,
      editing ? 'Quotation revision saved.' : 'Quotation added.');
  }

  function recordDecision(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    void save('PUT', '/decision', {quote_id: value(form, 'quote_id'), rationale: value(form, 'rationale')}, 'Buyer decision saved.');
  }

  function exportExcel(record: RecordDetail) {
    return run(async () => {
      const response = await fetch(api + '/' + record.id + '/export.xlsx');
      if (!response.ok) throw new Error('Excel export failed. Try reopening the RFQ.');
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement('a');
      link.href = url;
      link.download = record.id + '.xlsx';
      document.body.append(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      setNotice('Excel report downloaded.');
    });
  }

  const visible = records?.filter(row => showAll || (!row.archived_at && row.status !== 'Closed'));
  const eligible = rfq?.results.filter(row => row.status === 'COMPARABLE') ?? [];
  const editable = !!rfq && !rfq.archived_at && rfq.status !== 'Closed';
  const nextStatus = rfq ? statuses[statuses.indexOf(rfq.status) + 1] : undefined;
  const findQuote = (id: string) => rfq?.quotations.find(row => row.quotation.id === id)?.quotation;
  return <section className="panel" aria-labelledby="rfq-title" style={{minWidth: 0, overflowWrap: 'anywhere'}}>
    <h3 id="rfq-title">RFQ Management &amp; Quotation Comparison</h3>
    <Alert tone="neutral">Saved locally in the RFQ workspace. Synthetic examples are labeled. Historical supplier performance remains separate.</Alert>
    {!rfq && <>
      <button type="button" disabled={busy || editDetails} onClick={() => setEditDetails(true)}>New RFQ</button>{' '}
      <button type="button" disabled={busy || editDetails} onClick={() => void save('POST', '/demo', undefined, 'Synthetic RFQ created.')}>Load synthetic automotive RFQ</button>
      {editDetails ? <DetailsForm busy={busy} save={saveDetails} cancel={() => setEditDetails(false)}/> : <>
        <p><label><input type="checkbox" checked={showAll} onChange={event => setShowAll(event.target.checked)}/> Include closed and archived RFQs</label></p>
        {visible?.length ? <Table label="Saved RFQs" headers={['RFQ Reference', 'Internal Record ID', 'Part', 'Status', 'Source', 'Quotes', 'Awaiting quotation', 'Awarded supplier', 'Action']}
          rows={visible.map(row => [row.buyer_reference ?? noReference, row.id, row.requirement.buyer_part_number, row.status + (row.archived_at ? ' · Archived' : ''),
            row.source, row.quote_count, row.expected_suppliers.length ? row.missing_suppliers.join(', ') || 'None' : 'No suppliers specified',
            row.awarded_supplier ?? '—', <button disabled={busy} onClick={() => void run(async () => show(await request<RecordDetail>('/' + row.id)))}
              aria-label={'Open RFQ ' + row.id}>Open</button>])}/>
          : records ? <p>No saved {showAll ? '' : 'outstanding '}RFQs.</p> : error && <button onClick={load}>Retry RFQ list</button>}
      </>}
    </>}
    {rfq && <>
      <p><strong>RFQ Reference · {rfq.buyer_reference ?? noReference}</strong><br/>
        Internal Record ID · {rfq.id}<br/>
        <strong>{rfq.requirement.buyer_part_number} · {rfq.display_description}</strong><br/>
        Drawing Revision {rfq.requirement.drawing_revision} · {rfq.requirement.quantity} {displayUnit(rfq.requirement.uom)} · required {rfq.requirement.required_date}<br/>
        {rfq.status}{rfq.archived_at ? ' · Archived' : ''} · Initial source: {rfq.source} · Compared as of {rfq.as_of}</p>
      <p>Awaiting quotation: {rfq.expected_suppliers.length ? rfq.missing_suppliers.join(', ') || 'None' : 'No suppliers specified'}.{' '}
        {rfq.awarded_supplier && 'Awarded supplier: ' + rfq.awarded_supplier}</p>
      <button disabled={busy} onClick={() => {setRfq(undefined); setEditing(undefined); setEditDetails(false); void load();}}>Back to RFQs</button>{' '}
      <button disabled={busy} onClick={() => void exportExcel(rfq)}>Export to Excel</button>{' '}
      {editable && <button disabled={busy} onClick={() => {setEditing(undefined); setEditDetails(true);}}>Edit RFQ details</button>}{' '}
      {!rfq.archived_at && <button disabled={busy || editDetails} onClick={() => void save('POST', '/archive', undefined, 'RFQ archived.')}>Archive RFQ</button>}
      {editable && nextStatus && <p><button disabled={busy || editDetails || !!editing}
        onClick={() => void save('PUT', '/status', {status: nextStatus}, 'RFQ status updated.')}>
        Mark {nextStatus}{nextStatus === 'Sent' ? ' (manual)' : ''}
      </button>{' '}Sent records a manual update. Awarded records the buyer's sourcing decision.</p>}
      {editDetails && <DetailsForm rfq={rfq} busy={busy} save={saveDetails} cancel={() => setEditDetails(false)}/>}
      {editable && !editDetails && <QuoteForm key={'quote-form-' + (editing?.id ?? formVersion)} quote={editing} uom={rfq.requirement.uom}
        busy={busy || (!editing && rfq.quotations.length >= 50)} save={saveQuote} cancel={() => setEditing(undefined)}/>}
      {!rfq.quotations.length && <p>No active supplier quotations. {editable && 'Add a response to begin the comparison.'}</p>}
      {rfq.quotations.length >= 50 && <p>Active quotation limit reached (50). Remove an offer to add another.</p>}
      {rfq.quotations.length > 0 && <Table label="Active RFQ quotations" headers={['Supplier', 'Supplier Part / Drawing Revision', 'Specification',
        'Price', 'MOQ (' + displayUnit(rfq.requirement.uom) + ')', 'Lead days', 'Payment terms', 'Incoterm / location', 'Valid through', 'Quote Revision', 'Actions']}
        rows={rfq.quotations.map(({quotation: q, revision}) => [...quoteText(q), revision,
          editable ? <div><button disabled={busy || editDetails} aria-label={'Revise ' + q.supplier} onClick={() => setEditing(q)}>Revise</button>{' '}
            <button disabled={busy || editDetails} aria-label={'Remove ' + q.supplier}
              onClick={() => void save('DELETE', '/quotations/' + encodeURIComponent(q.id), undefined, 'Quotation removed from the comparison.')}>Remove</button></div> : '—',
        ])}/>}
      {rfq.history.length > 0 && <details><summary>Quotation revision history</summary>
        <Table label="Quotation revision history" headers={['Supplier', 'Supplier Part / Drawing Revision', 'Specification', 'Price', 'MOQ (' + displayUnit(rfq.requirement.uom) + ')',
          'Lead days', 'Payment terms', 'Incoterm / location', 'Valid through', 'Quote Revision', 'Version status', 'Recorded UTC', 'Source']}
          rows={rfq.history.map(row => [...quoteText(row.quotation), row.revision, row.active ? 'Active' : 'Historical', row.recorded_at, row.source])}/>
      </details>}
      <p>Dates are estimates at the quoted named location; EXW dates indicate supplier readiness. Rank by quote subtotal within the same currency, Incoterm, location and payment terms.
        Exchange rates are unverified, so currencies stay separate. Landed cost is UNVERIFIED.</p>
      {rfq.results.length > 0 && <Table label="Quotation comparison results" headers={['Supplier', 'Status and evidence', rfq.date_label,
        'Purchase Qty (' + displayUnit(rfq.requirement.uom) + ')', 'MOQ Excess (' + displayUnit(rfq.requirement.uom) + ')', 'Quoted subtotal', 'Comparison group', 'Rank within group']}
        rows={rfq.results.map(row => [
          findQuote(row.quote_id)?.supplier ?? unknown,
          <div style={wrapCell}><strong>{row.status}</strong>{[...row.issues, ...row.risks].map(note => <div key={note}>{note}</div>)}</div>,
          row.estimated_delivery_date ?? unknown, row.purchase_qty ?? unknown, row.excess_qty ?? unknown,
          row.quoted_subtotal === null ? unknown : (findQuote(row.quote_id)?.currency ?? unknown) + ' ' + row.quoted_subtotal,
          <div style={wrapCell}>{row.group ?? '—'}</div>, row.price_rank ?? '—',
        ])}/>}
      {rfq.decision?.state === 'needs_review' && <Alert tone="warning">Buyer decision requires re-evaluation. Previous choice: {rfq.decision.supplier} (Quote Revision {rfq.decision.revision}) · {rfq.decision.rationale}</Alert>}
      {rfq.decision?.state === 'current' && <p><strong>Recorded preference · {rfq.decision.supplier}</strong><br/>{rfq.decision.rationale}</p>}
      {editable && eligible.length > 0 && <form key={'decision-' + rfq.version} onSubmit={recordDecision}>
        <fieldset className="mrp-controls" disabled={busy || editDetails || !!editing}>
          <legend>Buyer decision</legend>
          <p>Compare total purchasing commitments when quantities differ. Landed costs and international delivery require separate evidence.</p>
          <label>Preferred quotation<select name="quote_id" required defaultValue={rfq.decision?.state === 'current' ? rfq.decision.quote_id : ''}>
            <option value="">Select a comparable offer</option>
            {eligible.map(row => <option value={row.quote_id} key={row.quote_id}>
              {findQuote(row.quote_id)?.supplier} · {findQuote(row.quote_id)?.supplier_part_number}
            </option>)}
          </select></label>
          <label>Selection rationale<textarea name="rationale" required maxLength={1000} rows={3}
            defaultValue={rfq.decision?.state === 'current' ? rfq.decision.rationale : ''}
            style={{font: 'inherit', maxWidth: '100%', background: 'var(--surface)', color: 'inherit',
              border: '1px solid var(--line)', borderRadius: 'var(--radius-sm)', padding: 'var(--space-2)'}}/></label>
          <button>Save buyer decision</button>
        </fieldset>
      </form>}
      {rfq.results.length > 0 && !eligible.length && <p>No comparable quotation is ready for selection.</p>}
    </>}
    {(busy || (!records && !error)) && <p role="status">Loading or saving RFQ data…</p>}
    {notice && <p role="status">{notice}</p>}
    {error && <Alert tone="error">{error}</Alert>}
  </section>;
}
