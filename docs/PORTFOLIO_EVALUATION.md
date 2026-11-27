# Evaluation and reproducibility

## Manufacturing planning evidence

The **synthetic** dataset contains 28,010 rows, including masters, business
events and derived tables, across 27 CSVs and 104 weeks. It contains ten
finished goods, 30 raw materials, five suppliers, two warehouses and ten
BOMs. [Dataset dictionary](../data/manufacturing_synthetic/DATA_DICTIONARY.md)

The frozen forecast evaluation uses an initial 78-week training prefix and
a 26-week walk-forward holdout. There are 23 complete four-week origins.
Four-week WAPE is the sum of absolute errors on cumulative four-week SKU
quantities divided by the sum of those actual quantities. The forecast,
fulfillment and material consumption targets were evaluated separately.

| Finished-goods model | Four-week WAPE |
| --- | ---: |
| Last observation | 16.56% |
| Moving Average | 9.15% |
| ETS | 9.53% |
| Individual XGBoost | 8.50% |
| Pooled XGBoost | **8.07%** |

The frozen replenishment study compares eight-week trailing consumption
with a forecast-driven policy using BOM-exploded requirements. Twenty
paired experiments cover 30 raw materials and 26 weeks. Each pair shares
initial stock, pending receipts, safety-stock rules and supplier-delay draws
on the same synthetic demand trace.

| Frozen simulation measure | Baseline | Forecast-driven | Relative change |
| --- | ---: | ---: | ---: |
| Stockouts per demand-positive SKU-week | 4.63095% | 3.75000% | −19.0% |
| Mean raw-material inventory value, synthetic USD | 349,724.47 | 331,849.19 | −5.11% |

The stockout difference is 0.88095 percentage points. Inventory value weights
weekly pre-/post-demand mean stock by synthetic unit costs. The historical
simulation source hash differs from the current refactored implementation.
The frozen CSV evidence is preserved. Exact end-to-end reproduction of the
historical simulation remains unestablished. Historical Plotly HTML is
withheld from distribution. [Model comparison](../data/manufacturing_synthetic/evaluation/MODEL_COMPARISON.md) · [Technical protocol](../data/manufacturing_synthetic/evaluation/TECHNICAL.md)

## Independent UCI retail benchmark

The [research report](../research/uci-forecast-benchmark/TECHNICAL_REPORT.md)
details the data audit, leakage controls and model comparison. Positive UK
sales were aggregated weekly from the original UCI Online Retail II workbook.
The top eligible cohort was selected using the initial training prefix,
then scored across 26 expanding weekly origins on four-week aggregate sales.
WAPE and signed bias use pooled observed sales in their denominators. MASE
uses a training-only scale from adjacent historical four-week blocks.
Adjacent forecast windows overlap. The sales target does not capture
unfulfilled demand or stock availability.

| Model | WAPE | MASE | Bias |
| --- | ---: | ---: | ---: |
| Seasonal Naive | 73.26% | 1.2644 | +47.72% |
| Moving Average | **45.41%** | **0.7397** | −4.09% |
| ETS | 46.44% | 0.7487 | **+3.22%** |
| XGBoost | 46.55% | 0.7561 | +3.91% |

The public benchmark includes the original numerical outputs and the pipeline
that produced them. The [reproduction guide](../research/uci-forecast-benchmark/README.md)
downloads the UCI workbook separately. The retail and manufacturing scores
describe different datasets, targets and evaluation protocols.
