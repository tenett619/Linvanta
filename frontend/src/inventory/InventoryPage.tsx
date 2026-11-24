import {Provenance, Quality} from '../Provenance';
import { useEffect, useState } from 'react';
import { Alert, Table } from '../ui';
import { InventoryError, loadInventory, loadSyncStatus, sameSnapshot, type Balance, type Source, type SyncStatus } from './api';
import './inventory.css';

const unknown = '—';
const sourceLabels = {demo: 'Demo / 模拟数据', erpnext: 'ERPNext / 已同步库存快照'};
const syncLabels = {
  not_configured: '未配置', never_synced: '尚未同步', running: '同步中',
  success: '成功', failed: '失败',
};
const errorMessages: Record<string, string> = {
  snapshot_unavailable: '没有可用的 ERPNext 库存快照。请联系管理员确认公司配置及最近一次同步。',
  configuration: 'ERPNext 库存连接未配置。请检查服务端的站点和公司设置。',
  storage_configuration: 'ERPNext 库存快照路径配置无效。请联系管理员。',
  storage_unavailable: '库存快照暂时无法读取。请重试或联系管理员。',
  invalid_inventory_source: '服务端库存数据源配置无效。请联系管理员。',
  snapshot_changed: '读取期间库存快照发生变化。请刷新重试。',
};

function decimal(value: string | null | undefined, minimumFractionDigits = 0) {
  if (value == null) return unknown;
  if (!minimumFractionDigits || !/^-?\d+(\.\d+)?$/.test(value)) return value;
  const [whole, fraction = ''] = value.split('.');
  return `${whole}.${fraction.padEnd(minimumFractionDigits, '0')}`;
}

function money(value: string | null | undefined, currency?: string | null) {
  if (value == null) return unknown;
  const amount = decimal(value, 2);
  return currency ? `${currency} ${amount}` : amount;
}

function timestamp(value: string | null | undefined) {
  if (!value) return unknown;
  const date = new Date(value);
  return <time dateTime={value} title={value}>{Number.isNaN(date.getTime()) ? value :
    date.toLocaleString('zh-CN', {dateStyle: 'medium', timeStyle: 'long'})}</time>;
}

function demoWarning(available: string | undefined, safety: string | null | undefined,
  reorder: string | null | undefined) {
  if (available == null || safety == null || reorder == null) return unknown;
  if (BigInt(available) < BigInt(safety)) return '低于安全库存';
  return BigInt(available) <= BigInt(reorder) ? '达到补货点' : '正常';
}

function erpBalance(row: Balance, currency?: string | null) {
  return [
    row.sku, row.item?.product ?? unknown, row.warehouse_id, row.stock_uom ?? unknown,
    decimal(row.actual_qty, 2), decimal(row.projected_qty, 2), row.reserved_stock ?? unknown,
    row.reserved_qty ?? unknown, row.unreserved_on_hand_qty ?? unknown, row.item?.safety_stock ?? unknown,
    money(row.valuation_rate, currency), money(row.stock_value, currency),
  ];
}

type Inventory = Awaited<ReturnType<typeof loadInventory>>;

export function InventoryPage() {
  const [data, setData] = useState<Inventory>();
  const [status, setStatus] = useState<SyncStatus>();
  const [source, setSource] = useState<Source>();
  const [error, setError] = useState('');
  const [statusError, setStatusError] = useState(false);
  const [busy, setBusy] = useState(true);
  const [revision, setRevision] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    const {signal} = controller;

    async function refresh() {
      setBusy(true);
      setError('');
      setStatus(undefined);
      setStatusError(false);
      let currentSource: Source | undefined;
      try {
        const next = await loadInventory(signal);
        if (signal.aborted) return;
        currentSource = next.balances.source;
        setSource(currentSource);
        setData(next);
      } catch (failure) {
        if (signal.aborted) return;
        const problem = failure instanceof InventoryError ? failure : undefined;
        currentSource = problem?.source;
        if (currentSource) {
          setSource(currentSource);
          setData(previous => previous?.balances.source === currentSource ? previous : undefined);
        }
        setError(errorMessages[problem?.code ?? ''] ?? '无法读取库存数据。请刷新重试。');
      }
      if (currentSource === 'erpnext') {
        try {
          const nextStatus = await loadSyncStatus(signal);
          if (!signal.aborted) setStatus(nextStatus);
        } catch {
          if (!signal.aborted) setStatusError(true);
        }
      }
      if (!signal.aborted) setBusy(false);
    }

    void refresh();
    return () => controller.abort();
  }, [revision]);

  const balances = data?.balances;
  const policies = data?.policies;
  const demo = source === 'demo';
  const statusMatches = Boolean(balances && status && sameSnapshot(balances, status));
  const latestSnapshotDiffers = Boolean(balances && status?.snapshot_id != null && !statusMatches);
  const stale = Boolean(balances?.lineage?.freshness === 'stale' || balances?.lineage?.freshness === 'historical' || balances?.stale || policies?.stale || (statusMatches && status?.stale) || latestSnapshotDiffers);
  const freshness = !balances ? unknown : stale ? '是' : error || statusError || !statusMatches ? '未确认' : '否';
  const demoPolicies = new Map(policies?.items.map(row => [JSON.stringify([row.sku, row.warehouse_id]), row]));

  return <div className="inventory-page">
    <header className="inventory-heading">
      <h1>库存</h1>
      <button type="button" aria-disabled={busy} onClick={() => {if (!busy) setRevision(value => value + 1);}}>
        刷新库存
      </button>
    </header>
    <section className="panel" aria-label="库存数据来源">
      <dl className="inventory-metadata">
        <div><dt>数据源</dt><dd>{source ? sourceLabels[source] : unknown}</dd></div>
        <div><dt>快照 ID</dt><dd>{balances?.snapshot_id ?? unknown}</dd></div>
        {demo ? <div><dt>模拟基准日期</dt><dd>{balances?.as_of_date ?? unknown}</dd></div> : <>
          <div><dt>ERPNext 公司</dt><dd>{balances?.company ?? status?.company ?? unknown}</dd></div>
          <div><dt>最近成功同步</dt><dd>{timestamp(status?.synchronized_at ?? balances?.synchronized_at)}</dd></div>
          <div><dt>同步状态</dt><dd>{status ? syncLabels[status.state] : unknown}</dd></div>
          <div><dt>当前快照是否陈旧</dt><dd>{freshness}</dd></div>
        </>}
      </dl>
    </section>
    {busy && <p className="muted" role="status">正在读取库存快照…</p>}
    {error && <Alert tone="error">{error}{data && ' 当前显示上次成功读取的数据。'}</Alert>}
    {statusError && <Alert tone="warning">无法读取 ERPNext 同步状态。请刷新重试。</Alert>}
    {stale && <Alert tone="warning">{latestSnapshotDiffers ? '已有新的库存快照，请刷新查看。' :
      '当前显示上次成功同步的库存快照。'}</Alert>}
    {balances?.lineage && <Provenance value={balances.lineage}/>}
    {balances?.data_quality && <Quality groups={{'First page of inventory positions': balances.data_quality}}/>}
    {balances && <section className="panel">
      <h2>库存余额</h2>
      {balances.items.length === 0 ? <Alert tone="neutral">此快照没有库存余额记录。</Alert> :
        demo ? <Table label="模拟库存余额" headers={['SKU', '产品', '类别', '仓库', '可用库存', '安全库存', '补货点', '状态']}
          rows={balances.items.map(row => {
            const policy = demoPolicies.get(JSON.stringify([row.sku, row.warehouse_id]));
            return [row.sku, row.product, row.category, row.warehouse_id, row.available_qty ?? unknown,
              policy?.safety_stock ?? unknown, policy?.reorder_point ?? unknown,
              demoWarning(row.available_qty, policy?.safety_stock, policy?.reorder_point)];
          })} /> :
          <Table label="ERPNext 库存余额" headers={['SKU', '物料名称', '仓库', '库存单位', '实际库存', '预计库存',
            '预留库存', '预留需求量', '未预留现货', '物料安全库存', '估值单价（每库存单位）', '库存价值']}
          rows={balances.items.map(row => erpBalance(row, balances.currency))} />}
    </section>}
    {!demo && policies && <section className="panel">
      <h2>补货策略</h2>
      {policies.items.length === 0 ? <Alert tone="neutral">此快照没有补货策略。</Alert> :
        <Table label="ERPNext 补货策略" headers={['SKU', '目标仓库', '仓库组', '库存单位', '补货点', '补货量', '物料申请类型']}
          rows={policies.items.map(row => [row.sku, row.warehouse_id, row.warehouse_group_id ?? unknown,
            row.item?.stock_uom ?? unknown, row.reorder_point ?? unknown, row.reorder_qty ?? unknown,
            row.material_request_type ?? unknown])} />}
    </section>}
  </div>;
}
