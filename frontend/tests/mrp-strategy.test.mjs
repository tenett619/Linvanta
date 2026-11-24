import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
import ts from 'typescript';

const code=ts.transpileModule(readFileSync(new URL('../src/mrp/strategy.ts',import.meta.url),'utf8'),{
  compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022},
}).outputText;
const exported={};
vm.runInNewContext(code,{exports:exported});
const {filterComparisons}=exported;
const rows=[
  {sku:'RM-001',week:'2026-05-18',baseline:{net_requirements:'0'},integrated:{net_requirements:'20'}},
  {sku:'RM-001',week:'2026-05-25',baseline:{net_requirements:'0'},integrated:{net_requirements:'0'}},
  {sku:'RM-002',week:'2026-05-18',baseline:{net_requirements:'10'},integrated:{net_requirements:'10'},policy_available:false},
];
test('combined component, week and net requirement filters include incremental reserves',()=>{
  assert.equal(filterComparisons(rows,'RM-001','2026-05-18',true).length,1);
  assert.equal(filterComparisons(rows,'RM-001','2026-05-25',true).length,0);
  assert.equal(filterComparisons(rows,'','',true).length,2);
});
test('unavailable policies remain visible and clearing filters restores unchanged input',()=>{
  const before=JSON.stringify(rows);
  const filtered=filterComparisons(rows,'RM-002','',true);
  assert.equal(filtered[0].policy_available,false);
  assert.equal(filterComparisons(rows,'','',false).length,3);
  assert.equal(filterComparisons(rows,'missing','',false).length,0);
  assert.equal(JSON.stringify(rows),before);
});
