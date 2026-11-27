import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';
import ts from 'typescript';

const source = readFileSync(new URL('../src/overview/demand-history.ts', import.meta.url), 'utf8');
const compiled = ts.transpileModule(source, {compilerOptions: {
  module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022,
}}).outputText;
const exports = {};
vm.runInNewContext(compiled, {exports});
const {demandHistory} = exports;

const history = Array.from({length: 112}, (_, day) => {
  const date = new Date(Date.UTC(2026, 6, 12 + day)).toISOString().slice(0, 10);
  return [{date, sku: 'A', units: 2}, {date, sku: 'B', units: 0}];
}).flat().reverse();

test('weekly buckets reconcile with all 112 days without dropping zero-demand SKUs', () => {
  const result = demandHistory(history, false, 'weekly');
  assert.equal(result.days, 112);
  assert.equal(result.points.length, 16);
  assert.equal(result.rangeStart, '2026-07-12');
  assert.equal(result.rangeEnd, '2026-10-31');
  assert.equal(result.points[0].through, '2026-07-18');
  assert.equal(result.points.reduce((total, p) => total + p.values.A, 0), 224);
  assert.ok(result.points.every(p => p.values.B === 0));
});

test('date filtering precedes weekly sums and shows a partial boundary bucket', () => {
  const weekly = demandHistory(history, true, 'weekly');
  const daily = demandHistory(history, true, 'daily');
  assert.equal(weekly.rangeStart, '2026-10-02');
  assert.equal(weekly.rangeEnd, '2026-10-31');
  assert.equal(weekly.points.length, 5);
  assert.equal(weekly.points[0].through, '2026-10-03');
  assert.equal(weekly.points[0].values.A, 4);
  assert.equal(weekly.points.reduce((total, p) => total + p.values.A, 0), 60);
  assert.equal(daily.points.length, 30);
});

test('missing observations are not represented as zero demand', () => {
  const {points} = demandHistory([{date: '2026-10-03', sku: 'A', units: 0},
    {date: '2026-10-04', sku: 'B', units: 4}], false, 'weekly');
  assert.equal(points.length, 2);
  assert.equal(points[0].values.A, 0);
  assert.equal(points[0].values.B, undefined);
  assert.equal(demandHistory([], true, 'weekly').points.length, 0);
});
