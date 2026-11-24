"""Run the offline Phase 7B.2 experiment and publish an immutable result directory."""

import argparse
import csv
from datetime import date
from hashlib import sha256
from importlib.metadata import version
import json
from pathlib import Path
import platform
import sys

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

from validate import validate
from charts import write_charts
from forecasting import TARGETS, evaluate, load_panel, summarize
from models import XGB_PARAMS, XGB_ROUNDS
from replenishment import SIM_SEED, SERVICE_Z, run_trials, summarize_trials


def write_rows(path, rows):
    with path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def run(dataset, output):
    if output.exists():
        raise FileExistsError(f"Choose a new output directory: {output}")
    validate(dataset)
    config = json.loads((dataset / "config.json").read_text())
    initial = config["training_weeks"]
    first = date.fromisoformat(config["start_week"])
    panels = {target: load_panel(dataset, target, first, config["weeks"]) for target in TARGETS}
    predictions = []
    settings = {}
    validation = {}
    demand_weekly = None
    for target, panel in panels.items():
        print(f"Evaluating {target}", flush=True)
        rows, weekly, tuning, history = evaluate(panel, target, initial)
        predictions.extend(rows)
        settings[target] = tuning
        validation[target] = history
        if target == "finished_demand":
            demand_weekly = weekly

    chosen = min(validation["finished_demand"], key=lambda model: validation["finished_demand"][model][4])
    print(f"Validation-selected replenishment forecast: {chosen}", flush=True)
    decisions = run_trials(dataset, panels["raw_consumption"], panels["finished_demand"],
                           demand_weekly[chosen], initial)
    overall_stock, by_run, by_sku = summarize_trials(decisions)
    accuracy = summarize(predictions)
    output.mkdir(parents=True)
    for name, rows in (
        ("actual_vs_predicted", predictions), ("forecast_accuracy", accuracy),
        ("replenishment_summary", overall_stock), ("replenishment_by_replication", by_run),
        ("replenishment_by_sku", by_sku), ("replenishment_weekly", decisions),
    ):
        write_rows(output / f"{name}.csv", rows)
    write_charts(output / "forecast_and_replenishment.html", accuracy, predictions, overall_stock)
    metadata = {
        "classification": "SYNTHETIC", "dataset_id": config["dataset_id"], "dataset_seed": config["seed"],
        "dataset_manifest_sha256": sha256((dataset / "manifest.json").read_bytes()).hexdigest(),
        "initial_training_weeks": initial, "holdout_weeks": config["weeks"] - initial, "horizons_weeks": [1, 4],
        "xgboost_parameters": XGB_PARAMS, "xgboost_rounds": XGB_ROUNDS, "selected_parameters": settings,
        "validation_wape_by_target": validation, "policy_forecast_selected_on_four_week_validation": chosen,
        "simulation_seed": SIM_SEED, "safety_stock_z": SERVICE_Z,
        "runtime": {"python": platform.python_version(), "platform": platform.system(), "architecture": platform.machine(),
                    **{pkg: version(pkg) for pkg in ("numpy", "pandas", "scipy", "statsmodels", "xgboost", "plotly")}},
        "code_sha256": {file.name: sha256(file.read_bytes()).hexdigest() for file in (
            *sorted(Path(__file__).resolve().parent.glob("*.py")), PROJECT / "forecast_protocol.py",
        )},
        "files": {file.name: sha256(file.read_bytes()).hexdigest() for file in sorted(output.iterdir())},
    }
    (output / "evaluation_manifest.json").write_text(json.dumps(metadata, sort_keys=True, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=PROJECT / "v1")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    run(args.dataset, args.output)
