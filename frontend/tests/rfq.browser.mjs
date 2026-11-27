import assert from 'node:assert/strict';
import {openSync,closeSync,mkdirSync,mkdtempSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {resolve,join} from 'node:path';
import {pathToFileURL} from 'node:url';
import {spawn} from 'node:child_process';
import {once} from 'node:events';
import {createServer} from 'node:net';
import {setTimeout} from 'node:timers/promises';
const [playwrightModule, chrome, output] = process.argv.slice(2);
assert(playwrightModule && chrome && output, 'Expected Playwright module, Chrome executable and output directory');
const {chromium} = await import(pathToFileURL(resolve(playwrightModule)));
mkdirSync(output, {recursive:true});
const database = join(mkdtempSync(join(tmpdir(),'linvanta-rfq-browser-')), 'simulation.sqlite3');
const server = createServer();
server.listen(0,'127.0.0.1'); await once(server,'listening');
const port=server.address().port; await new Promise(resolve=>server.close(resolve));
const origin='http://127.0.0.1:'+port;
const api=origin+'/api/procurement/rfq/records';
let backend;
async function start() {
  const log=openSync(join(output,'runtime.log'),'a');
  backend=spawn('./.venv/bin/python',['-B','-c',
    'import sys,uvicorn; from pathlib import Path; from sc_platform.mvp.api import create_app; uvicorn.run(create_app(Path(sys.argv[1])),host="127.0.0.1",port=int(sys.argv[2]))',
    database,String(port)],
    {env:{PATH:process.env.PATH,HOME:process.env.HOME,PYTHONDONTWRITEBYTECODE:'1'},stdio:['ignore',log,log]});
  closeSync(log);
  for(let i=0;i<60;i++){
    if (backend.exitCode !== null) throw Error('FastAPI exited early: '+backend.exitCode);
    if (await fetch(api).then(response => response.ok).catch(() => false)) return;
    await setTimeout(100);
  }
  throw Error('FastAPI startup timed out');
}
async function stop() {
  if (backend?.exitCode === null) {backend.kill(); await once(backend,'exit');}
  backend=undefined;
}
let browser;
try {
 await start();
 browser=await chromium.launch({executablePath:chrome,headless:true,
   args:['--disable-background-networking']});
 const context=await browser.newContext({viewport:{width:1440,height:1080},acceptDownloads:true,serviceWorkers:'block'});
 const failures=[];
 const part='SYN-BROWSER-'+Date.now();
 await context.route('**/*',r=>new URL(r.request().url()).origin===origin?r.continue():r.abort());
 const page=await context.newPage();
 page.on('pageerror',e=>failures.push(e.message));
 page.on('console',message=>{if(message.type()==='error')failures.push(message.text());});
 page.on('response',response=>{if(response.status()>=400)failures.push(response.status()+' '+response.url());});
 const rfq=page.getByRole('region',{name:'RFQ Management & Quotation Comparison',exact:true});
 const button=name=>rfq.getByRole('button',{name,exact:true});
 const fill=(label,value)=>rfq.getByLabel(label,{exact:true}).fill(value);
 const notice=text=>rfq.getByText(text,{exact:true}).waitFor();
 async function navigate() {
   await page.getByRole('button',{name:'Manufacturing MRP',exact:true}).click();
   await page.getByText('Procurement Intelligence · supplier evaluation and MRP sourcing',{exact:true}).click();
   await rfq.getByRole('heading',{name:'RFQ Management & Quotation Comparison'}).waitFor();
 }
 await page.goto(origin);
 await navigate();
 await button('New RFQ').click();
 for (const [key,value] of Object.entries({'Buyer part number':part,'Part description':'Automotive mount',
   'Required Drawing Revision':'Rev B','Required quantity':'100','Required delivery date':'2026-07-10',
   'Comparison date (assumed PO date)':'2026-06-01','Expected suppliers (one per line)':'Supplier A\nSupplier B'})) await fill(key,value);
 await button('Create RFQ').click();
 await notice('RFQ created.');
 await button('Edit RFQ details').click();
 await fill('Part description','Automotive mount revision test');
 await button('Save RFQ details').click();
 await notice('RFQ details saved.');
 await button('Mark Sent (manual)').click();
 await notice('RFQ status updated.');
 for (const [key,value] of Object.entries({'Supplier':'Supplier A','Supplier part number':'A-01','Quoted Drawing Revision':'Rev B',
    'Unit price per PCS':'9.00','Currency':'USD','MOQ (PCS)':'100','Quoted lead time (calendar days)':'27',
    'Payment terms':'Net 30','Named delivery location':'Ningbo','Valid through':'2026-06-30'})) await fill(key,value);
 await rfq.getByLabel('Specification confirmation').selectOption('confirmed');
 await rfq.getByLabel('Incoterm').selectOption('FOB');
 await button('Add quotation').click();
 await notice('Quotation added.');
 await rfq.getByText('Awaiting quotation: Supplier B.',{exact:false}).waitFor();
 await button('Mark Quotes Received').click();
 await notice('RFQ status updated.');
 await button('Mark Evaluated').click();
 await notice('RFQ status updated.');
 await rfq.locator('select[name="quote_id"]').selectOption({label:'Supplier A · A-01'});
 await fill('Selection rationale','Matches Rev B and the planned delivery date.');
 await button('Save buyer decision').click();
 await notice('Buyer decision saved.');
 await button('Mark Awarded').click();
 await notice('RFQ status updated.');
 await button('Revise Supplier A').click();
 await fill('Unit price per PCS','8.75');
 await button('Save revision').click();
 await notice('Quotation revision saved.');
 await rfq.getByText(/Buyer decision requires re-evaluation/).waitFor();
 await rfq.getByText('Quotation revision history',{exact:true}).click();
 await rfq.getByRole('cell',{name:'Historical',exact:true}).waitFor();
 const current = (await (await page.request.get(api)).json()).find(r=>r.requirement.buyer_part_number===part);
 assert.equal(current.status,'Quotes Received'); assert.equal(current.awarded_supplier,null);
 await page.reload(); await navigate();
 await button('Open RFQ '+current.id).click();
 await rfq.getByText(/Buyer decision requires re-evaluation/).waitFor();
 await stop(); await start();
 await page.reload(); await navigate();
 await button('Open RFQ '+current.id).click();
 await rfq.getByText(/Buyer decision requires re-evaluation/).waitFor();
 await rfq.getByRole('cell',{name:'USD 875.00',exact:true}).waitFor();
 for(const width of [375,768,1440]){
   await page.setViewportSize({width,height:1080});
   await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth),width);
 }
 await button('Back to RFQs').click();
 await button('Load synthetic automotive RFQ').click();
 await notice('Synthetic RFQ created.');
 await rfq.locator('select[name="quote_id"]').selectOption({label:'Supplier B · SYN-BRACKET-B'});
 await fill('Selection rationale','Confirmed Rev B, no MOQ excess, and estimated EXW readiness before the required date.');
 await button('Save buyer decision').click();
 await notice('Buyer decision saved.');
 const [download]=await Promise.all([page.waitForEvent('download'),button('Export to Excel').click()]);
 assert.match(download.suggestedFilename(),/^RFQ-.*\.xlsx$/);
 await download.saveAs(join(output,'example-rfq.xlsx'));
 await notice('Excel report downloaded.');
 await page.getByLabel('Assume overdue open Work Orders complete in the first planning week',{exact:true}).check();
 await page.getByRole('button',{name:'Evaluate procurement intelligence',exact:true}).click();
 await page.getByRole('heading',{name:'Historical price analysis',exact:true}).waitFor();
 assert.deepEqual(failures,[]);
 console.log('PASS: creation, edit, supplier tracking, revision, status/award, decision review, refresh, backend restart, 375/768/1440 widths, Excel download and legacy procurement');
} finally {
 if(browser) await browser.close();
 await stop();
}
