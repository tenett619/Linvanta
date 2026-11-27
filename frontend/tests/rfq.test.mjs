import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {dirname, resolve} from 'node:path';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {setImmediate} from 'node:timers/promises';
import test from 'node:test';
import vm from 'node:vm';
import ts from 'typescript';
import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';

const require = createRequire(import.meta.url);
const component = fileURLToPath(new URL('../src/procurement/RfqComparison.tsx', import.meta.url));
const elementTree = node => !React.isValidElement(node) ? [] : [
  node, ...React.Children.toArray(node.props.children).flatMap(elementTree),
];

function controller(fetch, globals = {}) {
  const state = [];
  let cursor = 0;
  let mounted = false;
  const react = {
    ...React,
    useState(initial) {
      const i = cursor++;
      if (!(i in state)) state[i] = initial;
      return [state[i], next => {state[i] = typeof next === 'function' ? next(state[i]) : next;}];
    },
    useEffect(effect) {
      if (!mounted) {mounted = true; effect();}
    },
  };
  function compile(path) {
    const exports = {};
    const source = ts.transpileModule(readFileSync(path, 'utf8'), {
      compilerOptions: {module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, target: ts.ScriptTarget.ES2022},
    }).outputText;
    vm.runInNewContext(source, {
      exports, fetch, ...globals, FormData: class {constructor(form) {return new Map(Object.entries(form));}},
      require(name) {
        if (name === 'react') return react;
        return name.startsWith('.') ? compile(resolve(dirname(path), name + '.tsx')) : require(name);
      },
    });
    return exports;
  }
  const {RfqComparison} = compile(component);
  return () => {cursor = 0; return RfqComparison();};
}

const requirement = {buyer_part_number: 'SYN-123', description: 'Mount', drawing_revision: 'Rev B',
  quantity: '100', uom: 'Nos', required_date: '2026-07-10'};
const rfq = {id: 'RFQ-TEST', buyer_reference: 'RFQ-BUYER-123', display_description: 'Mount',
  date_label: 'Estimated Supplier Readiness Date', source: 'USER_ENTERED', status: 'Draft', version: 1, archived_at: null,
  requirement, as_of: '2026-06-01', expected_suppliers: ['Supplier A', 'Supplier B'], missing_suppliers: ['Supplier A', 'Supplier B'],
  quote_count: 0, quotations: [], history: [], results: [], decision: null};
const quote = {id: 'Q-A', supplier: 'Supplier A', supplier_part_number: 'SYN-A', drawing_revision: 'Rev B',
  specification: 'confirmed', currency: 'USD', unit_price: '9.00', moq: '100', lead_days: '28',
  payment_terms: 'Net 30', incoterm: 'FOB', delivery_location: 'Ningbo', valid_through: '2026-06-30'};
const revision = {quotation: quote, revision: 1, active: true, recorded_at: '2026-06-01T00:00:00+00:00', source: 'USER_ENTERED'};
const result = {quote_id: 'Q-A', status: 'COMPARABLE', issues: [], risks: [], estimated_delivery_date: '2026-06-29',
  purchase_qty: '100', excess_qty: '0', quoted_subtotal: '900.00', group: 'USD · FOB · Ningbo · Net 30', price_rank: null};
const populated = {...rfq, version: 2, quotations: [revision], history: [revision], results: [result], quote_count: 1};
const ok = data => ({ok: true, json: async () => data});

function elements(render) { return elementTree(render()); }
function button(render, label) {
  const item = elements(render).find(node => node.type === 'button' && React.Children.toArray(node.props.children).join('') === label);
  assert.ok(item, 'Missing button: ' + label);
  return item;
}
function tableAction(render, table, label) {
  const item = elements(render).find(node => node.props.label === table);
  assert.ok(item, 'Missing table: ' + table);
  return item.props.rows.flat().flatMap(elementTree).find(node => node.props['aria-label'] === label);
}
function childForm(render, name) {
  return elements(render).find(node => typeof node.type === 'function' && node.type.name === name);
}
async function submit(handler, fields) {
  handler({preventDefault() {}, currentTarget: fields});
  await setImmediate();
}
async function mount(render) { render(); await setImmediate(); }
async function click(node) { node.props.onClick(); await setImmediate(); }

test('creates an RFQ with expected suppliers, then reloads and reopens from storage', async () => {
  const calls = [];
  let saved;
  const fetch = async (url, init) => {
    calls.push({url, method: init.method, body: init.body && JSON.parse(init.body)});
    if (init.method === 'POST') return ok(saved = rfq);
    return ok(url.endsWith('/records') ? saved ? [saved] : [] : saved);
  };
  const render = controller(fetch);
  await mount(render);
  button(render, 'New RFQ').props.onClick();
  await submit(childForm(render, 'DetailsForm').props.save, {...requirement, as_of: rfq.as_of, expected_suppliers: 'Supplier A\nSupplier B'});
  assert.deepEqual(calls[1].body, {requirement, as_of: rfq.as_of, expected_suppliers: ['Supplier A', 'Supplier B']});
  assert.match(renderToStaticMarkup(render()), /RFQ created/);
  assert.equal(calls[1].body.requirement.uom, 'Nos');
  const reopened = controller(fetch);
  await mount(reopened);
  await click(tableAction(reopened, 'Saved RFQs', 'Open RFQ RFQ-TEST'));
  assert.match(renderToStaticMarkup(reopened()), /Awaiting quotation: Supplier A, Supplier B/);
});

test('adds a quotation, advances status, records a decision and displays revision history and review state', async () => {
  const calls = [];
  const recorded = {...populated, status: 'Sent', version: 4, decision: {
    state: 'current', quote_id: 'Q-A', supplier: 'Supplier A', revision: 1, rationale: 'Verified fit',
  }};
  const revised = {...revision, revision: 2, quotation: {...quote, unit_price: '8.75'}};
  const updated = {...recorded, version: 5, quotations: [revised], history: [revised, {...revision, active: false}],
    decision: {...recorded.decision, state: 'needs_review'}};
  const render = controller(async (url, init) => {
    calls.push([url, init.method, init.body && JSON.parse(init.body)]);
    if (url.endsWith('/records')) return ok([rfq]);
    if (url.includes('/status')) return ok({...populated, status: 'Sent', version: 3});
    if (url.includes('/decision')) return ok(recorded);
    if (url.includes('/quotations/Q-A')) return ok(updated);
    return ok(init.method === 'POST' ? populated : rfq);
  });
  await mount(render);
  await click(tableAction(render, 'Saved RFQs', 'Open RFQ RFQ-TEST'));
  await submit(childForm(render, 'QuoteForm').props.save, quote);
  assert.equal(calls.at(-1)[0], '/api/procurement/rfq/records/RFQ-TEST/quotations?version=1');
  await click(button(render, 'Mark Sent (manual)'));
  assert.deepEqual(calls.at(-1).slice(1), ['PUT', {status: 'Sent'}]);
  await submit(elements(render).find(node => node.type === 'form').props.onSubmit, {quote_id: 'Q-A', rationale: 'Verified fit'});
  assert.match(renderToStaticMarkup(render()), /Recorded preference · Supplier A/);
  tableAction(render, 'Active RFQ quotations', 'Revise Supplier A').props.onClick();
  await submit(childForm(render, 'QuoteForm').props.save, {...quote, unit_price: '8.75'});
  assert.equal(calls.at(-1)[0], '/api/procurement/rfq/records/RFQ-TEST/quotations/Q-A?version=4');
  const html = renderToStaticMarkup(render());
  assert.match(html, /Buyer decision requires re-evaluation/);
  assert.match(html, /Quotation revision history/);
  assert.match(html, /RFQ Reference · RFQ-BUYER-123/);
  assert.match(html, /Internal Record ID · RFQ-TEST/);
  assert.match(html, /Estimated Supplier Readiness Date/);
  assert.match(html, /Quote Revision/);
  assert.match(html, /MOQ \(PCS\)/);
  assert.match(html, /Historical/);
});

test('downloads an Excel response from the selected RFQ and surfaces save validation errors', async () => {
  let downloaded;
  const render = controller(async (url, init) => {
    if (url.endsWith('/records')) return ok([rfq]);
    if (url.endsWith('/export.xlsx')) return {ok: true, blob: async () => 'workbook'};
    if (init.method === 'POST') return {ok: false, json: async () => ({detail: 'Invalid MOQ'})};
    return ok(rfq);
  }, {
    URL: {createObjectURL: () => 'blob:excel', revokeObjectURL() {}},
    document: {body: {append() {}}, createElement: () => ({click() {downloaded = this.download;}, remove() {}})},
    setTimeout: callback => callback(),
  });
  await mount(render);
  await click(tableAction(render, 'Saved RFQs', 'Open RFQ RFQ-TEST'));
  await click(button(render, 'Export to Excel'));
  assert.equal(downloaded, 'RFQ-TEST.xlsx');
  await submit(childForm(render, 'QuoteForm').props.save, {...quote, moq: 'invalid'});
  assert.match(renderToStaticMarkup(render()), /Invalid MOQ/);
  assert.match(renderToStaticMarkup(render()), /Add supplier quotation/);
});
