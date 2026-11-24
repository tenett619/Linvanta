# Linvanta manufacturing synthetic dataset

Phase 7B.1 publishes **LNV-SYN-MFG-v1**, a deterministic offline scenario
for the existing Linvanta Test Company. Every CSV row is **SYNTHETIC**.
The five suppliers, two warehouses and forty SKUs have dedicated IDs
outside the earlier demo and ERPNext pilot namespaces. The proposed
ERPNext date window runs from November 18, 2024 through November 15, 2026
and remains subject to live posting checks. No ERPNext documents have
been created, imported or submitted.

The versioned [configuration](config.json) fixes seed **7041**, dates,
disruption windows and opening/ordering/production assumptions. The
generator uses Python's standard library. It adds family-specific trends,
annual effects, time-bounded demand pulses and seeded correlated and
SKU-level variation. Procurement lead times vary by supplier and purchase,
including shorter, late and split receipts. Work Orders are planned from
booked demand, backlog, stock and prior sales. Actual dated receipts and
production readiness determine when demand can be fulfilled.

## Published files

- [Manifest](v1/manifest.json) · seed, source-code digests, per-file SHA-256 and row counts.
- [Data dictionary](DATA_DICTIONARY.md) · table grain, fields, units and links.
- [ERPNext mapping](ERPNEXT_MAPPING.md) · intended DocTypes and import preflight.
- [Quality report](v1/quality_report.json) · all counts and validation groups.
- [Forecast protocol](FORECAST_PIPELINE.md) · modeling design, data availability and holdout gates.

The release includes **27 CSV files and 28,010 rows**, including repeated
facts at analytical grains. Use the appropriate CSV for each target.

| Target | Rows | Quantity source |
| --- | ---: | --- |
| Finished demand | 1,040 | Booked Sales Order lines by booking week |
| Finished fulfillment | 1,040 | Delivery Note quantities by posting week |
| Raw consumption | 3,120 | Manufacture input legs by posting week |

## Verified outcomes

| Record group | Actual count |
| --- | ---: |
| Finished SKUs / raw SKUs | 10 / 30 |
| Dedicated suppliers / warehouses / customers | 5 / 2 / 1 |
| BOMs / component rows | 10 / 50 |
| Sales Orders / lines | 104 / 1,040 |
| Delivery Notes / lines | 104 / 1,170 |
| Purchase Orders / lines | 240 / 720 |
| Purchase Receipts / lines | 252 / 756 |
| Work Orders | 520, including 507 completed and 13 open |
| Manufacture vouchers / lines | 507 / 3,042 |
| Inventory movements / FIFO quantity allocations | 5,008 / 4,799 |
| Opening / ending inventory positions | 40 / 40 |

The generated scenario includes 24 split POs, 12 open POs, 139 sales lines
fulfilled across multiple deliveries and 302 completed jobs finished after
schedule. Full receipt lead times ranged from 5 to 32 days. Of 31,933
booked finished units, 31,466 shipped by cutoff and 467 remained open.
There are 273 SKU-weeks with some demand from that week still unfulfilled
at week end. That count describes the generated historical policy and
does not measure forecast or replenishment model performance.

The independent CSV validator passed namespace and identifier uniqueness,
expected counts, parent-child links, date and UOM checks, required and
actual BOM quantities, PO and receipt quantities, censored lead times,
sales and delivery quantities, source-linked nonnegative inventory replay,
FIFO allocation and ending balances, and all separate weekly panels.
A second build matched the full release byte for byte. The tests also
confirmed that a repeat run refuses to overwrite its output and that a
modified material withdrawal fails both checksum and quantity validation.

## Reproduce and verify

From the repository root:

```sh
.venv/bin/python -B data/manufacturing_synthetic/validate.py data/manufacturing_synthetic/v1
repro_root="$(mktemp -d)"
.venv/bin/python -B data/manufacturing_synthetic/generate.py --output "$repro_root/dataset"
.venv/bin/python -B data/manufacturing_synthetic/forecast_protocol.py --horizon 4
.venv/bin/python -B -m pytest -q
```

Choose a new path for each generated copy. The split script and metrics
functions prepare testing with no model fitting. The 78-week initial
training window and 26-week walk-forward holdout have 26 complete one-week
origins and 23 complete four-week origins. No app, Docker, ERPNext, snapshot,
or AI settings are required to run these scripts.

Live identity collisions, fiscal-year and posting restrictions, effective
permissions, ERPNext valuation and GL behavior, and two-warehouse backflush
support remain import preflight checks. These files are evidence for an
approved pilot, not evidence of live manufacturing transactions.
