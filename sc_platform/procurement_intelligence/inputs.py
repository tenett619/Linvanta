"""Manifest-verified synthetic source adapter; receipt semantics reuse existing KPI rules."""
from collections import defaultdict
from datetime import date,timedelta
from decimal import Decimal
from ..mrp.inputs import load_dataset
from ..erpnext_kpis.rules import line_delivery

D=Decimal


def indexed(rows,key='id'):
    result={r[key]:r for r in rows}
    if len(result)!=len(rows) or any(not k for k in result):
        raise ValueError('Missing or duplicate source identity')
    return result


def normalize(tables,start):
    suppliers=indexed(tables['suppliers']);items=indexed(tables['items'])
    all_orders=indexed(tables['purchase_orders']);all_receipts=indexed(tables['purchase_receipts'])
    all_lines=indexed(tables['purchase_lines'])
    orders={k:r for k,r in all_orders.items() if date.fromisoformat(r['order_date'])<start}
    incoming=defaultdict(list)
    for r in tables['receipt_lines']:
        header=all_receipts.get(r['receipt_id']);line=all_lines.get(r['purchase_line_id'])
        if not header or not line or header['purchase_order_id']!=line['order_id'] or r['sku']!=line['sku'] or r['stock_uom']!=line['stock_uom'] or r['warehouse_id']!=line['warehouse_id']:
            raise ValueError('Receipt identity, PO child, warehouse or UOM mismatch')
        day=date.fromisoformat(header['posting_date']) if header.get('posting_date') else None
        if day is None or day<start:
            incoming[line['id']].append(dict(posting_date=day,stock_qty=D(r['qty']) if r.get('qty') else None))
    prices=[];by_order=defaultdict(list);relationships=defaultdict(list)
    for line in all_lines.values():
        if line['order_id'] not in all_orders:raise ValueError('Unknown purchase order parent')
        if line['order_id'] not in orders:continue
        po=orders[line['order_id']];supplier=po['supplier_id'];sku=line['sku']
        if supplier not in suppliers or sku not in items:raise ValueError('Missing supplier or material identity')
        if items[sku]['item_type']!='raw_material' or line['stock_uom']!=items[sku]['stock_uom']:
            raise ValueError('Purchase line is not a compatible raw stock unit')
        quantity=D(line['qty']);step=D(1) if line['stock_uom']=='Nos' else D('.001')
        if not quantity.is_finite() or quantity<=0 or quantity%step:raise ValueError('Invalid ordered stock-unit quantity')
        day=date.fromisoformat(po['order_date']);due=date.fromisoformat(line['promised_date']) if line.get('promised_date') else None
        delivery=line_delivery(dict(stock_qty=D(line['qty'])),incoming[line['id']],start-timedelta(days=1))
        if delivery['received'] is not None and delivery['received']>D(line['qty']):raise ValueError('Receipt exceeds ordered stock quantity')
        if any(r['posting_date'] and r['posting_date']<day for r in incoming[line['id']]):raise ValueError('Receipt precedes order creation')
        by_order[po['id']].append(dict(delivery,sku=sku,uom=line['stock_uom'],promised=due,id=line['id']))
        # Source column is explicitly USD; never reinterpret it as another currency.
        rate=D(line['rate_usd']) if po['currency']=='USD' and line.get('rate_usd') else None
        prices.append(dict(id=line['id'],order_id=po['id'],supplier=supplier,sku=sku,date=day,
                           qty=D(line['qty']),price=rate,currency=po['currency'],uom=line['stock_uom'],
                           category=items[sku].get('family') or None,basis='Historical PO stock-unit rate; unrecorded charges excluded'))
        relationships[supplier,sku].append(line['id'])
    normalized_orders=[dict(id=k,supplier=r['supplier_id'],date=date.fromisoformat(r['order_date']),lines=by_order[k])
                       for k,r in sorted(orders.items())]
    return dict(suppliers=list(suppliers.values()),materials=[r for r in items.values() if r['item_type']=='raw_material'],
                prices=prices,orders=normalized_orders,
                relationships=[dict(supplier=s,sku=k,evidence='Visible historical PO child relationship',line_ids=ids)
                               for (s,k),ids in sorted(relationships.items())])


def prepare(start):
    tables,manifest,digest=load_dataset()
    if not date.fromisoformat(manifest['start'])<=start<=date.fromisoformat(manifest['end']):
        raise ValueError('Procurement cutoff is outside the frozen source coverage')
    facts=normalize(tables,start)
    source=dict(classification='HISTORICAL / SYNTHETIC',dataset=manifest['dataset_id'],dataset_hash=digest,
                as_of=str(start-timedelta(days=1)),history='All POs booked strictly before planning Monday; receipts only through as-of',
                price_basis='Unrounded ordered line quantity × source USD stock-unit rate; not paid spend or landed cost',
                supplier_active_status='UNAVAILABLE',current_quotations='UNAVAILABLE',quality='UNAVAILABLE',
                moq='UNAVAILABLE',capacity='UNAVAILABLE',formal_approval='UNAVAILABLE')
    return facts,source
