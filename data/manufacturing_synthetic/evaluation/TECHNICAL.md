# Phase 7B.2 technical protocol

## Run the offline evaluation

Use Python 3.13 with the isolated [evaluation packages](requirements.txt).
The code uses the installed Plotly library for portable charts. On macOS,
XGBoost also requires an Apple Silicon or Intel OpenMP build matching Python.
Install or provide the runtime locally, using the same CPU architecture.
The evaluated run used the pinned Python packages and the SHA-256-verified
conda-forge Apple Silicon LLVM OpenMP package 23.1.5 in a temporary folder.
No application dependency changes are needed.
[Statsmodels exponential smoothing](https://www.statsmodels.org/stable/generated/statsmodels.tsa.holtwinters.ExponentialSmoothing.html) ·
[XGBoost Python API](https://xgboost.readthedocs.io/en/stable/python/python_api.html)

From the repository root, use a new output path for each run:

```sh
eval_root="$(mktemp -d)"
.venv/bin/python -m pip install --target "$eval_root/deps" \
  -r data/manufacturing_synthetic/evaluation/requirements.txt

PYTHONPATH="$eval_root/deps" OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
  .venv/bin/python -B data/manufacturing_synthetic/evaluation/run.py \
  --output "$eval_root/results"

PYTHONPATH="$eval_root/deps" OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
  .venv/bin/python -B -m pytest -q
```

If OpenMP is provided in a custom location on macOS, add
`DYLD_LIBRARY_PATH="$OPENMP_LIB_DIR"` (set `OPENMP_LIB_DIR` to your installed library directory) to the run and test commands.
The pipeline validates the source manifest and CSVs. It creates a new
output directory, records exact package versions, and hashes the input
manifest, source scripts and resulting artifacts. It makes no network or
database calls and does not serve or save fitted models.

## Forecast design

Each week is Monday through Sunday. Targets are evaluated separately:
booked finished demand by sales week, actual finished deliveries by posting
week, and raw manufacturing withdrawals by posting week. Each is read
from its own weekly table. None is used as a substitute for another.

The first 78 weeks run from 2024-11-18 through 2026-05-17. Use the 15 weekly
validation origins from internal week index 60 through 74 so all four-week
validation labels land before the holdout. The 26-week holdout starts on
2026-05-18. Refit every Monday using data strictly before that week as the
expanding training prefix. Score 26 one-week origins and 23 four-week
origins. Four-week rows are sums of four predictions for the same origin.
Overlapping windows are forecast decisions, not independent samples.
Near the end of the holdout the policy can still request a four-step
forecast. Only windows with four observed targets enter four-week scoring.

- **Last observation** repeats the latest observed week. It is the simple
  forecast benchmark.
- **Moving Average** selects a four- or eight-week average by mean
  validation WAPE across horizons.
- **ETS** chooses additive level-only or additive damped-trend smoothing
  by validation WAPE. The annual training sample is too short to estimate
  an annual ETS season reliably. Fit after scaling by the prefix mean.
  Use SLSQP and retry with L-BFGS-B only if the first fit fails. Both
  optimizers receive the same past-only history.
- **XGBoost** fits direct forecasts at leads one through four, with the
  same shallow-tree hyperparameters for a pooled model and separate SKU
  models. Use lags 1/2/3/4/8/12, rolling means, local variability, known
  calendar terms and UOM indicators. Pooling adds a SKU indicator.
  Scale each training label by its own past-only trailing mean (floor 1)
  and reverse the scale for the prediction. Precomputed feature rows only
  see the prefix at their original timestamp. Direct-model labels at
  or after the current fitting origin are excluded. Clip predictions at
  zero. No generated future shocks, future orders or receipt dates enter
  forecast features.

Compute MAE, WAPE and signed bias with the Phase 7B.1 metric functions.
Four-week MAE uses four-week totals. WAPE and bias are unavailable when the
denominator is zero. Scores are available per SKU and volume-weighted
within a stock UOM. Cross-UOM validation selection averages the individual
UOM WAPEs equally. No quantities are pooled across Kg, Meter and Nos for
reported accuracy.

## Replenishment design

Run 20 paired simulations of the 30 raw materials during the holdout.
The event trace treats actual simulated raw withdrawals as exogenous
requests. Both policies start from raw on-hand and open-order quantities
as of the previous Sunday, reconstructed from the ledger and known
receipts. Arrivals on already placed POs become visible only when the
simulated weekly receiving event happens. The model does not see their
future dates in the inventory position. Non-Monday receipts become
available the following Monday. Manufacturing throughput and finished
service are outside this raw-material policy comparison.

The baseline uses an eight-week trailing raw-consumption mean. The
forecast policy explodes the validation-selected finished-demand profile
through the BOM, with no production timing lag between finished demand
and component requirements. Both policies use the same weekly review,
common cost basis and stock increments (whole Nos, or 0.001 Kg/Meter).
For each supplier count one full receipt per PO only when that receipt
posted before the decision date. Estimate lead weeks as the ceiling of
historical mean days divided by seven, minimum one. Use the last forecast
step beyond four weeks if the lead plus review window requires it.
Safety stock is `1.28 × historical raw one-week error standard deviation
× sqrt(lead weeks + 1)`. Errors are calculated against the trailing
eight-week mean with up to 26 prior residuals. This factor is a modeling
assumption, with no guaranteed service level.

The reorder point is expected lead-window requirements plus safety stock.
Place a simulated purchase when inventory position (on hand plus pending
supply minus outstanding backlog) is at or below that point, bringing it
up to the lead plus one review week target. After a purchase decision the
environment draws a supplier lead from the visible empirical reference.
The policies share a supplier-week draw per replication, deterministic
from the published simulation seed. Historical reference observations
are exogenous to both policies. Existing backlog is served first. Only
then does the environment reveal new demand and accumulate any unfilled
quantity as backlog.

`replenishment_weekly.csv` reports the policy inputs, purchase, receipts,
new demand, service, on-hand and backlog for each scenario. Stockout rate
is the share of demand-positive raw SKU-weeks with unmet new demand. Fill
rate averages per-SKU quantity fill rates, preserving units. On-hand
quantity is available per SKU; the policy-level comparison multiplies
the mean of pre-demand and ending weekly on-hand by the synthetic opening
valuation. Holding costs and emergency procurement costs are unavailable
because the dataset supplies no carrying rate or emergency premiums.

## Artifacts

- `actual_vs_predicted.csv` contains all target/model/SKU/origin/horizon observations.
- `forecast_accuracy.csv` contains per-SKU and per-unit overall MAE, WAPE and signed bias.
- `replenishment_summary.csv`, `replenishment_by_replication.csv`, `replenishment_by_sku.csv` and
  `replenishment_weekly.csv` contain the paired simulations and policy results.
- `forecast_and_replenishment.html` contains standalone interactive charts with no external dependency.
- `evaluation_manifest.json` records selected model configurations, validation scores, simulation settings, and checksums.
