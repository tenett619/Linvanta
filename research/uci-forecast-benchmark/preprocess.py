"""Read official workbook and build a Monday-aligned positive-sales panel."""
import argparse
import csv
from collections import Counter, defaultdict
from datetime import date, datetime
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
from zipfile import ZipFile

from python_calamine import CalamineWorkbook

ROOT = Path(__file__).resolve().parent
CONFIG = json.loads((ROOT / 'config.json').read_text())
ARCHIVE = ROOT / 'data/raw/online-retail-ii.zip'
WORKBOOK_SHA256 = 'bcbe73b35f5b7babf197fb0cb983a11f5d9ff929078d4aa53d171b1f2df2e980'
WORKBOOK = ROOT / 'data/raw/online_retail_II.xlsx'
PROCESSED = ROOT / 'data/processed'
EXPECTED_HEADER = ('Invoice', 'StockCode', 'Description', 'Quantity', 'InvoiceDate',
                   'Price', 'Customer ID', 'Country')
STOCK_CODE = re.compile(r'[0-9]{5}[A-Z]{0,2}')


def read_workbook(source):
    if source.suffix.lower() == '.zip':
        with ZipFile(source) as archive:
            matches = [name for name in archive.namelist() if name.lower().endswith('.xlsx')]
            if len(matches) != 1 or archive.testzip() is not None:
                raise ValueError('Expected one intact XLSX in the official archive')
            with archive.open(matches[0]) as member, WORKBOOK.open('wb') as target:
                shutil.copyfileobj(member, target)
        path = WORKBOOK
    else:
        path = source
    digest = sha(path)
    if digest != WORKBOOK_SHA256:
        raise ValueError(f'Unexpected workbook SHA-256: {digest}')
    return CalamineWorkbook.from_path(path), digest


def evaluate_row(row, start, end):
    invoice, stock, _, qty, timestamp, price, _, country = row
    code = str(int(stock)) if isinstance(stock, float) and stock.is_integer() else str(stock).strip().upper()
    if not isinstance(timestamp, datetime):
        return 'invalid_date', None
    day = timestamp.date()
    if not start <= day < end:
        return 'outside_complete_weeks', None
    if country != CONFIG['country']:
        return 'other_country', None
    if str(invoice).strip().upper().startswith('C'):
        return 'cancelled_invoice', None
    if not isinstance(qty, (int, float)) or not math.isfinite(qty) or qty <= 0 or int(qty) != qty:
        return 'nonpositive_or_invalid_quantity', None
    if not isinstance(price, (int, float)) or not math.isfinite(price) or price <= 0:
        return 'nonpositive_or_invalid_price', None
    if not STOCK_CODE.fullmatch(code):
        return 'nonstandard_stock_code', None
    return 'retained', (code, (day - start).days // 7, int(qty))


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=ARCHIVE, help='UCI ZIP or checksum-verified original XLSX')
    parser.add_argument('--download-url', default='https://archive.ics.uci.edu/static/public/502/online%2Bretail%2Bii.zip')
    args = parser.parse_args()
    source = args.source.resolve(strict=True)
    if not source.is_relative_to(ROOT / 'data/raw'):
        parser.error('Dataset files must reside inside data/raw')
    start = date.fromisoformat(CONFIG['first_week'])
    end = date.fromisoformat(CONFIG['end_exclusive'])
    assert start.weekday() == end.weekday() == 0
    weeks = (end - start).days // 7
    first_origin = weeks - CONFIG['horizon_weeks'] - CONFIG['holdout_origins'] + 1
    workbook, workbook_digest = read_workbook(source)
    counts, sheets = Counter(), {}
    weekly = defaultdict(Counter)
    seen = set()
    first, last = datetime.max, datetime.min
    duplicates = 0
    missing_customers = 0
    for name in workbook.sheet_names:
        iterator = iter(workbook.get_sheet_by_name(name).iter_rows())
        header = next(iterator)
        if tuple(header) != EXPECTED_HEADER:
            raise ValueError(f'Unexpected worksheet headers: {header!r}')
        n = 0
        for row in iterator:
            if not any(x != '' for x in row):
                continue
            n += 1
            full = tuple(row)
            if full in seen:
                duplicates += 1
            else:
                seen.add(full)
            missing_customers += row[6] in ('', None)
            if isinstance(row[4], datetime):
                first, last = min(first, row[4]), max(last, row[4])
            reason, accepted = evaluate_row(row, start, end)
            counts[reason] += 1
            if accepted:
                sku, week, qty = accepted
                weekly[sku][week] += qty
        sheets[name] = n
    if sum(sheets.values()) != 1_067_371 or sum(counts.values()) != sum(sheets.values()):
        raise ValueError(f'Unexpected raw row count: {sheets}')

    # Freeze SKU eligibility and rank using only the first origin's training prefix.
    eligible = []
    for sku, sales in weekly.items():
        past = {week: qty for week, qty in sales.items() if week < first_origin}
        if len(past) >= CONFIG['minimum_active_training_weeks'] and min(past) <= CONFIG['first_sale_max_week_index']:
            eligible.append((sku, sum(past.values())))
    cohort = [sku for sku, _ in sorted(eligible, key=lambda row: (-row[1], row[0]))[:CONFIG['maximum_skus']]]
    if len(cohort) != CONFIG['maximum_skus']:
        raise ValueError('Too few SKUs satisfy the predefined historical eligibility rule')
    PROCESSED.mkdir(exist_ok=True, parents=True)
    with (PROCESSED / 'weekly_sales.csv').open('w', newline='') as stream:
        writer = csv.writer(stream)
        writer.writerow(['sku', 'week_index', 'units'])
        writer.writerows((sku, week, weekly[sku][week]) for sku in cohort for week in range(weeks))
    metadata = dict(source='https://archive.ics.uci.edu/dataset/502/online+retail+ii',
                    download_url=args.download_url, source_file=source.name,
                    archive_sha256=sha(source) if source.suffix.lower() == '.zip' else None,
                    workbook_sha256=workbook_digest,
                    workbook_rows=sum(sheets.values()), sheet_rows=sheets,
                    earliest_invoice=first.isoformat(), latest_invoice=last.isoformat(),
                    raw_extra_exact_duplicates=duplicates, raw_missing_customer_ids=missing_customers,
                    filter_counts=dict(counts), retained_unique_skus=len(weekly),
                    eligible_skus=len(eligible), selected_skus=cohort,
                    selected_zero_weeks=sum(not weekly[sku][i] for sku in cohort for i in range(weeks)),
                    retained_weeks_without_rows=sorted(set(range(weeks)) - {i for sales in weekly.values() for i in sales}),
                    weeks=weeks, first_origin_index=first_origin,
                    weekly_sales_sha256=sha(PROCESSED / 'weekly_sales.csv'))
    (ROOT / 'results/data_audit.json').write_text(json.dumps(metadata, indent=2) + '\n')
    print('Preprocessing:', counts, 'weeks:', weeks, 'cohort:', len(cohort), flush=True)


if __name__ == '__main__':
    main()
