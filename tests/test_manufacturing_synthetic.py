import csv
from datetime import date
from decimal import Decimal
import importlib.util
import json
from pathlib import Path
import subprocess
import sys

import pytest


PROJECT = Path(__file__).resolve().parents[1] / "data" / "manufacturing_synthetic"


def module(name):
    spec = importlib.util.spec_from_file_location(f"synthetic_{name}", PROJECT / f"{name}.py")
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def generate(output):
    return subprocess.run(
        [sys.executable, "-B", str(PROJECT / "generate.py"), "--output", str(output)],
        capture_output=True, text=True, check=False,
    )


def test_offline_dataset_reproduces_and_does_not_overwrite(tmp_path):
    output = tmp_path / "new-dataset"
    result = generate(output)
    assert result.returncode == 0, result.stderr
    assert module("validate").validate(output)["result"] == "PASS"
    baseline = {p.name: p.read_bytes() for p in (PROJECT / "v1").iterdir()}
    assert {p.name: p.read_bytes() for p in output.iterdir()} == baseline
    assert generate(output).returncode != 0
    assert {p.name: p.read_bytes() for p in output.iterdir()} == baseline


def test_validator_detects_changed_manufacturing_withdrawal(tmp_path):
    output = tmp_path / "new-dataset"
    result = generate(output)
    assert result.returncode == 0, result.stderr
    path = output / "manufacturing_lines.csv"
    with path.open(newline="") as stream:
        reader = csv.DictReader(stream)
        fields = reader.fieldnames
        rows = list(reader)
    consume = next(row for row in rows if row["role"] == "consume")
    consume["qty"] = str(Decimal(consume["qty"]) + 1)
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    validator = module("validate")
    with pytest.raises(ValueError, match="Checksum manufacturing_lines"):
        validator.validate(output)
    (output / "manifest.json").unlink()
    with pytest.raises(ValueError, match="Manufacturing BOM consumption"):
        validator.validate(output)


def test_forecast_windows_and_metrics():
    protocol = module("forecast_protocol")
    config = json.loads((PROJECT / "config.json").read_text())
    start = date.fromisoformat(config["start_week"])
    one = list(protocol.walk_forward(start, config["weeks"], config["training_weeks"]))
    four = list(protocol.walk_forward(start, config["weeks"], config["training_weeks"], 4))
    assert len(one) == 26 and len(four) == 23
    assert one[0]["train_through"] == "2026-05-17" and one[0]["forecast_origin"] == "2026-05-18"
    assert one[-1]["target_through"] == four[-1]["target_through"] == "2026-11-15"
    assert all(window["train_through"] < window["forecast_origin"] for window in one + four)
    assert protocol.forecast_metrics([10, 30], [12, 26]) == {
        "mae": Decimal("3"), "wape": Decimal("0.15"), "forecast_bias": Decimal("-0.05"),
    }
    assert protocol.forecast_metrics([0], [1])["wape"] is None
    assert protocol.stockout_rate([(10, 2), (5, 0), (0, 0)]) == Decimal("0.5")
    with pytest.raises(ValueError, match="cannot exceed"):
        protocol.stockout_rate([(5, 6)])
