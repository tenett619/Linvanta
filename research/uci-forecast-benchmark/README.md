# UCI Online Retail II forecasting benchmark

This standalone research project compares four methods on observed UK online-retail unit sales. It uses the public [UCI Online Retail II dataset](https://archive.ics.uci.edu/dataset/502/online+retail+ii) and has no dependency on the Linvanta application or its databases.

## Reproduce

Run these commands from this directory using Python 3.13. All installed dependencies, caches, raw data and artifacts stay here.

```sh
mkdir -p .home .tmp .cache/pip data/raw
export TMPDIR="$PWD/.tmp" XDG_CACHE_HOME="$PWD/.cache" PIP_CACHE_DIR="$PWD/.cache/pip"
export PYTHONDONTWRITEBYTECODE=1 PIP_CONFIG_FILE=/dev/null
unset PIP_INDEX_URL PIP_EXTRA_INDEX_URL PYTHONPATH
python3 -m venv .venv
.venv/bin/python -m pip install --index-url https://pypi.org/simple -r requirements-lock.txt

curl --proto '=https' -fL --connect-timeout 20 --max-time 2400 \
  'https://archive.ics.uci.edu/static/public/502/online%2Bretail%2Bii.zip' \
  -o .tmp/online-retail-ii.zip
mv .tmp/online-retail-ii.zip data/raw/online-retail-ii.zip

# On Apple Silicon, only if importing XGBoost reports a missing libomp:
# sh setup_macos_openmp.sh
sh run.sh
```

`run.sh` preprocesses the official ZIP, checks the workbook SHA-256, then evaluates 26 weekly origins. An exact original XLSX can also be supplied via `sh run.sh --source data/raw/online_retail_II.xlsx --download-url <acquisition-url>`. The parser pins the same original workbook hash for both modes. Raw data and processed SKU-week input are Git-ignored.

```sh
DYLD_LIBRARY_PATH="$PWD/runtime/lib" OMP_NUM_THREADS=1 \
  .venv/bin/python -B -m unittest -v
```

## Outputs

- `results/data_audit.json` contains file hashes, raw coverage, filter counts and cohort eligibility.
- `results/model_comparison.csv` contains pooled WAPE, MASE and signed bias.
- `results/sku_metrics.csv` contains the same metrics for each SKU and model.
- `results/predictions.csv` contains origin, forecast end date, actual and predicted units, signed error and training-only MASE denominator.
- `results/folds.csv` shows the time boundaries and XGBoost training counts at each origin.
- `results/actual_vs_predicted.png` and `results/actual_vs_predicted_skus.png` visualize cohort totals and the first four pre-ranked SKUs.
- `TECHNICAL_REPORT.md` explains the protocol, results and limitations.

Dataset attribution: Chen, D. (2012). *Online Retail II* [Dataset]. UCI Machine Learning Repository. [DOI 10.24432/C5CG6D](https://doi.org/10.24432/C5CG6D). [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Derived outputs use a UK sales subset, SKU selection and weekly aggregation, as documented in the report.
