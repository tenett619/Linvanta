import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync,existsSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {dirname,resolve} from 'node:path';
import {createRequire} from 'node:module';
import {execFileSync} from 'node:child_process';
import vm from 'node:vm';
import ts from 'typescript';
import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';

const root=fileURLToPath(new URL('../../',import.meta.url));
const require=createRequire(new URL('../package.json',import.meta.url));
function load(path,react=React,fetcher=()=>{throw new Error('Unexpected request');}) {
 const cache=new Map();
 function compile(file) {
  if(cache.has(file))return cache.get(file);
  const output={};cache.set(file,output);
  const code=ts.transpileModule(readFileSync(file,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,jsx:ts.JsxEmit.ReactJSX,target:ts.ScriptTarget.ES2022}}).outputText;
  vm.runInNewContext(code,{exports:output,fetch:fetcher,require:(name)=>{
   if(name==='react')return react;
   if(!name.startsWith('.'))return require(name);
   const base=resolve(dirname(file),name),source=['.ts','.tsx'].map(ext=>base+ext).find(existsSync);
   assert.ok(source,`Missing test module ${name}`);return compile(source);
  }});
  return output;
 }
 return compile(path);
}
const path=resolve(root,'frontend/src/mrp/ScenarioAnalysis.tsx');
const view=load(resolve(root,'frontend/src/mrp/scenario-view.ts'));
// Real Python service result goes through stdout only; no scenario result is persisted.
const analysis=JSON.parse(execFileSync(resolve(root,'.venv/bin/python'),['-B','-c',
 "import json;from sc_platform.mrp.scenario_contracts import AnalysisRequest;from sc_platform.mrp.scenarios import analyze;print(json.dumps(analyze(AnalysisRequest(context={'start_date':'2026-05-18','reschedule_overdue_work':True},scenarios=[{'name':'A'},{'name':'B','service_level':'.99','demand_multiplier':'1.10','delay_days':7},{'name':'C','service_level':'.90','demand_multiplier':'.90'}]))))"],
 {cwd:root,maxBuffer:32*1024*1024,encoding:'utf8'}));

function nodes(tree) {
 if(tree==null||typeof tree!=='object')return [];
 const children=tree.props?.children;
 return [tree,...(Array.isArray(children)?children:[children]).flat(Infinity).flatMap(nodes)];
}
function harness(fetcher) {
 const values=[];let cursor=0;
 const mockReact={...React,useState(initial){const index=cursor++;if(!(index in values))values[index]=initial;return [values[index],next=>{values[index]=typeof next==='function'?next(values[index]):next;}];}};
 const {ScenarioAnalysis}=load(path,mockReact,fetcher);
 const planning={start_date:'2026-05-18',horizon_weeks:4,finished_products:[],forecast_model:'XGBoost pooled',demand_policy:'consume_forecast',production_lead_days:0,reschedule_overdue_work:true,allocated_stock:{},lookback_weeks:52,service_level:'.95',lead_variability:'auto',demand_variability:'historical'};
 return {render(){cursor=0;return ScenarioAnalysis({planning});}};
}

test('real service results render all sensitivity groups and selected scenario evidence',()=>{
 const {ScenarioResults}=load(path);
 for(const ref of analysis.requested) {
  const html=renderToStaticMarkup(React.createElement(ScenarioResults,{analysis,initialSelection:ref.calculation_id}));
  assert.ok(html.includes('Service level sensitivity'));
  assert.ok(html.includes('Demand sensitivity'));
  assert.ok(html.includes('Supplier delay analysis'));
  assert.ok(html.includes('Forecast publication')||html.includes('publication timestamp'));
  assert.ok(html.includes('2026-05-17'));
  assert.ok(html.includes('INSUFFICIENT DATA'));
  assert.ok(html.includes('Weekly scenario attribution'));
  assert.ok(html.includes(analysis.results[ref.calculation_id].calculation_id.slice(0,12)));
 }
});
test('comparison filtering retains increases and reductions with combined filters',()=>{
 const rows=[{sku:'A',week:'2026-05-18',incremental_procurement:'-5'},
 {sku:'A',week:'2026-05-25',incremental_procurement:'0'},
 {sku:'B',week:'2026-05-18',incremental_procurement:'5'}];
 assert.equal(view.filterAttribution(rows,'','',true).length,2);
 assert.equal(view.filterAttribution(rows,'A','2026-05-18',true)[0].incremental_procurement,'-5');
 assert.equal(view.filterAttribution(rows,'A','2026-05-25',true).length,0);
 assert.equal(view.filterAttribution(rows,'','',false).length,3);
 assert.equal(view.parseIdentities(' A, B, ').join('|'),'A|B');
});
test('scenario form transmits shared context and controls then displays actual API result',async()=>{
 let sent,release;
 const h=harness((url,options)=>{sent={url,body:JSON.parse(options.body)};return new Promise(resolve=>{release=resolve;});});
 let tree=h.render();
 const name=nodes(tree).find(n=>n.type==='input'&&n.props.value==='A · reference');
 name.props.onChange({target:{value:'Selected control'}});
 tree=h.render();
 const select=nodes(tree).find(n=>n.type==='select'&&n.props.value==='1.10');
 select.props.onChange({target:{value:'1.20'}});
 tree=h.render();
 const firstSupplier=nodes(tree).filter(n=>n.type==='input'&&n.props.placeholder==='Comma-separated IDs; empty = all')[0];
 firstSupplier.props.onChange({target:{value:'LNV-SYN-MFG-v1-SUP-001, LNV-SYN-MFG-v1-SUP-002'}});
 tree=h.render();
 const task=nodes(tree).find(n=>n.type==='form').props.onSubmit({preventDefault(){}});
 assert.equal(sent.url,'/api/mrp/scenario-analysis');
 assert.equal(sent.body.context.start_date,'2026-05-18');
 assert.equal(sent.body.context.reschedule_overdue_work,true);
 assert.equal(sent.body.scenarios[0].name,'Selected control');
 assert.equal(sent.body.scenarios[0].suppliers.length,2);
 assert.equal(sent.body.scenarios[1].demand_multiplier,'1.20');
 tree=h.render();
 assert.ok(nodes(tree).some(n=>n.type==='fieldset'&&n.props.disabled));
 assert.ok(nodes(tree).some(n=>n.props?.role==='status'));
 release({ok:true,json:async()=>analysis});await task;
 tree=h.render();
 assert.ok(nodes(tree).some(n=>n.props?.analysis===analysis));
 assert.ok(nodes(tree).some(n=>n.type==='fieldset'&&!n.props.disabled));
});
test('API errors leave actionable error state and clear loading',async()=>{
 const h=harness(async()=>({ok:false,json:async()=>({detail:'Operational scenarios unavailable: frozen source'})}));
 const task=nodes(h.render()).find(n=>n.type==='form').props.onSubmit({preventDefault(){}});
 await task;
 const tree=h.render();
 assert.ok(nodes(tree).some(n=>n.props?.tone==='error'&&n.props.children.includes('Operational scenarios unavailable')));
 assert.ok(!nodes(tree).some(n=>n.props?.role==='status'));
});
test('inspect and SKU controls switch result state; empty filters are explicit',()=>{
 let values=[],cursor=0;
 const mockReact={...React,useState(initial){const i=cursor++;if(!(i in values))values[i]=initial;return [values[i],next=>{values[i]=typeof next==='function'?next(values[i]):next;}];}};
 const {ScenarioResults}=load(path,mockReact);
 const render=()=>{cursor=0;return ScenarioResults({analysis});};
 let tree=render();
 // Inspect button is provided as a cell to the shared Table component.
 const table=nodes(tree).find(n=>n.props?.label==='Scenario comparison');
 table.props.rows[1].at(-1).props.onClick();
 tree=render();
 assert.equal(nodes(tree).find(n=>n.type==='select').props.value,analysis.requested[1].calculation_id);
 const component=nodes(tree).filter(n=>n.type==='select')[2];
 component.props.onChange({target:{value:'no matching SKU'}});
 tree=render();
 assert.ok(nodes(tree).some(n=>n.type==='p'&&n.props.children==='No attribution rows match these filters.'));
 assert.ok(nodes(tree).some(n=>n.type==='p'&&n.props.children==='No purchase recommendations for this selection.'));
});
