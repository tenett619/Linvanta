# Résumé project summary

**Linvanta | Supply Chain Planning and Procurement Intelligence**\
React, TypeScript, FastAPI, Python, XGBoost

- Built an offline planning and sourcing portfolio connecting SKU forecasts,
  BOM-based material requirements, warehouse inventory policies and supplier
  evidence, using 28,010 synthetic manufacturing records across 104 weeks.
- Evaluated four-week finished-goods forecasts on a 26-week chronological
  holdout, achieving 8.07% WAPE with pooled XGBoost versus 16.56% for a
  last-observation baseline on synthetic demand.
- Analyzed 20 paired synthetic replenishment experiments that recorded a
  19.0% relative reduction in demand-positive SKU-week stockouts and a
  5.11% reduction in average raw-material inventory value.

**Optional research line:** Benchmarked four forecasting methods on 40 UK
Online Retail II SKUs across 26 weekly forecast origins. Eight-week Moving
Average achieved the lowest four-week WAPE, 45.41%.

The stockout and inventory figures come from the frozen simulation evidence.
See [evaluation evidence and its reproducibility limits](PORTFOLIO_EVALUATION.md).
