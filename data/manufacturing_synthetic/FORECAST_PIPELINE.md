# Forecasting and replenishment protocol

This phase prepares the data, chronological splits and metric functions.
Model fitting and deployment are future work.

## Inputs and availability

Target A is finished SKU booked demand in `weekly_demand.csv`. Target B is
actual simulated shipments in `weekly_fulfillment.csv`. Target C is actual
simulated manufacturing withdrawals in `weekly_consumption.csv`. The
targets must remain separately keyed and scored. Booked demand is the
primary forecast target. Finished fulfillment measures service. Compare
BOM-exploded procurement requirements against observed raw consumption.
An experimental direct raw-consumption model can be evaluated separately.
Keep target units, cohorts and objective separate.

Load the manifest and validate the files first. At each origin expose only
facts with transaction dates before Monday of the forecast week. Stored
disruption labels, eventual receipts, completed-work-order outcomes, final
backlog and end-of-window inventory are off limits as features at earlier
origins. Future calendar indicators are usable only when defined in advance
and not generated as undisclosed simulation shocks. Shift lags and rolling
statistics per SKU. Fit transformations, error distributions and
hyperparameters on available training data at each stage. An operational
extract will also need event availability timestamps if postings arrive late.

## Window and model selection

- Train and tune on **78 weeks**, 2024-11-18 through 2026-05-17. Use earlier
  rolling splits inside training. Freeze the model-selection protocol
  before looking at the holdout.
- Test over **26 weeks**, 2026-05-18 through 2026-11-15. Each Monday refit
  with an expanding window through the previous Sunday. There are **26
  complete one-week origins** and **23 complete four-week origins**. Score
  each lead or the four-week total per origin separately, using the same
  eligible windows for all models.
- Compare moving averages using candidate 4- and 8-week windows, compact
  ETS or an ARIMA alternative, and pooled XGBoost with SKU, demand lags,
  shifted rolling aggregates and known calendar features. Use nonseasonal
  ETS initially because 78 weeks contain fewer than two annual cycles.
  For XGBoost train direct one- through four-step models using the same
  as-of features. Clip negative predictions to zero consistently. Save
  model version, origin, target, forecast and realized value for each row.
- The executable `forecast_protocol.py` outputs the dated folds and
  implements unscaled MAE, WAPE, signed bias and the stockout rate.
  `MAE = mean(|forecast - actual|)`; `WAPE = sum(|forecast - actual|) / sum(actual)`;
  `bias = sum(forecast - actual) / sum(actual)`. WAPE and bias are null with a
  zero denominator. Report metrics by SKU and horizon and avoid adding
  unlike units.

## Replenishment trial

Compare a predeclared baseline policy to forecast-driven weekly order-up-to
policies. Give all models the same starting stocks, BOMs, pending receipts,
lot sizes, service target, costing assumptions, demand and paired supply
delay draws. At each origin calculate projected lead-time-plus-review
requirements and safety stock based on available training errors. Net them
against the inventory position (on hand plus open supply minus backlog).
Derive historical lead-time distributions only from receipts visible at
that origin, reporting censored lines separately. Draw the what-if lead time
from fixed, paired scenario streams. Never feed the future draw to a policy.

Report demand-positive SKU-weeks with unmet new demand divided by all
demand-positive SKU-weeks as the simulated stockout rate, along with on-time
fill and average stock value. The generated dataset's historical fulfillment
gap is a scenario observation, independent of the later policy benchmark.
