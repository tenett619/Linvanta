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
 function compile(file){
  if(cache.has(file))return cache.get(file);
  const exported={};cache.set(file,exported);
  const code=ts.transpileModule(readFileSync(file,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,jsx:ts.JsxEmit.ReactJSX,target:ts.ScriptTarget.ES2022}}).outputText;
  vm.runInNewContext(code,{exports:exported,fetch:fetcher,require:name=>{
   if(name==='react')return react;if(!name.startsWith('.'))return require(name);
   const base=resolve(dirname(file),name);return compile(['.ts','.tsx'].map(ext=>base+ext).find(existsSync));
  }});return exported;
 }return compile(path);
}
const path=resolve(root,'frontend/src/procurement/ProcurementIntelligence.tsx');
const views=load(resolve(root,'frontend/src/procurement/view.ts'));
const actual=JSON.parse(execFileSync(resolve(root,'.venv/bin/python'),['-B','-c',
 "import json;from sc_platform.procurement_intelligence.service import preview,allocate;from sc_platform.procurement_intelligence.contracts import PreviewRequest,AllocationRequest;p=preview(PreviewRequest(context={'start_date':'2026-05-18','reschedule_overdue_work':True}));r=next(r for r in p['recommendations'] if r['sku'].endswith('RM-002') and r['week']=='2026-06-08');a=allocate(AllocationRequest(context=p['planning_context'],recommendation_id=r['id']));print(json.dumps(dict(preview=p,allocation=a)))"],
 {cwd:root,maxBuffer:32*1024*1024,encoding:'utf8'}));
function nodes(tree){if(tree==null||typeof tree!=='object')return [];const ch=tree.props?.children;return [tree,...(Array.isArray(ch)?ch:[ch]).flat(Infinity).flatMap(nodes)];}
function controller(name,fetcher){
 const state=[];let cursor=0;
 const mock={...React,useState(initial){const i=cursor++;if(!(i in state))state[i]=initial;return [state[i],next=>{state[i]=typeof next==='function'?next(state[i]):next;}];}};
 const component=load(path,mock,fetcher)[name];
 return {render(props){cursor=0;return component(props);}};
}
const planning=actual.preview.planning_context;

test('calculated evidence renders explicit missing approval, weights and historical cost',()=>{
 const {ProcurementResults,AllocationResults}=load(path);
 const html=renderToStaticMarkup(React.createElement(ProcurementResults,{value:actual.preview,planning}));
 assert.ok(html.includes('HISTORICAL / SYNTHETIC'));
 assert.ok(html.includes('Single observed source')||html.includes('SINGLE OBSERVED SOURCE'));
 assert.ok(html.includes('Composite')&&html.includes('Unavailable'));
 assert.ok(html.includes('2026-05-17'));
 assert.ok(html.includes('6682167')||html.includes('6,682,167'));
 const allocation=renderToStaticMarkup(React.createElement(AllocationResults,{value:actual.allocation}));
 assert.ok(allocation.includes('UNVERIFIED')&&allocation.includes('UNAVAILABLE'));
 assert.ok(allocation.includes('220.454'));
 assert.ok(allocation.includes('No purchase order is created'));
});
test('exact material and supplier filters never invent alternate suppliers',()=>{
 const sku=actual.preview.materials[0].sku;
 assert.equal(views.comparisons(actual.preview,sku,'').length,1);
 assert.equal(views.comparisons(actual.preview,sku,'missing').length,0);
 assert.equal(views.historicalRows(actual.preview.price_groups[0].history,'no such PO').length,0);
 assert.equal(views.historicalRows(actual.preview.price_groups[0].history,'').length,actual.preview.price_groups[0].history.length);
});
test('preview sends shared planning context and clears loading on success',async()=>{
 let sent,finish;
 const h=controller('ProcurementIntelligence',(url,options)=>{sent={url,body:JSON.parse(options.body)};return new Promise(resolve=>{finish=resolve;});});
 let tree=h.render({planning});
 const task=nodes(tree).find(n=>n.type==='form').props.onSubmit({preventDefault(){}});
 assert.equal(sent.url,'/api/procurement/intelligence/preview');
 assert.equal(sent.body.context.start_date,'2026-05-18');
 assert.equal(sent.body.context.mode,'historical');
 assert.ok(nodes(h.render({planning})).some(n=>n.props?.role==='status'));
 finish({ok:true,json:async()=>actual.preview});await task;
 tree=h.render({planning});assert.ok(nodes(tree).some(n=>n.props?.value===actual.preview));
 assert.ok(!nodes(tree).some(n=>n.props?.role==='status'));
});
test('allocation selector sends exact server MRP identity and renders response',async()=>{
 let sent;
 const h=controller('ProcurementResults',async(url,options)=>{sent={url,body:JSON.parse(options.body)};return {ok:true,json:async()=>actual.allocation};});
 const props={value:actual.preview,planning:{...planning,start_date:'2026-11-09'}};let tree=h.render(props);
 const selected=nodes(tree).find(n=>n.type==='select'&&String(n.props.value).includes('|'));
 selected.props.onChange({target:{value:actual.allocation.recommendation.id}});
 tree=h.render(props);
 await nodes(tree).find(n=>n.type==='form').props.onSubmit({preventDefault(){}});
 assert.equal(sent.url,'/api/procurement/allocation/preview');
 assert.equal(sent.body.recommendation_id,actual.allocation.recommendation.id);
 assert.equal('quantity' in sent.body,false);
 assert.equal(sent.body.context.start_date,'2026-05-18');
 assert.equal(sent.body.expected_mrp_calculation_id,actual.preview.mrp_calculation_id);
 assert.ok(nodes(h.render(props)).some(n=>n.props?.value===actual.allocation));
});
test('API failure and unmatched supplier search are explicit',async()=>{
 const h=controller('ProcurementIntelligence',async()=>({ok:false,json:async()=>({detail:'Manufacturing source unavailable'})}));
 const task=nodes(h.render({planning})).find(n=>n.type==='form').props.onSubmit({preventDefault(){}});await task;
 assert.ok(nodes(h.render({planning})).some(n=>n.props?.tone==='error'&&n.props.children==='Manufacturing source unavailable'));
 const detail=controller('ProcurementResults',()=>{throw new Error('No network for filtering');});
 const props={value:actual.preview,planning};let tree=detail.render(props);
 nodes(tree).filter(n=>n.type==='select')[1].props.onChange({target:{value:'missing'}});
 tree=detail.render(props);
 assert.ok(nodes(tree).some(n=>n.type==='p'&&n.props.children==='No verified historical sourcing relationship matches these filters.'));
});
