import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
import ts from 'typescript';

const path = new URL('../src/optimization/view.ts', import.meta.url);
const code = ts.transpileModule(readFileSync(path,'utf8'), {
  compilerOptions: {module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022},
}).outputText;
const exported = {};
vm.runInNewContext(code, {exports: exported});
const {filterHealth} = exported;
const rows = [
  {sku:'one',status:'CRITICAL',abc:'A',xyz:'Z',uom:'Kg'},
  {sku:'two',status:'EXCESS',abc:'C',xyz:'X',uom:'Nos'},
  {sku:'three',status:'INSUFFICIENT DATA',abc:null,xyz:null,uom:'Kg'},
];
const empty = {status:'',abc:'',xyz:'',unit:''};

test('combined health, matrix and UOM filters retain only matching rows', () => {
  assert.equal(filterHealth(rows,{status:'CRITICAL',abc:'A',xyz:'Z',unit:'Kg'})[0].sku,'one');
  assert.equal(filterHealth(rows,{...empty,unit:'Kg'}).length,2);
  assert.equal(filterHealth(rows,{...empty,abc:'A',xyz:'X'}).length,0);
});
test('missing classifications and clear filters are explicit and nonmutating', () => {
  const before = JSON.stringify(rows);
  assert.equal(filterHealth(rows,{...empty,abc:'Unclassified',xyz:'Unclassified'})[0].sku,'three');
  assert.equal(filterHealth(rows,empty).length,3);
  assert.equal(JSON.stringify(rows),before);
});
