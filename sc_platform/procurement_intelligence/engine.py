"""Pure historical procurement metrics and evidence scorecards."""
from collections import defaultdict
from decimal import Decimal
from statistics import median
from ..erpnext_kpis.rules import mean,ratio
from ..erpnext_kpis.procurement import completion_fraction
from ..inventory_optimization.engine import deviation

D=Decimal
ZERO=D(0)


def valid_price(row):
    return (row['qty'] is not None and row['qty'].is_finite() and row['qty']>0 and
            row['price'] is not None and row['price'].is_finite() and row['price']>=0)


def evidence(n,rules):
    return 'LOW EVIDENCE' if n<rules.minimum_samples else 'LIMITED EVIDENCE' if n<rules.reliable_samples else 'MORE RELIABLE SAMPLE'


def price_analysis(transactions):
    groups=defaultdict(list)
    for r in transactions:
        groups[r['sku'],r['supplier'],r['uom'],r['currency'],r['basis']].append(r)
    result=[]
    for (sku,supplier,uom,currency,basis),rows in sorted(groups.items()):
        valid=sorted([r for r in rows if valid_price(r)],key=lambda r:(r['date'],r['id']))
        values=[r['price'] for r in valid]
        average=mean(values);std=deviation(values)
        quantity=sum((r['qty'] for r in valid),ZERO)
        value=sum((r['qty']*r['price'] for r in valid),ZERO)
        latest=[r for r in valid if r['date']==valid[-1]['date']] if valid else []
        first=[r for r in valid if r['date']==valid[0]['date']] if valid else []
        def day_price(part):return ratio(sum((r['price']*r['qty'] for r in part),ZERO),sum((r['qty'] for r in part),ZERO))
        last_price,first_price=day_price(latest),day_price(first)
        result.append(dict(sku=sku,supplier=supplier,uom=uom,currency=currency,basis=basis,
                           samples=len(valid),excluded=len(rows)-len(valid),quantity=quantity,value=value,
                           average_price=average,weighted_average_price=ratio(value,quantity),
                           latest_price=last_price,latest_date=valid[-1]['date'] if valid else None,
                           first_price=first_price,minimum_price=min(values) if values else None,
                           maximum_price=max(values) if values else None,price_std=std,
                           price_cv=ratio(std,average),price_change=ratio(last_price-first_price,first_price) if first_price is not None else None,
                           latest_line_ids=[r['id'] for r in latest],history=valid,
                           quotation_status='UNAVAILABLE · historical transactions are not current quotations'))
    return result


def supplier_metrics(supplier,orders,rules):
    cohort=[r for r in orders if r['supplier']==supplier['id']]
    leads=[];events=[];first_leads=[];otd=[];delays=[];fulfill=[];split=0;promised_leads=[]
    for po in cohort:
        lines=po['lines']
        valid=bool(lines) and all(r['ordered'] is not None and r['ordered']>0 and r['received'] is not None for r in lines)
        complete=valid and all(r['completed'] is not None for r in lines)
        fulfill.extend(v for v in (completion_fraction(r) for r in lines) if v is not None)
        first=min((r['first'] for r in lines if r['first']),default=None)
        if first is not None:first_leads.append(D((first-po['date']).days))
        if valid and any(r['first'] and (not r['completed'] or r['first']<r['completed']) for r in lines):split+=1
        if complete:
            end=max(r['completed'] for r in lines)
            leads.append(D((end-po['date']).days))
            events.append(dict(purchase_order=po['id'],order_date=po['date'],completion_date=end,lead_days=leads[-1]))
            if all(r['promised'] is not None and r['promised']>=po['date'] for r in lines):
                otd.append(all(r['completed']<=r['promised'] for r in lines))
                delays.append(D(max(0,max((r['completed']-r['promised']).days for r in lines))))
        if lines and all(r['promised'] is not None for r in lines):
            promised_leads.append(D((max(r['promised'] for r in lines)-po['date']).days))
    average=mean(leads);std=deviation(leads);ontime=ratio(sum(otd),len(otd))
    return dict(supplier=supplier['id'],name=supplier['name'],active=None,quality_score=None,
                quote_lead_days=D(supplier['quoted_lead_days']) if supplier.get('quoted_lead_days') else None,
                requested_lead_days=None,promised_lead_mean=mean(promised_leads),lead_mean=average,
                lead_median=median(leads) if leads else None,lead_min=min(leads) if leads else None,
                lead_max=max(leads) if leads else None,lead_std=std,lead_cv=ratio(std,average),lead_observations=leads,lead_events=events,
                lead_samples=len(leads),evidence=evidence(len(leads),rules),po_count=len(cohort),
                completed_po_count=len(leads),censored_po_count=len(cohort)-len(leads),
                first_lead_mean=mean(first_leads),otd=ontime,otd_samples=len(otd),on_time_po_count=sum(otd),
                excluded_otd_po_count=len(cohort)-len(otd),late_delivery_frequency=None if ontime is None else 1-ontime,
                average_delay=mean(delays),fulfillment=mean(fulfill),fulfillment_samples=len(fulfill),
                partial_delivery_frequency=ratio(split,len(cohort)),partial_delivery_po_count=split,
                methodology='PO final completion lead and all-line promised-date OTD; equal-weight line fulfillment; as-of visible receipts')


def risk(metrics,rules):
    reasons=[]
    if metrics['lead_samples']<rules.minimum_samples or metrics['otd_samples']<rules.minimum_samples:
        return dict(level='INSUFFICIENT DATA',reasons=['Insufficient completed lead or eligible PO delivery observations'])
    if metrics['otd']<rules.critical_otd and metrics['otd_samples']>=rules.reliable_samples:
        level='CRITICAL';reasons.append('Completed-PO OTD below configured critical threshold')
    elif metrics['otd']<rules.high_otd or (metrics['lead_cv'] is not None and metrics['lead_cv']>rules.high_lead_cv):
        level='HIGH';reasons.append('Poor completed-PO OTD or high observed lead variability')
    elif metrics['otd']<rules.medium_otd or metrics['lead_mean']>rules.long_lead_days:
        level='MEDIUM';reasons.append('Delivery performance or average lead needs review')
    else:level='LOW';reasons.append('No configured historical performance warning crossed')
    return dict(level=level,reasons=reasons,quality='UNAVAILABLE',scope='Historical performance; not approval, current availability or SKU eligibility')


def scorecard(price,alternatives,metrics,rules):
    # Price competition is material/UOM/currency/basis-specific, never cross-material.
    comparable=[p for p in alternatives if all(p[k]==price[k] for k in ['sku','uom','currency','basis'])
                and p['latest_price'] is not None and p['samples']>=rules.minimum_samples]
    enough_price=price['samples']>=rules.minimum_samples and len({p['supplier'] for p in comparable})>=2
    best=min((p['latest_price'] for p in comparable),default=None)
    price_score=(D(100) if best==price['latest_price']==0 else D(100)*best/price['latest_price']) if enough_price and price['latest_price'] is not None else None
    delivery=D(100)*metrics['otd'] if metrics['otd_samples']>=rules.minimum_samples and metrics['otd'] is not None else None
    lead=(min(D(1),metrics['quote_lead_days']/metrics['lead_mean'])*100
          if metrics['lead_samples']>=rules.minimum_samples and metrics['lead_mean'] and metrics['quote_lead_days'] is not None else None)
    fulfillment=metrics['fulfillment']*100 if metrics['fulfillment_samples']>=rules.minimum_samples and metrics['fulfillment'] is not None else None
    dimensions=dict(price=price_score,delivery=delivery,lead=lead,fulfillment=fulfillment)
    missing=[k for k,v in dimensions.items() if v is None and rules.weights[k]>0]
    total=None if missing else sum(((v or ZERO)*rules.weights[k] for k,v in dimensions.items()),ZERO)
    return dict(dimensions=dimensions,weights=rules.weights,missing=missing,composite=total,
                quality=None,evidence_coverage=sum(v is not None for v in dimensions.values()),
                methodology='Price: best comparable latest-day rate / own; delivery: completed-PO OTD; lead: min(1, declared quote / observed mean); fulfillment: equal-weight eligible line fraction. Scores ×100. Missing positive weights are not reassigned.')


def spend_analysis(transactions):
    groups=defaultdict(list)
    for r in transactions:
        for dim,key in [('supplier',r['supplier']),('material',r['sku']),('category',r['category'] or 'Unclassified'),
                        ('month',r['date'].strftime('%Y-%m')),('quarter',f'{r["date"].year}-Q{(r["date"].month-1)//3+1}'),('currency',r['currency'])]:
            groups[dim,key,r['currency']].append(r)
    result=[]
    for (dimension,key,currency),rows in sorted(groups.items()):
        valid=[r for r in rows if valid_price(r)]
        subtotal=sum((r['qty']*r['price'] for r in valid),ZERO)
        qty=defaultdict(lambda:ZERO)
        for r in valid:qty[r['uom']]+=r['qty']
        result.append(dict(dimension=dimension,key=key,currency=currency,value=subtotal if len(valid)==len(rows) else None,
                           known_subtotal=subtotal,excluded=len(rows)-len(valid),quantity_by_uom=dict(qty)))
    totals={r['currency']:r['value'] for r in result if r['dimension']=='currency'}
    for r in result:
        if r['dimension']=='supplier':r['share']=ratio(r['value'],totals[r['currency']])
    return result
