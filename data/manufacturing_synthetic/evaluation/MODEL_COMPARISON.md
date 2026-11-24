# Phase 7B.2 model and replenishment comparison

**SYNTHETIC evaluation only.** The experiment uses the unchanged
`LNV-SYN-MFG-v1` dataset. The 78-week initial training prefix ends
May 17, 2026. The 26-week chronological holdout ends November 15, 2026.
There are 26 one-week and 23 complete four-week forecast origins. Each
model refits on the history available at that origin.

Charts: bundled historical HTML withheld pending third-party notice review; see the included forecast CSV evidence ·
[Actual versus predicted](results_v1/actual_vs_predicted.csv) ·
[Per-SKU and aggregate scores](results_v1/forecast_accuracy.csv) ·
[Replenishment metrics](results_v1/replenishment_summary.csv) ·
[Technical details](TECHNICAL.md) · [Run manifest](results_v1/evaluation_manifest.json)

## Main target · finished-goods booked demand

MAE is in Nos per SKU and forecast window. WAPE and signed bias use all
holdout observations for this target and horizon. Positive bias is
overforecasting.

| Model | 1w MAE | 1w WAPE | 1w bias | 4w MAE | 4w WAPE | 4w bias |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Last observation | 6.48 | 21.46% | −0.78% | 19.79 | 16.56% | −1.53% |
| Moving Average (8 weeks) | 4.90 | 16.23% | −2.17% | 10.94 | 9.15% | −2.07% |
| ETS (additive level) | 4.98 | 16.51% | −0.69% | 11.39 | 9.53% | −0.56% |
| XGBoost individual | 4.96 | 16.43% | −0.38% | 10.16 | 8.50% | +0.52% |
| **XGBoost pooled** | **4.75** | **15.73%** | **+0.14%** | **9.65** | **8.07%** | **+1.39%** |

Pooled XGBoost reduced WAPE by 5.73 and 8.49 percentage points against
the last-observation baseline, and by 0.50 and 1.08 points against Moving
Average. The individual model's four-week error was also competitive. On
each initial fit, direct horizon four has 63 labeled rows per individual
SKU and 630 across the 10 finished SKUs. Normalized pooling lets the model
learn across related SKU histories. Its advantage in this sample is
consistent with shared calendar and demand structure; the evaluation does
not isolate any one feature as the cause. The pooled model won only five
of ten SKU-level comparisons at one week and three of ten at four weeks.
Moving Average remains a useful low-complexity benchmark.

## Independent targets

| Target | Horizon | Best holdout WAPE | Last-observation WAPE |
| --- | --- | --- | --- |
| Actual fulfillment | 1 week | Pooled XGBoost, 42.21% | 61.21% |
| Actual fulfillment | 4 weeks | Pooled XGBoost, 15.00% | 45.23% |
| Raw consumption | 1 week | Individual XGBoost, 81.90% Kg / 68.60% Meter / 91.75% Nos | 153.50% / 135.48% / 148.04% |
| Raw consumption | 4 weeks | ETS, 19.44% Kg / 21.12% Meter / 25.14% Nos | 104.95% / 88.81% / 112.65% |

The raw-material winners reverse across horizons and do not favor pooling.
Work-order batching creates much larger week-to-week swings than booked
sales; four-week totals smooth that timing and show the value of
level-based ETS. Actual fulfillment remains affected by the synthetic
production and stock constraints and should be monitored separately from
booked demand. The scores CSV contains the MAE, signed bias and sample
count as well as WAPE for every outcome.

## Raw-material replenishment

Twenty paired 26-week runs compared an eight-week trailing-consumption
baseline with BOM-exploded forecasts. The policy selected **pooled XGBoost**
before the holdout using finished-demand four-week validation WAPE
**9.70%**. Both policies used the same initial stock, pending receipts,
receipt information cutoff, reorder formula, safety-stock rule, and
paired supplier delay draws.

| Across paired simulations | Baseline | Forecast-driven | Change |
| --- | ---: | ---: | ---: |
| Demand-positive SKU-weeks with stockouts | 4.63% | 3.75% | −0.88 pp |
| Macro SKU fill rate | 96.52% | 96.70% | +0.19 pp |
| Average raw inventory value | USD 349,724 | USD 331,849 | −USD 17,875 (−5.11%) |

The forecast policy lowered stockout rate in 18 of 20 paired runs and
tied twice. Its annualized inventory holding cost and emergency procurement
cost are unavailable. The dataset supplies synthetic inventory
valuations but no carrying-rate or expedite-premium inputs. Inventory quantity
and backlog are reported per SKU in their native UOM.
[Paired runs](results_v1/replenishment_by_replication.csv) ·
[Per-SKU stock and fill](results_v1/replenishment_by_sku.csv) ·
[Weekly policy decisions](results_v1/replenishment_weekly.csv)

This trial replays simulated material withdrawals as exogenous requests.
It does not model changes to the production schedule, missed production,
or customer service caused by the replenishment policy. The 20 replicates
vary supply draws on the same generated demand trace. This reads as evidence
for a controlled synthetic experiment, with no estimate of business
performance or generalization to a different company.

## Verification

The original v1 dataset manifest passed before both forecast runs. The
pipeline emitted 12,250 actual-versus-predicted rows, 550 accuracy rows,
31,200 weekly replenishment rows, 40 replication summaries and 1,200
replication/SKU summaries. Automated checks perturb future data without
altering earlier forecasts or purchases, check as-of lead availability,
and verify inventory flow balances. No models were deployed and the app
and ERPNext were outside the experiment.

The second run reproduced all eight published result artifacts byte for
byte, including the offline charts and manifest. Chrome rendered all three
figures. The complete Python suite passed **136 tests** with the isolated
evaluation dependencies. The output included existing FastAPI and
Statsmodels/pandas deprecation warnings. All original synthetic CSV hashes
and the four protected database checksums matched.
