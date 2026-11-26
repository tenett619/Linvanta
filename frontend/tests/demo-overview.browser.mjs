import assert from 'node:assert/strict';
import { mkdir } from 'node:fs/promises';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

// Optional browser acceptance. Playwright and Chrome are supplied by the audit runner.
const [playwrightModule, chrome, url, output] = process.argv.slice(2);
assert(playwrightModule && chrome && url && output, 'Expected Playwright module, Chrome executable, localhost URL and screenshot directory');
const origin = new URL(url).origin;
assert.equal(new URL(origin).hostname, '127.0.0.1');
const { chromium } = await import(pathToFileURL(resolve(playwrightModule)));
await mkdir(output, {recursive: true});
const browser = await chromium.launch({executablePath: chrome, headless: true, args: ['--disable-background-networking']});
const errors = [];
try {
  const context = await browser.newContext({viewport: {width: 1440, height: 1080}, serviceWorkers: 'block'});
  await context.route('**/*', route => {
    if (new URL(route.request().url()).origin === origin) return route.continue();
    errors.push('Unexpected external request');
    return route.abort();
  });
  const page = await context.newPage();
  page.on('pageerror', error => errors.push(error.message));
  page.on('requestfailed', request => errors.push(request.failure()?.errorText));
  page.on('response', response => { if (response.status() >= 400) errors.push(String(response.status())); });
  await page.goto(origin);
  const demand = page.locator('section').filter({has: page.getByRole('heading', {name: '模拟历史需求'})});
  const chart = demand.getByRole('group', {name: '各 SKU 模拟历史需求'});
  const lines = chart.locator('path.recharts-line-curve');
  await chart.locator('svg').waitFor();
  await lines.first().waitFor();
  assert.equal(await lines.count(), 3);
  assert.match(await demand.innerText(), /2026-07-12 至 2026-10-31 · 112 个记录日/);
  assert.equal(await page.getByRole('region', {name: '关键运营指标'}).locator('.kpi-card').count(), 6);
  assert.match(await page.getByRole('region', {name: '关键运营指标'}).innerText(), /1,177|1177/);
  assert.match(await page.getByRole('group', {name: '采购订单状态分布'}).innerText(), /逾期/);
  assert.match(await page.getByText(/未完成采购金额合计/).innerText(), /39,608\.00/);
  const inventory = page.locator('section').filter({has: page.getByRole('heading', {name: '库存分布', exact: true})});
  assert.equal(await inventory.locator('tbody tr').count(), 14);
  const snapshotResponse = await page.request.get(origin + '/api/demo/overview');
  assert.equal(snapshotResponse.status(), 200);
  const snapshot = await snapshotResponse.json();
  assert.equal(snapshot.lineage.classification, 'SYNTHETIC');
  for (const option of await demand.getByRole('checkbox').all()) await option.check();
  assert.equal(await lines.count(), 7);
  await page.screenshot({path: resolve(output, 'dashboard.png'), fullPage: true});
  await demand.screenshot({path: resolve(output, 'demand-trend.png')});

  const plot = chart.locator('svg.recharts-surface').first();
  await plot.hover({position: {x: 280, y: 90}});
  const tooltip = chart.locator('.recharts-tooltip-wrapper');
  await tooltip.getByText(/件／日/).first().waitFor();
  const tooltipText = await tooltip.innerText();
  const hoveredDate = tooltipText.match(/2026-\d\d-\d\d/)?.[0];
  assert.ok(hoveredDate, 'Tooltip includes the full ISO date');
  const expected = snapshot.demand_history.filter(point => point.date === hoveredDate);
  assert.equal(expected.length, 7);
  for (const {sku, units} of expected) {
    assert.ok(tooltipText.split('\n').some((line, index, rows) =>
      line.includes(sku) && rows.slice(index, index + 4).join(' ').includes(`${units} 件／日`)));
  }

  await demand.getByRole('combobox').selectOption('30');
  assert.match(await demand.innerText(), /2026-10-02 至 2026-10-31 · 30 个记录日/);
  await demand.getByRole('checkbox', {name: /SNS-04/}).uncheck();
  assert.equal(await lines.count(), 6);
  for (const option of await demand.getByRole('checkbox').all()) await option.uncheck();
  await demand.getByText('请选择要显示的 SKU。').waitFor();
  await demand.getByRole('checkbox', {name: /MTR-01/}).check();

  for (const width of [1440, 768, 375]) {
    await page.setViewportSize({width, height: 1080});
    await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), width);
    await demand.screenshot({path: resolve(output, `demand-${width}.png`)});
  }
  await page.getByRole('button', {name: '供应商', exact: true}).click();
  assert.equal(await page.locator('tbody tr').count(), snapshot.suppliers.length);
  await page.getByRole('button', {name: '采购', exact: true}).click();
  assert.equal(await page.locator('tbody tr').count(), snapshot.purchases.length);
  assert.deepEqual(errors, []);
  console.log('Dashboard KPI/PO/value, 112/30-day views, SKU filters, empty state, 1440/768/375 widths: PASS');
} finally {
  await browser.close();
}
