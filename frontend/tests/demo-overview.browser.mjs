import assert from 'node:assert/strict';
import {mkdir} from 'node:fs/promises';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';

// Optional browser acceptance. Playwright and Chrome are supplied by the audit runner.
const [playwrightModule, chrome, url, output] = process.argv.slice(2);
assert(playwrightModule && chrome && url && output, 'Expected Playwright module, Chrome executable, localhost URL and screenshot directory');
const origin = new URL(url).origin;
assert.equal(new URL(origin).hostname, '127.0.0.1');
const {chromium} = await import(pathToFileURL(resolve(playwrightModule)));
await mkdir(output, {recursive: true});
const browser = await chromium.launch({executablePath: chrome, headless: true, args: ['--disable-background-networking']});

const words = {
  en: {overview: 'Operations Overview', chart: 'Simulated demand by SKU', metrics: 'Key operational metrics',
    total: 'Available inventory units', dateRange: 'Date range', day: 'units/day', week: 'Units per week', empty: 'Select a SKU to display.',
    supplier: 'Suppliers', supplierTitle: 'Supplier Analytics', procurement: 'Procurement', orderStatus: 'Overdue',
    scenario: 'Scenario Analysis', run: 'Run simulation', results: 'Simulation results',
    disclosure: 'SYNTHETIC', noDemand: 'No simulated demand history.'},
  'zh-CN': {overview: '运营总览', chart: '各 SKU 模拟历史需求', metrics: '关键运营指标',
    total: '库存总件数', dateRange: '日期范围', day: '件／日', week: '件／周', empty: '请选择要显示的 SKU。',
    supplier: '供应商', supplierTitle: '供应商分析', procurement: '采购', orderStatus: '逾期',
    scenario: '情景模拟', run: '运行模拟', results: '天模拟结果',
    disclosure: '合成数据', noDemand: '当前没有模拟历史需求记录。'},
  ru: {overview: 'Обзор операций', chart: 'Смоделированный спрос по SKU', metrics: 'Ключевые операционные показатели',
    total: 'Доступный запас, шт.', dateRange: 'Период', day: 'шт./день', week: 'шт. в неделю', empty: 'Выберите SKU для отображения.',
    supplier: 'Поставщики', supplierTitle: 'Аналитика поставщиков', procurement: 'Закупки', orderStatus: 'Просрочен',
    scenario: 'Анализ сценариев', run: 'Запустить моделирование', results: 'Результаты моделирования',
    disclosure: 'СИНТЕТИЧЕСКИЕ ДАННЫЕ', noDemand: 'Нет истории смоделированного спроса.'},
};

try {
  const context = await browser.newContext({locale: 'ru-RU', viewport: {width: 1440, height: 1080}, serviceWorkers: 'block'});
  const errors = [];
  const injectedFailures = [];
  await context.route('**/*', route => {
    if (new URL(route.request().url()).origin === origin) return route.continue();
    errors.push('Unexpected external request');
    return route.abort();
  });
  const p = await context.newPage();
  p.on('pageerror', error => errors.push(error.message));
  p.on('requestfailed', request => errors.push(request.failure()?.errorText));
  p.on('response', response => {
    if (response.status() >= 400) {
      const key = response.status() + ' ' + new URL(response.url()).pathname;
      if (!injectedFailures.includes(key)) errors.push(key);
    }
  });

  const data = await (await p.request.get(origin + '/api/demo/overview')).json();
  const lang = p.locator('.language-control select');
  const heading = name => p.getByRole('heading', {name, exact: true});
  const button = name => p.getByRole('button', {name, exact: true});
  const viewport = async width => {
    await p.setViewportSize({width, height: 1080});
    await p.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
    assert.equal(await p.evaluate(() => document.documentElement.scrollWidth), width);
  };
  const boot = await p.goto(origin);
  assert.equal(boot.status(), 200);
  await heading(words.en.overview).waitFor();
  assert.equal(await lang.inputValue(), 'en');
  const sameDocument = await p.evaluate(() => performance.timeOrigin);

  for (const [code, w] of Object.entries(words)) {
    await viewport(1440);
    await lang.selectOption(code);
    await heading(w.overview).waitFor();
    assert.equal(await p.locator('html').getAttribute('lang'), code);
    const metrics = p.getByRole('region', {name: w.metrics});
    assert.equal(await metrics.locator('.kpi-card').count(), 6);
    const stock = metrics.locator('.kpi-card').filter({hasText: w.total}).locator('strong');
    assert.equal(await stock.innerText(), new Intl.NumberFormat(code).format(data.metrics.inventory_units));
    await p.locator('.provenance .badge').getByText(w.disclosure, {exact: true}).first().waitFor();
    const chart = p.getByRole('group', {name: w.chart});
    const lines = chart.locator('path.recharts-line-curve');
    await lines.first().waitFor();
    assert.equal(await lines.count(), 3);
    const cadence = p.locator('.demo-demand-options select').filter({has: p.locator('option[value="weekly"]')});
    const dateControl = p.locator('.demo-demand-options select').filter({has: p.locator('option[value="30"]')});
    assert.equal(await cadence.inputValue(), 'weekly');
    await dateControl.selectOption('30');
    const dates = new Intl.DateTimeFormat(code, {dateStyle: 'medium', timeZone: 'UTC'});
    const range = dates.formatRange(new Date('2026-10-02'), new Date('2026-10-31'));
    await p.getByText(range, {exact: false}).first().waitFor();
    await chart.locator('svg.recharts-surface').first().hover({position: {x: 275, y: 80}});
    await chart.locator('.recharts-tooltip-wrapper').getByText(w.week, {exact: false}).first().waitFor();
    await cadence.selectOption('daily');
    assert.equal(await dateControl.inputValue(), '30');
    await chart.locator('svg.recharts-surface').first().hover({position: {x: 310, y: 80}});
    await chart.locator('.recharts-tooltip-wrapper').getByText(w.day, {exact: false}).first().waitFor();
    await cadence.selectOption('weekly');
    assert.match(await chart.locator('.chart-legend').innerText(), /BRG-03/);
    await p.locator('.demo-demand-controls').getByRole('checkbox', {name: /SNS-04/}).check();
    assert.equal(await lines.count(), 4);
    // Check a live switch while the chart has a non-default filter and selection.
    if (code === 'en') {
      await lang.selectOption('ru');
      await heading(words.ru.overview).waitFor();
      assert.equal(await p.getByRole('group', {name: words.ru.chart}).locator('path.recharts-line-curve').count(), 4);
      assert.equal(await dateControl.inputValue(), '30');
      await lang.selectOption('en');
    }
    for (const option of await p.locator('.demo-demand-controls').getByRole('checkbox').all()) await option.uncheck();
    await p.getByText(w.empty, {exact: true}).waitFor();
    await p.locator('.demo-demand-controls').getByRole('checkbox', {name: /MTR-01/}).check();
    await viewport(768);
    await viewport(375);
    await p.screenshot({path: resolve(output, code + '-dashboard-375.png'), fullPage: true});

    await button(w.supplier).click();
    await heading(w.supplierTitle).waitFor();
    assert.equal(await p.locator('tbody tr').count(), data.suppliers.length);
    await viewport(375);
    await button(w.procurement).click();
    await heading(w.procurement).waitFor();
    assert.equal(await p.locator('tbody tr').count(), data.purchases.length);
    await p.locator('td').getByText(w.orderStatus, {exact: true}).first().waitFor();
    const money = new Intl.NumberFormat(code, {style: 'currency', currency: 'USD', currencyDisplay: 'code'});
    await p.getByText(money.format(data.purchases[0].unit_price), {exact: true}).first().waitFor();
    await viewport(375);

    await button(w.scenario).click();
    await heading(w.scenario).waitFor();
    await button(w.run).click();
    await p.getByRole('heading', {name: w.results, exact: false}).waitFor();
    await viewport(375);
    if (code === 'ru') {
      await p.screenshot({path: resolve(output, 'ru-scenario-375.png'), fullPage: true});
      await lang.selectOption('en');
      await p.getByRole('heading', {name: words.en.results, exact: false}).waitFor();
      await lang.selectOption('ru');
    }
    await p.locator('.sci-navigation button').first().click();
  }
  assert.equal(await p.evaluate(() => performance.timeOrigin), sameDocument);
  await p.reload();
  await heading(words.ru.overview).waitFor();
  assert.equal(await lang.inputValue(), 'ru');

  let respond;
  const gate = new Promise(resolve => {respond = resolve;});
  await p.route('**/api/demo/overview', async route => {
    await gate;
    await route.fulfill({json: {...data, demand_history: [], inventory: [], suppliers: [], purchases: [], risks: []}});
  });
  try {
    await p.reload({waitUntil: 'domcontentloaded'});
    await p.getByText('Загрузка синтетических данных…').waitFor();
  } finally { respond(); }
  await p.getByText(words.ru.noDemand, {exact: true}).waitFor();
  await lang.selectOption('zh-CN');
  await p.getByText(words['zh-CN'].noDemand, {exact: true}).waitFor();
  await p.unroute('**/api/demo/overview');

  injectedFailures.push('503 /api/demo/overview');
  await p.route('**/api/demo/overview', route => route.fulfill({status: 503, json: {detail: 'raw diagnostic'}}));
  await p.reload();
  await p.getByRole('alert').getByText('无法加载演示数据，请重试。').waitFor();
  await lang.selectOption('ru');
  await p.getByRole('alert').getByText('Не удалось загрузить демоданные. Повторите попытку.').waitFor();
  await p.unroute('**/api/demo/overview');

  injectedFailures.push('422 /api/demo/scenario');
  await p.route('**/api/demo/scenario', route => route.fulfill({status: 422, json: {detail: '该 SKU 没有需求历史'}}));
  await p.reload();
  await button(words.ru.scenario).click();
  await button(words.ru.run).click();
  await p.getByRole('alert').getByText('Для этого SKU нет истории спроса.').waitFor();
  await lang.selectOption('en');
  await p.getByRole('alert').getByText('This SKU has no demand history.').waitFor();

  await p.evaluate(() => localStorage.setItem('linvanta.language', 'fr'));
  await p.reload();
  await heading(words.en.overview).waitFor();
  assert.equal(await lang.inputValue(), 'en');
  assert.deepEqual(errors, []);
  console.log('PASS: en/zh-CN/ru views, chart and KPI text, persistence, localized loading/empty/errors, 1440/768/375px');
} finally {
  await browser.close();
}
