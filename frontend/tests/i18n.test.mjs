import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';
import ts from 'typescript';

function load(file) {
  const source = readFileSync(new URL('../src/i18n/' + file, import.meta.url), 'utf8');
  const {outputText} = ts.transpileModule(source, {
    compilerOptions: {module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022},
  });
  const exports = {};
  runInNewContext(outputText, {exports});
  return exports;
}

const {messages, languages, isLanguage, defaultLanguage, translate} = load('messages.ts');
const {demoKey, demoLabel, demoRisk} = load('demo-text.ts');
const ru = (key, params) => translate('ru', key, params);

test('all message keys contain three usable translations and the same interpolation tokens', () => {
  assert.equal(defaultLanguage, 'en');
  assert.equal(isLanguage('ru'), true);
  assert.equal(isLanguage('fr'), false);
  assert.equal(isLanguage(null), false);
  const tokens = text => Array.from(text.matchAll(/\{(\w+)\}/g), match => match[1]).sort();
  for (const [key, row] of Object.entries(messages)) {
    assert.equal(row.length, languages.length, key);
    assert.ok(row.every(text => text.trim()), key);
    for (const text of row) assert.deepEqual(tokens(text), tokens(row[0]), key);
  }
  assert.equal(ru('coverageDays', {range: '12–31', count: '20'}), '12–31 · дней с данными: 20');
});

test('wire labels, errors and risks localize without modifying identifiers', () => {
  assert.equal(demoKey('该 SKU 没有需求历史'), 'missingHistory');
  assert.equal(demoKey('constructor', 'scenarioError'), 'scenarioError');
  assert.equal(demoLabel(ru, 'BRG-03'), 'BRG-03');
  assert.equal(demoLabel(ru, '逾期'), 'Просрочен');
  assert.equal(demoRisk(ru, '深圳 · BRG-03 · 低于安全库存'), 'Шэньчжэнь · BRG-03 · Ниже страхового запаса');
  assert.equal(demoRisk(ru, '采购单 #1002 · 采购单已逾期 · 晚于承诺交期'),
    'Заказ № 1002 · Заказ на закупку просрочен · Позже обещанной даты поставки');
});
