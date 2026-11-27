# Four-week retail sales forecasting on UCI Online Retail II

## Research question

How accurately do four fixed forecasting methods predict cumulative sold units over the next four weeks for a high-volume UK retail SKU cohort? The evaluation measures out-of-sample forecast error on independently observed retail transactions. Its scope is external forecasting research.

## Source and preprocessing

Chen, D. (2012). *Online Retail II* [Dataset]. UCI Machine Learning Repository. [Dataset page](https://archive.ics.uci.edu/dataset/502/online+retail+ii) · [DOI](https://doi.org/10.24432/C5CG6D) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

Both workbook sheets are combined. Invoices are mapped to complete Monday-start weeks from 7 December 2009 through the week starting 28 November 2011. Boundary fragments are dropped. The sequential filter keeps United Kingdom purchases with non-cancelled invoice IDs, positive integer quantities, positive prices, and stock codes consisting of five digits followed by up to two letters. That SKU rule excludes services and administrative codes and can also exclude atypical merchandise codes. Exact repeated rows are counted and retained because the workbook has no line-level key to disambiguate them from separate purchases. Missing customer IDs do not affect unit aggregation. Customer IDs and descriptions are never exported.

The target is positive gross units sold. Returns and corrections are excluded. Missing SKU-week transactions are zero-filled as zero observed sales. The workbook alone cannot identify unsatisfied demand or tell whether a SKU was out of stock. A calendar origin assumes a complete preceding week's transactions are available before the next week starts.

## Evaluation protocol and models

The cohort is fixed using data through the first 75 complete weeks. Eligible products had positive sales in at least 40 of those weeks and their first positive sale within the first 12 weeks. The 40 SKUs with the largest eligible training-period quantities are selected, with stock code as the tie-breaker. Each model forecasts the same cohort on the same 26 weekly origins. Training histories expand from 75 to 100 weeks. Scored windows are four consecutive weeks, so adjacent evaluations overlap by three weeks. The model configurations were fixed before evaluation.

| Model | Four-week prediction |
| --- | --- |
| Seasonal Naive | Sum the four comparable weeks 52 weeks earlier. |
| Moving Average | Multiply the mean of the last eight observed weeks by four. |
| ETS | Refit additive-error, level-only ETS(A,N,N) for each SKU at each origin and sum four nonnegative weekly predictions. |
| XGBoost | Refit one pooled direct model at each origin with 140 depth-three trees, square-error objective, SKU index, sales lags, rolling summaries and annual calendar features. Exact parameters are in `models.py` and `config.json`. |

XGBoost training labels have four complete weeks ending at or before the forecast origin. The lagged and rolling features for each training example use only observations preceding that example. Models receive no future price, availability or sales observations. Fit warnings are captured in the run metadata.

## Measures

For each SKU and origin, error is forecast minus observed four-week units.

- **WAPE (%)** = 100 × sum of absolute errors ÷ sum of observed units. The model-level result pools the SKU-origin errors before dividing.
- **MASE** = mean of absolute error divided by a training-only naive scale for each SKU-origin. The scale is the mean absolute difference between adjacent, disjoint four-week totals aligned backwards from that origin. Zero or undefined scales are excluded from MASE and counted separately. The denominator is a lag-one **four-week block** comparator.
- **Forecast bias (%)** = 100 × sum of signed errors ÷ sum of observed units. Positive values indicate overforecasting, negative values underforecasting. A zero actual denominator is exported as undefined for WAPE and bias.

The actual-vs-predicted cohort plot sums quantities across all benchmark SKUs at each origin; the WAPE table calculates errors separately per SKU-origin so opposing errors do not cancel.

## Interpretation boundaries

This benchmark covers one UK-based online retailer and a fixed high-volume cohort. Eligibility favors better-observed items and limits conclusions about sparse and newly introduced products. The history covers only about two years and overlapping windows are correlated. Bulk wholesale purchases can drive sales spikes. Results should not be treated as a manufacturing forecast, an inventory-policy result, or a claim about an enterprise's realized performance.

## Data audit findings

The workbook was acquired via a read-only public mirror after the direct UCI transfer proved slow. Its entire 45,622,278-byte XLSX matched the [published snapshot SHA-256](https://raw.githubusercontent.com/DiogoRibeiro7/data/main/datasets/online-retail-ii/metadata.yaml), the size and CRC-32 from UCI’s official ZIP member header, and the first 21,860,301 bytes downloaded directly from UCI. The workbook SHA-256 is `bcbe73b35f5b7babf197fb0cb983a11f5d9ff929078d4aa53d171b1f2df2e980`. The original supplier of the data is UCI. The mirror was used solely as a transport for the checksum-verified workbook.

| Workbook audit | Observed |
| --- | ---: |
| Total invoice lines | 1,067,371 |
| Year 2009–2010 sheet | 525,461 |
| Year 2010–2011 sheet | 541,910 |
| Invoice timestamp range | 2009-12-01 07:45 to 2011-12-09 12:50 |
| Rows missing customer ID | 243,007 |
| Extra exact duplicate rows | 34,335 |

| Sequential filter (mutually exclusive) | Rows |
| --- | ---: |
| Outside the complete-week window | 32,112 |
| Other country | 84,269 |
| Cancelled invoice | 16,290 |
| Nonpositive or invalid quantity | 3,415 |
| Nonpositive or invalid price | 2,695 |
| Nonstandard stock code | 2,603 |
| Invalid timestamp | 0 |
| Retained UK sales lines | 925,987 |

The retained data covers 4,663 SKUs. At the first origin, 1,250 passed the history requirements. The fixed 40-SKU panel has 4,160 SKU-weeks, 291 of them zero. There are two weeks with no retained UK lines across the entire dataset, starting 28 December 2009 and 27 December 2010. Both remain in the calendar. The zero fill cannot distinguish closures from missing observations.

## Measured results

The first origin was 16 May 2011 and the last was 7 November 2011. The last window ended on 5 December 2011, exclusive. There were 1,040 SKU-origin forecasts per model and 4,160 prediction rows total. The WAPE and bias denominator is 1,373,873 observed units per model across the scored windows. Overlapping windows cause individual weeks to contribute to several origins. MASE has 1,040 valid scales per model.

| Model | WAPE ↓ | MASE ↓ | Forecast bias |
| --- | ---: | ---: | ---: |
| Seasonal Naive | 73.26% | 1.2644 | +47.72% |
| Moving Average | **45.41%** | **0.7397** | −4.09% |
| ETS | 46.44% | 0.7487 | **+3.22%** |
| XGBoost | 46.55% | 0.7561 | +3.91% |

The eight-week Moving Average had the lowest pooled WAPE and MASE. Its WAPE was 1.04 percentage points below ETS and 1.14 points below XGBoost. ETS had the smallest absolute pooled bias. SKU-level results varied: among the 39 SKUs with positive observed holdout totals, Moving Average had the lowest WAPE on 14, XGBoost on 13, and ETS and Seasonal Naive on six each. SKU 84270 had zero actual units over the scored windows, so its WAPE and bias are blank, while its MASE is available. XGBoost used 2,360 training examples at the first origin and 3,360 at the last. There were no captured ETS fit warnings.

Seasonal Naive systematically overforecast on this holdout. With fewer than two completed years at every origin, it relied on a single prior-year analogue. The benchmark supports keeping the simple Moving Average as the aggregate comparator for this cohort. The differences among Moving Average, ETS and XGBoost are descriptive. No statistical significance or expected performance for another retailer was estimated.

## Verification and artifacts

Five automated tests cover preprocessing filters, signed bias, WAPE and MASE scaling, permissible XGBoost label boundaries and prediction invariance to post-origin observations. The result verification script checks the full origin/SKU/model grid and independently recomputes all 160 SKU summaries and four model summaries from exported predictions. Repeating the full preprocessing and evaluation on the same machine produced the same SHA-256 for all eight result files.

- [Data audit](results/data_audit.json) and [source acquisition evidence](audit/acquisition.json)
- [Model comparison](results/model_comparison.csv), [SKU metrics](results/sku_metrics.csv), [predictions](results/predictions.csv) and [folds](results/folds.csv)
- [Cohort chart](results/actual_vs_predicted.png) and [SKU charts](results/actual_vs_predicted_skus.png)
- [Run metadata](results/run_metadata.json) and [reproduction instructions](README.md)
