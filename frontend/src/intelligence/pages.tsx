import { useState } from 'react';
import { Alert, Table } from '../ui';
import { Cards, Chart, DataTable, missing, money, number, percent, type Column } from './components';
import type { Amount, Bin, Data, Definition, GlLine, PurchaseLine, ReceiptLine } from './api';

type Props = {data: Data; definitions: Record<string, Definition>; selectSupplier: (supplier: string) => void};
const id = (row: {id: string}) => row.id;
const series = (entries: [string, Amount | number | undefined][]) => entries.map(([label, value]) => ({label, value}));
const short = (value: string) => value.replace(/^LNV-TEST(?:-SKU-)?\s*/, '').replace(/ - LTC$/, '');
function useView({data, definitions}: Props) {
  const {categories: c, dashboard: d, snapshot} = data;
  const m = (value: Amount | number | undefined, precision = 2) => money(value, snapshot.currency, precision);
  const overall = d.overall_delivery[0];
  const supplierSpend = Object.entries(d.supplier_metrics).map(([supplier, metrics]) => ({
    label: short(d.supplier_names[supplier] ?? supplier), value: metrics.total_purchase_spend,
  }));
  const warehouseValues = c.inventory.inventory_distribution_by_warehouse.map(row => ({label: short(row.warehouse), value: row.stock_value}));
  const itemValues = c.inventory.stock_value_by_item.map(row => ({label: short(row.item), value: row.stock_value}))
    .sort((a, b) => Number(b.value) - Number(a.value));
  const card = (id: string, label: string, value: string | number, warning = false) => ({id, label, value, warning});
  return {c, d, m, overall, supplierSpend, warehouseValues, itemValues, card, definitions};
}

function PurchaseTable({rows, format}: {rows: PurchaseLine[]; format: (v: Amount, precision?: number) => string}) {
  const quantity = (label: string, key: 'ordered' | 'received' | 'outstanding'): Column<PurchaseLine> => ({
    label, value: r => r[key], numeric: true, render: r => r[key] == null ? missing : `${number(r[key])} ${r.uom}`,
  });
  return <DataTable title="Purchase order lines" rows={rows} rowId={id} columns={[
    {label: 'PO number', value: r => r.po}, {label: 'Supplier', value: r => r.supplier}, {label: 'Transaction date', value: r => r.date},
    {label: 'Item', value: r => r.item}, quantity('Ordered', 'ordered'), quantity('Received', 'received'),
    {label: 'Unit price', value: r => r.rate, numeric: true, render: r => r.rate == null ? missing : `${format(r.rate, 9)} / ${r.rate_uom}`},
    {label: 'Line net value', value: r => r.value, numeric: true, render: r => format(r.value)},
    quantity('Outstanding', 'outstanding'), {label: 'Status', value: r => r.status},
  ]}/>;
}

function ReceiptTable({rows, format, title = 'Receipt history'}: {rows: ReceiptLine[]; format: (v: Amount, precision?: number) => string; title?: string}) {
  return <DataTable title={title} rows={rows} rowId={id} columns={[
    {label: 'Receipt', value: r => r.receipt}, {label: 'Posting date', value: r => r.date},
    {label: 'PO number', value: r => r.po}, {label: 'Item', value: r => r.item},
    {label: 'Quantity', value: r => r.qty, numeric: true, render: r => r.qty == null ? missing : `${number(r.qty)} ${r.uom}`},
    {label: 'PO rate', value: r => r.po_rate, numeric: true, render: r => format(r.po_rate, 9)},
    {label: 'Receipt rate', value: r => r.receipt_rate, numeric: true, render: r => format(r.receipt_rate, 9)},
    {label: 'Line net value', value: r => r.value, numeric: true, render: r => format(r.value)},
    {label: 'Price variance', value: r => r.variance, numeric: true, render: r => format(r.variance)},
  ]}/>;
}

export function Overview(props: Props) {
  const {c, d, m, overall, supplierSpend, warehouseValues, itemValues, card, definitions} = useView(props);
  const p = c.procurement, f = c.fulfillment, gl = c.financial.gl_debit_credit_reconciliation;
  const priceExceptions = d.receipt_lines.filter(r => r.variance != null && Number(r.variance) !== 0).length;
  const late = c.supplier.filter(r => r.supplier_delivery_performance.completed_lines_with_due_date >
    r.supplier_delivery_performance.on_time_completed_lines);
  const alerts = [
    f.overdue_purchase_orders > 0 && `${f.overdue_purchase_orders} POs have an open line past its due date. Review open lines in Procurement.`,
    f.partially_received_orders > 0 && `${f.partially_received_orders} POs have received some stock and still have quantity remaining. Confirm the remaining deliveries.`,
    !!c.warehouse.zero_stock_positions && `${c.warehouse.zero_stock_positions} stock positions have zero physical stock. Review availability in Inventory.`,
    priceExceptions > 0 && `${priceExceptions} receipt lines differ from their linked PO rates. Review the price comparison in Procurement.`,
    late.length > 0 && `${late.length} suppliers have at least one late completed line. Review delivery dates and sample sizes in Suppliers.`,
    gl.unbalanced_vouchers > 0 && `${gl.unbalanced_vouchers} vouchers have unequal debit and credit totals. Inspect the entries in Financial.`,
    gl.unknown_balance_vouchers > 0 && `${gl.unknown_balance_vouchers} vouchers have missing amounts. Check those vouchers before reconciling.`,
    c.financial.inventory_to_stock_in_hand_difference != null && Number(c.financial.inventory_to_stock_in_hand_difference) !== 0 &&
      'Inventory valuation differs from the default stock account. Review the financial reconciliation.',
  ].filter(Boolean);
  const ranking = [...c.supplier].filter(s => s.supplier_on_time_delivery_rate != null)
    .sort((a, b) => Number(b.supplier_on_time_delivery_rate) - Number(a.supplier_on_time_delivery_rate));
  return <>
    <Cards definitions={definitions} items={[
      card('total_purchase_spend', 'Total purchase spend', m(p.total_purchase_spend)),
      card('purchase_order_count', 'Purchase orders', p.purchase_order_count),
      card('outstanding_purchase_order_value', 'Outstanding PO value', m(p.outstanding_purchase_order_value)),
      card('purchase_receipt_count', 'Purchase receipts', p.purchase_receipt_count),
      card('supplier_on_time_delivery_rate', 'Supplier on-time delivery', percent(overall?.supplier_on_time_delivery_rate)),
      card('total_inventory_value', 'Inventory value', m(c.inventory.total_inventory_value)),
      card('overdue_purchase_orders', 'Overdue purchase orders', f.overdue_purchase_orders, f.overdue_purchase_orders > 0),
      card('gl_debit_credit_reconciliation', 'Financial reconciliation', !gl.voucher_count ? 'No vouchers' :
        gl.unbalanced_vouchers ? 'Differences found' : gl.unknown_balance_vouchers ? missing : 'Balanced', !!gl.unbalanced_vouchers),
    ]}/>
    <section className="panel"><h2>Historical demand unavailable</h2>
      <p>The published ERPNext extract lacks representative sales and material consumption history. Demand forecasting is unavailable.</p>
    </section>
    <section className="panel sci-alerts"><h2>Operational alerts</h2>
      {alerts.length ? <ul>{alerts.map(alert => <li key={String(alert)}>{alert}</li>)}</ul> : <p>No alerts for the selected filters.</p>}
    </section>
    <div className="sci-charts">
      <Chart title="Procurement spend overview" rows={supplierSpend} format={m}/>
      <Chart title="Supplier performance ranking" format={percent} rows={ranking.map(s => ({
        label: `${short(s.supplier_name ?? s.supplier)} · n=${s.supplier_delivery_performance.completed_lines_with_due_date}`,
        value: s.supplier_on_time_delivery_rate,
      }))}/>
      <Chart title="Inventory value by warehouse" rows={warehouseValues} format={m}/>
      <Chart title="Purchase order fulfillment" rows={series([['Mean line fulfillment', p.purchase_order_fulfillment_rate], ['Fully received orders', f.receipt_completion_rate]])} format={percent}/>
      <Chart title="Inventory distribution by item" rows={itemValues} format={m}/>
      <Chart title="Outstanding procurement summary" rows={series([['Outstanding', f.outstanding_purchase_orders], ['Overdue (subset)', f.overdue_purchase_orders], ['Partially received', f.partially_received_orders]])}/>
    </div>
  </>;
}

export function ProcurementPage(props: Props) {
  const {c, d, m, supplierSpend, card, definitions} = useView(props);
  const p = c.procurement;
  return <>
    <Cards definitions={definitions} items={[
      card('total_purchase_spend', 'Total purchase spend', m(p.total_purchase_spend)), card('purchase_order_count', 'Purchase orders', p.purchase_order_count),
      card('average_purchase_order_value', 'Average PO value', m(p.average_purchase_order_value)),
      card('outstanding_purchase_order_value', 'Outstanding PO value', m(p.outstanding_purchase_order_value)),
      card('purchase_price_variance', 'Purchase price variance', m(p.purchase_price_variance.value, 9)),
      card('purchase_order_fulfillment_rate', 'PO fulfillment rate', percent(p.purchase_order_fulfillment_rate)),
    ]}/>
    <div className="sci-charts">
      <Chart title="Procurement spend by supplier" rows={supplierSpend} format={m}/>
      <Chart title="Purchase spend by item · line net" rows={d.spend_by_item.map(r => ({label: short(r.item), value: r.value}))} format={m}/>
      <Chart title="Purchase order status distribution" rows={series(Object.entries(d.status_counts))}/>
      <Chart title="Outstanding PO value by supplier" rows={Object.entries(d.supplier_metrics).map(([name, r]) => ({label: short(name), value: r.outstanding_purchase_order_value}))} format={m}/>
      <Chart title="Purchase price comparison · receipt lines" rows={d.receipt_lines.map(r => ({label: `${r.receipt} · ${short(r.item)} · ${r.uom} · ${r.id}`, value: r.po_rate, second: r.receipt_rate}))}
        format={v => m(v, 9)} valueLabel="Linked PO rate" secondLabel="Receipt rate"/>
      <Chart title="Purchase receipt progress" rows={series([['Fully received', c.fulfillment.fully_received_orders], ['Partially received', c.fulfillment.partially_received_orders], ['Outstanding', c.fulfillment.outstanding_purchase_orders]])}/>
    </div>
    <PurchaseTable rows={d.purchase_orders} format={m}/>
    <ReceiptTable rows={d.receipt_lines} format={m} title="Receipt price detail · per stock unit"/>
  </>;
}

export function SuppliersPage(props: Props) {
  const {c, d, m, overall, card, definitions} = useView(props);
  const [selected, setSelected] = useState<string[]>([]);
  const [detail, setDetail] = useState('');
  const delivery = new Map(c.supplier.map(row => [row.supplier, row]));
  const scorecard = Object.entries(d.supplier_metrics).map(([name, metrics]) => ({name, metrics, delivery: delivery.get(name)}));
  const formatRate = (value: Amount | undefined, samples: number | undefined) => value == null ? missing : `${percent(value)} (n=${samples})`;
  const nameOf = (name: string) => d.supplier_names[name] ?? name;
  const detailRows = detail ? d.purchase_orders.filter(row => row.supplier === detail) : [];
  const detailReceipts = detail ? d.receipt_lines.filter(row => row.supplier === detail) : [];
  const performance = delivery.get(detail)?.supplier_delivery_performance;
  return <>
    <Cards definitions={definitions} items={[
      card('supplier_delivery_performance', 'Suppliers in scope', scorecard.length), card('supplier_purchase_spend', 'Total supplier spend', m(c.procurement.total_purchase_spend)),
      card('average_supplier_lead_time', 'Average lead time', overall?.average_supplier_lead_time == null ? missing : `${number(overall.average_supplier_lead_time)} days`),
      card('supplier_on_time_delivery_rate', 'On-time final completion', formatRate(overall?.supplier_on_time_delivery_rate, overall?.supplier_delivery_performance.completed_lines_with_due_date)),
      card('outstanding_purchase_order_value', 'Outstanding PO value', m(c.procurement.outstanding_purchase_order_value)),
    ]}/>
    <p className="muted">Delivery rates use eligible PO lines. First delivery is the first positive receipt. Final completion follows cumulative accepted quantities, including split receipts and returns. Fewer than five eligible completions are shown as a small sample. Price comparisons use linked PO rates. Market price competitiveness is unavailable because the snapshot has no market benchmark.</p>
    <DataTable title="Supplier scorecard" rows={scorecard} rowId={r => r.name} columns={[
      {label: 'Supplier', value: r => nameOf(r.name), render: r => <button className="sci-link" onClick={() => setDetail(r.name)}>{nameOf(r.name)}</button>},
      {label: 'Purchase spend', value: r => r.metrics.total_purchase_spend, numeric: true, render: r => m(r.metrics.total_purchase_spend)},
      {label: 'PO count', value: r => r.metrics.purchase_order_count, numeric: true},
      {label: 'Receipt count', value: r => r.metrics.purchase_receipt_count, numeric: true},
      {label: 'First delivery on time', value: r => r.delivery?.supplier_delivery_performance.first_delivery_on_time_rate, numeric: true,
        render: r => formatRate(r.delivery?.supplier_delivery_performance.first_delivery_on_time_rate, r.delivery?.supplier_delivery_performance.first_deliveries_with_due_date)},
      {label: 'Final completion on time', value: r => r.delivery?.supplier_on_time_delivery_rate, numeric: true,
        render: r => formatRate(r.delivery?.supplier_on_time_delivery_rate, r.delivery?.supplier_delivery_performance.completed_lines_with_due_date)},
      {label: 'Average lead time (days)', value: r => r.delivery?.average_supplier_lead_time, numeric: true, render: r => number(r.delivery?.average_supplier_lead_time)},
      {label: 'Price variance vs PO', value: r => r.metrics.purchase_price_variance.value, numeric: true, render: r => m(r.metrics.purchase_price_variance.value, 9)},
      {label: 'Performance status', value: r => {
        const samples = r.delivery?.supplier_delivery_performance;
        if (!samples?.completed_lines_with_due_date) return 'No eligible completions';
        if (samples.completed_lines_with_due_date < 5) return 'Small sample';
        return samples.on_time_completed_lines < samples.completed_lines_with_due_date ? 'Late completions observed' : 'All eligible completions on time';
      }},
    ]}/>
    <section className="panel sci-compare"><h2>Compare suppliers</h2>
      <fieldset><legend>Select suppliers</legend>{scorecard.map(r => <label key={r.name}>
        <input type="checkbox" checked={selected.includes(r.name)}
          onChange={e => setSelected(current => e.target.checked ? [...current, r.name] : current.filter(name => name !== r.name))}/>
        {nameOf(r.name)}</label>)}</fieldset>
      {scorecard.filter(r => selected.includes(r.name)).length ? <Table label="Supplier comparison"
        headers={['Supplier', 'Purchase spend', 'First delivery on time', 'Final completion on time', 'Lead time (days)', 'Price variance', 'Fulfillment']}
        rows={scorecard.filter(r => selected.includes(r.name)).map(r => [
          nameOf(r.name), m(r.metrics.total_purchase_spend),
          formatRate(r.delivery?.supplier_delivery_performance.first_delivery_on_time_rate, r.delivery?.supplier_delivery_performance.first_deliveries_with_due_date),
          formatRate(r.delivery?.supplier_on_time_delivery_rate, r.delivery?.supplier_delivery_performance.completed_lines_with_due_date),
          number(r.delivery?.average_supplier_lead_time), m(r.metrics.purchase_price_variance.value, 9), percent(r.metrics.purchase_order_fulfillment_rate),
        ])}/> : <p className="muted">Select suppliers to compare their results.</p>}
    </section>
    {detail && d.supplier_metrics[detail] && <section className="sci-detail" aria-label="Supplier detail">
      <div className="panel sci-table-heading"><div><h2>{nameOf(detail)}</h2><p className="muted">Purchase and delivery history</p></div>
        <div className="sci-actions"><button onClick={() => props.selectSupplier(detail)}>Filter to this supplier</button>
          <button onClick={() => setDetail('')}>Close supplier detail</button></div></div>
      <PurchaseTable rows={detailRows} format={m}/>
      <ReceiptTable rows={detailReceipts} format={m}/>
      <Table label="Delivery milestones" headers={['PO', 'First delivery', 'Final completion']}
        rows={(performance?.orders ?? []).map(row => [row.purchase_order, row.first_delivery_date ?? '—', row.completion_date ?? '—'])}/>
      <PriceHistory rows={detailReceipts} format={m}/>
    </section>}
  </>;
}

function PriceHistory({rows, format}: {rows: ReceiptLine[]; format: (v: Amount, precision?: number) => string}) {
  const [sku, setSku] = useState('');
  const items = [...new Set(rows.filter(r => r.receipt_rate != null && Number(r.qty) > 0).map(r => r.item))];
  const eligible = items.filter(item => rows.filter(r => r.item === item && r.receipt_rate != null && Number(r.qty) > 0).length >= 2);
  const current = eligible.includes(sku) ? sku : eligible[0];
  return <div className="panel"><h2>Receipt price history</h2>
    {current ? <><label>Item<select value={current} onChange={e => setSku(e.target.value)}>{eligible.map(item => <option key={item}>{item}</option>)}</select></label>
      <Chart title="Observed receipt rates per stock unit" format={v => format(v == null ? null : String(v), 9)}
        rows={rows.filter(r => r.item === current && r.receipt_rate != null && Number(r.qty) > 0).map(r => ({
          label: `${r.date} · ${r.receipt} · ${r.uom} · ${r.id}`, value: r.receipt_rate,
        }))}/></> : <p className="muted">Unavailable. Price history needs at least two positive receipt observations for the same SKU.</p>}
  </div>;
}

export function InventoryAnalytics(props: Props) {
  const {c, d, m, warehouseValues, itemValues, card, definitions} = useView(props);
  const i = c.inventory, w = c.warehouse;
  const quantities = (key: 'actual_stock_quantity' | 'projected_stock_quantity') => i.quantities_by_stock_uom.length ?
    i.quantities_by_stock_uom.map(r => `${number(r[key])} ${r.stock_uom}`).join(' · ') : i.status === 'unavailable' ? missing : 'No positions';
  const [unit, setUnit] = useState('');
  const units = i.quantities_by_stock_uom.map(r => r.stock_uom);
  const selected = units.includes(unit) ? unit : units[0];
  const active = i.quantities_by_stock_uom.find(r => r.stock_uom === selected);
  const highest = itemValues.find(row => row.value != null);
  const topWarehouse = [...warehouseValues].filter(row => row.value != null).sort((a, b) => Number(b.value) - Number(a.value))[0];
  const qtyColumn = (label: string, key: 'actual_qty' | 'reserved_stock' | 'projected_qty'): Column<Bin> => ({
    label, value: r => r[key], numeric: true, render: r => number(r[key]),
  });
  return <>
    {i.reason && <Alert tone="neutral">{i.reason}. Clear the supplier filter to see inventory.</Alert>}
    <Cards definitions={definitions} items={[
      card('total_inventory_value', 'Total inventory value', m(i.total_inventory_value)),
      card('actual_stock_quantity', 'Actual quantity by unit', quantities('actual_stock_quantity')),
      card('projected_stock_quantity', 'Projected quantity by unit', quantities('projected_stock_quantity')),
      card('total_inventory_value', 'SKU–warehouse positions', i.position_count ?? missing),
      card('zero_stock_positions', 'Zero-stock positions', w.zero_stock_positions ?? missing, !!w.zero_stock_positions),
      card('inventory_value_by_warehouse', 'Highest-value warehouse', topWarehouse ? `${topWarehouse.label} · ${m(topWarehouse.value)}` : missing),
    ]}/>
    <section className="panel sci-insights"><h2>Inventory observations</h2>
      {highest && <p>Highest-value SKU in scope <strong>{highest.label} · {m(highest.value)}</strong></p>}
      <p><strong>Inventory turnover</strong> · {i.inventory_turnover.value ?? missing}. {i.inventory_turnover.reason}</p>
      <p><strong>Days of inventory</strong> · {i.days_of_inventory.value ?? missing}. {i.days_of_inventory.reason}</p>
      <p className="muted">Bin balances use the selected snapshot. Date filters apply to stock movements.</p>
    </section>
    <div className="sci-charts">
      <Chart title="Inventory value by warehouse" rows={warehouseValues} format={m}/>
      <Chart title="Inventory value by item" rows={itemValues} format={m}/>
      <div className="sci-unit-charts">
        {units.length > 0 && <label>Stock unit<select value={selected} onChange={e => setUnit(e.target.value)}>
          {units.map(u => <option key={u}>{u}</option>)}</select></label>}
        <Chart title="Actual vs projected quantity" rows={active ? [{label: selected, value: active.actual_stock_quantity, second: active.projected_stock_quantity}] : []}
          valueLabel="Actual" secondLabel="Projected"/>
        <Chart title="Stock distribution by warehouse" rows={i.inventory_distribution_by_warehouse.flatMap(r =>
          r.stock_distribution.filter(q => q.stock_uom === selected).map(q => ({label: short(r.warehouse), value: q.actual_stock_quantity, second: q.projected_stock_quantity})))}
          valueLabel="Actual" secondLabel="Projected"/>
      </div>
      <Chart title="Stock movement summary · value change" rows={(w.stock_movement_summary.by_movement_type ?? []).map(r => ({
        label: `${r.stock_entry_type ?? r.voucher_type} · ${r.voucher_count} vouchers / ${r.ledger_rows} legs`, value: r.stock_value_change,
      }))} format={m}/>
      <Chart title="Inventory concentration" rows={i.inventory_distribution_by_warehouse.map(r => ({label: short(r.warehouse), value: r.value_share}))} format={percent}/>
    </div>
    <DataTable title="Inventory positions" rows={d.inventory} rowId={r => r.name} columns={[
      {label: 'SKU', value: r => r.item_code}, {label: 'Item description', value: r => r.description},
      {label: 'Item group', value: r => r.item_group}, {label: 'Warehouse', value: r => r.warehouse},
      qtyColumn('Actual quantity', 'actual_qty'), qtyColumn('Reserved quantity', 'reserved_stock'), qtyColumn('Projected quantity', 'projected_qty'),
      {label: 'Valuation rate', value: r => r.valuation_rate, numeric: true, render: r => m(r.valuation_rate, 9)},
      {label: 'Stock value', value: r => r.stock_value, numeric: true, render: r => m(r.stock_value)},
      {label: 'Stock UOM', value: r => r.stock_uom},
    ]}/>
  </>;
}

export function FinancialPage(props: Props) {
  const {c, d, m, supplierSpend, warehouseValues, card, definitions} = useView(props);
  const [voucher, setVoucher] = useState('');
  const f = c.financial, gl = f.gl_debit_credit_reconciliation, p = c.procurement;
  const voucherKey = (r: Pick<GlLine, 'voucher_no' | 'voucher_type'>) => JSON.stringify([r.voucher_type, r.voucher_no]);
  const vouchers = new Map(f.voucher_level_accounting_balance.map(r => [voucherKey(r), r]));
  const selected = vouchers.get(voucher);
  const amount = (label: string, key: 'debit' | 'credit'): Column<GlLine> => ({
    label, value: r => r[key], numeric: true, render: r => m(r[key]),
  });
  return <>
    <Cards definitions={definitions} items={[
      card('total_purchase_spend', 'Purchase order value', m(p.total_purchase_spend)),
      card('purchase_receipt_value', 'Purchase receipt value', m(p.purchase_receipt_value)),
      card('inventory_valuation', 'Inventory valuation', m(f.inventory_valuation)),
      card('gl_debit_credit_reconciliation', 'Total GL debits', m(gl.debit)),
      card('gl_credit', 'Total GL credits', m(gl.credit)),
      card('voucher_level_accounting_balance', 'GL reconciliation difference', m(gl.difference), !!gl.unbalanced_vouchers),
    ]}/>
    <Alert tone={gl.unbalanced_vouchers ? 'warning' : 'neutral'}>
      {gl.ledger_rows} GL entries across {gl.voucher_count} vouchers · {gl.unbalanced_vouchers} unbalanced · {gl.unknown_balance_vouchers} with unknown balance.
      {f.inventory_to_stock_in_hand_difference != null && ` Inventory less Stock In Hand ${m(f.inventory_to_stock_in_hand_difference)}.`}
    </Alert>
    <div className="sci-charts">
      <Chart title="Purchase spend by supplier" rows={supplierSpend} format={m}/>
      <Chart title="Inventory value by warehouse" rows={warehouseValues} format={m}/>
      <Chart title="GL debit vs credit" rows={series([['Debit', gl.debit], ['Credit', gl.credit]])} format={m}/>
      <Chart title="Stock In Hand" rows={series([['Default inventory account', f.stock_in_hand.value]])} format={m}/>
      <Chart title="Stock Received But Not Billed" rows={series([['Receipt accrual account', f.stock_received_but_not_billed.value]])} format={m}/>
      <Chart title="Purchase value distribution" rows={series([['Ordered', p.total_purchase_spend], ['Received', p.purchase_receipt_value]])} format={m}/>
    </div>
    {(f.stock_in_hand.reason || f.stock_received_but_not_billed.reason) && <p className="muted">
      Account balances unavailable. {f.stock_in_hand.reason ?? f.stock_received_but_not_billed.reason}.
    </p>}
    {selected && <section className="panel sci-table-heading" aria-label="Selected voucher">
      <div><h2>{selected.voucher_no}</h2><p>{selected.voucher_type} · Debit {m(selected.debit)} · Credit {m(selected.credit)} · Difference {m(selected.difference)}</p></div>
      <button onClick={() => setVoucher('')}>Show all vouchers</button>
    </section>}
    <DataTable key={selected ? voucher : 'all'} title="Reconciliation entries" rows={selected ? d.gl.filter(r => voucherKey(r) === voucher) : d.gl}
      rowId={r => r.name} columns={[
        {label: 'Voucher number', value: r => r.voucher_no, render: r => <button className="sci-link" onClick={() => setVoucher(voucherKey(r))}>{r.voucher_no}</button>},
        {label: 'Voucher type', value: r => r.voucher_type}, {label: 'Posting date', value: r => r.posting_date},
        {label: 'Account', value: r => r.account}, amount('Debit', 'debit'), amount('Credit', 'credit'),
        {label: 'Voucher balance', value: r => vouchers.get(voucherKey(r))?.difference, numeric: true,
          render: r => m(vouchers.get(voucherKey(r))?.difference)},
        {label: 'Reconciliation status', value: r => {
          const balance = vouchers.get(voucherKey(r))?.balanced;
          return balance == null ? missing : balance ? 'Balanced' : 'Unbalanced';
        }, render: r => {
          const balance = vouchers.get(voucherKey(r))?.balanced;
          return <span className={balance === false ? 'sci-unbalanced' : ''}>{balance == null ? missing : balance ? 'Balanced' : 'Unbalanced'}</span>;
        }},
      ]}/>
  </>;
}
